from decimal import Decimal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./data/kuber.db"
    reference_price: Decimal = Decimal("7500.00")
    min_purchase: Decimal = Decimal("10.00")
    max_purchase: Decimal = Decimal("100000.00")
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"
    llm_enabled: bool = False
    scheduler_enabled: bool = True


settings = Settings()
