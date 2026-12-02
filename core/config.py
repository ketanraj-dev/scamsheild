"""Environment settings; resolve paths relative to the project, not the shell."""

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    """Runtime configuration loaded without exposing credentials in representations."""

    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", extra="ignore")

    llm_provider: Literal["openai", "gemini"] = "openai"
    openai_api_key: SecretStr = SecretStr("")
    openai_model: str = "gpt-4o-mini"
    openai_guard_model: str = "gpt-5-nano"
    openai_vision_model: str | None = None
    gemini_api_key: SecretStr = SecretStr("")
    gemini_model: str = "gemini-2.5-flash"
    gemini_guard_model: str = "gemini-2.5-flash-lite"
    gemini_vision_model: str | None = None
    llm_timeout_seconds: float = Field(default=45, gt=0, le=180)
    llm_max_attempts: int = Field(default=3, ge=1, le=5)
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    embedding_local_only: bool = False
    embedding_cache_dir: Path = Path(".cache/models")
    chroma_path: Path = Path("data/chroma")
    chroma_collection: str = "scam_patterns_v1"
    rag_top_k: int = Field(default=3, ge=1, le=10)
    backend_url: str = "http://127.0.0.1:8000"

    def resolve_path(self, path: Path) -> Path:
        """Anchor relative data/cache paths at the project root."""
        return path if path.is_absolute() else PROJECT_ROOT / path
