"""Independent metric arithmetic, dataset boundaries, real sklearn and disk-cache behavior."""

import json
from collections import Counter
from pathlib import Path
from unittest.mock import Mock

import numpy as np
import pytest

from core.classifier import TRAIN_PATHS, Classifier, score_verdict, training_records
from core.config import Settings
from core.detector import Detector
from core.schemas import AnalyzeRequest
from eval.cache import PredictionCache, cache_key
from eval.costs import MeteredProvider
from eval.dataset import load_eval
from eval.metrics import ablation, compute, summarize
from eval.run_eval import Runner, require_live_approval, select_approaches
from llm.provider import read_prompt
from scripts.check_leakage import forbidden_entries, overlaps
from scripts.regression_debug import load_cases
from tests.conftest import ScriptedProvider, TinyEmbedder


def prediction(label, verdict, **extra):
    return {
        "id": "case",
        "label": label,
        "verdict": verdict,
        "error": "",
        "risk_score": 90,
        "latency_seconds": 2,
        "run_latency_seconds": 1,
        "estimated_cost_usd": 0.01,
        "run_cost_usd": 0.01,
        "approach": "C",
        "category": "other",
        "language": "en",
        "difficulty": "hard",
        **extra,
    }


def test_metrics_hand_computed_with_suspicious_and_failure():
    rows = [
        prediction("scam", "SCAM"),
        prediction("legit", "SUSPICIOUS"),
        prediction("legit", "LIKELY SAFE"),
        prediction("scam", "LIKELY SAFE"),
        prediction("scam", None, error="timeout", cost_unknown=True),
    ]
    m = compute(rows)
    assert (m["tp"], m["fp"], m["tn"], m["fn"]) == (1, 1, 1, 1)
    assert m["precision"] == m["recall"] == m["f1"] == m["false_positive_rate"] == 0.5
    assert m["accuracy"] == 0.4 and m["completed_accuracy"] == 0.5
    assert m["coverage"] == 0.8 and m["errors"] == 1 and m["cost_unknown_cases"] == 1
    assert m["confusion_matrix_3class"] == [[1, 1, 0], [0, 0, 0], [1, 0, 1]]
    assert m["estimated_cost_usd"] == pytest.approx(0.05)


def test_metrics_empty_denominators_are_undefined():
    m = compute([])
    assert m["accuracy"] is m["f1"] is m["recall"] is m["false_positive_rate"] is None
    assert compute([prediction("legit", "LIKELY SAFE")])["recall"] is None


def test_metrics_language_category_hard_and_paired_ablation():
    rows = [
        prediction("scam", "SCAM", id="1", language="kn", category="fake_kyc"),
        prediction("legit", "LIKELY SAFE", id="2", difficulty="easy"),
        prediction("scam", "LIKELY SAFE", id="1", approach="C-no-signals"),
        prediction("legit", None, id="2", approach="C-no-signals", error="timeout"),
    ]
    metrics, details = summarize(rows, ["C", "C-no-signals"])
    assert metrics[0]["per_language_f1"]["kn"] == 1
    assert metrics[0]["per_category_recall"]["fake_kyc"] == 1
    assert metrics[0]["hard_n"] == 1
    assert any(r["slice"] == "difficulty" for r in details)
    impact = ablation(rows)
    assert impact["paired_n"] == 1 and impact["excluded_unpaired"] == 1
    assert impact["full_minus_no_signals"]["recall"] == 1


def test_eval_corpus_is_fresh_balanced_multilingual_and_complete():
    rows = load_eval()
    assert len(rows) == 150 and len({r.text for r in rows}) == 150
    assert Counter(r.label for r in rows) == {"scam": 90, "legit": 60}
    assert {r.language for r in rows} == {"en", "hi", "hinglish", "kn"}
    assert len({r.category for r in rows if r.label == "scam"}) == 13
    assert {r.difficulty for r in rows} == {"easy", "hard"}
    assert not {r.text for r in rows} & {r.text for r in load_cases()}
    assert Counter(r.label for r in rows[:10]) == {"scam": 6, "legit": 4}
    assert {r.language for r in rows[:10]} == {"en", "hi", "hinglish", "kn"}


def test_leakage_detects_exact_unicode_and_cosine_not_just_strings():
    vectors = {"same": [1, 0], "ＳＡＭＥ": [0, 1], "paraphrase": [1, 0.1], "different": [0, 1]}
    embedder = Mock(model_name="fixture", encode=lambda texts: [vectors[t] for t in texts])
    hits, maximum = overlaps(
        [("a", "ＳＡＭＥ"), ("b", "paraphrase"), ("c", "different")], [("seed", "same")], embedder
    )
    assert {h["id"] for h in hits} == {"a", "b"}
    assert hits[0]["exact"] and not hits[1]["exact"] and maximum > 0.9
    assert overlaps([], [("seed", "same")], embedder) == ([], 0)


def test_leakage_sources_include_all_forbidden_kinds():
    entries, paths = forbidden_entries()
    assert {p.name for p in paths} >= {
        "scam_messages.jsonl",
        "legit_messages.jsonl",
        "scam_patterns.jsonl",
        "legit_patterns.jsonl",
        "regression_cases.jsonl",
    }
    assert any(source.startswith("legit-pattern-") for source, _ in entries)
    assert any(source.startswith("pattern-") for source, _ in entries)
    assert any(source.startswith("regression_cases.jsonl:") for source, _ in entries)


def test_classifier_real_sklearn_train_save_reload_is_seed_only(tmp_path):
    classifier = Classifier(TinyEmbedder())
    classifier.train()
    assert classifier.metadata["training_count"] == 100
    assert set(classifier.metadata["training_ids"]) == {r.id for r in training_records()}
    assert all(p.parent.name == "seed" for p in TRAIN_PATHS)
    assert not set(classifier.metadata["training_ids"]) & {c.id for c in load_eval()}
    path = tmp_path / "classifier.joblib"
    classifier.save(path)
    restored = Classifier.load(TinyEmbedder(), path)
    for text in ["Share your OTP for KYC", "Your parcel was delivered"]:
        before, after = classifier.predict(text), restored.predict(text)
        assert before == after
        assert 0 <= after["scam_probability"] <= 1
        assert (
            after["risk_score"] == score_verdict(after["scam_probability"], restored.threshold)[0]
        )
        assert after["binary_verdict"] == ("legit" if after["verdict"] == "LIKELY SAFE" else "scam")
    np.testing.assert_allclose(classifier.model.coef_, restored.model.coef_)
    with pytest.raises(ValueError, match="visible"):
        restored.predict("   ")
    wrong = TinyEmbedder()
    wrong.model_name = "different-model"
    with pytest.raises(ValueError, match="embedding model changed"):
        Classifier.load(wrong, path)


@pytest.mark.parametrize(
    ("p", "score", "verdict"),
    [
        (0.0, 0, "LIKELY SAFE"),
        (0.299, 29, "LIKELY SAFE"),
        (0.30, 30, "SUSPICIOUS"),
        (0.699, 69, "SUSPICIOUS"),
        (0.7, 70, "SCAM"),
        (1.0, 100, "SCAM"),
    ],
)
def test_classifier_fixed_api_bands(p, score, verdict):
    assert score_verdict(p) == (score, verdict)


def test_cache_invalidation_covers_approach_prompt_text_sender_and_context(tmp_path):
    args = dict(
        approach="C",
        prompt_version="detector_v3",
        text="hello",
        sender="VM-BANK-S",
        context={"provider": "openai", "model": "m1"},
    )
    key = cache_key(**args)
    for field, value in [
        ("approach", "C-no-signals"),
        ("prompt_version", "v4"),
        ("text", "bye"),
        ("sender", "9000000000"),
        ("context", {"provider": "gemini", "model": "m1"}),
    ]:
        assert cache_key(**(args | {field: value})) != key
    cache = PredictionCache(tmp_path)
    assert cache.get(key) is None
    cache.put(key, {"verdict": "SCAM", "error": ""})
    assert cache.get(key)["verdict"] == "SCAM"
    cache.put("failed", {"error": "timeout"})
    assert cache.get("failed") is None
    (tmp_path / "corrupt.json").write_text("{")
    assert cache.get("corrupt") is None
    assert not list(tmp_path.glob("*.tmp"))


def test_cli_cache_second_run_makes_zero_predictions(monkeypatch, tmp_path, capsys):
    from eval import run_eval

    calls = []
    cases = load_eval()[:2]

    def fake_predict(self, approach, text, sender):
        calls.append(text)
        return prediction("scam", "SCAM") | {"signals": [], "matched_patterns": [], "red_flags": []}

    monkeypatch.setattr(run_eval, "check_preflight", lambda: {})
    monkeypatch.setattr(
        run_eval,
        "context_fingerprint",
        lambda settings: {"detector_model": "gpt-4o-mini", "guard_model": "gpt-5-nano"},
    )
    monkeypatch.setattr(run_eval, "load_eval", lambda: cases)
    monkeypatch.setattr(run_eval, "OUTPUT", tmp_path)
    cache = PredictionCache(tmp_path / "cache")
    monkeypatch.setattr(run_eval, "PredictionCache", lambda path: cache)
    monkeypatch.setattr(Runner, "predict", fake_predict)
    monkeypatch.setattr("sys.argv", ["eval", "--approaches", "B0", "--limit", "2"])
    run_eval.main()
    assert len(calls) == 2
    calls.clear()
    monkeypatch.setattr(run_eval, "create_provider", Mock(side_effect=AssertionError("API called")))
    run_eval.main()
    assert not calls
    metrics = json.loads((tmp_path / "evaluation.json").read_text())["metrics"][0]
    assert metrics["cache_hits"] == 2 and metrics["run_cost_usd"] == 0
    assert list((tmp_path / "charts").glob("*.vl.json"))
    assert "Full-run cost projection" in capsys.readouterr().out


def test_full_live_gate_and_approach_names():
    with pytest.raises(ValueError, match="requires approval"):
        require_live_approval(150, ["A", "B0", "B", "C", "C-no-signals"], 600, False)
    require_live_approval(10, ["C"], 10, False)
    require_live_approval(150, ["A"], 150, False)
    require_live_approval(150, ["C"], 0, False)
    require_live_approval(150, ["C"], 150, True)
    assert select_approaches("A,B0,B,C,C-no-signals") == ["A", "B0", "B", "C", "C-no-signals"]
    with pytest.raises(ValueError):
        select_approaches("C,C")


def test_strict_zero_shot_is_mechanical_derivation_without_examples():
    original = read_prompt("detector_v4.md").split("COMPARATIVE EXAMPLES")[0]
    original = original[original.index("ROLE:") :]
    zero = read_prompt("eval_zero_shot_v2.md")
    assert zero[zero.index("ROLE:") :] == original
    assert "COMPARATIVE EXAMPLES" not in zero and "Style examples" not in zero


@pytest.mark.parametrize("approach", ["B0", "B"])
def test_b_variants_have_no_rag_signals_or_guard(monkeypatch, model_answer, approach):
    from eval import run_eval
    from tests.conftest import KYC_TEXT

    provider = ScriptedProvider([json.dumps(model_answer)])
    provider.model = "gpt-4o-mini"
    provider.last_usage = {"input_tokens": 200, "output_tokens": 100}
    monkeypatch.setattr(run_eval, "create_provider", lambda settings: provider)
    result = Runner(Settings()).predict(approach, KYC_TEXT, "VM-BANK-S")
    assert not result["error"] and not result["signals"] and not result["matched_patterns"]
    assert len(provider.calls) == 1 and not provider.guard_calls
    system, user = provider.calls[0]
    assert ("COMPARATIVE EXAMPLES" in system) == (approach == "B")
    assert ("Style examples" in system) == (approach == "B")
    assert "SERVER-COMPUTED STRUCTURAL FACTS" not in system
    assert "retrieved_patterns" in user and '"retrieved_patterns": []' in user


def test_no_signals_ablation_disables_parser_facts_and_severity_floor(store, model_answer):
    text = "Tap https://kotak-fraud-help.com/report to dispute a debit."
    answer = model_answer | {
        "verdict": "SUSPICIOUS",
        "risk_score": 50,
        "red_flags": [
            {
                "quote": "https://kotak-fraud-help.com/report",
                "reason": "Unrecognised reporting route",
            }
        ],
    }
    guard = Mock()
    guard.provider.model = "gpt-5-nano"
    guard.scan.return_value = []
    guard.enforce.side_effect = lambda answer, quotes, language: answer
    guard.post_check.return_value.consistent = True
    provider = ScriptedProvider([json.dumps(answer)])
    result = Detector(provider, store, guard=guard, use_signals=False).analyze(
        AnalyzeRequest(text=text, sender="VM-KOTAKB-S")
    )
    assert result.verdict == "SUSPICIOUS" and result.risk_score == 50
    assert result.sender_info is None and not result.signals and not result.url_facts
    assert "SERVER-COMPUTED STRUCTURAL FACTS" not in provider.calls[0][0]
    assert guard.post_check.call_args.args[-1] is None
    assert guard.post_check.call_args.kwargs["url_facts"] == []


def test_metering_counts_all_calls_and_unknown_usage():
    provider = Mock(name="openai", model="gpt-5-nano")
    provider.name = "openai"
    provider.generate_json.return_value = "{}"
    provider.last_usage = {"input_tokens": 100, "output_tokens": 400}
    events = []
    meter = MeteredProvider(provider, events)
    schema = Mock(__name__="ModelAnalysis")
    meter.generate_json("system", "user", schema)
    meter.generate_json("system", "retry", schema)
    assert len(events) == 2
    assert sum(e["estimated_cost_usd"] for e in events) == pytest.approx(0.00033)
    provider.last_usage = None
    meter.generate_json("s", "u", schema)
    assert events[-1]["estimated_cost_usd"] is None


@pytest.mark.parametrize("case", load_cases()[:12], ids=lambda c: c.id)
def test_every_devset_case_replays_frozen_live_v3_outputs_through_current_pipeline(case, store):
    """Replays guard/retries/quotes/policies for all 12 cases, without paid tests.

    A frozen LLM replay verifies orchestration regressions, not future model semantics.
    The separately documented live devset script remains the semantic regression check.
    """
    from core.baseline_v3.detector import Detector
    from core.baseline_v3.guard import InjectionGuard

    fixture = json.loads(
        (Path(__file__).parent / "fixtures/regression_v3_responses.json").read_text()
    )
    events = fixture[case.id]["events"]

    class Replay:
        name = "openai"

        def __init__(self, role):
            self.model = "gpt-4o-mini" if role == "detector" else "gpt-5-nano"
            self.queue = [e for e in events if e["role"] == role]

        def generate_json(self, system, user, schema, **kwargs):
            event = self.queue.pop(0)
            assert event["schema"] == schema.__name__
            output = event["output"].copy()
            if schema.__name__ == "ModelAnalysis":
                output["reasoning"] = "Recorded structured verdict and exact quoted evidence."
            return json.dumps(output)

    primary, reviewer = Replay("detector"), Replay("guard")
    result = Detector(primary, store, guard=InjectionGuard(reviewer)).analyze(
        AnalyzeRequest(text=case.text, sender=case.sender)
    )
    assert result.verdict == case.expected and result.prompt_version == "detector_v3"
    assert all(flag.quote in case.text for flag in result.red_flags)
    assert not primary.queue and not reviewer.queue


def test_leakage_threshold_is_strictly_greater_not_equal():
    embedder = Mock(
        encode=lambda texts: [[0.9, np.sqrt(0.19)] if t == "new" else [1.0, 0.0] for t in texts]
    )
    _, score = overlaps([("case", "new")], [("reference", "old")], embedder, threshold=1)
    assert score == pytest.approx(0.9)
    hits, _ = overlaps([("case", "new")], [("reference", "old")], embedder, threshold=score)
    assert hits == []


def test_evaluation_view_loads_disk_and_filters_errors_without_api(monkeypatch, tmp_path):
    import httpx
    from streamlit.testing.v1 import AppTest

    from eval.reporting import write_reports

    manifest = {
        "run_id": "fixture-run",
        "pilot": True,
        "n": 2,
        "total_cases": 150,
        "provider": "fixture",
    }
    rows = [
        prediction(
            "legit",
            "SCAM",
            id="wrong",
            text="Fictional completed transaction",
            sender="VM-BANK-S",
            risk_score=90,
            predicted_label="scam",
            red_flags=[],
            trust_signals_used=[],
            retrieved_patterns=[],
            run_id="fixture-run",
        ),
        prediction(
            "scam",
            "SCAM",
            id="right",
            text="Share a private code",
            sender=None,
            risk_score=90,
            predicted_label="scam",
            red_flags=[],
            trust_signals_used=[],
            retrieved_patterns=[],
            run_id="fixture-run",
        ),
    ]
    write_reports(rows, ["C"], tmp_path, manifest)
    monkeypatch.setattr(httpx, "post", Mock(side_effect=AssertionError("API called")))
    monkeypatch.setattr(
        "llm.provider.create_provider", Mock(side_effect=AssertionError("Model constructed"))
    )
    page = AppTest.from_string(
        "from ui.evaluation import show_evaluation\n"
        "from pathlib import Path\n"
        f"show_evaluation(Path({str(tmp_path)!r}))"
    ).run()
    assert not page.exception
    assert page.dataframe[-1].value["id"].tolist() == ["wrong"]
    page.checkbox[0].uncheck().run()
    assert page.dataframe[-1].value["id"].tolist() == ["wrong", "right"]
    page.text_input[0].input("completed").run()
    assert page.dataframe[-1].value["id"].tolist() == ["wrong"]
