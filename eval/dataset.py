"""Strict evaluation records, isolated from training and development fixtures."""

import hashlib
import unicodedata
from pathlib import Path
from typing import Literal

from pydantic import Field

from core.config import PROJECT_ROOT
from core.schemas import Contract, ScamCategory

EVAL_PATH = PROJECT_ROOT / "data/testset/eval_set.jsonl"


class EvalCase(Contract):
    id: str
    text: str = Field(min_length=1, max_length=8000)
    sender: str | None = None
    label: Literal["scam", "legit"]
    category: ScamCategory
    language: Literal["en", "hi", "hinglish", "kn"]
    difficulty: Literal["easy", "hard"]
    synthetic: Literal[True]


def load_eval(path: Path = EVAL_PATH) -> list[EvalCase]:
    """Read labels for scoring only; callers never pass them to a model."""
    cases = [
        EvalCase.model_validate_json(line) for line in path.read_text().splitlines() if line.strip()
    ]
    if not cases or len({c.id for c in cases}) != len(cases):
        raise ValueError("Evaluation IDs must be non-empty and unique.")
    return cases


def normalize(text: str) -> str:
    """Catch trivial spacing/case/Unicode changes as exact-equivalent text."""
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def file_hash(path: Path) -> str:
    """Stable content fingerprint, independent of filenames or modification times."""
    return hashlib.sha256(path.read_bytes()).hexdigest()
