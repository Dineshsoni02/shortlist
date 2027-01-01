"""All settings come from environment variables. Nothing here reads a .env file:
the Makefile loads one for local development, a container gets real variables."""

import base64
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", env_ignore_empty=True)

    # Each process gets only the database role it needs. Hidden from repr: they hold passwords.
    database_url_app: str | None = Field(default=None, repr=False)
    database_url_worker: str | None = Field(default=None, repr=False)
    database_url_owner: str | None = Field(default=None, repr=False)
    db_pool_size: int = 10

    file_encryption_key: SecretStr
    upload_dir: Path

    api_host: str = "0.0.0.0"  # noqa: S104  container-ready; .env binds 127.0.0.1 in development
    api_port: int = 8020
    allowed_origins: str = ""
    cookie_secure: bool = True
    session_hours: int = 12
    # Believe X-Forwarded-For only when a proxy you control overwrites it.
    trust_forwarded_for: bool = False

    max_upload_bytes: int = 5 * 1024 * 1024
    max_json_bytes: int = 64 * 1024
    login_per_minute: int = 10
    upload_per_minute: int = 600
    requests_per_minute: int = 3000  # per address
    session_requests_per_minute: int = 1200

    worker_concurrency: int = 2
    lease_seconds: int = 60
    max_attempts: int = 3
    retry_base_seconds: float = 2.0

    # Parser limits: see docs/THREAT_MODEL.md
    parse_max_pages: int = 20
    parse_max_chars: int = 200_000
    parse_wall_seconds: float = 20.0
    parse_cpu_seconds: int = 15
    parse_memory_mb: int = 512
    parse_max_output_bytes: int = 8 * 1024 * 1024

    # Language model. Model names live here and nowhere else.
    llm_extraction: bool = False
    llm_model: str = "claude-haiku-5-5"
    llm_timeout_seconds: float = 30.0
    llm_max_output_tokens: int = 8000
    llm_usd_per_mtok_in: float = 0.10
    llm_usd_per_mtok_out: float = 0.50
    llm_daily_cap_usd: float = 1.0

    # Ranking. The folder holds the downloaded weights (make weights); the file describes the
    # model in use: its version, its changed layers and where its bands begin.
    models_dir: Path = _ROOT / "var/models"
    scoring_model: Path = _ROOT / "ml/models/tuned-2/config.json"
    scoring_seconds: int = 120  # a scoring task that takes longer is given to another worker

    approval_minutes: float = Field(default=15, gt=0)  # then a question to confirm expires

    # How long uploads are kept. The owner of the installation decides; see docs/PRIVACY.md.
    retention_days: int = Field(default=90, ge=1)

    # Ids of what was deleted, read again after a restore. Keep it apart from the database.
    deletion_log: Path | None = None  # by default deletions.log in the upload folder

    # A link to an original file works for this long, in the same session only.
    link_seconds: int = Field(default=60, ge=5)

    # Visitors without an account. Off unless switched on. No paid service is ever called.
    demo_enabled: bool = False
    demo_minutes: int = Field(default=30, ge=1, le=600)
    demo_max_files: int = 3
    demo_max_bytes: int = 1024 * 1024
    demo_per_minute: int = 3  # new demos per address
    demo_total_per_minute: int = 20  # new demos together

    seed_user_email: str | None = None
    seed_user_password: SecretStr | None = None

    @field_validator("file_encryption_key")
    @classmethod
    def _key_is_256_bit(cls, value: SecretStr) -> SecretStr:
        if len(base64.b64decode(value.get_secret_value(), validate=True)) != 32:
            raise ValueError("FILE_ENCRYPTION_KEY must be 32 bytes, base64 encoded")
        return value

    def origin_allowed(self, origin: str | None) -> bool:
        allowed = {o.strip() for o in self.allowed_origins.split(",") if o.strip()}
        return origin in allowed


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
