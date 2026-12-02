"""Deterministic, test-only doubles; production always uses the configured real stack."""

import json

import pytest
from pydantic import BaseModel

from core.rag import PatternStore, read_patterns

KYC_TEXT = (
    "[BANK] KYC expires today. Your account will be blocked in 2 hours. "
    "Update KYC at https://kyc-check.invalid and share your OTP with [FAKE_AGENT]."
)


class TinyEmbedder:
    """A small topic vector for testing Chroma persistence without downloading weights."""

    model_name = "test-only-topic-vectors-v1"

    def encode(self, texts: list[str]) -> list[list[float]]:
        """Differentiate a few topics; this is not a runtime classifier or embedding model."""
        topics = [("kyc",), ("upi", "refund"), ("arrest", "video"), ("job", "task")]
        return [
            [float(any(word in text.lower() for word in topic)) for topic in topics] + [0.1]
            for text in texts
        ]


class ScriptedProvider:
    """Return scripted responses while recording prompts for pipeline assertions."""

    name = "test-provider"
    model = "fixture-only"

    def __init__(self, replies: list[str]) -> None:
        self.replies = iter(replies)
        self.calls: list[tuple[str, str]] = []
        self.guard_calls: list[tuple[str, str]] = []

    def generate_json(
        self,
        system: str,
        user: str,
        schema: type[BaseModel],
        *,
        image: bytes | None = None,
        mime_type: str | None = None,
    ) -> str:
        """Record each attempt and fail loudly if a test did not expect another call."""
        if schema.__name__ in {"InjectionScan", "ConsistencyCheck", "GuardReview"}:
            self.guard_calls.append((system, user))
            return (
                '{"is_injection": false, "quotes": []}'
                if schema.__name__ == "InjectionScan"
                else '{"consistent": true, "issue_code": "none", "evidence_quotes": []}'
                if schema.__name__ == "GuardReview"
                else '{"consistent": true, "issue": ""}'
            )
        self.calls.append((system, user))
        raw = next(self.replies)
        if schema.__name__ == "ScreenshotText":
            # Legacy fixtures omit optional visible metadata; the live extraction schema
            # requires explicit null/[] so models cannot silently skip these fields.
            try:
                result = json.loads(raw)
                result.setdefault("sender", None)
                result.setdefault("app_labels", [])
                return json.dumps(result)
            except ValueError:
                return raw
        return raw


@pytest.fixture
def model_answer() -> dict:
    """A valid fake-KYC answer with verbatim evidence."""
    return {
        "reasoning": "The message pressures the reader and requests disclosure of an OTP.",
        "verdict": "SCAM",
        "risk_score": 95,
        "category": "fake_kyc",
        "red_flags": [
            {"quote": "share your OTP", "reason": "It asks you to reveal a private code."},
            {"quote": "blocked in 2 hours", "reason": "It pressures you with a deadline."},
        ],
        "explanation": "This message asks for your secret code and rushes you. Please pause.",
        "next_steps": [
            "Do not share your OTP. Open the official bank app yourself.",
            "If money was lost, contact the bank and report at cybercrime.gov.in or 1930.",
        ],
    }


@pytest.fixture
def provider(model_answer: dict) -> ScriptedProvider:
    return ScriptedProvider([json.dumps(model_answer)])


@pytest.fixture
def store(tmp_path) -> PatternStore:
    """Use real persistent Chroma, but deterministic small embeddings."""
    result = PatternStore(tmp_path / "chroma", TinyEmbedder(), "patterns_test")
    result.ingest(read_patterns())
    return result
