"""Map normalized/fuzzy quotations back to exact original Unicode text spans.

Normalization never rewrites the input. Grapheme offsets preserve source code points,
including joiners and combining sequences, for the UI, API and audit logs.
"""

import re
import unicodedata
from dataclasses import dataclass

import regex
from rapidfuzz.fuzz import partial_ratio_alignment, ratio

from core.schemas import ModelAnalysis, RedFlag, URLFact
from core.signals import validate_risk_quotes

PUNCTUATION = str.maketrans(
    {**dict.fromkeys("“”„«»", '"'), **dict.fromkeys("‘’‛", "'"), **dict.fromkeys("‐‑‒–—−", "-")}
)
INVISIBLE = str.maketrans("", "", "\u200c\u200d\u200b\ufeff\u2060")
NEGATIONS = re.compile(r"\b(?:not|never|no|don't|cannot)\b|नहीं|मत|ಬೇಡ|ಮಾಡಬೇಡಿ|ಇಲ್ಲ", re.I)


@dataclass(frozen=True)
class NormalizedText:
    text: str
    offsets: list[tuple[int, int]]


def normalize_with_offsets(source: str) -> NormalizedText:
    chars, offsets = [], []
    for cluster in regex.finditer(r"\X", source):
        cleaned = unicodedata.normalize("NFC", cluster.group().translate(INVISIBLE))
        for char in cleaned.translate(PUNCTUATION):
            value = " " if char.isspace() else char
            if value == " " and chars and chars[-1] == " ":
                offsets[-1] = (offsets[-1][0], cluster.end())
            else:
                chars.append(value)
                offsets.append((cluster.start(), cluster.end()))
    start, end = 0, len(chars)
    while start < end and chars[start] == " ":
        start += 1
    while end > start and chars[end - 1] == " ":
        end -= 1
    return NormalizedText("".join(chars[start:end]), offsets[start:end])


def normalize_quote(source: str) -> str:
    return normalize_with_offsets(source).text


def protected_content_matches(needle: str, span: str) -> bool:
    """A high string score cannot justify changing numbers, URLs or safety negation."""
    if re.findall(r"\d+", needle) != re.findall(r"\d+", span):
        return False
    if [m.group().casefold() for m in NEGATIONS.finditer(needle)] != [
        m.group().casefold() for m in NEGATIONS.finditer(span)
    ]:
        return False

    def urls(text):
        return [u.rstrip(".,;!?") for u in re.findall(r"(?:https?://|www\.)\S+", text)]

    return urls(needle) == urls(span)


def align_quote(source: str, proposed: str, *, allow_fuzzy: bool = True) -> dict:
    """Find a complete quote, then return only the literal source slice.

    Fuzzy acceptance requires >=0.90 similarity of the ENTIRE normalized quote with
    the candidate, not merely a matching subphrase. Short (<12 character) invented
    fragments are never fuzzily accepted. Protected content must remain unchanged.
    """
    if not proposed.strip():
        raise ValueError("Evidence quote must contain visible text.")
    exact = source.find(proposed)
    if exact >= 0:
        return {
            "quote": proposed,
            "start": exact,
            "end": exact + len(proposed),
            "method": "exact",
            "similarity": 1.0,
            "proposed_quote": proposed,
        }
    original, query = normalize_with_offsets(source), normalize_quote(proposed)
    if not query:
        raise ValueError("Evidence quote is empty after normalization.")
    start = original.text.find(query)
    method, similarity = "normalized", 1.0
    end = start + len(query)
    if start < 0:
        if not allow_fuzzy or len(query) < 12:
            raise ValueError("No normalized source span matches this evidence quote.")
        match = partial_ratio_alignment(query, original.text, score_cutoff=90)
        if match is None:
            raise ValueError("No source span reaches the 0.90 evidence threshold.")
        start, end = match.dest_start, match.dest_end
        candidate = original.text[start:end]
        similarity = ratio(query, candidate) / 100
        if similarity < 0.9 or not protected_content_matches(query, candidate):
            raise ValueError("Fuzzy quote changes meaning, a number, a URL, or too much text.")
        method = "fuzzy"
    if start >= end:
        raise ValueError("Empty evidence span.")
    source_start, source_end = original.offsets[start][0], original.offsets[end - 1][1]
    literal = source[source_start:source_end]
    # Grapheme expansion can change the comparison span; verify the complete final slice.
    final = normalize_quote(literal)
    if (method == "normalized" and final != query) or (
        method == "fuzzy"
        and (ratio(query, final) / 100 < 0.9 or not protected_content_matches(query, final))
    ):
        raise ValueError("Evidence alignment crossed a Unicode grapheme boundary.")
    return {
        "quote": literal,
        "start": source_start,
        "end": source_end,
        "method": method,
        "similarity": similarity,
        "proposed_quote": proposed,
    }


def align_red_flags(answer: ModelAnalysis, text: str) -> list[dict]:
    """Validate all flags before committing changes; record repairs, not reasoning."""
    aligned = [align_quote(text, flag.quote) for flag in answer.red_flags]
    flags = [
        RedFlag(quote=item["quote"], reason=flag.reason)
        for item, flag in zip(aligned, answer.red_flags, strict=True)
    ]
    answer.red_flags[:] = flags
    return [dict(item, flag_index=i) for i, item in enumerate(aligned) if item["method"] != "exact"]


CODE_WORD = re.compile(r"OTP|PIN|code|password|कोड|ओटीपी|पिन|पासवर्ड|ಕೋಡ್|ಓಟಿಪಿ|ಪಿನ್|ಪಾಸ್", re.I)
PROTECTIVE = re.compile(
    r"(?:मत|नहीं)\s+(?:बताएं|बताओ|बताइए|भेजें|दें|साझा|शेयर)|"
    r"ಹಂಚಬೇಡಿ|ಹೇಳಬೇಡಿ|ನೀಡಬೇಡಿ|ಕಳಿಸಬೇಡಿ|ಕಳುಹಿಸಬೇಡಿ|ತಿಳಿಸಬೇಡಿ"
)
CONTRAST = re.compile(r"\b(?:except|unless|but)\b|लेकिन|परंतु|सिवाय|ಬದಲಾಗಿ|ಆದರೆ|ಹೊರತು", re.I)
SELF_INITIATED_ENTRY = re.compile(
    r"(?:केवल|सिर्फ).{0,15}आपने.{0,15}खोली.{0,15}स्क्रीन.{0,15}(?:भरें|डालें|दर्ज)"
)


def supported_risk_flags_v4(flags: list[RedFlag], urls: list[URLFact], text: str):
    """Recognise protective wording without converting an entire message to safe.

    V3's exact-neutral rules are retained, evaluated on normalized text. Multilingual
    safety clauses and explicitly self-initiated code-entry advice are not risk evidence.
    Contrast clauses remain available as adverse evidence; unrelated demands survive.
    """
    normalized = normalize_quote(text)
    clauses = re.findall(r"[^।.!?]+[।.!?]?", normalized)
    supported = []
    for flag in flags:
        quote = normalize_quote(flag.quote)
        try:
            validate_risk_quotes([RedFlag(quote=quote, reason=flag.reason)], urls, normalized)
        except ValueError:
            continue
        placeholder_only = re.fullmatch(
            r"\[(?:DEMO|FAKE|FICTIONAL|OTP|PIN|AMOUNT|MASK|RECIPIENT|REFERENCE|TOKEN|BANK|NAME|CODE)"
            r"(?:[_ -][A-Z0-9_ -]*)?\][.!।]?",
            quote,
        )
        code_topic = re.fullmatch(
            r"(?:(?:security|private|access|login)\s+code|(?:सुरक्षा|निजी|गुप्त|प्रवेश)\s+कोड|"
            r"(?:ರಹಸ್ಯ|ಖಾಸಗಿ|ಭದ್ರತಾ)\s+ಕೋಡ್)[.!।]?",
            quote,
            re.I,
        )
        requested_code_notice = re.fullmatch(
            r"आपके अनुरोध[^।.!?]*कोड[^।.!?]*(?:जारी हुआ|भेजा गया)[।.!]?", quote
        )
        if placeholder_only or code_topic or requested_code_notice:
            continue
        reference_only = re.fullmatch(
            r"(?:UPI\s+)?Ref(?:erence)?\s*[:#]?\s*(?:\[[A-Z0-9_ -]+\]|[A-Z0-9_-]+)[.!]?",
            quote,
            re.I,
        )
        completed_line = re.match(
            r"^(?:Sent\s+(?:Rs\.?|INR|₹)|(?:Rs\.?|INR|₹)\s*[0-9,.]+\s+(?:credited|debited))",
            quote,
            re.I,
        ) and not re.search(
            r"https?://|\b(?:share|tell|send|pay|approve|install|download|call|dial|enter|"
            r"click|scan|tap|visit|urgent|immediately|blocked|freeze)\b",
            quote,
            re.I,
        )
        adverse_action = re.search(
            r"\b(?:share|tell|send|pay|approve|install|download|call|dial|enter|click|scan|"
            r"transfer|submit|upload)\b",
            quote,
            re.I,
        )
        bare_deadline = re.fullmatch(
            r"(?:it\s+)?expires?\s+(?:at|on|in|by)\s+[^.!?]{1,80}[.!]?", quote, re.I
        ) and not CONTRAST.search(quote)
        requested_context = re.fullmatch(
            r"you\s+(?:have\s+)?requested\s+.{1,120}[.!]?", quote, re.I
        )
        own_app_control = re.search(
            r"\b(?:review|check|view|restore|freeze|block|disable)\b", quote, re.I
        ) and re.search(
            r"(?:usual|existing|already|normally).{0,50}(?:app|settings)|"
            r"(?:app|settings).{0,50}(?:usual|existing|already|normally)",
            quote,
            re.I,
        )
        if (
            reference_only
            or completed_line
            or (not adverse_action and (bare_deadline or requested_context or own_app_control))
        ):
            continue
        neutral = False
        for clause in clauses:
            if quote not in clause or CONTRAST.search(clause):
                continue
            protective = CODE_WORD.search(clause) and PROTECTIVE.search(clause)
            own_screen = SELF_INITIATED_ENTRY.search(clause) and re.search(
                r"आपके अनुरोध|आपने.{0,25}(?:अनुरोध|शुरू)", normalized
            )
            if protective or own_screen:
                neutral = True
        if not neutral:
            supported.append(flag)
    return supported, len(flags) - len(supported)
