from parcelry_common.config import env, env_int


class Config:
    """Settings read from the environment once at process start."""

    def __init__(self):
        self.db_host = env("DB_HOST", "localhost")
        self.db_port = env_int("DB_PORT", 5432)
        self.db_name = env("DB_NAME", "notifications")
        self.db_user = env("DB_USER", "notifications")
        self.db_password = env("DB_PASSWORD", "")

        self.amqp_url = env("AMQP_URL", "amqp://guest:guest@localhost:5672/%2F")
        self.jwt_secret = env("JWT_SECRET", "")
        self.internal_api_token = env("INTERNAL_API_TOKEN", "")
        self.core_api_url = env("CORE_API_URL", "http://core-api:8000").rstrip("/")

        self.smtp_host = env("SMTP_HOST", "localhost")
        self.smtp_port = env_int("SMTP_PORT", 1025)
        self.mail_from = env("MAIL_FROM", "Parcelry <no-reply@parcelry.example>")

        self.webhook_timeout = float(env("WEBHOOK_TIMEOUT_SECONDS", "5"))
        self.log_level = (env("LOG_LEVEL", "INFO") or "INFO").upper()

        # Tuning knobs, not set in any environment by default.
        self.retry_base_seconds = env_int("RETRY_BASE_SECONDS", 30)
        self.retry_poll_seconds = float(env("RETRY_POLL_SECONDS", "5"))
        self.core_cache_seconds = env_int("CORE_CACHE_SECONDS", 60)

    @property
    def db_params(self):
        return {
            "host": self.db_host,
            "port": self.db_port,
            "dbname": self.db_name,
            "user": self.db_user,
            "password": self.db_password,
        }
