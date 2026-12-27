from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_ROOT = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_ROOT.parent
ModelStage = Literal["planning", "basic", "advanced", "verification"]
ModelProvider = Literal["primary", "anthropic", "gemini"]
ProviderOrder = Annotated[list[ModelProvider], Field(min_length=1, max_length=3)]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(PROJECT_ROOT / ".env", BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "WMD-agent"
    environment: str = "development"
    api_prefix: str = "/api"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    openai_api_key: str | None = None
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str | None = None
    llm_api: Literal["auto", "responses", "chat_completions"] = "auto"
    llm_fast_model: str = "gpt-6.2-sol"
    llm_advanced_model: str = "gpt-6.3-astra"
    llm_utility_model: str = "gpt-6-luna"
    llm_timeout_seconds: float = Field(default=60, ge=3, le=180)
    llm_compatible_api_key: SecretStr | None = None
    llm_stage_routes: dict[ModelStage, ProviderOrder] = Field(default_factory=dict)
    llm_medical_providers: set[ModelProvider] = Field(default_factory=lambda: {"primary"})
    llm_evidence_max_chars: int = Field(default=12000, ge=2000, le=30000)
    anthropic_api_key: SecretStr | None = None
    anthropic_model: str = "claude-opus-5-6"
    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-4-neon"
    agent_state_db: Path = BACKEND_ROOT / "data" / "agent-state.sqlite3"
    rag_embedding_enabled: bool = True
    rag_embedding_model: str = "text-embedding-3-large"
    rag_embedding_base_url: str | None = None
    rag_embedding_api_key: str | None = None
    rag_embedding_dimensions: int = Field(default=1024, ge=256, le=3072)
    rag_model_timeout_seconds: float = Field(default=10.0, ge=1, le=60)
    cohere_api_key: str | None = None
    rag_cross_encoder_model: str = "rerank-v5.0-pro"
    google_search_api_key: str | None = None
    google_search_cx: str | None = None
    serpapi_api_key: str | None = None
    brave_search_api_key: str | None = None
    tavily_api_key: str | None = None
    exa_api_key: str | None = None
    search_provider: str = "auto"

    ncbi_email: str | None = None
    ncbi_api_key: str | None = None

    database_url: str = "postgresql://postgres:postgres@localhost:5432/wmd_agent"
    qdrant_url: str = "http://localhost:6333"
    redis_url: str = "redis://localhost:6379/0"
    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = "minio"
    minio_secret_key: str = "minio123"

    rag_default_top_k: int = Field(default=20, ge=1, le=100)
    rag_rerank_top_k: int = Field(default=8, ge=1, le=50)
    rag_confidence_threshold: float = Field(default=0.70, ge=0, le=1)

    request_timeout_seconds: float = Field(default=15.0, ge=3, le=60)
    demo_mode: bool = False

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
