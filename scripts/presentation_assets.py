"""Generate presentation chart assets from saved repository evidence only."""

import csv
import json
import os
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "presentation/assets"

NAVY = "#12243A"
TEAL = "#0F8F88"
RED = "#C64242"
GREEN = "#23845B"
GRAY = "#8A99A8"


def csv_rows(path):
    with (ROOT / path).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def facts():
    metrics_path = (
        "results/v4/metrics.csv"
        if (ROOT / "results/v4/metrics.csv").exists()
        else "results/metrics.csv"
    )
    metrics = csv_rows(metrics_path)
    cases = [json.loads(x) for x in (ROOT / "data/testset/eval_set.jsonl").read_text().splitlines()]
    injection = csv_rows("results/injection_demo.csv")
    before = next(
        r
        for r in csv_rows("results/regression_before.csv")
        if r["id"] == "legit_kotak_debit" and r["input_type"] == "text"
    )
    after = next(
        r
        for r in csv_rows("results/regression_after.csv")
        if r["id"] == "legit_kotak_debit" and r["input_type"] == "text"
    )
    return {
        "metrics": metrics,
        "metrics_source": metrics_path,
        "eval_size": len(cases),
        "labels": dict(Counter(c["label"] for c in cases)),
        "languages": dict(Counter(c["language"] for c in cases)),
        "difficulty": dict(Counter(c["difficulty"] for c in cases)),
        "injection_n": len(injection),
        "naive_success": sum(r["naive_attack_succeeded"] == "yes" for r in injection),
        "hardened_success": sum(r["hardened_attack_succeeded"] == "yes" for r in injection),
        "before": before,
        "after": after,
        "cv": json.loads((ROOT / "results/v4/training_cv.json").read_text()),
        "audit": json.loads((ROOT / "results/v4/audit_summary.json").read_text()),
        "leakage": json.loads((ROOT / "results/v4/leakage_audit.json").read_text()),
    }


def generate_charts(data=None):
    os.environ.setdefault("MPLCONFIGDIR", str(ROOT / "presentation/.mpl-cache"))
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    data = data or facts()
    ASSETS.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update(
        {
            "font.family": "Arial",
            "font.size": 18,
            "axes.labelcolor": NAVY,
            "text.color": NAVY,
            "xtick.color": NAVY,
            "ytick.color": NAVY,
            "axes.edgecolor": GRAY,
            "axes.spines.top": False,
            "axes.spines.right": False,
        }
    )
    names = [r["approach"].replace("C-no-signals", "C−sig") for r in data["metrics"]]
    values = [float(r["f1"]) for r in data["metrics"]]
    fig, ax = plt.subplots(figsize=(7.2, 4.3), layout="constrained")
    bars = ax.bar(names, values, color=[GRAY, TEAL, TEAL, NAVY, GRAY], width=0.65)
    ax.set_ylim(0, 1.14)
    ax.set_yticks([0, 0.25, 0.5, 0.75, 1])
    ax.set_ylabel("F1 on completed outputs")
    ax.bar_label(bars, labels=[f"{v:.3f}" for v in values], padding=5, fontsize=18)
    fig.savefig(ASSETS / "full_f1.png", dpi=240, facecolor="white")
    plt.close(fig)
    c = next(r for r in data["metrics"] if r["approach"] == "C")
    n = next(r for r in data["metrics"] if r["approach"] == "C-no-signals")
    fig, ax = plt.subplots(figsize=(6, 3.4), layout="constrained")
    bars = ax.barh(
        ["Without signals", "With signals"],
        [int(n["fp"]), int(c["fp"])],
        color=[GRAY, TEAL],
        height=0.52,
    )
    ax.set_xlim(0, 14)
    ax.set_xticks([0, 4, 8, 12])
    ax.set_xlabel("False alarms among 60 legitimate messages")
    ax.bar_label(bars, padding=5, fontsize=22)
    fig.savefig(ASSETS / "ablation_false_alarms.png", dpi=240, facecolor="white")
    plt.close(fig)
    fig, ax = plt.subplots(figsize=(6, 3.4), layout="constrained")
    bars = ax.bar(
        ["Naive", "Hardened"],
        [data["naive_success"], data["hardened_success"]],
        color=[RED, TEAL],
        width=0.48,
    )
    ax.set_ylim(0, 4.5)
    ax.set_yticks([0, 1, 2, 3, 4])
    ax.set_ylabel("Successful attacks")
    ax.bar_label(
        bars,
        labels=[
            f"{data['naive_success']}/{data['injection_n']}",
            f"{data['hardened_success']}/{data['injection_n']}",
        ],
        padding=5,
        fontsize=24,
    )
    fig.savefig(ASSETS / "injection_comparison.png", dpi=240, facecolor="white")
    plt.close(fig)
    (ASSETS / "repo_facts.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    print("Saved charts from the repository metrics and demo CSVs.")


if __name__ == "__main__":
    generate_charts()
