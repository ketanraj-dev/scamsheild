"""Fail on exact-equivalent or multilingual-E5 cosine > 0.9 overlap with forbidden corpora."""

import argparse
import json
from pathlib import Path

import numpy as np

from core.config import PROJECT_ROOT, Settings
from core.rag import Embedder, MultilingualEmbedder, read_patterns
from eval.dataset import EVAL_PATH, file_hash, load_eval, normalize


class LeakageEmbedder(MultilingualEmbedder):
    """Kannada-capable independent encoder; MiniLM collapses Kannada into UNK vectors.

    E5's model card specifies query: for BOTH sides of symmetric similarity tasks.
    No fitting, labels, or learned threshold; the user's strict >0.9 cutoff is fixed.
    """

    def __init__(self, settings: Settings) -> None:
        super().__init__(
            settings.model_copy(
                update={
                    "embedding_model": "intfloat/multilingual-e5-small",
                }
            )
        )

    def encode(self, texts: list[str]) -> list[list[float]]:
        return super().encode(["query: " + text for text in texts])


def forbidden_entries() -> tuple[list[tuple[str, str]], list[Path]]:
    """Include seed messages, both KB kinds and the separate regression devset."""
    paths = sorted((PROJECT_ROOT / "data/seed").glob("*.jsonl")) + [
        PROJECT_ROOT / "data/devset/regression_cases.jsonl",
    ]
    entries = []
    for path in paths:
        for line in path.read_text().splitlines():
            row = json.loads(line)
            if "text" in row:
                entries.append((f"{path.name}:{row['id']}", row["text"]))
    for pattern in read_patterns():
        entries.extend(
            [
                (pattern.id + ":document", pattern.search_text()),
                (pattern.id + ":description", pattern.description),
                (pattern.id + ":phrases", "\n".join(pattern.typical_phrases)),
            ]
        )
    return entries, paths


def overlaps(
    candidates: list[tuple[str, str]],
    references: list[tuple[str, str]],
    embedder: Embedder,
    threshold: float = 0.9,
) -> tuple[list[dict], float]:
    """Return all forbidden pairs, not just the nearest, with normalized cosine scores."""
    if not candidates or not references:
        return [], 0.0
    left = np.asarray(embedder.encode([text for _, text in candidates]), dtype=float)
    right = np.asarray(embedder.encode([text for _, text in references]), dtype=float)
    left /= np.maximum(np.linalg.norm(left, axis=1, keepdims=True), 1e-12)
    right /= np.maximum(np.linalg.norm(right, axis=1, keepdims=True), 1e-12)
    scores = np.clip(left @ right.T, -1, 1)
    violations = []
    for i, (case_id, text) in enumerate(candidates):
        for j, (source, reference) in enumerate(references):
            exact = normalize(text) == normalize(reference)
            if exact or scores[i, j] > threshold:
                violations.append(
                    {"id": case_id, "source": source, "cosine": float(scores[i, j]), "exact": exact}
                )
    return violations, float(scores.max())


def audit(path: Path, embedder: Embedder) -> dict:
    """Fingerprint every checked file so future runs cannot reuse a stale audit."""
    cases = load_eval(path)
    references, sources = forbidden_entries()
    violations, maximum = overlaps([(c.id, c.text) for c in cases], references, embedder)
    duplicates = len(cases) - len({normalize(c.text) for c in cases})
    return {
        "passed": not violations and not duplicates,
        "threshold": 0.9,
        "embedding_model": embedder.model_name,
        "eval_count": len(cases),
        "reference_views": len(references),
        "max_cosine": maximum,
        "duplicate_eval_texts": duplicates,
        "violations": violations,
        "fingerprints": {str(p.relative_to(PROJECT_ROOT)): file_hash(p) for p in [path, *sources]},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--eval-set", type=Path, default=EVAL_PATH)
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "results/leakage_audit.json")
    args = parser.parse_args()
    report = audit(args.eval_set, LeakageEmbedder(Settings()))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(
        f"Eval={report['eval_count']}, forbidden views={report['reference_views']}, "
        f"max cosine={report['max_cosine']:.6f}, violations={len(report['violations'])}"
    )
    for violation in report["violations"]:
        print(violation)
    if not report["passed"]:
        parser.exit(1, "Leakage check failed. Do not evaluate this corpus.\n")
    print("Leakage check passed.")


if __name__ == "__main__":
    main()
