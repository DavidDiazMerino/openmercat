from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql://openmercat:openmercat@localhost:5432/openmercat"
    openmercat_env: str = "local"
    public_base_url: str = "https://openmercat"
    slow_request_ms: float = 250.0
    curated_refresh_ttl_seconds: float = 60.0

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
