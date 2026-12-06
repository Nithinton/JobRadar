from pydantic_settings import BaseSettings, SettingsConfigDict


class ScraperSettings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file="../.env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    api_base_url: str = "http://localhost:8000/api/v1"

    # Local high-accuracy free embedding model (768 dims)
    embedding_model: str = "BAAI/bge-base-en-v1.5"

    # OpenAI-compatible LLM endpoint (defaults to local Ollama with qwen2.5:3b)
    llm_api_url: str = "http://localhost:11434/v1/chat/completions"
    llm_api_key: str = "ollama"
    llm_model: str = "qwen2.5:3b"

    # Politeness & rate-limit settings
    request_delay_min: float = 2.0
    request_delay_max: float = 4.5
    max_auto_retries: int = 2
    backoff_base_seconds: float = 10.0

    # Listing cache TTL (hours) to avoid re-fetching all listing pages on reruns
    listing_cache_ttl_hours: float = 12.0

    # Worker telemetry key matching backend settings.worker_api_key
    worker_api_key: str = "jobradar-local-worker"


scraper_settings = ScraperSettings()
