"""Orchestrate retrieval, prompt rendering, model validation and public output."""

import json
import logging
from string import Template
from typing import Protocol

from core.errors import OutputValidationError, ProviderError
from core.evidence import align_red_flags, supported_risk_flags_v4
from core.guard import InjectionGuard, data_payload
from core.languages import (
    DOMAIN_EXPLANATION,
    DOMAIN_REASON,
    INJECTION_STEPS,
    LANGUAGE_NAMES,
    validate_output_language,
)
from core.policy import bank_impersonation_signal
from core.schemas import (
    AnalysisResult,
    AnalyzeOptions,
    AnalyzeRequest,
    GuardOverride,
    ModelAnalysis,
    PatternMatch,
    RedFlag,
    Verdict,
)
from core.signals import collect_signals
from core.vision import ValidatedImage, extract_message
from llm.provider import LLMProvider, generate_validated, read_prompt

DISCLAIMER = (
    "ScamShield is an awareness tool, not a guarantee. "
    "When in doubt, contact your bank through its official number or call 1930."
)


class Retriever(Protocol):
    """Inject retrieval independently of the model provider."""

    def retrieve(self, text: str, top_k: int = 3) -> list[PatternMatch]:
        """Retrieve source-backed patterns for a message."""
        ...


class Detector:
    """One detector pipeline for both pasted and vision-extracted message text."""

    def __init__(
        self,
        provider: LLMProvider,
        retriever: Retriever,
        top_k: int = 3,
        max_attempts: int = 3,
        guard: InjectionGuard | None = None,
        vision_provider: LLMProvider | None = None,
        use_signals: bool = True,
    ) -> None:
        """Keep dependencies explicit so each part is easy to explain and test."""
        self.provider = provider
        self.retriever = retriever
        self.top_k = top_k
        self.max_attempts = max_attempts
        self.guard = guard if guard is not None else InjectionGuard(provider, max_attempts)
        self.vision_provider = vision_provider or provider
        self.use_signals = use_signals

    def analyze(
        self,
        request: AnalyzeRequest,
        *,
        app_labels: list[str] | None = None,
    ) -> AnalysisResult:
        """Return only grounded red flags and evidence obtained from our own store."""
        quotes = [] if request.naive_mode else self.guard.scan(request.text)
        sender_info, url_facts, signals = (
            collect_signals(request.text, request.sender, app_labels)
            if self.use_signals
            else (None, [], [])
        )
        # Do not promote arbitrary sender/label/path strings into system instructions.
        # Only enum/number/static-reason fields and parsed hosts enter the verified context.
        facts = {
            "sender_structure": sender_info.model_dump() if sender_info else None,
            "signals": [s.model_dump(exclude={"evidence"}) for s in signals],
            "destinations": [u.model_dump(exclude={"url", "host"}) for u in url_facts],
        }
        matches = self.retriever.retrieve(request.text, self.top_k)
        if request.naive_mode:
            user = Template(read_prompt("naive_payload_v1.md")).substitute(
                patterns=json.dumps([m.model_dump(mode="json") for m in matches]),
                message=request.text,
            )
        else:
            user = data_payload(
                {
                    "message": request.text,
                    "output_language": request.language,
                    "retrieved_patterns": [m.model_dump(mode="json") for m in matches],
                    "injection_quotes": quotes,
                }
            )
        prompt = "naive_detector_v1.md" if request.naive_mode else "detector_v4.md"
        language_rules = Template(read_prompt("language_v1.md")).substitute(
            language_name=LANGUAGE_NAMES[request.language],
            language=request.language,
        )
        system = "\n\n".join(
            [
                read_prompt(prompt),
                language_rules,
                read_prompt(f"language_{request.language}_v1.md"),
            ]
        )
        if not request.naive_mode and self.use_signals:
            system += "\n\n" + Template(read_prompt("signals_v1.md")).substitute(
                facts=json.dumps(facts, ensure_ascii=False),
            )

        quote_repairs = []

        def check_quotes(result: ModelAnalysis) -> None:
            """Reject hallucinated evidence instead of silently dropping it."""
            quote_repairs.extend(align_red_flags(result, request.text))
            validate_output_language(result, request.language)

        adjustments = []
        guard_overrides = []
        pending_review = None
        decision_model = self.provider.model

        def ground_answer(candidate: ModelAnalysis) -> ModelAnalysis:
            """Separate supported risk evidence from mere topic/reference/reporting fragments."""
            flags, removed = supported_risk_flags_v4(candidate.red_flags, url_facts, request.text)
            if removed:
                adjustments.append("removed_unsupported_risk_fragments")
            # Empty evidence for an elevated verdict raises validation error; it never
            # automatically grants a safe verdict. Independent reassessment must do that.
            return ModelAnalysis.model_validate(
                candidate.model_dump()
                | {
                    "red_flags": [flag.model_dump() for flag in flags],
                }
            )

        # At most one revision after independent review. No infinite self-correction loop.
        for review_round in range(2):
            decision_model = self.provider.model
            try:
                answer = generate_validated(
                    self.provider,
                    system,
                    user,
                    ModelAnalysis,
                    self.max_attempts,
                    check_quotes,
                )
            except OutputValidationError:
                if request.naive_mode or self.guard.provider is self.provider:
                    raise
                answer = generate_validated(
                    self.guard.provider,
                    system + "\n\n" + read_prompt("evidence_repair_v2.md"),
                    user,
                    ModelAnalysis,
                    self.max_attempts,
                    check_quotes,
                )
                decision_model = self.guard.provider.model
                adjustments.append("independent_schema_reassessment")
            if request.naive_mode:
                break
            if pending_review is not None:
                previous, can_change_verdict = pending_review
                if not can_change_verdict:
                    answer = ModelAnalysis.model_validate(
                        previous.model_dump()
                        | {"explanation": answer.explanation, "next_steps": answer.next_steps}
                    )
            try:
                answer = ground_answer(answer)
            except ValueError:
                answer = generate_validated(
                    self.guard.provider,
                    system + "\n\n" + read_prompt("evidence_repair_v2.md"),
                    user,
                    ModelAnalysis,
                    self.max_attempts,
                    check_quotes,
                )
                decision_model = self.guard.provider.model
                adjustments.append("independent_evidence_reassessment")
                try:
                    answer = ground_answer(answer)
                except ValueError as exc:
                    raise ProviderError(
                        "The independent answer still lacks supported risk evidence."
                    ) from exc
            impersonation = bank_impersonation_signal(request.text, signals, url_facts)
            if impersonation and answer.risk_score < 75:
                flags = [
                    RedFlag(quote=impersonation.evidence, reason=DOMAIN_REASON[request.language]),
                    *answer.red_flags,
                ]
                answer = ModelAnalysis.model_validate(
                    answer.model_dump()
                    | {
                        "verdict": Verdict.SCAM,
                        "risk_score": 75,
                        "red_flags": [flag.model_dump() for flag in flags[:12]],
                        "explanation": DOMAIN_EXPLANATION[request.language],
                        "next_steps": INJECTION_STEPS[request.language],
                    }
                )
                adjustments.append("bank_support_impersonation_severity_floor")
            answer = self.guard.enforce(answer, quotes, request.language)
            for event in guard_overrides:
                if event.accepted and event.after_verdict is None:
                    event.after_verdict = answer.verdict
                    logging.getLogger(__name__).warning(
                        "guard_post_check_applied %s", event.model_dump_json()
                    )
            check = self.guard.post_check(
                request.text,
                answer,
                quotes,
                request.language,
                facts if self.use_signals else None,
                url_facts=url_facts,
            )
            event = getattr(check, "audit", None)
            if isinstance(event, GuardOverride):
                event.review_round = review_round
                guard_overrides.append(event)
            if check.consistent:
                break
            if review_round == 1:
                raise ProviderError(
                    "Independent review still found inconsistent advice. Try again."
                )
            pending_review = (answer, check.revise_verdict)
            user += "\n\n" + Template(read_prompt("guard_revise_v2.md")).substitute(
                issue=json.dumps(
                    {
                        "scope": "verdict_consistency" if check.revise_verdict else "advice_only",
                        "reason": check.issue,
                        "existing_risk_quotes": event.cited_quotes if event else [],
                    },
                    ensure_ascii=False,
                ),
            )
        # Construct a separate public type; the internal summary cannot leak through serialization.
        return AnalysisResult(
            **answer.model_dump(exclude={"reasoning"}),
            language=request.language,
            matched_patterns=matches,
            provider=self.provider.name,
            model=self.provider.model,
            prompt_version=prompt.removesuffix(".md"),
            disclaimer=DISCLAIMER,
            naive_mode=request.naive_mode,
            injection_detected=bool(quotes),
            injection_quotes=quotes,
            consistency_checked=not request.naive_mode,
            guard_model=None if request.naive_mode else self.guard.provider.model,
            sender=request.sender,
            app_labels=app_labels or [],
            sender_info=sender_info,
            signals=signals,
            url_facts=url_facts,
            decision_model=decision_model,
            evidence_adjustments=list(dict.fromkeys(adjustments)),
            guard_version=None if request.naive_mode else "guard_v2",
            guard_overrides=guard_overrides,
            quote_repairs=quote_repairs,
        )

    def analyze_image(self, image: ValidatedImage, options: AnalyzeOptions) -> AnalysisResult:
        """Extract text once, then call exactly the same text pipeline and quote checks."""
        extraction = extract_message(self.vision_provider, image, self.max_attempts)
        result = self.analyze(
            AnalyzeRequest(text=extraction.text, sender=extraction.sender, **options.model_dump()),
            app_labels=extraction.app_labels,
        )
        return result.model_copy(update={"extracted_text": extraction.text, "input_type": "image"})
