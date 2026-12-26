from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    app_name: str
    app_env: str

    llm_api_key: str
    llm_base_url: str
    llm_model: str

    embed_api_key: str
    embed_base_url: str
    embed_model: str = "BAAI/bge-m3"
    embed_dim: int = 1024

    reranker_api_key: str
    reranker_base_url: str
    reranker_model: str = "BAAI/bge-reranker-v2-m3"

    database_url: str

    mineru_endpoint: str | None = None
    mineru_api_key: str | None = None

    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()  # pyright: ignore[reportCallIssue]
