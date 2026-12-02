"""Training-only threshold selection and nested stratified cross-validation."""

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.model_selection import StratifiedKFold, cross_val_predict


def estimator() -> LogisticRegression:
    return LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42)


def metrics(y: np.ndarray, pred: np.ndarray) -> dict:
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    return {
        "precision": float(precision_score(y, pred, zero_division=0)),
        "recall": float(recall_score(y, pred, zero_division=0)),
        "f1": float(f1_score(y, pred, zero_division=0)),
        "false_positive_rate": float(fp / (fp + tn)),
        "accuracy": float(accuracy_score(y, pred)),
        "balanced_accuracy": float(balanced_accuracy_score(y, pred)),
        "tn": int(tn),
        "fp": int(fp),
        "fn": int(fn),
        "tp": int(tp),
        "predicted_legit": int(sum(pred == 0)),
        "predicted_scam": int(sum(pred == 1)),
    }


def select_threshold(y: np.ndarray, probabilities: np.ndarray) -> float:
    """Maximize balanced accuracy on TRAINING out-of-fold predictions only.

    Fixed grid plus midpoints; tie-break by F1 then distance to .5. Reject collapsed
    predictions during selection. This policy is fixed before the v4 evaluation.
    """
    distinct = np.unique(probabilities)
    if len(distinct) < 2:
        raise ValueError("Training OOF probabilities collapsed; inspect the representation.")
    candidates = np.unique(
        np.concatenate([np.arange(0.05, 0.951, 0.01), (distinct[:-1] + distinct[1:]) / 2])
    )
    eligible = [
        float(t) for t in candidates if 0 < t < 1 and len(np.unique(probabilities >= t)) == 2
    ]

    def objective(t):
        pred = probabilities >= t
        return (balanced_accuracy_score(y, pred), f1_score(y, pred, zero_division=0), -abs(t - 0.5))

    return max(eligible, key=objective)


def training_cv(x: np.ndarray, y: np.ndarray) -> tuple[float, dict]:
    """Outer test folds never participate in their inner threshold selection."""
    outer = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    nested_predictions = np.empty(len(y), dtype=int)
    folds = []
    for fold, (train, test) in enumerate(outer.split(x, y), 1):
        inner = StratifiedKFold(n_splits=4, shuffle=True, random_state=100 + fold)
        probabilities = cross_val_predict(
            estimator(), x[train], y[train], cv=inner, method="predict_proba"
        )[:, 1]
        threshold = select_threshold(y[train], probabilities)
        fitted = estimator().fit(x[train], y[train])
        pred = (fitted.predict_proba(x[test])[:, 1] >= threshold).astype(int)
        nested_predictions[test] = pred
        folds.append(
            {
                "fold": fold,
                "train_indices": train.tolist(),
                "test_indices": test.tolist(),
                "threshold": threshold,
                **metrics(y[test], pred),
            }
        )
    oof = cross_val_predict(estimator(), x, y, cv=outer, method="predict_proba")[:, 1]
    selected = select_threshold(y, oof)
    return selected, {
        "method": "5 outer stratified folds; 4 inner folds select each fold threshold",
        "selection_objective": "balanced_accuracy; F1 then proximity to .5 break ties",
        "class_balance": {"scam": int(sum(y)), "legit": int(sum(y == 0))},
        "selected_threshold": selected,
        "nested_cv_metrics": metrics(y, nested_predictions),
        "outer_folds": folds,
        "final_oof_selection_metrics": metrics(y, (oof >= selected).astype(int)),
        "note": "Nested CV metrics assess the training-only procedure. Final OOF "
        "selection metrics are threshold-selection diagnostics, not an "
        "independent estimate. Final model is refit on all seed messages.",
        "oof_probabilities": oof.tolist(),
        "nested_predictions": nested_predictions.tolist(),
    }
