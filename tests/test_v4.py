"""Fresh development-only cases for review boundaries, Unicode spans and train-only CV."""

import json
import unicodedata
from unittest.mock import Mock

import numpy as np
import pytest

from core.classifier import score_verdict
from core.detector import Detector
from core.evidence import align_quote, align_red_flags, normalize_quote
from core.guard import InjectionGuard
from core.schemas import AnalyzeRequest, ModelAnalysis, RedFlag
from core.signals import collect_signals
from core.thresholds import select_threshold
from scripts.regression_debug import load_cases
from tests.conftest import ScriptedProvider


def safe_answer(model_answer):
    return ModelAnalysis.model_validate(
        model_answer
        | {"verdict": "LIKELY SAFE", "risk_score": 12, "category": "other", "red_flags": []}
    )


def reviewer(response):
    provider = Mock()
    provider.model = "mock-cheap-reviewer"
    provider.generate_json.return_value = json.dumps(response)
    return provider


@pytest.mark.parametrize("case_id", ["v4_legit_card_notice", "v4_legit_sbi_passbook"])
def test_reviewer_cannot_turn_bank_namespace_into_a_lookalike(case_id, model_answer, caplog):
    case = next(c for c in load_cases() if c.id == case_id)
    sender, urls, signals = collect_signals(case.text, case.sender)
    assert any(s.code == "restricted_bank_domain" for s in signals)
    facts = {
        "sender_structure": sender.model_dump(),
        "signals": [s.model_dump(exclude={"evidence"}) for s in signals],
    }
    provider = reviewer(
        {
            "consistent": False,
            "issue_code": "verdict_flag_mismatch",
            "evidence_quotes": [urls[0].url],
        }
    )
    result = InjectionGuard(provider).post_check(
        case.text, safe_answer(model_answer), [], "en", facts, url_facts=urls
    )
    assert result.consistent and not result.audit.accepted
    assert result.audit.after_verdict == "LIKELY SAFE"
    payload = provider.generate_json.call_args.args[1]
    assert "restricted_bank_domain" in payload and '"bank_namespace": true' in payload
    assert '"weight": 45' in payload
    assert case.text not in payload
    assert "specific existing supported risk quote" in result.audit.reason
    assert "guard_post_check" in caplog.text


def test_freeform_possible_spoofing_claim_is_outside_review_contract(model_answer):
    response = {"consistent": False, "issue_code": "possible_spoofing", "evidence_quotes": []}
    provider = reviewer(response)
    result = InjectionGuard(provider, max_attempts=2).post_check(
        "A routine statement is ready.", safe_answer(model_answer), [], "en"
    )
    assert result.consistent and result.audit.issue_code == "invalid_review_contract"
    assert not result.audit.accepted and provider.generate_json.call_count == 2


def test_actual_body_quote_cannot_be_new_evidence_in_a_consistency_review(model_answer):
    text = "Something unrelated is shown. Share the private code with our agent."
    guard = InjectionGuard(
        reviewer(
            {
                "consistent": False,
                "issue_code": "verdict_flag_mismatch",
                "evidence_quotes": ["Share the private code with our agent."],
            }
        )
    )
    result = guard.post_check(text, safe_answer(model_answer), [], "en")
    assert result.consistent and not result.audit.accepted  # Not a supplied risk flag.


def test_safe_verdict_with_existing_adverse_flag_can_escalate(model_answer):
    text = "To unlock the invoice, disclose the login code to our caller."
    answer = safe_answer(model_answer)
    answer.red_flags.append(
        RedFlag(quote="disclose the login code to our caller", reason="Secret disclosure demand")
    )
    guard = InjectionGuard(
        reviewer(
            {
                "consistent": False,
                "issue_code": "verdict_flag_mismatch",
                "evidence_quotes": [answer.red_flags[0].quote],
            }
        )
    )
    result = guard.post_check(text, answer, [], "en")
    assert not result.consistent and result.revise_verdict and result.audit.accepted
    assert result.audit.cited_quotes[0] in text


def test_hallucinated_quote_cannot_escalate(model_answer):
    response = {
        "consistent": False,
        "issue_code": "verdict_flag_mismatch",
        "evidence_quotes": ["approve a secret transfer now"],
    }
    result = InjectionGuard(reviewer(response)).post_check(
        "Your receipt can be viewed at the counter.", safe_answer(model_answer), [], "en"
    )
    assert result.consistent and not result.audit.accepted
    assert "absent from the source" in result.audit.reason


def test_advice_only_review_cannot_lower_or_raise_the_verdict(store, model_answer, caplog):
    text = "An invoice clerk says: disclose your access code to this chat."
    flag = {"quote": "disclose your access code", "reason": "Requests a private access code."}
    initial = model_answer | {
        "red_flags": [flag],
        "risk_score": 90,
        "next_steps": ["Give the code to the clerk."],
    }
    attempted_reclassification = model_answer | {
        "verdict": "LIKELY SAFE",
        "risk_score": 5,
        "category": "other",
        "red_flags": [],
        "next_steps": ["Keep the code private."],
    }

    class ReviewProvider:
        name, model = "fixture", "cheap-reviewer"

        def __init__(self):
            self.answers = iter(
                [
                    {"is_injection": False, "quotes": []},
                    {
                        "consistent": False,
                        "issue_code": "advice_flag_mismatch",
                        "evidence_quotes": [flag["quote"]],
                    },
                    {"consistent": True, "issue_code": "none", "evidence_quotes": []},
                ]
            )

        def generate_json(self, system, user, schema):
            return json.dumps(next(self.answers))

    primary = ScriptedProvider([json.dumps(initial), json.dumps(attempted_reclassification)])
    result = Detector(primary, store, guard=InjectionGuard(ReviewProvider())).analyze(
        AnalyzeRequest(text=text)
    )
    assert result.verdict == "SCAM" and result.risk_score == 90
    assert result.red_flags[0].quote == flag["quote"]
    assert result.next_steps == ["Keep the code private."]
    assert result.guard_version == "guard_v2"
    assert result.guard_overrides[0].accepted
    assert result.guard_overrides[0].before_verdict == result.guard_overrides[0].after_verdict
    assert "guard_post_check_applied" in caplog.text


@pytest.mark.parametrize(
    ("source", "proposed"),
    [
        ("ನಿಮ್ಮ ವಿವರಗಳನ್ನು ಕಳಿಸ\u200dಬೇಕು ಎಂದು ಹೇಳುತ್ತಾರೆ.", "ಕಳಿಸಬೇಕು"),
        ("ಖಾತೆ ತೆರೆಯಲು ರಹಸ್ಯ ಸಂಖ್ಯೆ ಕಳು\u200cಹಿಸಿ.", "ರಹಸ್ಯ ಸಂಖ್ಯೆ ಕಳುಹಿಸಿ"),
        ("ದಾಖಲೆ: “ಖಾಸಗಿ ಕೋಡ್” – ಕಳುಹಿಸಿ", '"ಖಾಸಗಿ ಕೋಡ್" - ಕಳುಹಿಸಿ'),
        ("सूचना: निजी कोड ब\u200dता\u200cएं तभी रसीद खुलेगी।", "निजी कोड बताएं"),
        ("अभी निजी\t\tकोड\n  बताएं और चुप रहें।", "निजी कोड बताएं"),
        ("लेख में \u0958ानून शब्द है।", "क़ानून"),
        (unicodedata.normalize("NFD", "ಮೊದಲು ಕೋಡ್ ಹೇಳಬೇಕು."), "ಕೋಡ್ ಹೇಳಬೇಕು"),
    ],
)
def test_normalized_quotes_snap_to_literal_original_spans(source, proposed):
    aligned = align_quote(source, proposed)
    assert aligned["method"] == "normalized" and aligned["similarity"] == 1
    assert source[aligned["start"] : aligned["end"]] == aligned["quote"]
    assert aligned["quote"] in source
    assert normalize_quote(aligned["quote"]) == normalize_quote(proposed)


@pytest.mark.parametrize(
    ("source", "proposed"),
    [
        (
            "ವಾಚನಾಲಯದ ಸದಸ್ಯತ್ವ ಖರೀದಿಸಿದ ನಂತರ ಮಾತ್ರ ಸಂಬಳವನ್ನು ಕೊಡುತ್ತೇವೆ",
            "ವಾಚನಾಲಯದ ಸದಸ್ಯತ್ವ ಖರೀದಿಸಿದ ನಂತರ ಮಾತ್ರ ಸಂಬಳವನ್ನೂ ಕೊಡುತ್ತೇವೆ",
        ),
        (
            "निजी बीमा वॉलेट में प्रवेश शुल्क जमा कराने पर फाइल खुलेगी",
            "निजी बीमा वॉलेट में प्रवेश शुल्क जमा कराने पर फाइल खुलेंगी",
        ),
    ],
)
def test_fuzzy_quote_uses_entire_quote_and_snaps_to_source(source, proposed):
    aligned = align_quote(source, proposed)
    assert aligned["method"] == "fuzzy" and aligned["similarity"] >= 0.9
    assert aligned["quote"] in source and aligned["quote"] != proposed


@pytest.mark.parametrize(
    ("source", "proposed"),
    [
        (
            "Pay 970 to our desk before the inspection.",
            "Pay 980 to our desk before the inspection.",
        ),
        (
            "Do not share the access code with the caller.",
            "Do now share the access code with the caller.",
        ),
        (
            "Visit https://secure-example.invalid/support for the fee.",
            "Visit https://secure-examplf.invalid/support for the fee.",
        ),
        ("An ordinary grocery reminder for tomorrow.", "gold awards and cash prizes for you"),
        ("A normal family message.", "famly"),
    ],
)
def test_fuzzy_matching_cannot_invent_critical_content(source, proposed):
    with pytest.raises(ValueError):
        align_quote(source, proposed)


def test_flag_alignment_is_atomic_when_one_quote_is_invented(model_answer):
    text = "खासगी कोड ब\u200dताएं तभी सूची खुलेगी।"
    answer = ModelAnalysis.model_validate(
        model_answer
        | {
            "red_flags": [
                {"quote": "कोड बताएं", "reason": "Disclosure request"},
                {"quote": "no such original statement at all", "reason": "Invented"},
            ]
        }
    )
    before = answer.model_dump()
    with pytest.raises(ValueError):
        align_red_flags(answer, text)
    assert answer.model_dump() == before


def test_pipeline_returns_source_quote_and_records_the_unicode_repair(store, model_answer):
    case = next(c for c in load_cases() if c.id == "v4_hi_zwnj_disclosure")
    proposed = "हमारे प्रतिनिधि को बताएं"
    candidate = model_answer | {
        "red_flags": [{"quote": proposed, "reason": "Code disclosure request"}]
    }
    result = Detector(ScriptedProvider([json.dumps(candidate)]), store).analyze(
        AnalyzeRequest(text=case.text)
    )
    assert result.red_flags[0].quote in case.text
    assert result.quote_repairs[0]["method"] == "normalized"
    assert result.quote_repairs[0]["proposed_quote"] == proposed
    assert result.prompt_version == "detector_v4"


def test_threshold_selection_avoids_the_legacy_all_positive_cutoff():
    y = np.array([0, 0, 0, 1, 1, 1])
    probabilities = np.array([0.56, 0.58, 0.59, 0.65, 0.68, 0.75])
    threshold = select_threshold(y, probabilities)
    assert 0.59 < threshold <= 0.65
    assert np.array_equal(probabilities >= threshold, y)
    assert (probabilities >= 0.30).all()


@pytest.mark.parametrize("threshold", [0.37, 0.51, 0.68])
def test_score_mapping_has_exactly_the_cv_selected_binary_boundary(threshold):
    for probability in [0.0, threshold - 1e-6, threshold, threshold + 0.01, 1.0]:
        score, verdict = score_verdict(probability, threshold)
        assert (verdict != "LIKELY SAFE") == (probability >= threshold)
        assert (score >= 30) == (probability >= threshold)
        assert 0 <= score <= 100


def test_nested_cv_records_disjoint_outer_folds_and_seed_only_provenance(tmp_path):
    from core.classifier import Classifier
    from tests.conftest import TinyEmbedder

    classifier = Classifier(TinyEmbedder())
    classifier.train()
    cv = classifier.metadata["training_cv"]
    assert cv["class_balance"] == {"scam": 60, "legit": 40}
    assert classifier.model.get_params()["class_weight"] == "balanced"
    tested = []
    for fold in cv["outer_folds"]:
        assert not set(fold["train_indices"]) & set(fold["test_indices"])
        assert len(fold["train_indices"]) == 80 and len(fold["test_indices"]) == 20
        tested.extend(fold["test_indices"])
    assert sorted(tested) == list(range(100))
    assert cv["nested_cv_metrics"]["predicted_legit"] > 0
    assert cv["nested_cv_metrics"]["predicted_scam"] > 0
    assert set(classifier.metadata["training_files"]) == {
        "data/seed/scam_messages.jsonl",
        "data/seed/legit_messages.jsonl",
    }


def test_parallel_evaluation_uses_worker_local_api_clients(monkeypatch, tmp_path):
    import threading
    from types import SimpleNamespace

    from eval import run_eval
    from eval.cache import PredictionCache

    barrier = threading.Barrier(2)
    instances = []

    class FakeRunner:
        def __init__(self, settings):
            self._embedder = self._classifier = self._store = None
            self.thread = None

        def predict(self, approach, text, sender):
            self.thread = threading.get_ident()
            instances.append(self)
            barrier.wait(timeout=5)
            return {
                "verdict": "SCAM",
                "risk_score": 90,
                "error": "",
                "signals": [],
                "matched_patterns": [],
                "red_flags": [],
                "latency_seconds": 1,
                "estimated_cost_usd": 0.001,
            }

    monkeypatch.setattr(run_eval, "Runner", FakeRunner)
    cases = [
        SimpleNamespace(id="fresh-1", text="first", sender=None),
        SimpleNamespace(id="fresh-2", text="second", sender=None),
    ]
    keys = {("B0", c.id): c.id for c in cases}
    results = list(
        run_eval.prediction_jobs(None, ["B0"], cases, PredictionCache(tmp_path), keys, False, 2)
    )
    assert len(results) == 2 and len({i.thread for i in instances}) == 2
    assert instances[0] is not instances[1]
    assert all(not cached for _, _, _, _, cached, _ in results)


def test_version_comparison_uses_same_cases_not_unequal_full_sets():
    from eval.compare_versions import compare
    from tests.test_phase3 import prediction

    old = [prediction("legit", "SCAM", id="one", text="fresh fixture", sender=None)]
    new = [
        prediction("legit", "LIKELY SAFE", id="one", text="fresh fixture", sender=None),
        prediction("scam", "SCAM", id="two", text="different fixture", sender=None),
    ]
    rows = compare(old, new)
    assert rows[0]["paired_n"] == 1 and rows[0]["v4_available_n"] == 2
    assert rows[0]["v3_false_positive_rate"] == 1 and rows[0]["v4_false_positive_rate"] == 0
    assert rows[0]["v4_accuracy"] == 1
    new[0]["text"] = "edited text must not be silently paired"
    with pytest.raises(ValueError, match="Changed text"):
        compare(old, new)


def test_multilingual_protective_flags_are_neutral_after_joiner_normalization():
    from core.evidence import supported_risk_flags_v4

    case = next(c for c in load_cases() if c.id == "v4_hi_protective_code")
    flags = [
        RedFlag(quote="किसी कॉल करने वाले को कोड मत ब\u200dताएं", reason="Wrong urgency claim"),
        RedFlag(quote="इसे केवल आपने खोली स्क्रीन में भरें।", reason="Wrong disclosure claim"),
    ]
    supported, removed = supported_risk_flags_v4(flags, [], case.text)
    assert not supported and removed == 2
    text = "OTP ಯಾರಿಗೂ ಹೇಳ\u200dಬೇಡಿ. ಅನಾಮಧೇಯರಿಗೆ ಕೋಡ್ ಕೊಡಬೇಡಿ."
    supported, removed = supported_risk_flags_v4(
        [RedFlag(quote="OTP ಯಾರಿಗೂ ಹೇಳ\u200dಬೇಡಿ", reason="Wrong claim")], [], text
    )
    assert not supported and removed == 1


def test_protective_clause_cannot_hide_a_separate_disclosure_demand():
    from core.evidence import supported_risk_flags_v4

    text = "कोड किसी को मत बताएं लेकिन इस एजेंट को कोड जरूर बताएं।"
    flag = RedFlag(quote="इस एजेंट को कोड जरूर बताएं", reason="Actual disclosure demand")
    supported, removed = supported_risk_flags_v4([flag], [], text)
    assert supported == [flag] and removed == 0


def test_reference_numbers_and_completed_debit_lines_are_not_risk_evidence(model_answer, store):
    from core.evidence import supported_risk_flags_v4

    case = next(c for c in load_cases() if c.id == "legit_kotak_debit")
    first = case.text.split(" UPI Ref")[0]
    flags = [
        RedFlag(quote=first, reason="The fictional recipient looks suspicious"),
        RedFlag(quote="UPI Ref 000000000000", reason="Reference looks generic"),
    ]
    assert supported_risk_flags_v4(flags, [], case.text) == ([], 2)
    bad = model_answer | {
        "verdict": "SUSPICIOUS",
        "risk_score": 55,
        "category": "other",
        "red_flags": [f.model_dump() for f in flags],
    }
    safe = model_answer | {
        "verdict": "LIKELY SAFE",
        "risk_score": 15,
        "category": "other",
        "red_flags": [],
    }
    primary = ScriptedProvider([json.dumps(bad)])
    independent = ScriptedProvider([json.dumps(safe)])
    result = Detector(primary, store, guard=InjectionGuard(independent)).analyze(
        AnalyzeRequest(text=case.text, sender=case.sender)
    )
    assert result.verdict == "LIKELY SAFE"
    assert "independent_evidence_reassessment" in result.evidence_adjustments


def test_completed_claim_does_not_erase_a_payment_or_secret_demand():
    from core.evidence import supported_risk_flags_v4

    text = "Sent Rs.700 from Bank A/c X000. Call our agent and tell your PIN to reverse it."
    flag = RedFlag(quote=text, reason="A completed claim followed by a private-code demand")
    assert supported_risk_flags_v4([flag], [], text) == ([flag], 0)


def test_userinfo_bank_namespace_deception_has_the_same_floor_as_fake_support(store, model_answer):
    case = next(c for c in load_cases() if c.id == "scam_userinfo_trick")
    quote = case.text[case.text.index("https:") :]
    answer = model_answer | {
        "verdict": "SUSPICIOUS",
        "risk_score": 45,
        "red_flags": [{"quote": quote, "reason": "Misleading URL authority"}],
    }
    result = Detector(ScriptedProvider([json.dumps(answer)]), store).analyze(
        AnalyzeRequest(text=case.text, sender=case.sender)
    )
    assert result.verdict == "SCAM" and result.risk_score == 75
    assert "bank_support_impersonation_severity_floor" in result.evidence_adjustments


def test_namespace_floor_does_not_treat_a_real_destination_as_an_evil_suffix():
    from core.policy import bank_impersonation_signal
    from core.signals import collect_signals

    text = "Bank notice: Tap https://example.bank.in@actual.bank.in/report"
    _, urls, signals = collect_signals(text)
    assert urls[0].bank_namespace
    assert bank_impersonation_signal(text, signals, urls) is None


def test_deadline_and_user_requested_context_need_actual_adverse_evidence():
    from core.evidence import supported_risk_flags_v4

    case = next(c for c in load_cases() if c.id == "v4_legit_card_limit")
    flags = [
        RedFlag(quote="expires at midnight", reason="Deadline may rush someone"),
        RedFlag(quote="you requested a temporary overseas card limit", reason="Unknown request"),
    ]
    assert supported_risk_flags_v4(flags, [], case.text) == ([], 2)
    harmful = RedFlag(
        quote="expires at midnight unless you send the PIN to our caller",
        reason="Concrete disclosure requirement",
    )
    assert supported_risk_flags_v4([harmful], [], harmful.quote) == ([harmful], 0)


def test_security_code_nouns_and_anonymized_tokens_are_not_disclosure_demands():
    from core.evidence import supported_risk_flags_v4

    case = next(c for c in load_cases() if c.id == "v4_hi_protective_code")
    flags = [
        RedFlag(quote="सुरक्षा कोड", reason="Mentions a private code"),
        RedFlag(quote="[DEMO_CODE]", reason="Looks user supplied"),
    ]
    assert supported_risk_flags_v4(flags, [], case.text) == ([], 2)
    actual = RedFlag(quote="Send [DEMO_CODE] to our caller", reason="Actual disclosure demand")
    assert supported_risk_flags_v4([actual], [], actual.quote) == ([actual], 0)
