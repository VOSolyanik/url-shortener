"""Application configuration using pydantic settings."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-driven settings for the service."""

    AWS_REGION: str = "us-east-1"
    DYNAMODB_TABLE_NAME: str = "url-shortener"
    DYNAMODB_ENDPOINT_URL: str | None = None
    BASE_URL: str = "http://localhost:8000"
    RATE_LIMIT_CREATE: str = "100/minute"
    ENV: str = "LOCAL"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
    )


settings = Settings()
