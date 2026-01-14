from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    openai_api_key: str = ""
    openai_base_url: str | None = None
    shopify_api_key: str = ""
    shopify_api_secret: str = ""
    database_url: str = "postgresql://shopify_user:shopify_password@localhost:5432/shopify_analytics"

    class Config:
        env_file = ".env"


@lru_cache()
def get_settings() -> Settings:
    return Settings()
