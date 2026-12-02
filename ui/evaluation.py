"""Read-only evaluation viewer: no providers, embeddings, fitting or API requests."""

import json
from pathlib import Path

import pandas as pd
import streamlit as st

from core.config import PROJECT_ROOT


def show_evaluation(output: Path = PROJECT_ROOT / "results/v4") -> None:
    path = output / "evaluation.json"
    if not path.exists():
        st.info("No evaluation results yet. Run the evaluation CLI's 10-message pilot first.")
        return
    try:
        report = json.loads(path.read_text())
        predictions = pd.read_csv(output / "predictions.csv", keep_default_na=False)
    except (OSError, ValueError, KeyError):
        st.error("Evaluation files are incomplete. Finish or re-run the evaluation CLI.")
        return
    manifest = report["manifest"]
    if "run_id" not in predictions or set(predictions["run_id"]) != {manifest["run_id"]}:
        st.info("A new evaluation is still running. Reload when its reports are complete.")
        return
    st.subheader("Evaluation results from disk")
    st.caption(
        f"{'Pilot' if manifest['pilot'] else 'Full evaluation'} · "
        f"{manifest['n']}/{manifest['total_cases']} synthetic messages · "
        f"{manifest['provider']} · {manifest['run_id']}"
    )
    if manifest["pilot"]:
        st.warning("This is a small pilot, not the final 150-message quality estimate.")
    columns = [
        "approach",
        "approach_name",
        "n",
        "completed",
        "errors",
        "precision",
        "recall",
        "f1",
        "false_positive_rate",
        "accuracy",
        "average_latency_seconds",
        "estimated_cost_usd",
        "run_cost_usd",
        "hard_f1",
    ]
    st.dataframe(pd.DataFrame(report["metrics"])[columns], hide_index=True)
    st.caption(
        "SUSPICIOUS counts as scam. Accuracy counts errors as incorrect; other binary "
        "rates use completed predictions. Empty denominators are undefined. "
        "Estimated inference cost includes guard calls and retries; cache hits cost $0 "
        "in this run. Unknown billing is separately flagged in metrics.csv."
    )
    st.caption(manifest.get("scope_note", ""))
    st.write(report["matrix_note"])
    if (output / "comparison.csv").exists():
        with st.expander("v3 / v4 comparison on the same saved pilot cases"):
            st.caption(
                "V4 was motivated by pilot errors; these results may be slightly optimistic. "
                "The saved v3 baseline has 10 cases, so this comparison uses those same IDs."
            )
            st.dataframe(pd.read_csv(output / "comparison.csv"), hide_index=True)
    for chart in sorted((output / "charts").glob("*.vl.json")):
        st.vega_lite_chart(json.loads(chart.read_text()), use_container_width=True)
    with st.expander("Per-language, per-category and hard/easy metrics"):
        slices = pd.DataFrame(report["slices"])
        st.dataframe(
            slices.drop(columns=["confusion_matrix_3class"], errors="ignore"), hide_index=True
        )
    st.subheader("Inspect prediction errors")
    approaches = st.multiselect(
        "Approaches",
        list(predictions["approach"].unique()),
        default=list(predictions["approach"].unique()),
    )
    languages = st.multiselect(
        "Input languages",
        sorted(predictions["language"].unique()),
        default=sorted(predictions["language"].unique()),
    )
    difficulty = st.selectbox("Difficulty", ["All", "easy", "hard"])
    wrong_only = st.checkbox("Wrong predictions and failed requests only", value=True)
    search = st.text_input("Find text", key="evaluation_search")
    filtered = predictions[
        predictions["approach"].isin(approaches) & predictions["language"].isin(languages)
    ]
    if difficulty != "All":
        filtered = filtered[filtered["difficulty"] == difficulty]
    if wrong_only:
        filtered = filtered[filtered["predicted_label"] != filtered["label"]]
    if search:
        filtered = filtered[filtered["text"].str.contains(search, case=False, regex=False)]
    visible = [
        "id",
        "text",
        "sender",
        "label",
        "predicted_label",
        "verdict",
        "risk_score",
        "scam_probability",
        "decision_threshold",
        "native_binary_verdict",
        "feature_evidence",
        "predicted_category",
        "approach",
        "language",
        "difficulty",
        "red_flags",
        "trust_signals_used",
        "retrieved_patterns",
        "evidence_adjustments",
        "guard_overrides",
        "quote_repairs",
        "error",
    ]
    st.dataframe(filtered[[c for c in visible if c in filtered]], hide_index=True)
    st.download_button(
        "Download all predictions",
        (output / "predictions.csv").read_bytes(),
        "predictions.csv",
        "text/csv",
    )
