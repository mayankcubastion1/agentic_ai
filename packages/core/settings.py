"""Application settings — cloud LLM hosts are never allowed."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]

# Explicit deny-list for public cloud LLM endpoints (RFP Part 6).
BLOCKED_LLM_HOST_FRAGMENTS = (
    "openai.com",
    "api.openai.com",
    "anthropic.com",
    "googleapis.com",
    "generativelanguage.googleapis.com",
    "api.groq.com",
    "api.together.xyz",
    "azure.com",
    "cohere.com",
    "fireworks.ai",
    "replicate.com",
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SSC_", env_file=".env", extra="ignore")

    database_url: str = ""  # set postgresql+psycopg://... in docker; else SQLite file
    sqlite_path: Path = ROOT / "data" / "ssc_genai.db"
    redis_url: str | None = None
    qdrant_url: str | None = None

    generator_backend: str = "deterministic"  # deterministic | openai_compatible
    vllm_base_url: str = "http://127.0.0.1:8000/v1"
    vllm_model: str = "Qwen/Qwen3-8B"
    vllm_api_key: str = "not-needed"

    index_path: Path = ROOT / "data" / "index"
    sample_docs_path: Path = ROOT / "data" / "sample_docs"
    fixtures_path: Path = ROOT / "data" / "fixtures"
    config_dir: Path = ROOT / "config"

    index_alias: str = "ssc-public-current"
    index_name: str = "ssc-public-embed-v1-chunk-v1"
    embedding_model_version: str = "hash-embed-v1"
    top_k: int = 8
    max_gap_hops: int = 1
    degrade_skip_gap_retrieval: bool = False
    allow_cloud_llm: bool = False  # RFP invariant — must stay False

    @field_validator("vllm_base_url")
    @classmethod
    def reject_cloud_llm(cls, v: str) -> str:
        lowered = v.lower()
        for frag in BLOCKED_LLM_HOST_FRAGMENTS:
            if frag in lowered:
                raise ValueError(f"Cloud LLM host blocked by RFP Part 6: {frag}")
        return v

    @property
    def sqlalchemy_url(self) -> str:
        # Prefer SQLite for zero-deps local demo; docker-compose sets postgres via env.
        if self.database_url and self.database_url.startswith("postgresql"):
            return self.database_url
        return f"sqlite:///{self.sqlite_path}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
