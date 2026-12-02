"""Seed-only multilingual MiniLM + logistic regression discriminative baseline."""

import json
from pathlib import Path

import joblib
import numpy as np

from core.config import PROJECT_ROOT
from core.rag import Embedder
from core.schemas import SeedMessage, Verdict
from core.thresholds import estimator, training_cv
from eval.dataset import file_hash

MODEL_PATH = PROJECT_ROOT / "models/classifier_v2.joblib"
TRAIN_PATHS = [PROJECT_ROOT / f"data/seed/{name}_messages.jsonl" for name in ("scam", "legit")]


def training_records() -> list[SeedMessage]:
    """Fixed allowlist: no caller-supplied eval/dev paths, KB patterns, or extra records."""
    return [
        SeedMessage.model_validate_json(line)
        for path in TRAIN_PATHS
        for line in path.read_text().splitlines()
        if line.strip()
    ]


def score_verdict(probability: float, threshold: float | None = None) -> tuple[int, Verdict]:
    """Map a training-selected binary cutoff to API bands, without claiming calibration.

    Raw probability remains separate. The optional legacy path preserves v3's helper
    for old callers; trained v4 classifiers always pass the CV-selected threshold.
    """
    if threshold is None:  # Preserved v3 helper semantics for old replay callers.
        score = min(100, max(0, int(probability * 100)))
    else:
        if not 0 < threshold < 1:
            raise ValueError("Threshold must be strictly between zero and one.")
        p = min(1.0, max(0.0, probability))
        score = (
            min(29, round(29 * p / threshold))
            if p < threshold
            else min(100, 30 + int(70 * (p - threshold) / (1 - threshold)))
        )
    verdict = (
        Verdict.SCAM if score >= 70 else Verdict.SUSPICIOUS if score >= 30 else Verdict.LIKELY_SAFE
    )
    return score, verdict


class Classifier:
    """Persist a local sklearn model and a complete training provenance record."""

    def __init__(self, embedder: Embedder) -> None:
        self.embedder = embedder
        self.model = estimator()
        self.threshold = 0.5
        self.metadata: dict = {}

    def train(self) -> None:
        rows = training_records()
        x = np.asarray(self.embedder.encode([r.text for r in rows]))
        y = np.asarray([int(r.label == "scam") for r in rows])
        self.threshold, cv_report = training_cv(x, y)
        self.model.fit(x, y)
        self.metadata = {
            "embedding_model": self.embedder.model_name,
            "training_ids": [r.id for r in rows],
            "training_count": len(rows),
            "training_files": {str(p.relative_to(PROJECT_ROOT)): file_hash(p) for p in TRAIN_PATHS},
            "native_threshold": 0.5,
            "version": "classifier_v2",
            "api_binary_threshold": self.threshold,
            "training_cv": cv_report,
            "score_policy": "Below chosen threshold maps to 0..29; above maps to 30..100. "
            "Raw uncalibrated probability is separate. SUSPICIOUS is scam.",
        }

    def predict(self, text: str) -> dict:
        if not text.strip():
            raise ValueError("Enter visible text.")
        p = float(
            self.model.predict_proba(self.embedder.encode([text]))[0][
                list(self.model.classes_).index(1)
            ]
        )
        score, verdict = score_verdict(p, self.threshold)
        return {
            "verdict": verdict.value,
            "risk_score": score,
            "scam_probability": p,
            "native_binary_verdict": "scam" if p >= 0.5 else "legit",
            "binary_verdict": "legit" if verdict == Verdict.LIKELY_SAFE else "scam",
            "category": "other",
            "red_flags": [],
            "signals": [],
            "matched_patterns": [],
            "feature_evidence": "MiniLM embedding + seed-only LogisticRegression; no text spans",
            "prompt_version": "classifier_v2",
            "decision_threshold": self.threshold,
            "model": self.embedder.model_name,
        }

    def save(self, path: Path = MODEL_PATH) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"model": self.model, "metadata": self.metadata}, path)
        path.with_suffix(".json").write_text(json.dumps(self.metadata, indent=2) + "\n")

    @classmethod
    def load(cls, embedder: Embedder, path: Path = MODEL_PATH) -> "Classifier":
        # Only load this locally trained artifact; joblib is not an untrusted import format.
        stored = joblib.load(path)
        result = cls(embedder)
        result.model, result.metadata = stored["model"], stored["metadata"]
        if result.metadata.get("version") != "classifier_v2":
            raise ValueError("Classifier version changed. Retrain on seeds.")
        result.threshold = result.metadata["api_binary_threshold"]
        expected = {str(p.relative_to(PROJECT_ROOT)): file_hash(p) for p in TRAIN_PATHS}
        if result.metadata["embedding_model"] != embedder.model_name:
            raise ValueError("Classifier embedding model changed. Retrain on seeds.")
        if result.metadata["training_files"] != expected:
            raise ValueError("Classifier seed files changed. Retrain on seeds.")
        if not np.array_equal(result.model.classes_, [0, 1]):
            raise ValueError("Classifier must have exactly the two expected classes.")
        return result
