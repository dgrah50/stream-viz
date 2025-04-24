
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config: SettingsConfigDict = SettingsConfigDict(
        # Load .env file first, then environment variables
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",  # Ignore extra fields from env/file
    )

    # --- Core Settings ---
    DEBUG: bool = True
    HOST: str = "0.0.0.0"
    PORT: int = 8585

    # --- Timeplus Settings ---
    # Ensure these are set in your .env file or environment variables
    TIMEPLUS_HOST: str = "localhost"
    TIMEPLUS_PORT: int = 8463  # Port might be part of workspace/url

    # --- Perspective Settings ---
    # Perspective settings might be managed directly if not configurable

    # --- CORS --- (Example, adjust as needed)
    CORS_ALLOW_ORIGINS: list[str] = ["*"]


settings = Settings()
