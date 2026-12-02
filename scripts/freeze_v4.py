"""Freeze a passing, development-only v4 experiment before the holdout is scored."""

import json
from datetime import UTC, datetime

from core.classifier import MODEL_PATH
from core.config import PROJECT_ROOT
from eval.dataset import EVAL_PATH, file_hash
from llm.provider import PROMPT_DIR
from scripts.check_leakage import forbidden_entries

MANIFEST = PROJECT_ROOT / "data/devset/v4_experiment.json"


def main() -> None:
    if MANIFEST.exists():
        raise ValueError("V4 is already frozen. Do not overwrite it after seeing eval results.")
    output = PROJECT_ROOT / "results/v4"
    dev = json.loads((output / "regression_after.json").read_text())
    if len(dev["cases"]) != 24 or any(
        c.get("error")
        or c["result"]["verdict"] != c["expected"]
        or c["result"]["prompt_version"] != "detector_v4"
        for c in dev["cases"]
    ):
        raise ValueError("Complete a passing live v4 devset regression before freezing.")
    audit = json.loads((output / "leakage_audit.json").read_text())
    _, paths = forbidden_entries()
    expected = {str(p.relative_to(PROJECT_ROOT)): file_hash(p) for p in [EVAL_PATH, *paths]}
    if not audit["passed"] or audit["fingerprints"] != expected:
        raise ValueError("Run the current leakage audit before freezing.")
    original = json.loads(EVAL_PATH.with_name("eval_manifest.json").read_text())
    if file_hash(EVAL_PATH) != original["eval_sha256"]:
        raise ValueError("The original holdout changed; refusing to freeze v4.")
    for name, digest in original["prompt_hashes"].items():
        if file_hash(PROMPT_DIR / name) != digest:
            raise ValueError("A preserved v3 prompt changed.")
    files = [
        *sorted((PROJECT_ROOT / "core").glob("*.py")),
        *sorted((PROJECT_ROOT / "llm").glob("*.py")),
        *sorted(PROMPT_DIR.glob("*.md")),
        *sorted((PROJECT_ROOT / "eval").glob("*.py")),
        *sorted((PROJECT_ROOT / "data/seed").glob("*.jsonl")),
        PROJECT_ROOT / "data/devset/regression_cases.jsonl",
        MODEL_PATH,
        PROJECT_ROOT / "scripts/train_classifier.py",
        PROJECT_ROOT / "scripts/check_leakage.py",
    ]
    manifest = {
        "version": "v4",
        "detector_version": "detector_v4",
        "guard_version": "guard_v2",
        "classifier_version": "classifier_v2",
        "frozen_at_utc": datetime.now(UTC).isoformat(),
        "motivated_by_v3_pilot": True,
        "caveat": "V4 fixes were motivated by pilot errors, so v4 eval numbers may be "
        "slightly optimistic. Development used only fresh devset examples; "
        "classifier threshold selection used only seed training data.",
        "eval_sha256": original["eval_sha256"],
        "devset_cases": 22,
        "devset_live_checks": 24,
        "regression_trace_sha256": file_hash(output / "regression_after.json"),
        "training_cv_sha256": file_hash(output / "training_cv.json"),
        "frozen_files": {str(p.relative_to(PROJECT_ROOT)): file_hash(p) for p in files},
    }
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    print(f"Frozen {MANIFEST}; full eval may now use the explicit authorization flag.")


if __name__ == "__main__":
    main()
