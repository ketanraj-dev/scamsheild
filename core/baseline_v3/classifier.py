"""Seed-only multilingual MiniLM + logistic regression discriminative baseline."""

import json
from pathlib import Path

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression

from core.config import PROJECT_ROOT
from core.rag import Embedder
from core.schemas import SeedMessage, Verdict
from eval.dataset import file_hash

MODEL_PATH = PROJECT_ROOT / "models/classifier.joblib"
TRAIN_PATHS = [PROJECT_ROOT / f"data/seed/{name}_messages.jsonl" for name in ("scam", "legit")]


def training_records() -> list[SeedMessage]:
    """Fixed allowlist: no caller-supplied eval/dev paths, KB patterns, or extra records."""
    return [
        SeedMessage.model_validate_json(line)
        for path in TRAIN_PATHS
        for line in path.read_text().splitlines()
        if line.strip()
    ]


def score_verdict(probability: float) -> tuple[int, Verdict]:
    """Use API risk bands; probability is separately exposed, with native 0.5 label.

    Binary evaluation counts SUSPICIOUS as scam, so its effective probability
    threshold is 0.30 (before rounding). This policy is fixed before any evaluation.
    """
    score = min(100, max(0, int(probability * 100)))
    verdict = (
        Verdict.SCAM if score >= 70 else Verdict.SUSPICIOUS if score >= 30 else Verdict.LIKELY_SAFE
    )
    return score, verdict


class Classifier:
    """Persist a local sklearn model and a complete training provenance record."""

    def __init__(self, embedder: Embedder) -> None:
        self.embedder = embedder
        self.model = LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42)
        self.metadata: dict = {}

    def train(self) -> None:
        rows = training_records()
        self.model.fit(
            self.embedder.encode([r.text for r in rows]), [int(r.label == "scam") for r in rows]
        )
        self.metadata = {
            "embedding_model": self.embedder.model_name,
            "training_ids": [r.id for r in rows],
            "training_count": len(rows),
            "training_files": {str(p.relative_to(PROJECT_ROOT)): file_hash(p) for p in TRAIN_PATHS},
            "native_threshold": 0.5,
            "api_binary_threshold": 0.30,
            "score_policy": "floor(100*p), API bands 30/70; SUSPICIOUS is scam",
        }

    def predict(self, text: str) -> dict:
        if not text.strip():
            raise ValueError("Enter visible text.")
        p = float(
            self.model.predict_proba(self.embedder.encode([text]))[0][
                list(self.model.classes_).index(1)
            ]
        )
        score, verdict = score_verdict(p)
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
            "prompt_version": "classifier_v1",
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
        expected = {str(p.relative_to(PROJECT_ROOT)): file_hash(p) for p in TRAIN_PATHS}
        if result.metadata["embedding_model"] != embedder.model_name:
            raise ValueError("Classifier embedding model changed. Retrain on seeds.")
        if result.metadata["training_files"] != expected:
            raise ValueError("Classifier seed files changed. Retrain on seeds.")
        if not np.array_equal(result.model.classes_, [0, 1]):
            raise ValueError("Classifier must have exactly the two expected classes.")
        return result
