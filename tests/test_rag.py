"""Verify persistent Chroma and optionally the actual multilingual model."""

import os

import pytest

from core.config import Settings
from core.errors import ConfigurationError, KnowledgeBaseError
from core.rag import MultilingualEmbedder, PatternStore, read_patterns
from tests.conftest import KYC_TEXT, TinyEmbedder


def test_ingest_is_idempotent_and_retrievable_after_reopen(store, tmp_path) -> None:
    assert store.ingest(read_patterns()) == 35
    reopened = PatternStore(tmp_path / "chroma", TinyEmbedder(), "patterns_test")
    matches = reopened.retrieve(KYC_TEXT, top_k=100)
    assert len(matches) == 35
    assert any(match.category == "fake_kyc" for match in matches)
    assert {match.kind for match in matches} == {"scam", "legitimate"}
    assert matches[0].source and matches[0].advisory_refs
    assert all(-1 <= match.similarity <= 1 for match in matches)


def test_empty_store_has_actionable_error(tmp_path) -> None:
    store = PatternStore(tmp_path / "empty", TinyEmbedder(), "empty_patterns")
    with pytest.raises(KnowledgeBaseError, match="python -m core.rag ingest"):
        store.retrieve(KYC_TEXT)


def test_changed_model_does_not_reuse_incompatible_vectors(store, tmp_path) -> None:
    other = TinyEmbedder()
    other.model_name = "some-other-model"
    with pytest.raises(ConfigurationError, match="new CHROMA_COLLECTION"):
        PatternStore(tmp_path / "chroma", other, "patterns_test")


@pytest.mark.integration
@pytest.mark.skipif(os.getenv("RUN_MODEL_INTEGRATION") != "1", reason="Set RUN_MODEL_INTEGRATION=1")
def test_real_multilingual_retrieval_and_persistence(tmp_path) -> None:
    embedder = MultilingualEmbedder(Settings())
    store = PatternStore(tmp_path / "real", embedder, "real_patterns")
    assert store.ingest(read_patterns()) == 35
    reopened = PatternStore(tmp_path / "real", embedder, "real_patterns")
    for message in [
        KYC_TEXT,
        "KYC अधूरा है। खाता बंद होने से बचाने के लिए कार्ड का PIN भरें।",
        "KYC pending hai, account block hoga. OTP share karo.",
        "KYC ಇಂದು ಮುಗಿಯುತ್ತದೆ. ಖಾತೆ ಬಂದ್ ಆಗದಿರಲು ನಿಮ್ಮ OTP ಕಳುಹಿಸಿ.",
    ]:
        matches = reopened.retrieve(message, top_k=3)
        assert any(match.category == "fake_kyc" for match in matches)
