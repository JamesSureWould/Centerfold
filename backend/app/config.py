"""Environment-driven runtime settings for Centerfold."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings sourced from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Centerfold"
    app_version: str = "0.4.0-phase4"
    config_dir: Path = Field(default=Path("/config"), alias="CONFIG_DIR")
    media_dir: Path = Field(default=Path("/data"), alias="MEDIA_DIR")
    static_dir: Path = Field(default=Path("/app/static"), alias="STATIC_DIR")
    host: str = Field(default="0.0.0.0", alias="HOST")
    port: int = Field(default=8008, alias="PORT")
    log_level: str = Field(default="INFO", alias="CENTERFOLD_LOG_LEVEL")
    thumbnail_max_dim: int = Field(default=640, alias="THUMBNAIL_MAX_DIM")
    preview_duration_sec: int = Field(default=4, alias="PREVIEW_DURATION_SEC")

    # Phase 3: Download Queue, Rate Limiting & Retries
    download_rate_limit_sec: float = Field(default=2.0, alias="DOWNLOAD_RATE_LIMIT_SEC")
    download_max_attempts: int = Field(default=3, alias="DOWNLOAD_MAX_ATTEMPTS")
    download_retry_backoff_sec: float = Field(default=10.0, alias="DOWNLOAD_RETRY_BACKOFF_SEC")
    download_timeout_sec: int = Field(default=1800, alias="DOWNLOAD_TIMEOUT_SEC")

    @property
    def db_path(self) -> Path:
        return self.config_dir / "centerfold.db"

    @property
    def sources_yaml_path(self) -> Path:
        return self.config_dir / "sources.yaml"

    @property
    def cookies_path(self) -> Path:
        return self.config_dir / "cookies.txt"

    @property
    def providers_config_path(self) -> Path:
        return self.config_dir / "providers.json"

    @property
    def discover_boards_path(self) -> Path:
        return self.config_dir / "discover_boards.json"

    @property
    def integrations_config_path(self) -> Path:
        return self.config_dir / "integrations.json"

    @property
    def download_profiles_path(self) -> Path:
        return self.config_dir / "download_profiles.json"

    @property
    def preferences_path(self) -> Path:
        return self.config_dir / "preferences.json"

    @property
    def cache_dir(self) -> Path:
        return self.config_dir / "cache"

    @property
    def archives_dir(self) -> Path:
        return self.cache_dir / "archives"

    @property
    def thumbnails_dir(self) -> Path:
        return self.cache_dir / "thumbnails"

    @property
    def previews_dir(self) -> Path:
        return self.cache_dir / "previews"

    @property
    def logs_dir(self) -> Path:
        return self.config_dir / "logs"

    @property
    def default_sources_yaml(self) -> Path:
        return Path(__file__).resolve().parent / "defaults" / "sources.yaml"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
