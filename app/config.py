"""All settings come from environment variables (or a local .env file). Nothing secret is hard-coded."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://widgets:widgets@localhost:5432/widgets"
    public_base_url: str = "http://localhost:8000"

    operator_token: str = ""
    chaos_enabled: bool = False

    geo_providers: str = "mock-a,mock-b"
    geo_timeout_seconds: float = 1.5
    geo_dev_ip: str = ""
    trust_proxy: bool = False

    max_body_bytes: int = 16 * 1024
    rate_ip_widget_burst: int = 5
    rate_ip_widget_per_min: float = 30
    rate_widget_burst: int = 60
    rate_widget_per_min: float = 300

    email_backend: str = "console"  # console | smtp
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_username: str = ""
    smtp_password: str = ""
    email_from: str = "widgets@localhost"

    job_max_attempts: int = 4
    job_backoff_seconds: float = 2.0
    worker_poll_seconds: float = 1.0

    seed_key_alpha: str = "wk_demo_alpha_0000000000000000"
    seed_key_beta: str = "wk_demo_beta_00000000000000000"

    @property
    def geo_provider_list(self) -> list[str]:
        return [p.strip() for p in self.geo_providers.split(",") if p.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
