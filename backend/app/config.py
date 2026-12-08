from pathlib import Path
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BASE_DIR.parent
ENV_FILES = [PROJECT_ROOT / ".env", BASE_DIR / ".env"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=[str(p) for p in ENV_FILES],
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Academic Workbench Assistant"
    groq_api_key: str = ""
    groq_fast_model: str = "openai/gpt-oss-20b"
    groq_reasoning_model: str = "openai/gpt-oss-120b"
    groq_vision_model: str = ""

    openrouter_api_key: str = ""
    openrouter_model: str = "google/gemma-4-31b-it:free"
    openrouter_vision_model: str = "google/gemma-4-31b-it:free"

    sarvam_api_key: str = ""
    tavily_api_key: str = ""

    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/api/integrations/google/callback"

    database_path: str = str(BASE_DIR / "data" / "assistant.db")
    upload_dir: str = str(BASE_DIR / "data" / "uploads")
    allowed_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    rate_limit_per_minute: int = 40

    @field_validator(
        "groq_api_key",
        "openrouter_api_key",
        "sarvam_api_key",
        "tavily_api_key",
        mode="before",
    )
    @classmethod
    def strip_key(cls, value: str) -> str:
        return value.strip().strip('"').strip("'") if isinstance(value, str) else ""

    @property
    def origins_list(self) -> list[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]


_cached_settings: Settings | None = None
_cached_mtimes: tuple[float, ...] | None = None


def _current_mtimes() -> tuple[float, ...]:
    return tuple(p.stat().st_mtime if p.exists() else 0.0 for p in ENV_FILES)


def get_settings() -> Settings:
    global _cached_settings, _cached_mtimes
    mtimes = _current_mtimes()
    if _cached_settings is None or _cached_mtimes != mtimes:
        _cached_settings = Settings()
        _cached_mtimes = mtimes
        Path(_cached_settings.database_path).parent.mkdir(parents=True, exist_ok=True)
        Path(_cached_settings.upload_dir).mkdir(parents=True, exist_ok=True)
    return _cached_settings
