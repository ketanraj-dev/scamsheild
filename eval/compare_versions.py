"""Compare v3/v4 only on identical case/approach pairs, never 10 versus 150."""

import argparse
import csv
import json
from pathlib import Path

import altair as alt

from core.config import PROJECT_ROOT
from eval.metrics import compute
from eval.reporting import write_csv


def load_predictions(path: Path) -> list[dict]:
    with path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    for row in rows:
        for field in (
            "latency_seconds",
            "run_latency_seconds",
            "estimated_cost_usd",
            "run_cost_usd",
        ):
            row[field] = float(row.get(field) or 0)
        for field in ("cost_unknown", "cached"):
            row[field] = str(row.get(field, "")).lower() == "true"
    return rows


def compare(before: list[dict], after: list[dict]) -> list[dict]:
    old = {(r["approach"], r["id"]): r for r in before}
    new = {(r["approach"], r["id"]): r for r in after}
    if len(old) != len(before) or len(new) != len(after):
        raise ValueError("Version comparison requires unique case/approach pairs.")
    paired = old.keys() & new.keys()
    for key in paired:
        for field in ("text", "sender", "label", "language", "difficulty", "category"):
            if (old[key].get(field) or "") != (new[key].get(field) or ""):
                raise ValueError(f"Changed {field} for {key}; not a paired comparison.")
    rows = []
    for approach in sorted({k[0] for k in paired}):
        keys = sorted(k for k in paired if k[0] == approach)
        b, a = compute([old[k] for k in keys]), compute([new[k] for k in keys])
        row = {
            "approach": approach,
            "paired_n": len(keys),
            "scope": "same v3 pilot case IDs",
            "v3_available_n": sum(k[0] == approach for k in old),
            "v4_available_n": sum(k[0] == approach for k in new),
        }
        for metric in (
            "precision",
            "recall",
            "f1",
            "false_positive_rate",
            "accuracy",
            "errors",
            "average_latency_seconds",
            "estimated_cost_usd",
        ):
            row["v3_" + metric], row["v4_" + metric] = b[metric], a[metric]
            row["delta_" + metric] = (
                a[metric] - b[metric] if (a[metric] is not None and b[metric] is not None) else None
            )
        rows.append(row)
    return rows


def write_comparison(v3: Path, v4: Path) -> list[dict]:
    rows = compare(
        load_predictions(v3 / "predictions.csv"), load_predictions(v4 / "predictions.csv")
    )
    if not rows:
        raise ValueError("No identical case/approach pairs to compare.")
    write_csv(v4 / "comparison.csv", rows)
    note = (
        "V3 has only a saved 10-message pilot. This table/chart compares the SAME case IDs, "
        "text, sender, labels and approaches in v3/v4; full v4 metrics are reported separately. "
        "V4 fixes were motivated by pilot errors, so v4 evaluation numbers may be slightly "
        "optimistic. Model outputs are stochastic; the paired improvement is descriptive, "
        "not an independent significance test."
    )
    (v4 / "comparison.json").write_text(
        json.dumps({"note": note, "paired_metrics": rows}, indent=2) + "\n"
    )
    values = [
        {
            "approach": row["approach"],
            "version": version,
            "metric": metric,
            "value": row[f"{version}_{metric}"],
        }
        for row in rows
        for version in ("v3", "v4")
        for metric in ("f1", "false_positive_rate", "accuracy")
    ]
    plot = (
        alt.Chart(alt.Data(values=values))
        .mark_bar()
        .encode(
            x=alt.X("approach:N", title="Approach"),
            xOffset="version:N",
            y=alt.Y("value:Q", scale=alt.Scale(domain=[0, 1])),
            color="version:N",
            column=alt.Column("metric:N", title=None),
            tooltip=["approach:N", "version:N", "metric:N", alt.Tooltip("value:Q", format=".3f")],
        )
        .properties(
            width=220, height=260, title="v3 vs v4: SAME 10 pilot messages; FPR lower is better"
        )
    )
    charts = v4 / "charts"
    charts.mkdir(exist_ok=True)
    (charts / "v3_vs_v4.vl.json").write_text(plot.to_json(indent=2) + "\n")
    plot.save(str(charts / "v3_vs_v4.vl.html"))
    table = [
        "# Paired v3/v4 comparison",
        "",
        note,
        "",
        "| Approach | n | v3 F1 | v4 F1 | v3 FPR | v4 FPR | v3 accuracy | v4 accuracy |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in rows:
        table.append(
            f"| {r['approach']} | {r['paired_n']} | {r['v3_f1']:.3f} | {r['v4_f1']:.3f} | "
            f"{r['v3_false_positive_rate']:.3f} | {r['v4_false_positive_rate']:.3f} | "
            f"{r['v3_accuracy']:.3f} | {r['v4_accuracy']:.3f} |"
        )
    (v4 / "comparison.md").write_text("\n".join(table) + "\n")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--v3", type=Path, default=PROJECT_ROOT / "results/v3")
    parser.add_argument("--v4", type=Path, default=PROJECT_ROOT / "results/v4")
    args = parser.parse_args()
    print(json.dumps(write_comparison(args.v3, args.v4), indent=2))


if __name__ == "__main__":
    main()
