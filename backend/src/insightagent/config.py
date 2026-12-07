"""Central settings, read from environment variables (or a local .env file).

Nothing secret is ever hard-coded here: API keys come only from the environment.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Repo root = .../DataAgent_project (this file lives in backend/src/insightagent/)
REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- LLM ---
    llm_provider: str = "gemini"  # "gemini" | "claude"
    llm_model: str = ""  # empty = provider default
    llm_fallback_model: str = ""  # gemini: backup model if the main one is overloaded (empty = built-in default)
    gemini_api_key: str = ""
    anthropic_api_key: str = ""
    llm_max_retries: int = 4
    llm_cache: bool = False  # cache LLM responses on disk (used by evaluation runs)

    # --- Agent budget (hard limits) ---
    max_llm_calls: int = 8
    max_queries: int = 20
    max_run_seconds: int = 180

    # --- Query guardrails ---
    query_timeout_seconds: float = 10.0
    query_max_rows: int = 500  # rows returned to the agent / UI per query
    duckdb_memory_limit: str = "256MB"

    # --- Public demo protection (keeps the free AI quota safe) ---
    live_runs_enabled: bool = True
    max_concurrent_runs: int = 1
    max_runs_per_ip_per_day: int = 3
    max_runs_per_day: int = 6

    # --- Web ---
    cors_origins: str = "http://localhost:3000"
    max_upload_mb: int = 10
    data_dir: Path = REPO_ROOT / "data"
    samples_dir: Path = REPO_ROOT / "samples"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
