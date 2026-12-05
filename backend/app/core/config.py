from pydantic_settings import BaseSettings
from typing import Optional

class Settings(BaseSettings):
    PROJECT_NAME: str = "DebugMemory"
    API_V1_STR: str = "/api/v1"
    
    # Database
    DATABASE_URL: str = "sqlite+aiosqlite:///./debugmemory.db"
    
    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    
    # LLM Settings
    GEMINI_API_KEY: Optional[str] = None
    OPENAI_API_KEY: Optional[str] = None
    LLM_PROVIDER: str = "openai"
    LLM_MODEL: str = ""
    LLM_TIMEOUT_SECONDS: float = 30.0
    
    # Thresholds
    CACHE_SIMILARITY_THRESHOLD: float = 0.96
    HYBRID_CONFIDENCE_THRESHOLD: float = 0.88
    AUTO_CREATE_TABLES: bool = True
    API_CORS_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000"
    
    class Config:
        env_file = ".env"
        extra = "allow"

settings = Settings()
