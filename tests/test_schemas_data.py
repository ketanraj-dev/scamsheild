"""Validate the corpus and reject inconsistent model classifications."""

import json
from collections import Counter

import pytest
from pydantic import ValidationError

from core.config import PROJECT_ROOT
from core.rag import read_patterns
from core.schemas import AnalyzeRequest, ModelAnalysis, ScamCategory, SeedMessage


@pytest.mark.parametrize("text", ["", "   \n\t", "x" * 8001])
def test_reject_invalid_text(text: str) -> None:
    with pytest.raises(ValidationError):
        AnalyzeRequest(text=text)


@pytest.mark.parametrize("language", ["fr", "", "kannada"])
def test_reject_unsupported_explanation_languages(language: str) -> None:
    with pytest.raises(ValidationError):
        AnalyzeRequest(text="hello", language=language)


@pytest.mark.parametrize(
    "changes",
    [
        {"risk_score": -1},
        {"risk_score": 101},
        {"risk_score": "95"},
        {"risk_score": True},
        {"verdict": "LIKELY SAFE"},
        {"category": "unknown_category"},
        {"red_flags": []},
        {"made_up_field": "unexpected"},
    ],
)
def test_reject_invalid_or_inconsistent_model_output(model_answer: dict, changes: dict) -> None:
    with pytest.raises(ValidationError):
        ModelAnalysis.model_validate(model_answer | changes)


def test_seed_corpus_counts_languages_labels_and_provenance() -> None:
    seed = PROJECT_ROOT / "data/seed"
    scams = [
        SeedMessage.model_validate_json(line)
        for line in (seed / "scam_messages.jsonl").read_text().splitlines()
    ]
    legit = [
        SeedMessage.model_validate_json(line)
        for line in (seed / "legit_messages.jsonl").read_text().splitlines()
    ]
    assert len(scams) == 60 and len(legit) == 40
    assert {m.label for m in scams} == {"scam"}
    assert {m.label for m in legit} == {"legitimate"}
    assert {m.category for m in scams} == set(ScamCategory)
    assert Counter(m.language for m in scams) == {"en": 15, "hi": 15, "hinglish": 15, "kn": 15}
    assert Counter(m.language for m in legit) == {"en": 10, "hi": 10, "hinglish": 10, "kn": 10}
    assert len({m.text for m in scams + legit}) == 100
    assert len({m.id for m in scams + legit}) == 100
    assert all(m.synthetic and m.source for m in scams + legit)


def test_pattern_provenance_and_category_coverage() -> None:
    patterns = read_patterns()
    sources = json.loads((PROJECT_ROOT / "data/seed/sources.json").read_text())
    assert len(patterns) == 35
    assert Counter(p.kind for p in patterns) == {"scam": 25, "legitimate": 10}
    assert {p.category for p in patterns} == set(ScamCategory)
    assert all(ref in sources for p in patterns for ref in p.advisory_refs)
    assert all(p.synthetic and p.source for p in patterns)


def test_reject_duplicate_pattern_ids_before_ingest(tmp_path) -> None:
    line = read_patterns()[0].model_dump_json() + "\n"
    path = tmp_path / "duplicates.jsonl"
    path.write_text(line * 2)
    with pytest.raises(ValueError, match="unique IDs"):
        read_patterns(path)
