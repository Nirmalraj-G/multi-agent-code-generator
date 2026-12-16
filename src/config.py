from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All app settings, loaded from the .env file (or environment variables)."""

    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", protected_namespaces=()
    )

    llm_provider: str = "ollama"
    ollama_base_url: str = "http://localhost:11434"
    model_name: str = "qwen2.5-coder:7b"
    sandbox_timeout_seconds: int = 10
    sandbox_memory_limit: str = "256m"
    max_debug_retries: int = 3
    keep_alive: str = "30m"
    database_url: str = "sqlite:///./app.db"


settings = Settings()