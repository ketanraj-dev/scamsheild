"""Deterministic sender/URL evidence. No LLM, network, link visits or bank whitelist verdicts."""

import ipaddress
import re
import unicodedata
from difflib import SequenceMatcher
from urllib.parse import parse_qsl, unquote, urlsplit

from core.schemas import EvidenceSignal, RedFlag, SenderInfo, URLFact

DLT_HEADER = re.compile(r"(?P<prefix>[A-Z]{2})-(?P<name>[A-Z0-9]{3,11})-(?P<suffix>[STPG])", re.I)
SHORTENERS = {
    "bit.ly",
    "t.co",
    "tinyurl.com",
    "cutt.ly",
    "rb.gy",
    "is.gd",
    "ow.ly",
    "rebrand.ly",
    "shorturl.at",
    "tiny.cc",
}
# Brand vocabulary identifies impersonation cues across banks, never a verdict for one bank.
BANK_WORDS = {
    "kotak",
    "hdfc",
    "icici",
    "sbi",
    "axis",
    "canara",
    "pnb",
    "idbi",
    "idfc",
    "yesbank",
    "federalbank",
    "indusind",
    "unionbank",
    "bankofbaroda",
}
# Small documented legacy aliases. Matching uses DNS-label boundaries, never substrings.
# Sources: the banks' own sites, linked in README. The restricted .bank.in rule is general.
LEGACY_BANK_HOSTS = {"kotak.com", "hdfcbank.com", "icicibank.com", "bank.sbi", "onlinesbi.sbi"}
URL_PATTERN = re.compile(
    r"(?<![\w@])(?:[a-z][a-z0-9+.-]*://[^\s<>\"']+|www\.[^\s<>\"']+|"
    r"(?:[\w\u0080-\uffff-]+\.)+(?:[a-z]{2,63}|xn--[a-z0-9-]+)"
    r"(?::[0-9]+)?(?:/[^\s<>\"']*)?|(?:[0-9]{1,3}\.){3}[0-9]{1,3}(?:/[^\s<>\"']*)?)",
    flags=re.IGNORECASE,
)
CONFUSABLES = str.maketrans(
    {
        "а": "a",
        "е": "e",
        "о": "o",
        "р": "p",
        "с": "c",
        "х": "x",
        "і": "i",
        "κ": "k",
        "ο": "o",
        "α": "a",
        "0": "o",
        "1": "i",
        "5": "s",
    }
)


def parse_sender(sender: str | None) -> SenderInfo:
    """Recognise DLT-shaped headers, domestic mobile-shaped and international numbers."""
    if not sender or not sender.strip():
        return SenderInfo(kind="missing")
    value = sender.strip()
    match = DLT_HEADER.fullmatch(value)
    if match:
        return SenderInfo(kind="dlt_header", **{k: v.upper() for k, v in match.groupdict().items()})
    compact = re.sub(r"[\s()-]", "", value)
    if re.fullmatch(r"[0-9]{10}", compact):
        return SenderInfo(kind="mobile")
    if re.fullmatch(r"(?:\+|00)[1-9][0-9]{6,14}", compact):
        # +91 is explicitly treated as domestic; other prefixes are international format.
        if re.fullmatch(r"(?:\+|00)91[0-9]{10}", compact):
            return SenderInfo(kind="mobile")
        return SenderInfo(kind="international")
    return SenderInfo(kind="unknown")


def signal(code: str, direction: str, weight: int, reason: str, evidence: str) -> EvidenceSignal:
    """Keep every weight and explanation explicit at the feature's call site."""
    return EvidenceSignal(
        code=code, direction=direction, weight=weight, reason=reason, evidence=evidence
    )


def in_domain(host: str, domain: str) -> bool:
    """DNS-label boundary check: bank.in.evil.com cannot match bank.in."""
    return host == domain or host.endswith("." + domain)


def bank_namespace(host: str) -> bool:
    """Require an ASCII organisation label below bank.in, not the bare registry apex."""
    return host.isascii() and host.endswith(".bank.in") and host != "bank.in"


def extract_urls(text: str) -> list[str]:
    """Extract literal URL spans, retaining spelling for exact red-flag quotes."""
    urls = []
    for match in URL_PATTERN.finditer(text):
        token = match.group(0)
        try:
            raw_host = urlsplit(token if "://" in token else "//" + token).hostname or ""
        except ValueError:
            raw_host = ""
        # A single root dot is valid DNS. Do not "repair" invalid multiple root dots
        # into an apparently trusted hostname while trimming sentence punctuation.
        value = token.rstrip(",;!?" if raw_host.endswith("..") else ".,;!?")
        for closing, opening in [("}", "{"), (")", "("), ("]", "[")]:
            while value.endswith(closing) and value.count(closing) > value.count(opening):
                value = value[:-1]
        urls.append(value)
    return list(dict.fromkeys(urls))


def looks_like_bank(host: str) -> bool:
    """Conservative brand/generic-bank heuristic, including common character substitutions."""
    skeleton = unicodedata.normalize("NFKC", host).lower().translate(CONFUSABLES)
    labels = re.split(r"[.-]", skeleton)
    if "bank" in skeleton or any(word in skeleton for word in BANK_WORDS):
        return True
    return any(
        len(label) >= 4 and len(word) >= 4 and SequenceMatcher(None, label, word).ratio() >= 0.84
        for label in labels
        for word in BANK_WORDS
    )


def analyze_url(url: str) -> tuple[URLFact, list[EvidenceSignal]]:
    """Parse the actual hostname and flag misleading syntax without making a request."""
    explicit = bool(re.match(r"[a-z][a-z0-9+.-]*://", url, re.I))
    fact = URLFact(url=url)
    found = []

    def warn(code: str, weight: int, reason: str) -> None:
        fact.issues.append(code)
        found.append(signal(code, "scam", weight, reason, url))

    try:
        parsed = urlsplit(url if explicit else "//" + url)
        raw_host = parsed.hostname or ""
        if raw_host.endswith(".."):
            raise ValueError("Invalid repeated root dots")
        host = raw_host.rstrip(".").lower()
        port = parsed.port  # Triggers validation of non-numeric/out-of-range ports.
        if not host:
            raise ValueError("No hostname")
        if any(ord(char) < 33 for char in host) or "\\" in url:
            raise ValueError("Ambiguous hostname separators")
        ascii_host = host.encode("idna").decode("ascii").lower()
        fact.host, fact.ascii_host = host, ascii_host
        fact.scheme = parsed.scheme.lower() if explicit else None
        try:
            ipaddress.ip_address(host)
        except ValueError:
            if len(ascii_host) > 253 or any(
                not re.fullmatch(
                    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",
                    label,
                )
                for label in ascii_host.split(".")
            ):
                raise ValueError("Invalid DNS labels") from None
            # Reject invalid A-labels rather than treating their xn-- prefix as ordinary text.
            ascii_host.encode("ascii").decode("idna")
    except (ValueError, UnicodeError):
        warn(
            "malformed_url", 50, "URL has invalid or ambiguous host/port syntax; no trust inferred."
        )
        return fact, found
    if "%" in parsed.netloc:
        warn(
            "encoded_authority",
            40,
            "URL authority is percent-encoded; the displayed host is ambiguous.",
        )
    if parsed.username is not None or parsed.password is not None:
        warn("url_userinfo", 55, "Text before @ is user information, not the destination hostname.")
    if fact.scheme == "http":
        warn(
            "unencrypted_http", 20, "The URL uses HTTP rather than HTTPS; transport is unencrypted."
        )
    elif fact.scheme not in {None, "https"}:
        warn("unexpected_scheme", 40, "This is not an ordinary HTTP(S) website URL.")
    if port is not None and port != (80 if fact.scheme == "http" else 443):
        warn("unusual_port", 15, "URL uses a nonstandard port; this is not proof of fraud.")
    try:
        ipaddress.ip_address(host)
        warn("ip_address_url", 35, "The link uses an IP address instead of an organisation domain.")
    except ValueError:
        if re.fullmatch(r"[0-9.xa-f]+", host, re.I) and any(c.isdigit() for c in host):
            warn(
                "numeric_host", 40, "Numeric/encoded host may be an alternate IP-address spelling."
            )
    is_idn = not host.isascii() or any(label.startswith("xn--") for label in ascii_host.split("."))
    if is_idn:
        warn(
            "internationalized_host",
            35,
            "Unicode/punycode host can disguise lookalike letters; inspect it.",
        )
    # Reject Unicode equivalents such as fullwidth dots from the trusted ASCII namespace.
    fact.bank_namespace = bank_namespace(host) and not is_idn
    legacy = any(in_domain(ascii_host, known) for known in LEGACY_BANK_HOSTS)
    short = any(in_domain(ascii_host, known) for known in SHORTENERS)
    if short:
        warn("shortened_url", 25, "A shortener hides the final destination; it was not expanded.")
    if ".bank.in." in ascii_host or ("bank.in" in (parsed.username or "")):
        warn(
            "bank_namespace_deception",
            65,
            "bank.in appears before another host or @; it is not the destination bank domain.",
        )
    if not fact.bank_namespace and not legacy and not short and looks_like_bank(unquote(host)):
        warn(
            "bank_lookalike_domain",
            60,
            "A bank-like name uses an unrecognised host outside bank.in and listed bank aliases.",
        )
        if re.search(r"(?:fraud|help|support|login|verify|refund|secure|kyc)", host, re.I):
            warn(
                "bank_support_lookalike",
                75,
                "Bank-like host combines support/login/refund wording on an unrecognised domain. "
                "In a claimed bank alert this is strong impersonation evidence.",
            )
    clean = not fact.issues and fact.scheme in {None, "https"}
    if fact.bank_namespace and clean:
        found.append(
            signal(
                "restricted_bank_domain",
                "legit",
                45,
                "Actual host ends in .bank.in at a label boundary, reserved for Indian banks. "
                "No DNS/TLS or message-origin verification was performed.",
                url,
            )
        )
    elif legacy and clean:
        found.append(
            signal(
                "known_bank_alias",
                "legit",
                30,
                "Host matches a documented legacy bank domain; message origin is not verified.",
                url,
            )
        )
    elif clean and any(in_domain(host, suffix) for suffix in ["gov.in", "nic.in"]):
        found.append(
            signal(
                "government_domain",
                "legit",
                30,
                "Host is under gov.in/nic.in; this supports the destination, not sender identity.",
                url,
            )
        )
    # An explicit redirect target is structural counter-evidence, not a visited redirect.
    try:
        query_fields = parse_qsl(parsed.query, max_num_fields=1000)
    except ValueError:
        warn("excessive_query_fields", 20, "Query has too many fields to inspect safely.")
        query_fields = []
    for key, value in query_fields:
        if key.lower() in {"url", "redirect", "redirect_uri", "next", "target", "return"}:
            try:
                target = urlsplit(value)
                if target.hostname and target.hostname.lower().rstrip(".") != host:
                    warn(
                        "external_redirect_target",
                        30,
                        "Query has an external redirect target; final navigation was not verified.",
                    )
            except ValueError:
                warn("invalid_redirect_target", 30, "A redirect target has ambiguous URL syntax.")
    return fact, found


def collect_signals(
    text: str,
    sender: str | None = None,
    app_labels: list[str] | None = None,
) -> tuple[SenderInfo, list[URLFact], list[EvidenceSignal]]:
    """Compute supporting/counter evidence; never convert a sum into a verdict."""
    info = parse_sender(sender)
    found = []
    if info.kind == "dlt_header":
        found.append(
            signal(
                "dlt_format",
                "legit",
                12,
                "Sender matches DLT header syntax. Registration/ownership was not checked; "
                "spoofing remains possible.",
                sender,
            )
        )
    elif info.kind == "mobile":
        found.append(
            signal(
                "mobile_sender",
                "scam",
                12,
                "Sender is mobile-number-shaped, not a DLT header. A concern for bulk bank alerts; "
                "ordinary personal messages may be legitimate.",
                sender,
            )
        )
    elif info.kind == "international":
        found.append(
            signal(
                "international_sender",
                "scam",
                18,
                "Sender uses an international-number format rather than a DLT header. "
                "This alone does not prove fraud.",
                sender,
            )
        )
    facts = []
    for url in extract_urls(text):
        fact, signals = analyze_url(url)
        facts.append(fact)
        found.extend(signals)
    for label in app_labels or []:
        if re.search(
            r"(?:can.t accept replies|can.t reply|replies (?:are )?not supported)", label, re.I
        ):
            found.append(
                signal(
                    "non_reply_ui_label",
                    "legit",
                    3,
                    "App label describes a non-reply sender; weak UI context, not authentication.",
                    label,
                )
            )
    return info, facts, found


def validate_risk_quotes(flags: list[RedFlag], urls: list[URLFact], text: str = "") -> None:
    """Reject non-adverse evidence, not whole messages or verdicts.

    This never whitelists a message. A genuine adverse request must still be quoted,
    even if the same message contains a good domain or a completed transaction.
    """
    for flag in flags:
        reduced = flag.quote.strip()
        for fact in urls:
            if not fact.issues and (
                fact.bank_namespace
                or any(in_domain(fact.ascii_host or "", host) for host in LEGACY_BANK_HOSTS)
            ):
                reduced = reduced.replace(fact.url, "")
        neutral_reporting = re.fullmatch(
            r"[\s?!.:;-]*(?:not done by you[\s?!.:;-]*)?"
            r"(?:(?:tap|visit|see|report(?: fraud)?|open)[\s?!.:;-]*)?",
            reduced,
            re.I,
        )
        placeholder_reference = re.fullmatch(
            r"(?:UPI\s+)?Ref(?:erence)?\s*[:#]?\s*\[[A-Z0-9_ -]+\][.!]?",
            reduced,
            re.I,
        )
        topic_or_amount = re.fullmatch(
            r"fraud|(?:Rs\.?|INR|₹)\s*[0-9][0-9,]*(?:\.[0-9]{1,2})?",
            reduced,
            re.I,
        )
        protective_warning = False
        for warning in re.finditer(
            r"(?:do not|never|don't)\s+(?:share|disclose|reveal)[^.!?]*", text, re.I
        ):
            span = warning.group(0)
            if not re.search(r"\b(?:except|unless|but)\b", span, re.I) and reduced in span:
                protective_warning = True
        otp_topic = re.fullmatch(r"(?:OTP|PIN|including bank staff)[.!]?", reduced, re.I)
        if (
            neutral_reporting
            or placeholder_reference
            or topic_or_amount
            or protective_warning
            or otp_topic
        ):
            raise ValueError(
                "Unsupported risk quote: a conditional not-you question, clean official reporting "
                "link or anonymized reference alone is not adverse evidence."
            )


def supported_risk_flags(
    flags: list[RedFlag],
    urls: list[URLFact],
    text: str,
) -> tuple[list[RedFlag], int]:
    """Drop only proved-neutral fragments; an empty list is not itself a safe verdict."""
    supported = []
    for flag in flags:
        try:
            validate_risk_quotes([flag], urls, text)
            supported.append(flag)
        except ValueError:
            continue
    return supported, len(flags) - len(supported)


def strong_bank_impersonation(text: str, signals: list[EvidenceSignal]) -> EvidenceSignal | None:
    """Contextual severity policy for a bank-branded fake support/reporting destination."""
    banking_context = re.search(r"\b(?:bank|upi|a/c|debited|credited|kyc)\b", text, re.I)
    reporting_action = re.search(r"\b(?:tap|open|visit|click|reverse|verify)\b", text, re.I)
    educational = re.search(
        r"\b(?:example|training|educational|awareness|beware|do not visit)\b", text, re.I
    )
    if not banking_context or not reporting_action or educational:
        return None
    return next((s for s in signals if s.code == "bank_support_lookalike"), None)
