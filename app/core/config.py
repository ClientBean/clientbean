import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

VERSION = "3.1.0"
BASE_DIR = Path(__file__).resolve().parents[2]

# Where user data lives. The `clientbean` command sets CLIENTBEAN_HOME (~/.clientbean) so that
# updating the package never touches keys or leads. Running from source uses the repo folder.
HOME_DIR = Path(os.environ.get("CLIENTBEAN_HOME") or BASE_DIR).resolve()
ENV_PATH = HOME_DIR / ".env"

load_dotenv(dotenv_path=ENV_PATH)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ENV_PATH),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = Field(default="ClientBean")
    database_url: str = Field(default=f"sqlite:///{(HOME_DIR / 'clientbean.db').as_posix()}")

    jwt_secret_key: str = Field(default="")
    jwt_algorithm: str = Field(default="HS256")
    jwt_expire_minutes: int = Field(default=60 * 24 * 30)
    openclaw_bridge_token: str = Field(default="")
    cors_origins: str = Field(default="http://127.0.0.1:4747,http://localhost:4747")

    # Optional email provider configuration (never auto-send)
    smtp_host: str = Field(default="")
    smtp_port: int = Field(default=587)
    smtp_user: str = Field(default="")
    smtp_password: str = Field(default="")
    smtp_use_tls: bool = Field(default=True)
    smtp_from_email: str = Field(default="")
    smtp_from_name: str = Field(default="ClientBean")
    resend_api_key: str = Field(default="")

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def email_provider_configured(self) -> str:
        if self.resend_api_key and self.smtp_from_email:
            return "resend"
        if self.smtp_host and self.smtp_user and self.smtp_password and self.smtp_from_email:
            return "smtp"
        return "none"


@lru_cache
def get_settings() -> Settings:
    return Settings()
