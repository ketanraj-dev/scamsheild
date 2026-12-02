"""Explicit binary scoring and a three-verdict matrix, with failures kept visible."""

from statistics import mean

VERDICTS = ["LIKELY SAFE", "SUSPICIOUS", "SCAM"]
APPROACH_NAMES = {
    "A": "A · MiniLM + LogisticRegression",
    "B0": "B0 · strict zero-shot (no RAG/signals/guard)",
    "B": "B · detector_v4 few-shot (no RAG/signals/guard)",
    "C": "C · detector_v4 full pipeline",
    "C-no-signals": "C-no-signals · detector_v4 ablation",
}


def divide(top: int | float, bottom: int) -> float | None:
    return top / bottom if bottom else None


def compute(rows: list[dict]) -> dict:
    """Errors count against accuracy, never become safe predictions or disappear."""
    done = [r for r in rows if not r.get("error") and r.get("verdict") in VERDICTS]
    counts = {"tp": 0, "fp": 0, "tn": 0, "fn": 0}
    matrix = [[0] * 3 for _ in range(3)]
    for row in done:
        truth, predicted = row["label"] == "scam", row["verdict"] != "LIKELY SAFE"
        counts["tp" if truth and predicted else "fp" if predicted else "fn" if truth else "tn"] += 1
        matrix[2 if truth else 0][VERDICTS.index(row["verdict"])] += 1
    tp, fp, tn, fn = (counts[k] for k in ("tp", "fp", "tn", "fn"))
    unknown_cost = sum(r.get("cost_unknown", False) for r in rows)
    return {
        "n": len(rows),
        "completed": len(done),
        "errors": len(rows) - len(done),
        "coverage": divide(len(done), len(rows)),
        **counts,
        "precision": divide(tp, tp + fp),
        "recall": divide(tp, tp + fn),
        "f1": divide(2 * tp, 2 * tp + fp + fn),
        "false_positive_rate": divide(fp, fp + tn),
        "accuracy": divide(tp + tn, len(rows)),
        "completed_accuracy": divide(tp + tn, len(done)),
        "average_latency_seconds": mean(r["latency_seconds"] for r in rows) if rows else None,
        "average_run_latency_seconds": mean(r["run_latency_seconds"] for r in rows)
        if rows
        else None,
        "estimated_cost_usd": sum(r.get("estimated_cost_usd") or 0 for r in rows),
        "run_cost_usd": sum(r.get("run_cost_usd") or 0 for r in rows),
        "cost_unknown_cases": unknown_cost,
        "cache_hits": sum(r.get("cached", False) for r in rows),
        "confusion_matrix_3class": matrix,
    }


def summarize(rows: list[dict], approaches: list[str]) -> tuple[list[dict], list[dict]]:
    overall, details = [], []
    for approach in approaches:
        group = [r for r in rows if r["approach"] == approach]
        base = {"approach": approach, "approach_name": APPROACH_NAMES[approach]}
        summary = base | compute(group)
        hard = compute([r for r in group if r["difficulty"] == "hard"])
        summary.update(
            {
                "hard_" + k: hard[k]
                for k in (
                    "n",
                    "completed",
                    "errors",
                    "precision",
                    "recall",
                    "f1",
                    "false_positive_rate",
                    "accuracy",
                )
            }
        )
        summary["per_language_f1"] = {}
        summary["per_category_recall"] = {}
        for field in ("language", "category", "difficulty"):
            for value in sorted({r[field] for r in group}):
                subset = [r for r in group if r[field] == value]
                if field == "category":
                    subset = [r for r in subset if r["label"] == "scam"]
                    if not subset:
                        continue
                measured = compute(subset)
                details.append(base | {"slice": field, "value": value} | measured)
                if field == "language":
                    summary["per_language_f1"][value] = measured["f1"]
                if field == "category":
                    summary["per_category_recall"][value] = measured["recall"]
        overall.append(summary)
    return overall, details


def ablation(rows: list[dict]) -> dict:
    """Paired cases only; full-minus-without signals, no extrapolated causal claim."""
    full = {r["id"]: r for r in rows if r["approach"] == "C" and not r.get("error")}
    without = {r["id"]: r for r in rows if r["approach"] == "C-no-signals" and not r.get("error")}
    shared = sorted(full.keys() & without.keys())
    a, b = compute([full[k] for k in shared]), compute([without[k] for k in shared])
    return {
        "paired_n": len(shared),
        "excluded_unpaired": len(full.keys() | without.keys()) - len(shared),
        "full_minus_no_signals": {
            key: a[key] - b[key] if a[key] is not None and b[key] is not None else None
            for key in ("f1", "false_positive_rate", "accuracy", "recall")
        },
    }
