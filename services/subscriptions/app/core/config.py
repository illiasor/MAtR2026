from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    service_name: str = "sunsub-service-subscriptions"
    port: int = 8002

    database_url: str = "postgresql+asyncpg://sunsub_subscriptions:change_me@localhost:5432/sunsub_subscriptions"
    rabbitmq_url: str = "amqp://guest:guest@localhost:5672/"
    events_exchange: str = "sub.events"

    jwt_secret_key: str = "change_me_to_a_long_random_string"
    jwt_algorithm: str = "HS256"
    sharing_service_url: str = "http://sharing-service:8003"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

settings = Settings()

