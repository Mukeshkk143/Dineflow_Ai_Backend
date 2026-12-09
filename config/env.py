from pathlib import Path
import os
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class Settings:
    """Centralized backend environment configuration (mirrors frontend/src/config/env.js)."""

    APP_TITLE: str = "DineFlow AI"
    BASE_DIR: Path = BASE_DIR

    # Database & Vector Store
    DB_PATH: Path = (BASE_DIR / os.getenv("DB_PATH", "dineflow.db")).resolve()
    CHROMA_DIR: Path = (BASE_DIR / os.getenv("CHROMA_DIR", "chroma_db")).resolve()
    DOCUMENTS_DIR: Path = BASE_DIR / "documents"

    # API Keys
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    JINA_API_KEY: str = os.getenv("JINA_API_KEY", "")

    # Auth / JWT
    JWT_SECRET_KEY: str = os.getenv("JWT_SECRET_KEY", "dineflow_dev_secret_change_in_production")
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_HOURS: int = int(os.getenv("JWT_EXPIRE_HOURS", "24"))

    # CORS
    CORS_ORIGINS: list[str] = [
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173",
        ).split(",")
        if origin.strip()
    ]

    # Rate Limiting (Token Bucket)
    RATE_LIMIT_CAPACITY: int = int(os.getenv("RATE_LIMIT_CAPACITY", "100"))
    RATE_LIMIT_REFILL_SECONDS: float = float(os.getenv("RATE_LIMIT_REFILL_SECONDS", "20"))


settings = Settings()
