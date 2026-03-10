"""
Core Configuration

Application settings and environment variables management using Pydantic.
"""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Main application settings.
    
    Loads configuration from environment variables with fallback to .env file.
    Provides centralized access to all application settings.
    """
    
    model_config = SettingsConfigDict(
        env_file=".env",
        case_sensitive=False, # ignore uppercase and lowercase
        extra="ignore" # ignore extra fields
    )

    mode: str = Field(..., description="Mode: development or production")
    debug: bool = Field(..., description="Debug mode")
    
    redis_host: str = Field(..., description="Redis server host")
    redis_port: int = Field(..., description="Redis server port")
    redis_db: int = Field(..., description="Redis database number")
    redis_password: str = Field(default="", description="Redis password (optional)")
    
    supabase_url: str = Field(..., description="Supabase project URL")
    supabase_key: str = Field(..., description="Supabase API key")
    supabase_user: str = Field(..., description="Supabase user email (optional)")
    supabase_password: str = Field(..., description="Supabase user password (optional)")
    supabase_schema: str = Field(..., description="Supabase database schema")
    
    service_name: str = Field(default="seeker", description="Service identifier")

    log_level: str = Field(..., description="Logging level")
    suppress_httpx: bool = Field(..., description="Suppress httpx HTTP requests logs")
    
    @property # not using def by ()
    def redis_url(self) -> str:
        """
        Generate Redis connection URL from components.
        
        Returns:
            str: Formatted Redis connection URL with or without authentication.
        """
        if self.redis_password:
            return f"redis://:{self.redis_password}@{self.redis_host}:{self.redis_port}/{self.redis_db}"
        return f"redis://{self.redis_host}:{self.redis_port}/{self.redis_db}"


settings = Settings()

