"""Content-addressed, atomic disk cache; only successful public predictions are stored."""

import hashlib
import json
import os
import tempfile
from pathlib import Path


def digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def cache_key(
    *, approach: str, prompt_version: str, text: str, sender: str | None, context: dict
) -> str:
    """Separate text, metadata, approach, prompt, code, corpus, provider and models."""
    return digest(
        {
            "cache_schema": 1,
            "approach": approach,
            "prompt_version": prompt_version,
            "text_hash": digest(text),
            "sender": sender,
            "context": context,
        }
    )


class PredictionCache:
    def __init__(self, path: Path) -> None:
        self.path = path

    def get(self, key: str) -> dict | None:
        path = self.path / f"{key}.json"
        try:
            record = json.loads(path.read_text())
            if record["key"] != key or record["prediction"].get("error"):
                return None
            return record["prediction"]
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def put(self, key: str, prediction: dict) -> None:
        if prediction.get("error"):
            return
        self.path.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(dir=self.path, suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as handle:
                json.dump({"key": key, "prediction": prediction}, handle, ensure_ascii=False)
            os.replace(temporary, self.path / f"{key}.json")
        finally:
            Path(temporary).unlink(missing_ok=True)
