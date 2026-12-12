from typing import List, Optional
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    ENVIRONMENT: str = "development"
    DEBUG: bool = True
    APP_NAME: str = "PSX KMI-30 Fundamental Intelligence Platform"
    API_V1_STR: str = "/api/v1"

    # Database
    DATABASE_URL: str = "sqlite:///./data/psx_kmi30.db"

    # CORS
    BACKEND_CORS_ORIGINS: List[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "https://psx-kmi30.vercel.app",
        "https://psx-kmi30-api.vercel.app",
    ]
    BACKEND_CORS_ORIGIN_REGEX: Optional[str] = r"https://.*\.vercel\.app"

    # Paths
    DATA_RAW_DIR: str = "./data/raw"
    DATA_INBOX_DIR: str = "./data/inbox"
    DATA_EXTRACTED_DIR: str = "./data/extracted"
    DATA_PROCESSED_DIR: str = "./data/processed"
    DATA_MANIFESTS_DIR: str = "./data/manifests"
    DATA_GOLDEN_SET_DIR: str = "./data/golden_set"
    LOGS_DIR: str = "./logs"

    # Macro Defaults
    SBP_RISK_FREE_RATE: float = 0.1550
    EQUITY_RISK_PREMIUM: float = 0.0650
    COUNTRY_RISK_PREMIUM: float = 0.0400
    DEFAULT_TERMINAL_GROWTH: float = 0.0250
    MAX_TERMINAL_GROWTH: float = 0.0350
    MIN_MARGIN_OF_SAFETY: float = 0.2500

settings = Settings()

