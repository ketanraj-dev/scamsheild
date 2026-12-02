"""Trace the fixed anonymized development set; never a Phase 3 evaluation harness.

Use --stage before before changing the pipeline, and --stage after after the fix.
The screenshot is a synthetic reconstruction, not the user's original screenshot.
Only structured outputs are saved; internal reasoning and credentials are excluded.
"""

import argparse
import csv
import json
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel

from app.main import get_detector
from core.config import PROJECT_ROOT
from core.detector import Detector
from core.schemas import AnalyzeOptions, AnalyzeRequest, Contract, PatternMatch, Verdict
from core.vision import validate_image
from llm.provider import LLMProvider


class RegressionCase(Contract):
    """Synthetic development fixtures; explicitly excluded from future eval data."""

    id: str
    expected: Verdict
    sender: str
    text: str
    synthetic: Literal[True]
    source: str


def load_cases() -> list[RegressionCase]:
    """Load the complete fixed, balanced development corpus."""
    path = PROJECT_ROOT / "data/devset/regression_cases.jsonl"
    return [RegressionCase.model_validate_json(line) for line in path.read_text().splitlines()]


class TraceProvider:
    """Capture schema results from real adapters without recording private reasoning."""

    def __init__(self, provider: LLMProvider, events: list[dict], role: str) -> None:
        self.provider, self.events, self.role = provider, events, role
        self.name, self.model = provider.name, provider.model

    def generate_json(self, system: str, user: str, schema: type[BaseModel], **kwargs) -> str:
        """Keep only the typed output, model and role for each real model call."""
        raw = self.provider.generate_json(system, user, schema, **kwargs)
        try:
            result = json.loads(raw)
            result.pop("reasoning", None)
        except (ValueError, AttributeError):
            result = {"invalid_json": True}
        self.events.append(
            {"role": self.role, "schema": schema.__name__, "model": self.model, "output": result}
        )
        return raw


class TraceRetriever:
    """Record actual Chroma matches and cosine scores, without altering their order."""

    def __init__(self, retriever, events: list[dict]) -> None:
        self.retriever, self.events = retriever, events

    def retrieve(self, text: str, top_k: int = 3) -> list[PatternMatch]:
        matches = self.retriever.retrieve(text, top_k)
        self.events.append(
            {"role": "retrieval", "matches": [m.model_dump(mode="json") for m in matches]}
        )
        return matches


def reconstructed_screenshot(case: RegressionCase) -> bytes:
    """Render fictional values plus known sender and an illustrative visible UI label."""
    image = Image.new("RGB", (1100, 420), "white")
    draw = ImageDraw.Draw(image)
    draw.text((30, 25), case.sender, fill="black", font=ImageFont.load_default(size=30))
    draw.text(
        (30, 80), "Sender can't accept replies", fill="gray", font=ImageFont.load_default(size=22)
    )
    # Fixed wrapping keeps this reconstruction readable and avoids changing URL spelling.
    lines = [
        "Sent Rs.246.00 from Kotak Bank A/c X0000",
        "to [FICTIONAL_RECIPIENT] on 07-11-26.",
        "UPI Ref 000000000000. Not done by you?",
        "Tap https://kotak.bank.in/KBANKT/Fraud",
    ]
    draw.text(
        (30, 150), "\n".join(lines), fill="black", spacing=15, font=ImageFont.load_default(size=27)
    )
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def supplied_layout_fixture(case: RegressionCase) -> bytes:
    """New anonymized fixture matching the supplied screenshot's wraps and app controls.

    No original image pixels, account identifiers, names or transaction refs are copied.
    """
    image = Image.new("RGB", (738, 1600), "#121216")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 738, 195), fill="#202024")
    draw.text((225, 110), case.sender, fill="white", font=ImageFont.load_default(size=35))
    draw.rounded_rectangle((16, 195, 580, 378), radius=35, outline="#454549", width=2)
    draw.text((130, 290), "Tap to load preview", fill="white", font=ImageFont.load_default(size=32))
    draw.text(
        (245, 452), "Yesterday - 1:42 am", fill="#cccccc", font=ImageFont.load_default(size=26)
    )
    draw.rounded_rectangle((16, 515, 580, 1215), radius=48, fill="#202024")
    lines = [
        "Sent Rs.246.00 from Kotak",
        "Bank A/c X0000 to",
        "[FICTIONAL_RECIPIENT] on",
        "07-11-26. UPI Ref",
        "000000000000. Not done",
        "by you? Tap",
        "https://kotak.bank.in",
        "/KBANKT/Fraud",
    ]
    font = ImageFont.load_default(size=37)
    for index, line in enumerate(lines):
        draw.text((48, 542 + 61 * index), line, fill="white", font=font)
    draw.line((18, 1037, 578, 1037), fill="#454549", width=2)
    draw.text(
        (130, 1135), "Tap to load preview", fill="white", font=ImageFont.load_default(size=32)
    )
    draw.text(
        (55, 1425),
        "Sender can't accept replies. Contact\nthem directly. Learn more",
        fill="white",
        font=ImageFont.load_default(size=28),
        spacing=16,
    )
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def trace_case(
    detector: Detector,
    case: RegressionCase,
    image: bool = False,
    observed_layout: bool = False,
) -> dict:
    """Trace ordinary public pipeline calls; the fixed inputs contain no user secrets."""
    events = []
    original = (
        detector.provider,
        detector.guard.provider,
        detector.vision_provider,
        detector.retriever,
    )
    detector.provider = TraceProvider(original[0], events, "detector")
    detector.guard.provider = TraceProvider(original[1], events, "guard")
    detector.vision_provider = TraceProvider(original[2], events, "vision")
    detector.retriever = TraceRetriever(original[3], events)
    kwargs = {"text": case.text}
    input_type = (
        "anonymized_supplied_layout"
        if observed_layout
        else "reconstructed_image"
        if image
        else "text"
    )
    if "sender" in AnalyzeRequest.model_fields:
        kwargs["sender"] = case.sender
    try:
        if image:
            blob = (
                supplied_layout_fixture(case) if observed_layout else reconstructed_screenshot(case)
            )
            result = detector.analyze_image(
                validate_image(blob, "reconstruction.png", "image/png"), AnalyzeOptions()
            )
        else:
            result = detector.analyze(AnalyzeRequest(**kwargs))
        return {
            "id": case.id,
            "expected": case.expected.value,
            "input_type": input_type,
            "sender_supplied": case.sender,
            "sender_supported": "sender" in AnalyzeRequest.model_fields,
            "events": events,
            "result": result.model_dump(mode="json"),
            "error": None,
        }
    except Exception as exc:
        # Provider errors are sanitized by the adapter; no traceback or cause is serialized.
        return {
            "id": case.id,
            "expected": case.expected.value,
            "events": events,
            "input_type": input_type,
            "error": type(exc).__name__ + ": " + str(exc),
            "result": None,
        }
    finally:
        detector.provider, detector.guard.provider, detector.vision_provider, detector.retriever = (
            original
        )


def main() -> None:
    """Write an audit JSON, a per-case CSV and a concise live comparison table."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=["before", "after"], required=True)
    parser.add_argument("--case", help="Optional single case ID; default runs all devset cases.")
    parser.add_argument("--output", type=Path, help="Separate versioned trace destination.")
    parser.add_argument(
        "--overwrite-before",
        action="store_true",
        help="Explicitly allow replacing an existing historical before trace.",
    )
    args = parser.parse_args()
    path = args.output or PROJECT_ROOT / f"results/regression_{args.stage}.json"
    if args.stage == "before" and path.exists() and not args.overwrite_before:
        parser.error(
            "Historical before trace already exists; use --stage after for the fixed pipeline."
        )
    cases = load_cases()
    if args.case:
        cases = [case for case in cases if case.id == args.case]
        if not cases:
            parser.error("Unknown case ID")
    detector = get_detector()
    rows = []
    print("Case                       Expected      Actual        Score", flush=True)
    for case in cases:
        row = trace_case(detector, case)
        rows.append(row)
        result = row["result"] or {}
        print(
            f"{case.id:<26} {case.expected.value:<13} {result.get('verdict', 'ERROR'):<13} "
            f"{result.get('risk_score', '-')}",
            flush=True,
        )
        if row["error"]:
            print(row["error"], flush=True)
    base = next((c for c in cases if c.id == "legit_kotak_debit"), None)
    if base:
        rows.append(trace_case(detector, base, image=True))
        if args.stage == "after":
            rows.append(trace_case(detector, base, image=True, observed_layout=True))
    report = {
        "stage": args.stage,
        "run_at_utc": datetime.now(UTC).isoformat(),
        "detector_model": detector.provider.model,
        "guard_model": detector.guard.provider.model,
        "note": "Synthetic development set, not Phase 3 eval. Screenshot is reconstructed.",
        "cases": rows,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    with path.with_suffix(".csv").open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "input_type", "expected", "actual", "score", "error"])
        for row in rows:
            result = row["result"] or {}
            writer.writerow(
                [
                    row["id"],
                    row["input_type"],
                    row["expected"],
                    result.get("verdict"),
                    result.get("risk_score"),
                    row["error"],
                ]
            )
    print(f"Saved full extraction/retrieval/guard trace to {path}", flush=True)
    if args.stage == "after" and any(
        row["error"] or row["result"]["verdict"] != row["expected"] for row in rows
    ):
        parser.exit(1, "Regression mismatch or error: inspect the saved trace.\n")


if __name__ == "__main__":
    main()
