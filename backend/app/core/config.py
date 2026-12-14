"""Application settings (environment variables prefixed with FSAT_, or a .env file)."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_DIR = BACKEND_DIR.parent

DEFAULT_SECRET = "dev-only-secret-change-me-in-production-0123456789"
DEFAULT_ADMIN_PASSWORD = "admin123!"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="FSAT_", env_file=".env", extra="ignore")

    app_env: str = "dev"  # dev | production | test
    database_url: str = f"sqlite:///{(BACKEND_DIR / 'var' / 'fsat.db').as_posix()}"
    secret_key: str = DEFAULT_SECRET
    access_token_minutes: int = 15
    refresh_token_days: int = 7
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    admin_email: str = "admin@fsat.ma"
    admin_password: str = DEFAULT_ADMIN_PASSWORD
    var_dir: Path = BACKEND_DIR / "var"
    data_dir: Path = REPO_DIR / "data"
    frontend_dist: Path = REPO_DIR / "frontend" / "dist"
    # "process" runs solver jobs in a ProcessPoolExecutor, "inline" runs them synchronously (tests).
    job_executor: str = "process"

    def check_production(self) -> None:
        if self.app_env == "production" and (
            self.secret_key == DEFAULT_SECRET or self.admin_password == DEFAULT_ADMIN_PASSWORD
        ):
            raise RuntimeError("Set FSAT_SECRET_KEY and FSAT_ADMIN_PASSWORD before running in production.")


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.var_dir.mkdir(parents=True, exist_ok=True)
    return settings
