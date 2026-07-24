"""Central configuration, loaded from environment variables / a local ``.env``.

Nothing here is secret — real values live in ``.env`` (git-ignored). Copy
``.env.example`` to ``.env`` and fill it in. See that file for every key.
"""

from __future__ import annotations

from pathlib import Path
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

# Repository root: src/vlsi_verif/config.py -> parents[2] == repo root
PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Typed application settings sourced from the environment / ``.env``."""

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- LLM providers (at least one required to run the agents) ------------
    anthropic_api_key: str | None = Field(default=None, alias="ANTHROPIC_API_KEY")
    openai_api_key: str | None = Field(default=None, alias="OPENAI_API_KEY")

    # --- Models -------------------------------------------------------------
    # Planning / orchestration uses the most capable model; cheap sub-tasks
    # (routing, short extraction) can drop to a smaller one. Override in .env.
    planner_model: str = Field(default="claude-opus-4-8", alias="PLANNER_MODEL")
    fast_model: str = Field(default="claude-haiku-4-5", alias="FAST_MODEL")
    embedding_model: str = Field(
        default="text-embedding-3-small", alias="EMBEDDING_MODEL"
    )

    # --- LangSmith tracing (optional; great for debugging agent runs) -------
    langchain_tracing_v2: bool = Field(default=False, alias="LANGCHAIN_TRACING_V2")
    langchain_api_key: str | None = Field(default=None, alias="LANGCHAIN_API_KEY")
    langchain_project: str = Field(
        default="vlsi-multiagent-verification", alias="LANGCHAIN_PROJECT"
    )
    langchain_endpoint: str = Field(
        default="https://api.smith.langchain.com", alias="LANGCHAIN_ENDPOINT"
    )

    # --- Paths --------------------------------------------------------------
    specs_dir: Path = Field(default=PROJECT_ROOT / "data" / "specs", alias="SPECS_DIR")
    vector_store_dir: Path = Field(
        default=PROJECT_ROOT / "data" / "vector_store", alias="VECTOR_STORE_DIR"
    )
    knowledge_base_dir: Path = Field(
        default=PROJECT_ROOT / "data" / "knowledge_base", alias="KNOWLEDGE_BASE_DIR"
    )
    plans_dir: Path = Field(default=PROJECT_ROOT / "plans", alias="PLANS_DIR")


@lru_cache
def get_settings() -> Settings:
    """Return a cached ``Settings`` instance (read the environment once)."""
    return Settings()
