from functools import lru_cache
from urllib.parse import urlsplit

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables or a local .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "AI Job Hunter"
    environment: str = "development"
    log_level: str = "INFO"
    database_url: SecretStr | None = None
    data_encryption_key: SecretStr | None = None
    jwt_secret_key: SecretStr | None = None
    access_token_expire_minutes: int = Field(default=30, ge=1, le=1440)
    jwt_issuer: str = "ai-job-hunter"
    jwt_audience: str = "ai-job-hunter-api"
    resume_storage_dir: str = "data/resumes"
    max_resume_upload_bytes: int = 10 * 1024 * 1024
    cors_allowed_origins: str = "http://localhost:8501,http://127.0.0.1:8501"
    api_base_url: str = "http://127.0.0.1:8000"
    job_discovery_worker_enabled: bool = False
    job_discovery_targets_json: str = "{}"
    job_discovery_schedule_refresh_seconds: int = Field(default=60, ge=15, le=3600)
    job_discovery_max_retries: int = Field(default=2, ge=0, le=4)
    job_discovery_retry_base_seconds: int = Field(default=30, ge=1, le=600)
    job_discovery_retry_max_seconds: int = Field(default=300, ge=1, le=3600)

    @property
    def allowed_origins(self) -> list[str]:
        """Return only explicit HTTP(S) origins with no path or wildcard."""
        origins: list[str] = []
        for value in self.cors_allowed_origins.split(","):
            candidate = value.strip()
            if not candidate or "*" in candidate:
                continue
            try:
                parsed = urlsplit(candidate)
                valid_origin = (
                    parsed.scheme in {"http", "https"}
                    and parsed.hostname is not None
                    and parsed.username is None
                    and parsed.password is None
                    and parsed.path in {"", "/"}
                    and not parsed.query
                    and not parsed.fragment
                )
                _ = parsed.port  # Validate malformed port values.
            except ValueError:
                continue
            if valid_origin:
                origins.append(f"{parsed.scheme}://{parsed.netloc}")
        return origins


@lru_cache
def get_settings() -> Settings:
    """Return the cached application settings instance."""
    return Settings()
