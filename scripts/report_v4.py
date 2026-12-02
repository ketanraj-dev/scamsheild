"""Summarize completed disk reports and paired v3/v4 results; never run an LLM."""

import json

from core.config import PROJECT_ROOT
from eval.compare_versions import load_predictions, write_comparison


def main() -> None:
    root = PROJECT_ROOT / "results/v4"
    comparison = write_comparison(PROJECT_ROOT / "results/v3", root)
    report = json.loads((root / "evaluation.json").read_text())
    cv = json.loads((root / "training_cv.json").read_text())
    dev = json.loads((root / "regression_after.json").read_text())
    rows = load_predictions(root / "predictions.csv")
    if report["manifest"]["pilot"] or report["manifest"]["n"] != 150:
        raise ValueError("V4 final report requires the complete frozen 150-message set.")
    pairs = {(r["approach"], r["id"]) for r in rows}
    if len(pairs) != len(rows) or len(rows) != 150 * len(report["metrics"]):
        raise ValueError("Incomplete or duplicated v4 predictions.")
    for row in rows:
        for flag in json.loads(row.get("red_flags") or "[]"):
            if flag["quote"] not in row["text"]:
                raise ValueError(f"Nonliteral published quote: {row['id']} / {row['approach']}")
    passed_dev = sum(
        not c.get("error") and c["result"]["verdict"] == c["expected"] for c in dev["cases"]
    )
    metrics = cv["training_cv"]["nested_cv_metrics"]
    output = [
        "# V4 evaluation report",
        "",
        "**Caveat: v4 fixes were motivated by v3 pilot errors, so v4 eval numbers may be "
        "slightly optimistic.** Development used only fresh devset cases; classifier "
        "threshold selection used only training seeds. The 150 eval texts/labels and all "
        "v3 prompt files remained unchanged. No fixes were made using this full run.",
        "",
        "## Training-only cross-validation",
        "",
        f"Seed balance: {cv['training_cv']['class_balance']}; balanced class weights. "
        f"Final selected cutoff: {cv['api_binary_threshold']:.4f}. Five outer stratified "
        "folds assess the procedure; four inner folds select thresholds. Final model refits "
        "all 100 seeds. No eval/dev examples are training inputs.",
        "",
        f"Nested CV precision={metrics['precision']:.4f}, recall={metrics['recall']:.4f}, "
        f"F1={metrics['f1']:.4f}, FPR={metrics['false_positive_rate']:.4f}, "
        f"accuracy={metrics['accuracy']:.4f}, balanced accuracy="
        f"{metrics['balanced_accuracy']:.4f}. Predictions: "
        f"{metrics['predicted_scam']} scam / {metrics['predicted_legit']} legit.",
        "",
        "## Development checks",
        "",
        f"Live devset: {passed_dev}/{len(dev['cases'])} exact expected verdicts, including "
        "22 text cases and two fictional reconstructed screenshots. Earlier development "
        "attempts are retained under development/. Unit/integration tests and ruff are "
        "documented in README; no paid requests are made by those tests.",
        "",
        "## Full v4 results: 150 cases per approach",
        "",
        "| Approach | Precision | Recall | F1 | FPR | Accuracy | Errors | Avg s | Est. USD |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for m in report["metrics"]:
        output.append(
            f"| {m['approach']} | {m['precision']:.4f} | {m['recall']:.4f} | "
            f"{m['f1']:.4f} | {m['false_positive_rate']:.4f} | {m['accuracy']:.4f} | "
            f"{m['errors']} | {m['average_latency_seconds']:.3f} | "
            f"{m['estimated_cost_usd']:.5f} |"
        )
    output += [
        "",
        "SUSPICIOUS counts as scam. Failures count incorrect in accuracy; other binary "
        "rates use completed predictions, with errors/coverage separately reported. "
        "The three-verdict matrix has no true SUSPICIOUS row because ground truth is "
        "binary. Latency includes all inference/review attempts, excludes local startup; "
        f"the run used {report['manifest'].get('workers', 1)} independent API workers. "
        "Costs include SDK-reported input/output/reasoning tokens and retries at ordinary "
        "input rates, without cached-input discounts; they are estimates, not an invoice.",
        "",
        "## Signal ablation",
        "",
        json.dumps(report["ablation"], indent=2),
        "",
        "## Paired v3/v4 comparison",
        "",
        "Only the same ten saved v3 pilot IDs per approach can be compared. V3 has no "
        "full 150-message result; comparing its 10-case metric directly against v4’s "
        "150-case metric would be misleading. Paired numbers are descriptive and affected "
        "by pilot-informed development and stochastic hosted outputs.",
        "",
        "| Approach | n | v3 F1 | v4 F1 | v3 FPR | v4 FPR |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for m in comparison:
        output.append(
            f"| {m['approach']} | {m['paired_n']} | {m['v3_f1']:.4f} | "
            f"{m['v4_f1']:.4f} | {m['v3_false_positive_rate']:.4f} | "
            f"{m['v4_false_positive_rate']:.4f} |"
        )
    overrides, repairs = [], []
    for row in rows:
        overrides += [
            dict(id=row["id"], approach=row["approach"], **event)
            for event in json.loads(row.get("guard_overrides") or "[]")
        ]
        repairs += [
            dict(id=row["id"], approach=row["approach"], **event)
            for event in json.loads(row.get("quote_repairs") or "[]")
        ]
    output += [
        "",
        "## Review and quotation audit",
        "",
        f"{len(overrides)} post-check override attempts: "
        f"{sum(o['accepted'] for o in overrides)} accepted, "
        f"{sum(not o['accepted'] for o in overrides)} blocked. "
        f"{len(repairs)} recorded normalized/fuzzy evidence repairs. Every published "
        "red flag was verified to be a literal substring of its unchanged source text. "
        "Review reasons are in postcheck_overrides.jsonl and predictions.csv; raw public "
        "guard/detector outputs and usage are in the calls column and cost ledger.",
        "",
        "## Remaining errors",
        "",
        "Predictions, flags, parsed signals, retrieved scam/legitimate patterns, guard "
        "decisions and quote repairs are retained for every case. These errors are "
        "findings, not a source for further tuning in this experiment.",
        "",
    ]
    for approach in ["A", "B0", "B", "C", "C-no-signals"]:
        wrong = [
            r for r in rows if r["approach"] == approach and r["predicted_label"] != r["label"]
        ]
        output.append(f"- {approach}: {len(wrong)} incorrect/failed out of 150.")
    output += [
        "",
        "Files: metrics.csv, slice_metrics.csv, predictions.csv, evaluation.json, "
        "training_cv.json/.csv, regression_after.json/.csv, comparison.csv/.md/.json, "
        "charts/, cost_ledger.jsonl and postcheck_overrides.jsonl. Streamlit Evaluation "
        "loads these files without live calls.",
        "",
    ]
    (root / "report.md").write_text("\n".join(output))
    (root / "audit_summary.json").write_text(
        json.dumps(
            {
                "devset_passed": passed_dev,
                "devset_total": len(dev["cases"]),
                "published_quotes_literal": True,
                "override_attempts": len(overrides),
                "overrides_accepted": sum(o["accepted"] for o in overrides),
                "overrides_blocked": sum(not o["accepted"] for o in overrides),
                "quote_repairs": len(repairs),
            },
            indent=2,
        )
        + "\n"
    )
    print(f"Saved {root / 'report.md'} and paired comparison charts/table.")


if __name__ == "__main__":
    main()
