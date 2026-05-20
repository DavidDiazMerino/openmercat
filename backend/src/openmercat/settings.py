from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Inferred project root: backend/src/openmercat/ → 3 levels up = project root
_DEFAULT_FRONTEND_DIST = str(Path(__file__).resolve().parents[3] / "frontend" / "dist")


class Settings(BaseSettings):
    database_url: str = "postgresql://openmercat:openmercat@localhost:5432/openmercat"
    openmercat_env: str = "local"
    # Base URL used to build OG share-page links (set to your public domain in production).
    public_base_url: str = "http://localhost:8000"
    slow_request_ms: float = 250.0
    curated_refresh_ttl_seconds: float = 60.0
    # Absolute path to the Vite build output served by /t/<id> and /p/<id>.
    # Override in Docker with e.g. FRONTEND_DIST_PATH=/app/frontend/dist after
    # adding COPY frontend/dist /app/frontend/dist to the Dockerfile.
    frontend_dist_path: str = _DEFAULT_FRONTEND_DIST

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
