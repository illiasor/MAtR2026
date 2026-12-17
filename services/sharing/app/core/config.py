from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    service_name: str = "sunsub-service-sharing"
    port: int = 8003

    database_url: str = "postgresql+asyncpg://sunsub_sharing:change_me@localhost:5432/sunsub_sharing"
    rabbitmq_url: str = "amqp://guest:guest@localhost:5672/"
    events_exchange: str = "sub.events"

    jwt_secret_key: str = "change_me_to_a_long_random_string"
    jwt_algorithm: str = "HS256"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

settings = Settings()

