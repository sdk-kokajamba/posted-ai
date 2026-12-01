"""Settings (environment variables) and Limits (constants).

``Settings`` is the only source of runtime configuration. Besides the variables of the
specification it keeps two optional features of the project template: ``REDIS_URL`` (FSM state
survives restarts) and the webhook variables (``WEBHOOK_*``, ``WEB_*``). ``Limits`` holds the
numbers that validation.
"""

import re
from datetime import timedelta
from typing import Annotated, Final, Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_SUPPORTED_DATABASE_PREFIXES: Final = ("postgresql+asyncpg://", "sqlite+aiosqlite://")
_LOG_LEVELS: Final = frozenset({"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"})
# ``module.path:ClassName``
_AI_BACKEND_PATTERN: Final = re.compile(r"^[A-Za-z_][\w.]*:[A-Za-z_]\w*$")


class _ImmutableMeta(type):
    """Forbid changing or deleting class attributes."""

    def __setattr__(cls, name: str, value: object) -> None:
        raise AttributeError(f"{cls.__name__} is immutable: cannot set {name!r}")

    def __delattr__(cls, name: str) -> None:
        raise AttributeError(f"{cls.__name__} is immutable: cannot delete {name!r}")


class Limits(metaclass=_ImmutableMeta):
    """Constants shared by validation, services and texts. Immutable, never instantiated.

    Units: a name with a unit suffix (``_H`` hours, ``_DAYS`` days, ``_MINUTE`` minute of the
    day) is an ``int`` in that unit. Spans that are added to or subtracted from a ``datetime``
    are ``timedelta``. Spans passed to ``asyncio`` or compared with ``time.monotonic()`` are
    ``float`` seconds. The only exception is ``REPORT_LATE_LIMIT``: it is compared with minutes
    of the day, so it is an ``int`` number of minutes.
    """

    def __new__(cls, *args: object, **kwargs: object) -> "Limits":
        raise TypeError("Limits is a namespace of constants and cannot be instantiated")

    # Entities
    MAX_CHANNELS: Final = 5
    NAME_MAX: Final = 128  # channel, prompt and autopost names
    PROMPT_MAX: Final = 4000
    FOOTER_MAX: Final = 255
    THEME_MAX: Final = 255
    THEME_DEFAULT_LEN: Final = 80
    DESCRIPTION_MAX: Final = 500  # channel description in onboarding

    # Telegram message limits (visible characters after entities are parsed)
    MESSAGE_LIMIT: Final = 4096
    CAPTION_LIMIT: Final = 1024
    BODY_SEP: Final = 2  # the "\n\n" between body and footer
    # The body limit is fixed and does not depend on whether a footer is present, so that
    # body + separator + footer always fits into a single message or caption.
    BODY_MAX: Final = MESSAGE_LIMIT - FOOTER_MAX - BODY_SEP  # 3839
    BODY_CAPTION_MAX: Final = CAPTION_LIMIT - FOOTER_MAX - BODY_SEP  # 767

    # Auto-delete of published messages
    MSG_DELETE_MAX_H: Final = 47
    MSG_DELETE_PRESETS: Final = (1, 6, 24, 47)  # hours

    # UI
    REGEN_LIMIT: Final = 3  # regenerations of one post per session
    PAGE_SIZE: Final = 6

    # Scheduling windows
    GENERATION_LEAD: Final = timedelta(minutes=90)
    MIN_MODERATION_LEAD: Final = timedelta(minutes=15)
    PUBLISH_GRACE: Final = timedelta(minutes=30)

    # Generation and publication retries
    GEN_ATTEMPTS: Final = 3
    GEN_BACKOFF: Final = (timedelta(seconds=5), timedelta(seconds=20))
    PUBLISH_ATTEMPTS: Final = 3
    PUBLISH_BACKOFF: Final = (timedelta(seconds=30), timedelta(seconds=120))
    GEN_CONCURRENCY: Final = 3
    AI_OUTER_TIMEOUT: Final = 90.0  # seconds, for ``asyncio.timeout``

    # Maintenance
    STALE_MODER_DAYS: Final = 7
    DIGEST_AFTER_DAYS: Final = 7
    MODER_PUSH_QUIET: Final = timedelta(minutes=60)

    # Daily report
    REPORT_DEFAULT_MINUTE: Final = 1320  # 22:00
    REPORT_LATE_LIMIT: Final = 120  # minutes
    REPORT_LINKS_CAP: Final = 25

    # Middleware and errors
    THROTTLE_INTERVAL: Final = 0.5  # seconds
    ERROR_STREAK_THRESHOLD: Final = 3

    # Users
    DEFAULT_TIMEZONE: Final = "Europe/Moscow"


class _EnvSettings(BaseSettings):
    """Shared configuration of all settings classes."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_ignore_empty=True,
        # The same ``.env`` is shared with docker compose (POSTGRES_* and so on).
        extra="ignore",
    )


class DatabaseSettings(_EnvSettings):
    """Database settings.

    Kept apart from :class:`Settings` so that Alembic can load them without a bot token.
    """

    database_url: str

    @field_validator("database_url")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        """Accept ``postgres://`` and ``postgresql://`` URLs as given by hosting providers."""
        for prefix in ("postgres://", "postgresql://"):
            if value.startswith(prefix):
                value = "postgresql+asyncpg://" + value.removeprefix(prefix)
                break
        if not value.startswith(_SUPPORTED_DATABASE_PREFIXES):
            # The message must not repeat the value: the URL may contain a password.
            raise ValueError(
                "DATABASE_URL must start with postgresql+asyncpg:// or sqlite+aiosqlite://"
            )
        return value


class Settings(DatabaseSettings):
    """All application settings."""

    bot_token: SecretStr
    admin_ids: Annotated[list[int], NoDecode] = Field(default_factory=list)
    # ``module:Class`` of an ``AIGenerator`` implementation
    ai_backend: str = "bot.ai.fake:FakeAIGenerator"
    env: Literal["dev", "prod", "test"] = "dev"
    log_level: str = "INFO"
    log_json: bool = False

    # FSM storage: Redis if ``redis_url`` is set, in-memory otherwise
    redis_url: str | None = None

    # Update delivery: long polling by default, webhook if ``webhook_base_url`` is set
    webhook_base_url: str | None = None
    webhook_path: str = Field(default="/webhook", pattern=r"^/")
    webhook_secret: SecretStr | None = None
    web_host: str = "0.0.0.0"
    web_port: int = Field(default=8080, ge=1, le=65535)
    drop_pending_updates: bool = False

    @field_validator("admin_ids", mode="before")
    @classmethod
    def parse_admin_ids(cls, value: object) -> object:
        """Allow ``ADMIN_IDS=1,2,3`` in addition to a real list."""
        if isinstance(value, str):
            return [int(part) for part in value.split(",") if part.strip()]
        if isinstance(value, int):
            return [value]
        return value

    @field_validator("ai_backend")
    @classmethod
    def check_ai_backend_format(cls, value: str) -> str:
        """Fail early on a malformed ``AI_BACKEND`` instead of at the first generation."""
        if _AI_BACKEND_PATTERN.fullmatch(value) is None:
            raise ValueError("AI_BACKEND must look like 'package.module:ClassName'")
        return value

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        """Accept any case and reject names the ``logging`` module does not use."""
        level = value.strip().upper()
        if level not in _LOG_LEVELS:
            raise ValueError(f"LOG_LEVEL must be one of {', '.join(sorted(_LOG_LEVELS))}")
        return level

    @model_validator(mode="after")
    def check_webhook_secret(self) -> Self:
        """Telegram signs webhook calls with a secret; refuse to run without one."""
        if self.webhook_base_url and self.webhook_secret is None:
            raise ValueError("WEBHOOK_SECRET must be set when WEBHOOK_BASE_URL is used")
        return self

    @property
    def webhook_enabled(self) -> bool:
        """Whether updates are delivered through a webhook instead of long polling."""
        return bool(self.webhook_base_url)

    @property
    def webhook_url(self) -> str | None:
        """Full public webhook URL, or ``None`` when long polling is used."""
        if not self.webhook_base_url:
            return None
        return f"{self.webhook_base_url.rstrip('/')}{self.webhook_path}"
