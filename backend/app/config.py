import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field

class Settings(BaseSettings):
    # App Settings
    PROJECT_NAME: str = "AI Learning Studio API"
    DEBUG: bool = False
    
    # Database
    DATABASE_URL: str = Field(default="postgresql+psycopg://studio:studio@localhost:5432/learning_studio")
    
    # LLM Provider: Google Gemini
    GEMINI_API_KEY: str = Field(default="")
    GEMINI_GENERATION_MODEL: str = Field(default="gemini-2.5-flash")
    ALLOW_MOCK_AI: bool = Field(default=False)
    
    # Supabase (Auth)
    SUPABASE_URL: str = Field(default="")
    SUPABASE_ANON_KEY: str = Field(default="")
    SUPABASE_JWT_SECRET: str = Field(default="")  # Optional, can be used for HS256 verification
    SUPABASE_JWT_AUDIENCE: str = Field(default="authenticated")
    SUPABASE_JWT_ISSUER: str = Field(default="")
    ALLOW_MOCK_AUTH: bool = Field(default=False)
    
    # File Storage
    UPLOAD_DIR: str = Field(default="storage")
    MAX_UPLOAD_SIZE_MB: int = Field(default=25, ge=1, le=200)
    CORS_ORIGINS: str = Field(default="http://localhost:3000")

    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parents[1] / ".env"),
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()

# Ensure storage directory exists
os.makedirs(settings.UPLOAD_DIR, exist_ok=True)
