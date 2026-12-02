"""Exercise retrieval, validation, retries and the public HTTP contract together."""

import json

import pytest
from fastapi.testclient import TestClient

from app.main import app, get_detector
from core.detector import Detector
from core.errors import KnowledgeBaseError, ProviderError
from core.schemas import AnalyzeRequest
from tests.conftest import KYC_TEXT, ScriptedProvider


def test_fake_kyc_acceptance_via_api_with_real_chroma(store, provider) -> None:
    app.dependency_overrides[get_detector] = lambda: Detector(provider, store)
    try:
        with TestClient(app) as client:
            response = client.post("/analyze", json={"text": KYC_TEXT})
        assert response.status_code == 200
        result = response.json()
        assert result["verdict"] == "SCAM" and result["category"] == "fake_kyc"
        assert result["risk_score"] == 95
        assert all(flag["quote"] in KYC_TEXT for flag in result["red_flags"])
        assert len(result["matched_patterns"]) == 3
        assert any(p["category"] == "fake_kyc" for p in result["matched_patterns"])
        assert {p["kind"] for p in result["matched_patterns"]} == {"scam", "legitimate"}
        assert "reasoning" not in result
        assert "not a guarantee" in result["disclaimer"]
        assert "BEGIN_UNTRUSTED_DATA" in provider.calls[0][1]
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize("invalid_first", ["not json", '{"verdict": "SCAM"}'])
def test_schema_retry_recovers(store, model_answer, invalid_first: str) -> None:
    provider = ScriptedProvider([invalid_first, json.dumps(model_answer)])
    result = Detector(provider, store).analyze(AnalyzeRequest(text=KYC_TEXT))
    assert result.verdict == "SCAM" and len(provider.calls) == 2
    assert "did not pass validation" in provider.calls[1][1]


def test_hallucinated_quote_is_retried(store, model_answer) -> None:
    bad = model_answer | {"red_flags": [{"quote": "this never appeared", "reason": "Urgency"}]}
    provider = ScriptedProvider([json.dumps(bad), json.dumps(model_answer)])
    result = Detector(provider, store).analyze(AnalyzeRequest(text=KYC_TEXT))
    assert len(provider.calls) == 2
    assert all(flag.quote in KYC_TEXT for flag in result.red_flags)


def test_exhausted_retries_fail_without_a_verdict(store) -> None:
    provider = ScriptedProvider(["{}", "{}", "{}"])
    with pytest.raises(ProviderError, match="valid, grounded"):
        Detector(provider, store).analyze(AnalyzeRequest(text=KYC_TEXT))
    assert len(provider.calls) == 3


def test_legitimate_otp_with_no_disclosure_request_can_be_safe(store, model_answer) -> None:
    safe = model_answer | {
        "verdict": "LIKELY SAFE",
        "risk_score": 10,
        "category": "other",
        "red_flags": [],
        "explanation": (
            "This is a code notification. It does not ask you to send the code to anyone."
        ),
    }
    result = Detector(ScriptedProvider([json.dumps(safe)]), store).analyze(
        AnalyzeRequest(
            text="[BANK] OTP [OTP_CODE] for login. Do not share it with anyone.",
        )
    )
    assert result.verdict == "LIKELY SAFE"
    assert result.red_flags == []
    # Nearest neighbours are references even for safe messages, never grounds alone for a scam.
    assert result.matched_patterns


@pytest.mark.parametrize(
    "payload",
    [
        {"text": " "},
        {"text": "x" * 8001},
        {"text": "hello", "language": "fr"},
        {"text": "hello", "naive_mode": "yes"},
        {},
    ],
)
def test_bad_request_is_422(store, provider, payload) -> None:
    app.dependency_overrides[get_detector] = lambda: Detector(provider, store)
    try:
        with TestClient(app) as client:
            assert client.post("/analyze", json=payload).status_code == 422
        assert not provider.calls
    finally:
        app.dependency_overrides.clear()


@pytest.mark.parametrize(
    "error,status",
    [
        (ProviderError("Service unavailable"), 502),
        (KnowledgeBaseError("Run ingest first"), 503),
    ],
)
def test_expected_failure_never_returns_a_safe_result(error, status) -> None:
    def fail():
        raise error

    app.dependency_overrides[get_detector] = fail
    try:
        with TestClient(app) as client:
            response = client.post("/analyze", json={"text": KYC_TEXT})
        assert response.status_code == status
        assert "verdict" not in response.json()
    finally:
        app.dependency_overrides.clear()


def test_health_and_schema_do_not_require_a_key() -> None:
    with TestClient(app) as client:
        assert client.get("/health").json() == {"status": "ok", "phase": "2"}
        assert client.get("/openapi.json").status_code == 200
