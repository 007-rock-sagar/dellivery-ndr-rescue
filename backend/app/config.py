import base64
import hashlib
from functools import lru_cache
from pathlib import Path
from pydantic import Field, AliasChoices
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8-sig",
        extra="ignore",
    )

    database_url: str = Field(
        default="sqlite+aiosqlite:///./ndr_rescue.db",
        validation_alias=AliasChoices("DATABASE_URL", "database_url"),
    )
    gemini_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("GEMINI_API_KEY", "gemini_api_key"),
    )
    gemini_model: str = Field(
        default="gemini-3.5-flash-lite",
        validation_alias=AliasChoices("GEMINI_MODEL", "gemini_model"),
    )
    tms_base_url: str = Field(
        default="https://d2fx6o52qv8n2b.cloudfront.net",
        validation_alias=AliasChoices("TMS_BASE_URL", "tms_base_url"),
    )
    tms_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("TMS_API_KEY", "tms_api_key"),
    )
    app_secret_key: str = Field(
        default="dellivery-ndr-rescue-dev-secret-key-2026",
        validation_alias=AliasChoices("APP_SECRET_KEY", "app_secret_key"),
    )
    enable_eval_hooks: bool = Field(
        default=True,
        validation_alias=AliasChoices(
            "ENABLE_EVAL_HOOKS", "ENABLE_EVAL_ENDPOINTS", "enable_eval_hooks"
        ),
    )
    twilio_account_sid: str = Field(default="", validation_alias="TWILIO_ACCOUNT_SID")
    twilio_auth_token: str = Field(default="", validation_alias="TWILIO_AUTH_TOKEN")
    twilio_from_number: str = Field(default="", validation_alias="TWILIO_FROM_NUMBER")

    @property
    def db_connection_config(self) -> tuple[str, dict]:
        """
        Normalizes SQLite and PostgreSQL (Neon/Supabase) URLs for async drivers.
        Strips sslmode/channel_binding query params for asyncpg and passes ssl=True via connect_args.
        """
        from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

        url = self.database_url
        if url.startswith("sqlite:///") and "+aiosqlite" not in url:
            return url.replace("sqlite:///", "sqlite+aiosqlite:///", 1), {
                "check_same_thread": False
            }
        if url.startswith("sqlite"):
            return url, {"check_same_thread": False}

        if url.startswith("postgres://"):
            url = url.replace("postgres://", "postgresql+asyncpg://", 1)
        elif url.startswith("postgresql://") and "+asyncpg" not in url:
            url = url.replace("postgresql://", "postgresql+asyncpg://", 1)

        connect_args: dict = {}
        if url.startswith("postgresql+asyncpg://"):
            parsed = urlparse(url)
            qparams = parse_qsl(parsed.query, keep_blank_values=True)
            filtered = []
            for k, v in qparams:
                lk = k.lower()
                if lk == "sslmode":
                    if v.lower() in ("require", "verify-ca", "verify-full"):
                        connect_args["ssl"] = True
                elif lk == "channel_binding":
                    continue
                else:
                    filtered.append((k, v))
            url = urlunparse(parsed._replace(query=urlencode(filtered)))
        return url, connect_args

    @property
    def normalized_database_url(self) -> str:
        url, _ = self.db_connection_config
        return url

    @property
    def fernet_key(self) -> bytes:
        digest = hashlib.sha256(self.app_secret_key.encode("utf-8")).digest()
        return base64.urlsafe_b64encode(digest)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
