from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    postgres_user: str = "ytsystem"
    postgres_password: str = "ytsystem"
    postgres_db: str = "ytsystem"
    postgres_host: str = "postgres"
    postgres_port: int = 5432

    redis_url: str = "redis://redis:6379/0"

    youtube_api_key: str = ""
    youtube_client_id: str = ""
    youtube_client_secret: str = ""
    youtube_refresh_token: str = ""
    youtube_daily_quota_units: int = 10_000

    # M2 production pipeline (config/models.yaml records which task uses which)
    anthropic_api_key: str = ""
    elevenlabs_api_key: str = ""
    kie_api_key: str = ""

    # quality_gate: VidPulse is a separate sibling deployment on the same
    # VPS (docker.galipbadem.com:8001, its own repo/compose project) - no
    # shared auth, just a plain HTTP call between two containers on the
    # same box.
    vidpulse_api_base: str = "http://docker.galipbadem.com:8001"
    vidpulse_score_threshold: float = 65.0

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )


settings = Settings()
