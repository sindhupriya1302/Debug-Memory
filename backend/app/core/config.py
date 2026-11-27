from pydantic_settings import BaseSettings
from typing import Optional

class Settings(BaseSettings):
    PROJECT_NAME: str = "DebugMemory"
    API_V1_STR: str = "/api/v1"
    
    # Database
    DATABASE_URL: str = "postgresql+asyncpg://debugmemory:debugmemory_password@localhost:5432/debugmemory_db"
    
    # Redis
    REDIS_URL: str = "redis://localhost:6379/0"
    
    # LLM Settings
    GEMINI_API_KEY: Optional[str] = None
    OPENAI_API_KEY: Optional[str] = None
    
    # Thresholds
    CACHE_SIMILARITY_THRESHOLD: float = 0.96
    HYBRID_CONFIDENCE_THRESHOLD: float = 0.88
    
    class Config:
        env_file = ".env"
        extra = "allow"

settings = Settings()
