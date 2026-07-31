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

    # --- Gemini (NanoChip v1.2 primary LLM) ---------------------------------
    gemini_api_key: str | None = Field(default=None, alias="GEMINI_API_KEY")
    gemini_model: str = Field(default="gemini-2.5-flash", alias="GEMINI_MODEL")
    gemini_pro_model: str = Field(default="gemini-2.5-pro", alias="GEMINI_PRO_MODEL")

    # --- Models (legacy + fallback) -----------------------------------------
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

    # --- PostgreSQL (signal definitions & baseline specs) -------------------
    postgres_dsn: str = Field(
        default="postgresql://localhost:5432/nanochip", alias="POSTGRES_DSN"
    )

    # --- Simulation: Icarus Verilog (NanoChip v1.2 sandbox) -----------------
    iverilog_bin: str = Field(default="iverilog", alias="IVERILOG_BIN")
    vvp_bin: str = Field(default="vvp", alias="VVP_BIN")
    sim_work_dir: Path = Field(
        default=PROJECT_ROOT / "hw" / "sim" / "work", alias="SIM_WORK_DIR"
    )

    # --- Simulation: QuestaSim (legacy, kept for existing scripts) ----------
    questa_home: Path | None = Field(default=None, alias="QUESTA_HOME")

    # --- Pipeline settings --------------------------------------------------
    max_self_correction_retries: int = Field(
        default=3, alias="MAX_SELF_CORRECTION_RETRIES"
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

