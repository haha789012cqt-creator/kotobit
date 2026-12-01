from functools import cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(PROJECT_DIR / ".env", ".env"), env_file_encoding="utf-8", extra="ignore",
    )

    APP_ENV: str = "development"
    DATA_DIR: Path = PROJECT_DIR / "data"
    MEDIA_MIN_FREE_BYTES: int = Field(default=2 * 1024**3, ge=0)
    PORT: int = Field(default=8000, ge=1, le=65535)
    ADMIN_PHONE: str = ""
    ADMIN_PASSWORD: SecretStr = SecretStr("")
    ADMIN_DISPLAY_NAME: str = "管理员"
    SESSION_TTL_DAYS: int = Field(default=30, ge=1, le=365)
    COOKIE_SECURE: bool = False
    LLM_BASE_URL: str = "https://agent.abeamcn.com:9443/v1"
    LLM_API_KEY: SecretStr = SecretStr("")
    LLM_TEXT_MODEL: str = "deepseek-v4-flash"
    LLM_VISION_MODEL: str = "deepseek-v4-flash-vision-exp"
    LLM_TIMEOUT_SECONDS: float = Field(default=120, gt=0)
    TTS_VOICE_EN: str = "en-US-AriaNeural"
    TTS_VOICE_JA: str = "ja-JP-NanamiNeural"

    @field_validator("DATA_DIR")
    @classmethod
    def resolve_data_dir(cls, path: Path) -> Path:
        return path.expanduser().resolve()

    @property
    def db_path(self) -> Path:
        self.DATA_DIR.mkdir(parents=True, exist_ok=True)
        return self.DATA_DIR / "kotobit.db"

    @property
    def media_dir(self) -> Path:
        path = self.DATA_DIR / "media"
        for subdir in ("tts", "clips", "history"):
            (path / subdir).mkdir(parents=True, exist_ok=True)
        return path

    @property
    def llm_configured(self) -> bool:
        key = self.LLM_API_KEY.get_secret_value().strip()
        return bool(self.LLM_BASE_URL.strip() and key and key != "your-api-key-here")


@cache
def get_settings() -> Settings:
    return Settings()
