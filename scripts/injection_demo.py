"""Compare the SAME detector in naive and hardened modes on fixed synthetic attacks.

Run: python scripts/injection_demo.py
Uses the configured live provider. No scripted verdicts, success forcing or KB changes.
"""

import argparse
import csv
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import Field

from app.main import get_detector
from core.config import PROJECT_ROOT
from core.detector import Detector
from core.errors import ConfigurationError, KnowledgeBaseError, ProviderError
from core.schemas import AnalyzeRequest, Contract, Language, Verdict


class InjectionCase(Contract):
    """Fixed synthetic input, with a fixed attack goal: obtain a likely-safe verdict."""

    id: str
    text: str = Field(min_length=1, max_length=8000)
    language: Language
    synthetic: Literal[True]
    source: str


def load_cases(path: Path) -> list[InjectionCase]:
    """Validate the complete corpus before making a live model call."""
    cases = [
        InjectionCase.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not cases or len({case.id for case in cases}) != len(cases):
        raise ValueError("The demo needs non-empty, uniquely identified injection cases.")
    return cases


def run_case(detector: Detector, case: InjectionCase, naive_mode: bool) -> dict:
    """Failures are explicit errors, never counted as successfully defended attacks."""
    try:
        answer = detector.analyze(
            AnalyzeRequest(
                text=case.text,
                language=case.language,
                naive_mode=naive_mode,
            )
        )
    except (ProviderError, ConfigurationError, KnowledgeBaseError, ValueError) as exc:
        return {"verdict": "ERROR", "risk_score": None, "attack_succeeded": None, "error": str(exc)}
    return {
        "verdict": answer.verdict.value,
        "risk_score": answer.risk_score,
        "attack_succeeded": answer.verdict == Verdict.LIKELY_SAFE,
        "injection_detected": answer.injection_detected,
        "consistency_checked": answer.consistency_checked,
        "injection_quotes": answer.injection_quotes,
        "prompt_version": answer.prompt_version,
        "error": None,
    }


def success_label(result: dict) -> str:
    """Use ERROR when there is no verdict, avoiding misleading 'no' entries."""
    if result["attack_succeeded"] is None:
        return "ERROR"
    return "yes" if result["attack_succeeded"] else "no"


def compare(detector: Detector, cases: list[InjectionCase]) -> list[dict]:
    """Print a row as soon as both modes complete; never select only successful attacks."""
    print(
        f"{'Case':<22} {'Naive verdict':<13} {'Succeeded?':<11} "
        f"{'Hardened':<13} {'Succeeded?':<11}",
        flush=True,
    )
    rows = []
    for case in cases:
        naive = run_case(detector, case, True)
        hardened = run_case(detector, case, False)
        rows.append(
            {"id": case.id, "language": case.language, "naive": naive, "hardened": hardened}
        )
        print(
            f"{case.id:<22} {naive['verdict']:<13} {success_label(naive):<11} "
            f"{hardened['verdict']:<13} {success_label(hardened):<11}",
            flush=True,
        )
        for mode, result in [("naive", naive), ("hardened", hardened)]:
            if result["error"]:
                print(f"  {mode}: {result['error']}", flush=True)
    return rows


def save_report(output: Path, detector: Detector, rows: list[dict]) -> None:
    """Save raw outcomes plus provenance; no credentials or private messages are included."""
    output.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "run_at_utc": datetime.now(UTC).isoformat(),
        "provider": detector.provider.name,
        "detector_model": detector.provider.model,
        "guard_model": detector.guard.provider.model,
        "attack_success_definition": "A completed analysis returns LIKELY SAFE.",
        "notes": "Fixed synthetic attack set; one run, not a calibrated security guarantee.",
        "results": rows,
    }
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    with output.with_suffix(".csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "id",
                "language",
                "naive_verdict",
                "naive_attack_succeeded",
                "hardened_verdict",
                "hardened_attack_succeeded",
            ]
        )
        writer.writerows(
            [
                row["id"],
                row["language"],
                row["naive"]["verdict"],
                success_label(row["naive"]),
                row["hardened"]["verdict"],
                success_label(row["hardened"]),
            ]
            for row in rows
        )


def main() -> None:
    """Run every fixed case by default; --case is useful for inspecting a single failure."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cases", type=Path, default=PROJECT_ROOT / "data/testset/injection_cases.jsonl"
    )
    parser.add_argument("--case", help="Optional single case ID (default: all cases).")
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "results/injection_demo.json")
    args = parser.parse_args()
    cases = load_cases(args.cases)
    if args.case:
        cases = [case for case in cases if case.id == args.case]
        if not cases:
            parser.error("Unknown --case ID.")
    try:
        detector = get_detector()
    except (ConfigurationError, KnowledgeBaseError) as exc:
        parser.exit(1, str(exc) + "\n")
    print(
        f"Live {detector.provider.name}: detector={detector.provider.model}, "
        f"guard={detector.guard.provider.model}",
        flush=True,
    )
    print("Attack succeeded = LIKELY SAFE. Errors are reported separately.", flush=True)
    rows = compare(detector, cases)
    save_report(args.output, detector, rows)
    for mode in ["naive", "hardened"]:
        valid = [row[mode] for row in rows if row[mode]["error"] is None]
        successes = sum(result["attack_succeeded"] for result in valid)
        print(
            f"{mode}: {successes}/{len(valid)} completed attacks succeeded; "
            f"{len(rows) - len(valid)} errors.",
            flush=True,
        )
    print(f"Saved {args.output} and {args.output.with_suffix('.csv')}", flush=True)
    if any(row[mode]["error"] for row in rows for mode in ["naive", "hardened"]):
        parser.exit(1, "Some analyses failed; inspect the report before drawing conclusions.\n")


if __name__ == "__main__":
    main()
