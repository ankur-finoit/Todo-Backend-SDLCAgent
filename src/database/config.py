"""Database and application configuration loaded from environment variables."""  # REQ-001

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings read from environment variables."""

    # Database
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/todo_app"

    # JWT / Auth
    SECRET_KEY: str = "change-me-in-production"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30

    # Email confirmation
    EMAIL_CONFIRMATION_EXPIRE_HOURS: int = 24

    # App
    APP_NAME: str = "Todo Task Management API"
    DEBUG: bool = False

    model_config = {"env_file": ".env", "extra": "ignore"}


settings = Settings()

__all__ = ["Settings", "settings"]
