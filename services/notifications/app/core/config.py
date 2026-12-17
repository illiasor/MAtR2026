from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    service_name: str = "sunsub-service-notifications"
    port: int = 8004

    database_url: str = "postgresql+asyncpg://sunsub_admin:change_me@localhost:5432/sunsub_notifications"
    rabbitmq_url: str = "amqp://guest:guest@localhost:5672/"
    events_exchange: str = "sub.events"
    events_queue: str = "notifications.events"

    jwt_secret_key: str = "change_me_to_a_long_random_string"
    jwt_algorithm: str = "HS256"

    timezone: str = "Europe/Kyiv"
    notify_hour: int = 9
    scheduler_interval_seconds: int = 900
    dispatcher_interval_seconds: int = 20
    max_days_before: int = 14
    default_days_before: list[int] = [3, 1]

    max_attempts: int = 5

    telegram_bot_token: str = ""
    telegram_bot_username: str = ""
    telegram_link_ttl_minutes: int = 15

    smtp_host: str = "localhost"
    smtp_port: int = 1025
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "SunSub <no-reply@sunsub.local>"
    smtp_starttls: bool = False
    smtp_ssl: bool = False

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

settings = Settings()
