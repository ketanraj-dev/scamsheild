"""Local multilingual embeddings and persistent Chroma retrieval of known patterns."""

import argparse
import json
import math
from pathlib import Path
from typing import Protocol

from core.config import PROJECT_ROOT, Settings
from core.errors import ConfigurationError, KnowledgeBaseError
from core.schemas import PatternDocument, PatternMatch

SEED_PATTERNS = PROJECT_ROOT / "data/seed/scam_patterns.jsonl"
LEGIT_PATTERNS = PROJECT_ROOT / "data/seed/legit_patterns.jsonl"


class Embedder(Protocol):
    """Narrow interface keeps model downloads out of ordinary unit tests."""

    model_name: str

    def encode(self, texts: list[str]) -> list[list[float]]:
        """Return one dense, normalised vector per text."""
        ...


class MultilingualEmbedder:
    """Use the requested Sentence Transformers model locally, with an offline toggle."""

    def __init__(self, settings: Settings) -> None:
        """Load cached weights or download once, without sending text to a remote API."""
        from sentence_transformers import SentenceTransformer

        self.model_name = settings.embedding_model
        try:
            self.model = SentenceTransformer(
                self.model_name,
                cache_folder=str(settings.resolve_path(settings.embedding_cache_dir)),
                local_files_only=settings.embedding_local_only,
                device="cpu",
            )
        except (OSError, RuntimeError) as exc:
            raise KnowledgeBaseError(
                "Cannot load the embedding model. Check the first download, "
                "EMBEDDING_CACHE_DIR and EMBEDDING_LOCAL_ONLY."
            ) from exc

    def encode(self, texts: list[str]) -> list[list[float]]:
        """Normalisation makes the cosine similarity interpretation explicit."""
        return self.model.encode(
            texts,
            normalize_embeddings=True,
            show_progress_bar=False,
        ).tolist()


def read_patterns(path: Path | None = None) -> list[PatternDocument]:
    """Validate every input and reject duplicate IDs before changing the index."""
    patterns = [
        PatternDocument.model_validate_json(line)
        for source in ([path] if path is not None else [SEED_PATTERNS, LEGIT_PATTERNS])
        for line in source.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not patterns or len({p.id for p in patterns}) != len(patterns):
        raise ValueError("Pattern file must be non-empty and have unique IDs.")
    return patterns


class PatternStore:
    """Upsert reference patterns and expose source-backed nearest-neighbour evidence."""

    def __init__(self, path: Path, embedder: Embedder, collection_name: str) -> None:
        """Keep embedding identity with the index to reject incompatible model changes."""
        import chromadb
        from chromadb.config import Settings as ChromaSettings

        self.embedder = embedder
        self.client = chromadb.PersistentClient(
            path=str(path),
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        self.collection = self.client.get_or_create_collection(
            name=collection_name,
            embedding_function=None,
            metadata={
                "hnsw:space": "cosine",
                "embedding_model": embedder.model_name,
                "document_schema": "v1",
            },
        )
        metadata = self.collection.metadata or {}
        if metadata.get("embedding_model") != embedder.model_name:
            raise ConfigurationError("Embedding model changed. Use a new CHROMA_COLLECTION.")

    def ingest(self, patterns: list[PatternDocument]) -> int:
        """Idempotent upsert; re-running does not duplicate known pattern IDs."""
        if not patterns or len({p.id for p in patterns}) != len(patterns):
            raise ValueError("Supply a non-empty list of uniquely identified patterns.")
        documents = [pattern.search_text() for pattern in patterns]
        self.collection.upsert(
            ids=[p.id for p in patterns],
            documents=documents,
            embeddings=self.embedder.encode(documents),
            metadatas=[
                {"pattern_json": p.model_dump_json(), "category": p.category.value, "kind": p.kind}
                for p in patterns
            ],
        )
        return self.collection.count()

    def retrieve(self, text: str, top_k: int = 3) -> list[PatternMatch]:
        """Return real stored patterns; never fabricate evidence in the language model."""
        count = self.collection.count()
        if not count:
            raise KnowledgeBaseError("Knowledge base is empty. Run: python -m core.rag ingest")
        if not text.strip() or top_k < 1:
            raise ValueError("Retrieval requires text and a positive top_k.")
        query = self.embedder.encode([text])
        if top_k >= count:
            # Asking for the whole small KB should return all records, not an approximate
            # HNSW subset (ties/duplicate test vectors can otherwise omit a record).
            records = self.collection.get(include=["metadatas", "embeddings"])
            qnorm = math.sqrt(sum(v * v for v in query[0]))
            distances = []
            for vector in records["embeddings"]:
                norm = math.sqrt(sum(v * v for v in vector))
                cosine = (
                    sum(a * b for a, b in zip(query[0], vector, strict=True)) / (qnorm * norm)
                    if qnorm and norm
                    else 0.0
                )
                distances.append(1.0 - cosine)
            result = {"metadatas": [records["metadatas"]], "distances": [distances]}
        else:
            result = self.collection.query(
                query_embeddings=query,
                n_results=min(top_k, count),
                include=["metadatas", "distances"],
            )
        matches = self._matches(result)
        # Always include counter-evidence when both kinds exist. Cosine scores remain
        # the original scores; the label is never a claim about the submitted message.
        for kind in ("legitimate", "scam"):
            if not any(match.kind == kind for match in matches):
                extra = self.collection.query(
                    query_embeddings=query,
                    n_results=1,
                    where={"kind": kind},
                    include=["metadatas", "distances"],
                )
                candidates = self._matches(extra)
                if candidates:
                    if len(matches) >= max(2, top_k):
                        matches.pop(min(range(len(matches)), key=lambda i: matches[i].similarity))
                    matches.extend(candidates)
        return sorted(matches, key=lambda match: -match.similarity)

    @staticmethod
    def _matches(result: dict) -> list[PatternMatch]:
        """Deserialize stored documents, preserving old scam-only records' default kind."""
        matches = []
        for metadata, distance in zip(result["metadatas"][0], result["distances"][0], strict=True):
            pattern = PatternDocument.model_validate_json(metadata["pattern_json"])
            fields = pattern.model_dump(exclude={"synthetic"})
            matches.append(PatternMatch(**fields, similarity=max(-1.0, min(1.0, 1.0 - distance))))
        return matches


def build_store(settings: Settings) -> PatternStore:
    """Wire real embeddings and persistent Chroma for both CLI and API."""
    return PatternStore(
        settings.resolve_path(settings.chroma_path),
        MultilingualEmbedder(settings),
        settings.chroma_collection,
    )


def main() -> None:
    """Ingest the seed KB or inspect retrieval without needing any LLM credentials."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["ingest", "query"])
    parser.add_argument("--text", help="Message to retrieve patterns for (query only).")
    args = parser.parse_args()
    if args.command == "query" and not args.text:
        parser.error("query requires --text")
    store = build_store(Settings())
    if args.command == "ingest":
        print(f"Indexed {store.ingest(read_patterns())} patterns in persistent Chroma.")
    else:
        print(
            json.dumps(
                [m.model_dump(mode="json") for m in store.retrieve(args.text)],
                ensure_ascii=False,
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
