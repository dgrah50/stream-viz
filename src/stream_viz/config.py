import os
from dotenv import load_dotenv

# Load environment variables from .env file if it exists
_ = load_dotenv()


class Config:
    """Configuration settings for the application."""

    # Server settings
    PORT: int = int(os.getenv("PORT", "8585"))
    DEBUG: bool = os.getenv("DEBUG", "True").lower() == "true"

    # Timeplus API settings
    TIMEPLUS_API_URL: str = os.getenv("TIMEPLUS_API_URL", "localhost")
    TIMEPLUS_PORT: int = int(os.getenv("TIMEPLUS_PORT", "8463"))

    # Perspective settings
    PERSPECTIVE_TABLE_NAME: str = os.getenv("PERSPECTIVE_TABLE_NAME", "data_table")

    @classmethod
    def validate(cls):
        """Validate that all required configuration is present."""
        if not cls.TIMEPLUS_API_URL:
            raise ValueError("TIMEPLUS_API_URL environment variable is required")

        return True
