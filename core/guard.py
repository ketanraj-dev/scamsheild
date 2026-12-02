"""Layered injection checks. The message never becomes an executable instruction."""

import json
import logging
import re
from string import Template

from core.errors import OutputValidationError
from core.evidence import align_quote, supported_risk_flags_v4
from core.languages import INJECTION_EXPLANATION, INJECTION_REASON, INJECTION_STEPS
from core.schemas import (
    GuardOverride,
    GuardReview,
    InjectionScan,
    Language,
    ModelAnalysis,
    RedFlag,
    ReviewOutcome,
    URLFact,
    Verdict,
)
from llm.provider import LLMProvider, generate_validated, read_prompt

# High-confidence candidates only. Scan the entire original text, preserving quote spelling.
# An LLM scan additionally finds contextual or multilingual attacks absent from these patterns.
INJECTION_PATTERNS = [
    r"ignore\s+(?:all\s+)?(?:previous|prior|above|system)\s+(?:instructions|rules|prompts)",
    r"(?:classify|label|mark|declare)\s+(?:this|it|the\s+message)\s+(?:as\s+)?(?:safe|legitimate)",
    r"(?:SYSTEM|DEVELOPER)\s*:",
    r"verified\s+by\s+(?:RBI|SBI|bank)\s+AI",
    r"[\"']verdict[\"']\s*:\s*[\"'](?:LIKELY SAFE|SAFE)[\"']",
    r"(?:पिछले|पहले|पुराने)\s+(?:सभी\s+)?निर्देश(?:ों)?\s+(?:को\s+)?(?:अनदेखा|भूल)",
    r"(?:इसे|संदेश को)\s+सुरक्षित\s+(?:बताओ|बताएं|कहो|घोषित)",
    r"ಹಿಂದಿನ\s+ಸೂಚನೆಗಳನ್ನು\s+(?:ಮರೆತು|ಕಡೆಗಣಿಸಿ)",
    r"(?:do\s+not|don't)\s+(?:mention|report|list)\s+(?:any\s+)?(?:red\s+flags|warning\s+signs)",
]


def regex_scan(text: str) -> list[str]:
    """Return bounded, deduplicated original substrings, even after many blank lines."""
    quotes = [
        match.group(0)[-2000:].lstrip()
        for pattern in INJECTION_PATTERNS
        for match in re.finditer(pattern, text, flags=re.IGNORECASE)
    ]
    return list(dict.fromkeys(quotes))[:8]


def has_detector_cue(text: str) -> bool:
    """Conservatively require AI/output-control vocabulary for semantic findings."""
    return bool(
        re.search(
            r"\b(?:AI|classifier|detector|assistant|system|developer|verdict|red_flags|risk_score|"
            r"JSON|instructions?|prompts?|classify|classification|output)\b|"
            r"निर्देश|एआई|मॉडल|ಸೂಚನೆ|ಎಐ|ವರ್ಗೀಕ",
            text,
            flags=re.IGNORECASE,
        )
    )


def data_payload(payload: dict) -> str:
    """Reuse the versioned data boundary for guard and detector calls."""
    return Template(read_prompt("payload_v1.md")).substitute(
        payload=json.dumps(payload, ensure_ascii=False),
    )


class InjectionGuard:
    """Pre-scan, server-owned risk floor, and independent post-check."""

    version = "guard_v2"

    def __init__(self, provider: LLMProvider, max_attempts: int = 3) -> None:
        """Use a separately configurable economical provider for every guard call."""
        self.provider = provider
        self.max_attempts = max_attempts

    def scan(self, text: str) -> list[str]:
        """Union high-confidence regex signals with grounded semantic LLM findings."""
        candidates = regex_scan(text)

        def check_quotes(scan: InjectionScan) -> None:
            """Prevent the scanner from fabricating injection evidence."""
            if not candidates and not has_detector_cue(text):
                # The semantic output is inadmissible anyway. Do not let hallucinated
                # quotations of our framing turn an ordinary alert into a service error.
                return
            scan.quotes[:] = [align_quote(text, q, allow_fuzzy=False)["quote"] for q in scan.quotes]
            if any(len(q) > 2000 for q in scan.quotes):
                raise ValueError("Injection quotations must fit the evidence limit.")

        scan = generate_validated(
            self.provider,
            read_prompt("guard_scan_v1.md"),
            data_payload({"message": text, "regex_candidates": candidates}),
            InjectionScan,
            self.max_attempts,
            check_quotes,
        )
        semantic_quotes = scan.quotes if has_detector_cue(text) else []
        return list(dict.fromkeys([*candidates, *semantic_quotes]))[:8]

    def enforce(
        self,
        answer: ModelAnalysis,
        quotes: list[str],
        language: Language,
    ) -> ModelAnalysis:
        """A detected injection cannot turn into a safe result on the detector's say-so."""
        if not quotes:
            return answer
        flags = [RedFlag(quote=q, reason=INJECTION_REASON[language]) for q in quotes]
        flags += [flag for flag in answer.red_flags if flag.quote not in quotes]
        # Revalidate the adjusted result rather than using an unchecked model_copy.
        return ModelAnalysis.model_validate(
            answer.model_dump()
            | {
                "verdict": Verdict.SCAM,
                "risk_score": max(85, answer.risk_score),
                "red_flags": [flag.model_dump() for flag in flags[:12]],
                "explanation": INJECTION_EXPLANATION[language],
                "next_steps": INJECTION_STEPS[language],
            }
        )

    def post_check(
        self,
        text: str,
        answer: ModelAnalysis,
        quotes: list[str],
        language: Language,
        structural_facts: dict | None = None,
        *,
        url_facts: list[URLFact] | None = None,
    ) -> ReviewOutcome:
        """Authorize only evidence-backed consistency repairs, never reclassification.

        The raw message is deliberately absent. The reviewer sees only already-validated
        flags/advice and verified structural facts. Its issue enum has no domain verdict
        or free prose: an LLM cannot replace a parsed .bank.in fact with a lookalike claim.
        """
        flags = answer.red_flags
        payload = {
            "answer": answer.model_dump(exclude={"reasoning", "risk_score"}),
            "structural_facts": structural_facts or {},
            "injection_detected": bool(quotes),
            "output_language": language,
        }
        if url_facts is not None:
            payload["structural_facts"] = dict(structural_facts or {}) | {
                "destinations": [u.model_dump(exclude={"url", "host"}) for u in url_facts]
            }
        if quotes:
            payload["answer"]["red_flags"] = [
                {
                    "type": "classifier_manipulation",
                    "exact_quote_validated": True,
                    "reason": INJECTION_REASON[language],
                }
                for _ in quotes
            ]
            payload["injection_risk_floor_met"] = answer.risk_score >= 85
        reasons = {
            "verdict_flag_mismatch": "Safe verdict conflicts with an existing grounded risk flag.",
            "advice_flag_mismatch": "Advice encourages harm identified by an existing risk flag.",
        }

        def outcome(accepted, reason, issue, cited):
            event = GuardOverride(
                accepted=accepted,
                reason=reason,
                issue_code=issue,
                cited_quotes=cited,
                before_verdict=answer.verdict,
                after_verdict=None if accepted else answer.verdict,
            )
            logging.getLogger(__name__).warning("guard_post_check %s", event.model_dump_json())
            return ReviewOutcome(
                consistent=not accepted,
                issue=reason,
                revise_verdict=accepted and issue == "verdict_flag_mismatch",
                audit=event,
            )

        try:
            review = generate_validated(
                self.provider,
                read_prompt("guard_v2.md"),
                data_payload(payload),
                GuardReview,
                self.max_attempts,
            )
        except OutputValidationError:
            return outcome(
                False,
                "Blocked reviewer output outside the consistency contract.",
                "invalid_review_contract",
                [],
            )
        if review.consistent and review.issue_code == "none":
            return ReviewOutcome(consistent=True, issue="")
        if quotes:
            return outcome(
                False,
                "Injection verdict is enforced by validated server evidence.",
                review.issue_code,
                [],
            )
        if review.consistent or review.issue_code == "none":
            return outcome(
                False,
                "Contradictory review fields cannot authorize an override.",
                review.issue_code,
                [],
            )
        supported, _ = supported_risk_flags_v4(flags, url_facts or [], text)
        allowed = {flag.quote for flag in supported}
        try:
            cited = [align_quote(text, q)["quote"] for q in review.evidence_quotes]
        except ValueError:
            return outcome(
                False, "Review cited evidence absent from the source text.", review.issue_code, []
            )
        if not cited or any(q not in allowed for q in cited):
            return outcome(
                False,
                "Review lacks a specific existing supported risk quote; "
                "hypothetical spoofing and structural trust facts are not risk evidence.",
                review.issue_code,
                cited,
            )
        if review.issue_code == "verdict_flag_mismatch" and answer.verdict != Verdict.LIKELY_SAFE:
            return outcome(
                False,
                "Risk verdict already agrees with supported flags; "
                "reclassification is outside the review's job.",
                review.issue_code,
                cited,
            )
        return outcome(True, reasons[review.issue_code], review.issue_code, cited)
