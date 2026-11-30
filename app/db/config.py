from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_MODELS = {"groq": "openai/gpt-oss-120b", "anthropic": "claude-opus-5-5"}


class Settings(BaseSettings):
    """Read from the environment or `.env` (never committed)."""

    # env_ignore_empty: Docker Compose passes unset keys as "", which must count as "not set".
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    database_url: str  # Neon pooled endpoint, libpq form: postgresql://...?sslmode=require
    database_pool_size: int = 5
    hospital_name: str = "Main hospital"
    hospital_timezone: str = "Asia/Kolkata"
    sources_root: Path | None = None  # folder with the source PDFs, for quote checks

    # Voice agent. `agent_effort` is the reasoning-effort dial: lower is faster on live calls.
    llm_provider: Literal["groq", "anthropic"] = "groq"
    groq_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    # Speech: Gnani Vachana speech-to-text and text-to-speech
    gnani_api_key: SecretStr | None = None
    gnani_tts_model: str = "timbre-v2.5"
    gnani_voice_hi: str = "Nalini"  # female voice: the Hindi prompt has the agent speak as a woman
    gnani_voice_en: str = "Kaveri"
    agent_model: str | None = None  # default depends on the provider, see `model_name`
    agent_effort: Literal["low", "medium", "high"] = "medium"  # low skipped plan rules in live tests
    agent_temperature: float = 0.3  # low: consistent, rule-following answers
    summary_effort: Literal["low", "medium", "high"] = "low"
    min_stt_confidence: float = 0.45  # below this, ask the caller to repeat instead of guessing
    emergency_number: str = "108"  # said when the system itself can't help (India: 108 ambulance)
    voice_api_token: SecretStr | None = None  # if set, the speech layer must send it as X-Voice-Token
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    @property
    def llm_key_set(self) -> bool:
        return (self.groq_api_key if self.llm_provider == "groq" else self.anthropic_api_key) is not None

    @property
    def model_name(self) -> str:
        return self.agent_model or DEFAULT_MODELS[self.llm_provider]

    @property
    def async_url(self) -> str:
        """SQLAlchemy URL for the async psycopg 3 driver (keeps sslmode / channel_binding)."""
        return self.database_url.replace("postgresql://", "postgresql+psycopg://", 1)

    @property
    def direct_async_url(self) -> str:
        """Neon's direct (non-pooled) endpoint. Migrations use it, as Neon recommends for schema changes."""
        return self.async_url.replace("-pooler.", ".", 1)


@lru_cache
def get_settings() -> Settings:
    return Settings()
