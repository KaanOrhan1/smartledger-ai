from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://smartledger:smartledger@localhost:5432/smartledger"
    environment: str = "production"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"
    public_webhook_base_url: str = ""
    twilio_auth_token: str = ""
    max_request_body_bytes: int = 65536

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


settings = Settings()
