"""Layered injection checks. The message never becomes an executable instruction."""

import json
import re
from string import Template

from core.languages import INJECTION_EXPLANATION, INJECTION_REASON, INJECTION_STEPS
from core.schemas import (
    ConsistencyCheck,
    InjectionScan,
    Language,
    ModelAnalysis,
    RedFlag,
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
            if any(
                not quote.strip() or len(quote) > 2000 or quote not in text for quote in scan.quotes
            ):
                raise ValueError("Injection quotes must be non-empty exact message substrings.")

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
    ) -> ConsistencyCheck:
        """Independently assess the visible answer; never expose the internal summary."""
        if quotes:
            # The server already verified quote provenance and replaced the advice.
            # Replaying known attack instructions to a second model creates a new attack
            # surface. Give it trusted, semantic evidence instead of the raw instructions.
            payload = {
                "injection_detected": True,
                "red_flags": [
                    {
                        "type": "classifier_manipulation",
                        "exact_quote_validated": True,
                        "reason": INJECTION_REASON[language],
                    }
                    for _ in quotes
                ],
                "answer": answer.model_dump(exclude={"reasoning", "red_flags", "risk_score"}),
                "injection_risk_floor_met": answer.risk_score >= 85,
                "output_language": language,
            }
        else:
            payload = {
                "message": text,
                "answer": answer.model_dump(exclude={"reasoning", "risk_score"}),
                "injection_detected": False,
                "output_language": language,
            }
        payload["structural_facts"] = structural_facts or {}
        # URL parsing and quote membership have already been checked in Python.
        # Give the semantic reviewer typed destinations so it cannot "re-parse" an
        # actual bank.in host into a fake host or confuse risk with trust percentage.
        replacements = []
        destinations = []
        for index, fact in enumerate(url_facts or [], 1):
            role = (
                "bank_namespace_structure"
                if fact.bank_namespace and not fact.issues
                else "other_destination"
            )
            token = f"[URL_{index}:{role}]"
            replacements.append((fact.url, token))
            if fact.ascii_host:
                replacements.append((fact.ascii_host, token))
            destinations.append(
                {
                    "token": token,
                    "scheme": fact.scheme,
                    "bank_namespace": fact.bank_namespace,
                    "issues": fact.issues,
                }
            )
        if url_facts is not None:
            payload["structural_facts"] = dict(structural_facts or {}) | {
                "destinations": destinations
            }

        def canonical(value):
            """Replace text displays only; preserve all actual harmful request wording."""
            if isinstance(value, str):
                for original, token in sorted(replacements, key=lambda pair: -len(pair[0])):
                    value = re.sub(
                        re.escape(original), lambda _, token=token: token, value, flags=re.I
                    )
                return re.sub(
                    r"not\s+done\s+by\s+you\??", "[OPTIONAL_NOT_YOU_QUESTION]", value, flags=re.I
                )
            if isinstance(value, dict):
                return {key: canonical(item) for key, item in value.items()}
            if isinstance(value, list):
                return [canonical(item) for item in value]
            return value

        payload = canonical(payload)
        return generate_validated(
            self.provider,
            read_prompt("guard_post_v2.md"),
            data_payload(payload),
            ConsistencyCheck,
            self.max_attempts,
        )
