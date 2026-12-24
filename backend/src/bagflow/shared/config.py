"""Application configuration via environment variables (spec: 17-deployment)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    env: str = "dev"  # dev | test | prod
    log_level: str = "INFO"

    # Persistence
    database_url: str = "sqlite+aiosqlite:///./var/bagflow.db"
    auto_create_schema: bool = True  # dev/test convenience; prod uses alembic

    # Broker: "memory" (in-process, dev/test) or "kafka" (Redpanda)
    broker_backend: str = "memory"
    broker_bootstrap: str = "localhost:9092"

    redis_url: str = "redis://localhost:6379/0"

    # Raw payload store: "filesystem" or "s3"
    payload_store: str = "filesystem"
    payload_dir: str = "var/raw-payloads"
    cors_origins: str = "http://localhost:3100"
    s3_endpoint: str = "http://localhost:9000"
    s3_bucket: str = "bagflow-raw-events"
    s3_access_key: str = "minio"
    s3_secret_key: str = "minio123"

    # Auth
    jwt_secret: str = "dev-only-secret-change-me"
    jwt_alg: str = "HS256"
    jwt_access_ttl_seconds: int = 900
    jwt_refresh_ttl_seconds: int = 43200  # 12h per doc 09 §1

    # Rate limits (doc 09 §11)
    rate_limit_enabled: bool = True
    rate_limit_user_per_minute: int = 300
    rate_limit_strict_per_minute: int = 30  # case-open + manual events
    rate_limit_source_events_per_second: float = 100.0
    rate_limit_source_burst: int = 500

    # Run consumer coroutine inside the API process (requires memory broker)
    embedded_consumer: bool = True

    # Ingestion limits
    ingestion_batch_max: int = 500
    ingestion_clock_skew_seconds: int = 60
    import_max_rows: int = 5000
    source_stale_after_minutes: int = 5
    source_lag_warn_seconds: float = 30.0

    # Simulation
    sim_seed: int = 42
    sim_speedup: float = 60.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
