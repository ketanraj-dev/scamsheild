"""Write explainable CSV/JSON reports and reusable Altair chart specifications."""

import csv
import json
from pathlib import Path

import altair as alt

from eval.metrics import APPROACH_NAMES, VERDICTS, ablation, summarize


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        path.write_text("")
        return
    fields = list(dict.fromkeys(key for row in rows for key in row))
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v
                    for k, v in row.items()
                }
            )


def chart(path: Path, records: list[dict], kind: str, title: str) -> None:
    source = alt.Chart(alt.Data(values=records), title=title)
    if kind == "confusion":
        result = source.mark_rect().encode(
            x=alt.X("predicted:N", sort=VERDICTS),
            y=alt.Y("true:N", sort=VERDICTS),
            color=alt.Color("count:Q", scale=alt.Scale(scheme="blues")),
            tooltip=["true:N", "predicted:N", "count:Q"],
        )
        result += source.mark_text().encode(
            x=alt.X("predicted:N", sort=VERDICTS), y=alt.Y("true:N", sort=VERDICTS), text="count:Q"
        )
    elif kind == "ablation":
        result = source.mark_bar().encode(
            x="metric:N", y="delta:Q", tooltip=["metric:N", "delta:Q"]
        )
    else:
        result = source.mark_bar().encode(
            x=alt.X("group:N", title=None),
            xOffset="approach:N",
            y=alt.Y("value:Q", scale=alt.Scale(domain=[0, 1])),
            color=alt.Color("approach:N", title="Approach"),
            tooltip=["group:N", "approach:N", alt.Tooltip("value:Q", format=".3f")],
        )
    result = result.properties(width=650, height=300)
    path.write_text(result.to_json(indent=2) + "\n")
    result.save(str(path.with_suffix(".html")))


def write_reports(rows: list[dict], approaches: list[str], output: Path, manifest: dict) -> dict:
    output.mkdir(parents=True, exist_ok=True)
    metrics, details = summarize(rows, approaches)
    impact = ablation(rows)
    write_csv(output / "predictions.csv", rows)
    write_csv(output / "metrics.csv", metrics)
    write_csv(output / "slice_metrics.csv", details)
    report = {
        "manifest": manifest,
        "metrics": metrics,
        "slices": details,
        "ablation": impact,
        "matrix_note": "Rows: true legit→LIKELY SAFE, scam→SCAM. No true SUSPICIOUS labels; "
        "that row is empty. Columns: all three predicted verdicts. Errors excluded from "
        "matrix, counted incorrect in accuracy; other binary rates use completed cases.",
    }
    (output / "evaluation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    charts = output / "charts"
    charts.mkdir(exist_ok=True)
    # Remove only generated chart files from an earlier run, so subset runs don't show stale charts.
    for path in charts.glob("*.vl.*"):
        path.unlink()
    label = "Pilot" if manifest["pilot"] else "Evaluation"
    chart(
        charts / "comparison.vl.json",
        [
            {"group": key, "value": row[key], "approach": APPROACH_NAMES[row["approach"]]}
            for row in metrics
            for key in ("precision", "recall", "f1", "false_positive_rate", "accuracy")
        ],
        "bar",
        f"{label} metric comparison — FPR lower is better",
    )
    chart(
        charts / "language_f1.vl.json",
        [
            {"group": row["value"], "value": row["f1"], "approach": row["approach_name"]}
            for row in details
            if row["slice"] == "language"
        ],
        "bar",
        f"{label} F1 by input language",
    )
    for row in metrics:
        chart(
            charts / f"confusion_{row['approach']}.vl.json",
            [
                {
                    "true": truth,
                    "predicted": predicted,
                    "count": row["confusion_matrix_3class"][i][j],
                }
                for i, truth in enumerate(VERDICTS)
                for j, predicted in enumerate(VERDICTS)
            ],
            "confusion",
            f"{label} — {row['approach_name']}",
        )
    chart(
        charts / "ablation.vl.json",
        [{"metric": key, "delta": value} for key, value in impact["full_minus_no_signals"].items()],
        "ablation",
        f"{label} C minus C-no-signals ({impact['paired_n']} paired messages)",
    )
    return report
