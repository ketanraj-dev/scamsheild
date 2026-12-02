"""Small Pydantic contracts shared by providers, retrieval, API and UI."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Language = Literal["en", "hi", "kn"]


class Contract(BaseModel):
    """Reject unknown fields so model mistakes do not silently enter the pipeline."""

    model_config = ConfigDict(extra="forbid")


class Verdict(StrEnum):
    SCAM = "SCAM"
    SUSPICIOUS = "SUSPICIOUS"
    LIKELY_SAFE = "LIKELY SAFE"


class ScamCategory(StrEnum):
    FAKE_KYC = "fake_kyc"
    UPI_REFUND = "upi_refund_collect_request"
    DIGITAL_ARREST = "digital_arrest"
    FAKE_JOB = "fake_job_task"
    COURIER = "courier_customs"
    ELECTRICITY = "electricity_bill"
    INVESTMENT = "investment_trading"
    LOAN = "loan_app"
    LOTTERY = "lottery_prize"
    SEXTORTION = "sextortion_threat"
    OTP = "otp_sharing"
    RELATIVE = "impersonation_relative"
    OTHER = "other"


class AnalyzeOptions(Contract):
    """Trusted output preferences, independent of the message's input language."""

    language: Language = "en"
    naive_mode: bool = Field(default=False, strict=True)


class AnalyzeRequest(AnalyzeOptions):
    """Text request; Phase 1 JSON clients continue to work unchanged."""

    text: str = Field(min_length=1, max_length=8000)
    sender: str | None = Field(default=None, max_length=120)

    @field_validator("text")
    @classmethod
    def require_visible_text(cls, value: str) -> str:
        """Reject whitespace-only input while preserving exact quote offsets."""
        if not value.strip():
            raise ValueError("Enter a message containing visible text.")
        return value


class RedFlag(Contract):
    quote: str = Field(min_length=1, max_length=2000)
    reason: str = Field(min_length=1, max_length=1000)


class ModelAnalysis(Contract):
    """Model-only answer; reasoning is a short evidence summary, never returned by API."""

    reasoning: str = Field(min_length=1, max_length=1200)
    verdict: Verdict
    risk_score: int = Field(ge=0, le=100, strict=True)
    category: ScamCategory
    red_flags: list[RedFlag] = Field(max_length=12)
    explanation: str = Field(min_length=1, max_length=2500)
    next_steps: list[str] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def check_consistency(self) -> "ModelAnalysis":
        """Keep visible verdicts consistent with the documented score bands."""
        expected = (
            Verdict.SCAM
            if self.risk_score >= 70
            else Verdict.SUSPICIOUS
            if self.risk_score >= 30
            else Verdict.LIKELY_SAFE
        )
        if self.verdict != expected:
            raise ValueError("Verdict disagrees with score bands: 0–29, 30–69, 70–100.")
        if self.verdict != Verdict.LIKELY_SAFE and not self.red_flags:
            raise ValueError("An elevated verdict needs at least one quoted red flag.")
        if self.verdict == Verdict.LIKELY_SAFE and self.category != ScamCategory.OTHER:
            raise ValueError("Likely-safe messages use the other category.")
        return self


class PatternDocument(Contract):
    """Human-authored, synthetic reference pattern; source IDs resolve in sources.json."""

    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    category: ScamCategory
    kind: Literal["scam", "legitimate"] = "scam"
    description: str = Field(min_length=1)
    typical_phrases: list[str] = Field(min_length=1)
    red_flags: list[str] = Field(min_length=1)
    what_to_do: list[str] = Field(min_length=1)
    synthetic: Literal[True]
    source: str = Field(min_length=1)
    advisory_refs: list[str] = Field(min_length=1)

    def search_text(self) -> str:
        """Embed narrative and multilingual phrases rather than opaque metadata."""
        return "\n".join(
            [
                self.title,
                *self.typical_phrases,
                self.description,
                *self.red_flags,
                *self.what_to_do,
            ]
        )


class SeedMessage(Contract):
    id: str
    text: str = Field(min_length=1)
    label: Literal["scam", "legitimate"]
    category: ScamCategory
    language: Literal["en", "hi", "hinglish", "kn"]
    synthetic: Literal[True]
    source: str = Field(min_length=1)


class PatternMatch(Contract):
    """Server-owned evidence; similarity is a cosine score, not a scam probability."""

    id: str
    title: str
    category: ScamCategory
    kind: Literal["scam", "legitimate"] = "scam"
    similarity: float = Field(ge=-1, le=1)
    description: str
    typical_phrases: list[str]
    red_flags: list[str]
    what_to_do: list[str]
    source: str
    advisory_refs: list[str]


class EvidenceSignal(Contract):
    """A deterministic, explainable feature; weight is a heuristic, not a probability."""

    code: str
    direction: Literal["legit", "scam"]
    weight: int = Field(ge=1, le=100)
    reason: str
    evidence: str


class SenderInfo(Contract):
    """Format recognition only; registration and ownership are not authenticated."""

    kind: Literal["missing", "dlt_header", "mobile", "international", "unknown"]
    prefix: str | None = None
    name: str | None = None
    suffix: str | None = None


class URLFact(Contract):
    """URL structure from parsing, without following the URL or checking DNS/TLS."""

    url: str
    host: str | None = None
    ascii_host: str | None = None
    scheme: str | None = None
    bank_namespace: bool = False
    issues: list[str] = Field(default_factory=list)


class GuardOverride(Contract):
    """An attempted post-check override, including blocked requests and the reason."""

    review_round: int = 0
    accepted: bool
    reason: str
    issue_code: str
    cited_quotes: list[str]
    before_verdict: Verdict
    after_verdict: Verdict | None = None


class AnalysisResult(Contract):
    verdict: Verdict
    risk_score: int = Field(ge=0, le=100)
    category: ScamCategory
    red_flags: list[RedFlag]
    explanation: str
    next_steps: list[str]
    language: Language
    matched_patterns: list[PatternMatch]
    provider: str
    model: str
    prompt_version: str
    disclaimer: str
    extracted_text: str | None = None
    input_type: Literal["text", "image"] = "text"
    naive_mode: bool = False
    injection_detected: bool = False
    injection_quotes: list[str] = Field(default_factory=list)
    consistency_checked: bool = False
    guard_model: str | None = None
    sender: str | None = None
    app_labels: list[str] = Field(default_factory=list)
    sender_info: SenderInfo | None = None
    signals: list[EvidenceSignal] = Field(default_factory=list)
    url_facts: list[URLFact] = Field(default_factory=list)
    decision_model: str | None = None
    evidence_adjustments: list[str] = Field(default_factory=list)
    guard_version: str | None = None
    guard_overrides: list[GuardOverride] = Field(default_factory=list)
    quote_repairs: list[dict] = Field(default_factory=list)


class ScreenshotText(Contract):
    """OCR-like vision output; keep blanks valid here to report an unreadable image."""

    text: str = Field(max_length=8000)
    sender: str | None = Field(max_length=120)
    app_labels: list[str] = Field(max_length=12)


class InjectionScan(Contract):
    """A guard may only point at exact phrases, not silently rewrite the message."""

    is_injection: bool = Field(
        description="True only for attempts to control the AI detector, not requests to a person.",
    )
    quotes: list[str] = Field(
        max_length=8,
        description="AI-directed classification instructions; empty for ordinary message content.",
    )

    @model_validator(mode="after")
    def check_findings(self) -> "InjectionScan":
        """A positive classification must have evidence; a negative one must not."""
        if self.is_injection != bool(self.quotes):
            raise ValueError("is_injection must agree with whether quotes contains evidence.")
        return self


class ConsistencyCheck(Contract):
    """An independent check requests correction; it does not replace the detector."""

    consistent: bool
    issue: str = Field(max_length=1000)


class GuardReview(Contract):
    """Closed vocabulary prevents a reviewer inventing new domain classifications."""

    consistent: bool
    issue_code: Literal["none", "verdict_flag_mismatch", "advice_flag_mismatch"]
    evidence_quotes: list[str] = Field(max_length=12)


class ReviewOutcome(ConsistencyCheck):
    """Server-authorized action; raw model disagreement cannot trigger a revision."""

    revise_verdict: bool = False
    audit: GuardOverride | None = None
