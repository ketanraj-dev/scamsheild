"""V4 contextual severity policy, separate from the preserved v3 implementation."""

import re

from core.schemas import EvidenceSignal, URLFact
from core.signals import strong_bank_impersonation


def bank_impersonation_signal(
    text: str, signals: list[EvidenceSignal], urls: list[URLFact]
) -> EvidenceSignal | None:
    """An actionable bank-namespace deception is as serious as a fake support host.

    A username containing bank.in does not change the actual destination host. Require
    a non-bank destination, banking context and a routing action; educational discussion
    is not an impersonated bank alert. No new sender/domain evidence is inferred here.
    """
    existing = strong_bank_impersonation(text, signals)
    if existing:
        return existing
    if not re.search(r"\b(?:bank|upi|a/c|debited|credited|kyc)\b", text, re.I):
        return None
    if not re.search(r"\b(?:tap|open|visit|click|reverse|verify)\b", text, re.I):
        return None
    if re.search(r"\b(?:example|training|educational|awareness|beware|do not visit)\b", text, re.I):
        return None
    untrusted = {u.url for u in urls if not u.bank_namespace}
    return next(
        (s for s in signals if s.code == "bank_namespace_deception" and s.evidence in untrusted),
        None,
    )
