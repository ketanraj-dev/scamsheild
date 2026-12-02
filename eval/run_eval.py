"""Evaluate five frozen approaches; a ten-case pilot precedes full paid evaluation."""

import argparse
import json
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from string import Template
from time import perf_counter

from core.classifier import MODEL_PATH, Classifier
from core.config import PROJECT_ROOT, Settings
from core.detector import Detector
from core.errors import ConfigurationError, ProviderError
from core.evidence import align_red_flags
from core.guard import InjectionGuard, data_payload
from core.rag import MultilingualEmbedder, PatternStore, read_patterns
from core.schemas import AnalyzeRequest, ModelAnalysis
from core.signals import collect_signals
from eval.cache import PredictionCache, cache_key
from eval.costs import SOURCES, MeteredProvider, rate_for
from eval.dataset import EVAL_PATH, file_hash, load_eval
from eval.metrics import APPROACH_NAMES
from eval.reporting import write_csv, write_reports
from llm.provider import PROMPT_DIR, create_provider, generate_validated, read_prompt
from scripts.check_leakage import forbidden_entries

APPROACHES = list(APPROACH_NAMES)
VERSIONS = {
    "A": "classifier_v2",
    "B0": "eval_zero_shot_v2",
    "B": "detector_v4",
    "C": "detector_v4",
    "C-no-signals": "detector_v4",
}
OUTPUT = PROJECT_ROOT / "results/v4"


def check_preflight() -> dict:
    """Require a successful current audit and frozen corpus/prompts before inference."""
    audit = json.loads((OUTPUT / "leakage_audit.json").read_text())
    _, sources = forbidden_entries()
    expected = {str(p.relative_to(PROJECT_ROOT)): file_hash(p) for p in [EVAL_PATH, *sources]}
    if (
        not audit["passed"]
        or audit["fingerprints"] != expected
        or audit["threshold"] != 0.9
        or audit["embedding_model"] != "intfloat/multilingual-e5-small"
        or audit["violations"]
        or audit["max_cosine"] > 0.9
    ):
        raise ValueError("Leakage audit failed or stale. Run python -m scripts.check_leakage.")
    manifest = json.loads(EVAL_PATH.with_name("eval_manifest.json").read_text())
    if manifest["eval_sha256"] != file_hash(EVAL_PATH):
        raise ValueError("Frozen eval corpus changed. Do not score a silently changed holdout.")
    for name, value in manifest["prompt_hashes"].items():
        if file_hash(PROMPT_DIR / name) != value:
            raise ValueError(
                "A frozen prompt changed: bump its version and record a new experiment."
            )
    experiment = json.loads((PROJECT_ROOT / "data/devset/v4_experiment.json").read_text())
    for name, value in experiment["frozen_files"].items():
        if file_hash(PROJECT_ROOT / name) != value:
            raise ValueError(
                "V4 development changed after freezing; record a new experiment first."
            )
    return manifest | {"v4_experiment": experiment}


def context_fingerprint(settings: Settings) -> dict:
    files = [
        *sorted((PROJECT_ROOT / "core").glob("*.py")),
        *sorted((PROJECT_ROOT / "llm").glob("*.py")),
        *sorted((PROJECT_ROOT / "eval").glob("*.py")),
        *sorted(PROMPT_DIR.glob("*.md")),
        *sorted((PROJECT_ROOT / "data/seed").glob("*.jsonl")),
    ]
    return {
        "files": {str(p.relative_to(PROJECT_ROOT)): file_hash(p) for p in files},
        "experiment_version": "v4",
        "guard_version": "guard_v2",
        "provider": settings.llm_provider,
        "detector_model": getattr(settings, f"{settings.llm_provider}_model"),
        "guard_model": getattr(settings, f"{settings.llm_provider}_guard_model"),
        "top_k": settings.rag_top_k,
        "max_attempts": settings.llm_max_attempts,
        "timeout": settings.llm_timeout_seconds,
        "output_language": "en",
        "embedding_model": settings.embedding_model,
        "classifier_sha256": file_hash(MODEL_PATH) if MODEL_PATH.exists() else None,
    }


def require_live_approval(
    case_count: int, approaches: list[str], misses: int, allowed: bool
) -> None:
    if case_count > 10 and any(a != "A" for a in approaches) and misses and not allowed:
        raise ValueError(
            "Full live evaluation requires approval after the pilot. "
            "Review results/evaluation.json; then use --allow-full-live only "
            "after the user has approved the cost."
        )


class TraceRetriever:
    def __init__(self, store) -> None:
        self.store, self.matches = store, []

    def retrieve(self, text, top_k=3):
        self.matches = self.store.retrieve(text, top_k)
        return self.matches


class Runner:
    """Lazy local models and API adapters; cache hits never construct an API client."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._embedder = self._classifier = self._store = None
        self._primary = self._guard = None

    @property
    def embedder(self):
        if self._embedder is None:
            self._embedder = MultilingualEmbedder(self.settings)
        return self._embedder

    @property
    def classifier(self):
        if self._classifier is None:
            self._classifier = Classifier.load(self.embedder)
        return self._classifier

    @property
    def store(self):
        if self._store is None:
            # A dedicated snapshot contains ONLY the 35 validated KB documents.
            # Avoid accidental stale records in the interactive application's Chroma index.
            self._store = PatternStore(
                PROJECT_ROOT / ".cache/eval_chroma", self.embedder, "eval_patterns_v1"
            )
            expected = {p.id for p in read_patterns()}
            extra = set(self._store.collection.get()["ids"]) - expected
            if extra:
                self._store.collection.delete(ids=sorted(extra))
            self._store.ingest(read_patterns())
        return self._store

    def predict(self, approach: str, text: str, sender: str | None) -> dict:
        events: list[dict] = []
        start = perf_counter()
        evidence = []
        signal_evidence = []
        initialization_seconds = 0.0
        try:
            if approach == "A":
                _ = self.classifier
            elif approach in {"C", "C-no-signals"}:
                _ = self.store
            initialization_seconds = perf_counter() - start
            start = perf_counter()
            if approach == "A":
                result = self.classifier.predict(text)
            else:
                if self._primary is None:
                    self._primary = create_provider(self.settings)
                primary = MeteredProvider(self._primary, events)
                if approach in {"B0", "B"}:
                    # B includes detector and locale demonstrations. B0 removes both.
                    parts = [
                        read_prompt(
                            "eval_zero_shot_v2.md" if approach == "B0" else "detector_v4.md"
                        ),
                        Template(read_prompt("language_v1.md")).substitute(
                            language_name="English", language="en"
                        ),
                    ]
                    if approach == "B":
                        parts.append(read_prompt("language_en_v1.md"))
                    user = data_payload(
                        {
                            "message": text,
                            "output_language": "en",
                            "retrieved_patterns": [],
                            "injection_quotes": [],
                        }
                    )

                    quote_repairs = []

                    def quotes(answer):
                        quote_repairs.extend(align_red_flags(answer, text))

                    answer = generate_validated(
                        primary,
                        "\n\n".join(parts),
                        user,
                        ModelAnalysis,
                        self.settings.llm_max_attempts,
                        quotes,
                    )
                    result = answer.model_dump(mode="json", exclude={"reasoning"}) | {
                        "signals": [],
                        "matched_patterns": [],
                        "prompt_version": VERSIONS[approach],
                        "model": primary.model,
                        "consistency_checked": False,
                        "quote_repairs": quote_repairs,
                    }
                else:
                    if self._guard is None:
                        self._guard = create_provider(self.settings, "guard")
                    guard = MeteredProvider(self._guard, events)
                    retriever = TraceRetriever(self.store)
                    if approach == "C":
                        signal_evidence = [s.model_dump() for s in collect_signals(text, sender)[2]]
                    try:
                        result = (
                            Detector(
                                primary,
                                retriever,
                                top_k=self.settings.rag_top_k,
                                max_attempts=self.settings.llm_max_attempts,
                                guard=InjectionGuard(guard, self.settings.llm_max_attempts),
                                use_signals=approach == "C",
                            )
                            .analyze(AnalyzeRequest(text=text, sender=sender))
                            .model_dump(mode="json")
                        )
                    finally:
                        evidence = [p.model_dump(mode="json") for p in retriever.matches]
            result["error"] = ""
        except (ProviderError, ConfigurationError, ValueError, OSError) as exc:
            result = {
                "verdict": None,
                "risk_score": None,
                "red_flags": [],
                "signals": signal_evidence,
                "matched_patterns": evidence,
                "prompt_version": VERSIONS[approach],
                "error": str(exc),
            }
        latency = perf_counter() - start
        costs = [e["estimated_cost_usd"] for e in events]
        cost = sum(c for c in costs if c is not None)
        return result | {
            "initialization_seconds": initialization_seconds,
            "latency_seconds": latency,
            "estimated_cost_usd": cost,
            "cost_unknown": any(c is None for c in costs),
            "calls": events,
        }


class LockedEmbedder:
    """Serialize short local encodes; paid calls run independently on worker clients."""

    def __init__(self, embedder):
        self.embedder, self.model_name = embedder, embedder.model_name
        self.lock = threading.Lock()

    def encode(self, texts):
        with self.lock:
            return self.embedder.encode(texts)


def prediction_jobs(settings, approaches, cases, cache, keys, cache_only, workers):
    """Separate SDK adapters per thread, so per-response token usage cannot race."""
    parent = Runner(settings)
    if workers > 1 and not cache_only:
        needed = {a for a in approaches if any(cache.get(keys[a, c.id]) is None for c in cases)}
        if "A" in needed:
            _ = parent.classifier
        if needed & {"C", "C-no-signals"}:
            _ = parent.store
        if parent._embedder is not None:
            parent._embedder = LockedEmbedder(parent._embedder)
            if parent._classifier is not None:
                parent._classifier.embedder = parent._embedder
            if parent._store is not None:
                parent._store.embedder = parent._embedder
    local = threading.local()

    def job(case, approach):
        start = perf_counter()
        key = keys[approach, case.id]
        result = cache.get(key)
        cached = result is not None
        if result is None:
            if cache_only:
                result = {
                    "error": "Cache miss (--cache-only)",
                    "verdict": None,
                    "risk_score": None,
                    "latency_seconds": 0,
                    "estimated_cost_usd": 0,
                    "red_flags": [],
                    "signals": [],
                    "matched_patterns": [],
                }
            else:
                if not hasattr(local, "runner"):
                    local.runner = Runner(settings)
                    local.runner._embedder = parent._embedder
                    local.runner._classifier = parent._classifier
                    local.runner._store = parent._store
                result = local.runner.predict(approach, case.text, case.sender)
        return case, approach, key, result, cached, perf_counter() - start

    if workers == 1:
        for case in cases:
            for approach in approaches:
                yield job(case, approach)
    else:
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = [executor.submit(job, case, a) for case in cases for a in approaches]
            for future in as_completed(futures):
                yield future.result()


def select_approaches(raw: str) -> list[str]:
    approaches = raw.split(",")
    if (
        not approaches
        or len(set(approaches)) != len(approaches)
        or any(a not in APPROACHES for a in approaches)
    ):
        raise ValueError("Use unique comma-separated approaches: " + ",".join(APPROACHES))
    return approaches


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approaches", default=",".join(APPROACHES))
    parser.add_argument("--provider", choices=["openai", "gemini"], default="openai")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--workers", type=int, default=1, help="Independent API workers, 1..8.")
    parser.add_argument("--allow-full-live", action="store_true")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument(
        "--cache-only", action="store_true", help="Never call an API on a cache miss."
    )
    args = parser.parse_args()
    output = args.output or OUTPUT
    try:
        approaches = select_approaches(args.approaches)
        if not 1 <= args.workers <= 8:
            raise ValueError("--workers must be between 1 and 8.")
        if args.limit is not None and args.limit < 1:
            raise ValueError("--limit must be positive.")
        frozen = check_preflight()
        all_cases = load_eval()
        cases = all_cases[: args.limit] if args.limit else all_cases
        settings = Settings(llm_provider=args.provider)
        if "A" in approaches and not MODEL_PATH.exists():
            raise ValueError("Train A first: python -m scripts.train_classifier")
        context = context_fingerprint(settings)
        cache = PredictionCache(PROJECT_ROOT / ".cache/eval_predictions")
        keys = {
            (a, c.id): cache_key(
                approach=a,
                prompt_version=VERSIONS[a],
                text=c.text,
                sender=c.sender,
                context=context,
            )
            for a in approaches
            for c in cases
        }
        misses = sum(
            cache.get(keys[a, c.id]) is None for a in approaches if a != "A" for c in cases
        )
        if not args.cache_only:
            require_live_approval(len(cases), approaches, misses, args.allow_full_live)
        for model in (context["detector_model"], context["guard_model"]):
            if any(a != "A" for a in approaches):
                rate_for(model)
    except (ValueError, OSError, KeyError) as exc:
        parser.error(str(exc))
    rows = []
    run_id = datetime.now(UTC).isoformat()
    output.mkdir(parents=True, exist_ok=True)
    for case, approach, key, result, cached, run_latency in prediction_jobs(
        settings, approaches, cases, cache, keys, args.cache_only, args.workers
    ):
        if not cached:
            if not args.cache_only:
                with (output / "cost_ledger.jsonl").open("a", encoding="utf-8") as ledger:
                    ledger.write(
                        json.dumps(
                            {
                                "run_id": run_id,
                                "id": case.id,
                                "approach": approach,
                                "cache_key": key,
                                "estimated_cost_usd": result.get("estimated_cost_usd"),
                                "cost_unknown": result.get("cost_unknown", False),
                                "error": result.get("error", ""),
                                "calls": result.get("calls", []),
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
            cache.put(key, result)
        row = (
            result
            | case.model_dump(mode="json")
            | {
                "predicted_category": result.get("category"),
                "experiment_version": "v4",
                "approach": approach,
                "approach_name": APPROACH_NAMES[approach],
                "cached": cached,
                "run_cost_usd": 0 if cached else result.get("estimated_cost_usd", 0),
                "run_latency_seconds": run_latency,
                "cache_key": key,
                "trust_signals_used": result.get("signals", []),
                "retrieved_patterns": result.get("matched_patterns", []),
                "run_id": run_id,
            }
        )
        row["predicted_label"] = (
            "error" if row.get("error") else "legit" if row["verdict"] == "LIKELY SAFE" else "scam"
        )
        row["correct"] = row["predicted_label"] == row["label"]
        rows.append(row)
        with (output / "postcheck_overrides.jsonl").open("a", encoding="utf-8") as audit_log:
            for event in row.get("guard_overrides", []):
                audit_log.write(
                    json.dumps(
                        {"run_id": run_id, "id": case.id, "approach": approach, **event},
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        # Cache and cost ledger are durable per prediction; batch the larger CSV checkpoints.
        if len(rows) == 1 or len(rows) % 5 == 0:
            write_csv(output / "predictions.csv", rows)
        print(
            f"{case.id} {approach:12} {str(row['verdict'] or 'ERROR'):12} "
            f"score={str(row['risk_score']):3} {'cache' if cached else 'fresh'} "
            f"cost=${row['run_cost_usd']:.5f}",
            flush=True,
        )
        if row.get("error"):
            print("  " + row["error"], flush=True)
    manifest = {
        "run_id": run_id,
        "pilot": len(cases) < len(all_cases),
        "n": len(cases),
        "total_cases": len(all_cases),
        "approaches": approaches,
        "provider": args.provider,
        "configuration": context,
        "frozen_dataset": frozen,
        "pricing_sources": SOURCES,
        "rates_checked": "2026-11-09",
        "output_language": "en",
        "cache_only": args.cache_only,
        "workers": args.workers,
        "experiment_version": "v4",
        "scope_note": "V4 fixes were motivated by v3 pilot errors; v4 evaluation may be "
        "slightly optimistic. Development used only fresh devset cases; classifier threshold "
        "selection used seed training data only. Eval text and labels were unchanged. "
        "C-no-signals disables all deterministic signal-dependent policies.",
    }
    report = write_reports(rows, approaches, output, manifest)
    projection = {}
    for metric in report["metrics"]:
        estimated = metric["estimated_cost_usd"] / len(cases) * len(all_cases)
        projection[metric["approach"]] = {
            "full_estimated_usd": estimated,
            "remaining_estimated_usd": estimated * (len(all_cases) - len(cases)) / len(all_cases),
            "cost_unknown_cases": metric["cost_unknown_cases"],
        }
    (output / "cost_projection.json").write_text(json.dumps(projection, indent=2) + "\n")
    for metric in report["metrics"]:
        print(
            f"{metric['approach']:12} n={metric['n']} errors={metric['errors']} "
            f"precision={metric['precision']} recall={metric['recall']} f1={metric['f1']} "
            f"FPR={metric['false_positive_rate']} cost=${metric['estimated_cost_usd']:.5f}"
        )
    print("Full-run cost projection:", json.dumps(projection), flush=True)
    if any(row.get("error") for row in rows):
        parser.exit(1, "Some predictions failed. Inspect reports; failures were not cached.\n")


if __name__ == "__main__":
    main()
