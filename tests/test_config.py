"""Tests for application settings."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from bot.config import DatabaseSettings, Settings

DATABASE_URL = "sqlite+aiosqlite:///:memory:"


@pytest.fixture
def required_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "123:abc")
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)


def error_locations(error: pytest.ExceptionInfo[ValidationError]) -> set[str]:
    return {str(item["loc"][0]) for item in error.value.errors()}


@pytest.mark.usefixtures("required_env")
def test_defaults() -> None:
    settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]

    assert settings.bot_token.get_secret_value() == "123:abc"
    assert settings.database_url == DATABASE_URL
    assert settings.admin_ids == []
    assert settings.ai_backend == "bot.ai.fake:FakeAIGenerator"
    assert settings.env == "dev"
    assert settings.log_level == "INFO"
    assert settings.log_json is False
    assert settings.redis_url is None
    assert settings.webhook_base_url is None
    assert settings.webhook_path == "/webhook"
    assert settings.webhook_secret is None
    assert settings.web_host == "0.0.0.0"
    assert settings.web_port == 8080
    assert settings.drop_pending_updates is False


def test_bot_token_and_database_url_are_required() -> None:
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None)  # pyright: ignore[reportCallIssue]

    assert error_locations(error) == {"bot_token", "database_url"}


def test_database_url_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "123:abc")

    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None)  # pyright: ignore[reportCallIssue]

    assert error_locations(error) == {"database_url"}


def test_empty_value_counts_as_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "")
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)

    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None)  # pyright: ignore[reportCallIssue]

    assert error_locations(error) == {"bot_token"}


def test_database_settings_do_not_need_a_bot_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", DATABASE_URL)

    assert DatabaseSettings(_env_file=None).database_url == DATABASE_URL  # pyright: ignore[reportCallIssue]


@pytest.mark.usefixtures("required_env")
@pytest.mark.parametrize(
    ("raw", "expected"),
    [("1, 2,3", [1, 2, 3]), ("", []), ("42", [42]), (" 7 , ", [7])],
)
def test_admin_ids_are_parsed_from_a_comma_separated_string(
    monkeypatch: pytest.MonkeyPatch, raw: str, expected: list[int]
) -> None:
    monkeypatch.setenv("ADMIN_IDS", raw)

    assert Settings(_env_file=None).admin_ids == expected  # pyright: ignore[reportCallIssue]


@pytest.mark.usefixtures("required_env")
def test_admin_ids_reject_non_numbers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ADMIN_IDS", "1,abc")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # pyright: ignore[reportCallIssue]


@pytest.mark.parametrize("scheme", ["postgres", "postgresql"])
def test_plain_postgres_urls_use_the_asyncpg_driver(
    monkeypatch: pytest.MonkeyPatch, scheme: str
) -> None:
    monkeypatch.setenv("DATABASE_URL", f"{scheme}://user:pass@db:5432/bot")

    settings = DatabaseSettings(_env_file=None)  # pyright: ignore[reportCallIssue]

    assert settings.database_url == "postgresql+asyncpg://user:pass@db:5432/bot"


def test_asyncpg_url_is_kept_as_is(monkeypatch: pytest.MonkeyPatch) -> None:
    url = "postgresql+asyncpg://user:pass@db:5432/bot"
    monkeypatch.setenv("DATABASE_URL", url)

    assert DatabaseSettings(_env_file=None).database_url == url  # pyright: ignore[reportCallIssue]


@pytest.mark.parametrize(
    "url",
    ["sqlite:///bot.db", "mysql://user:pass@db/bot", "postgresql+psycopg://u:p@db/bot", "bot.db"],
)
def test_unsupported_database_urls_are_rejected(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    monkeypatch.setenv("DATABASE_URL", url)

    with pytest.raises(ValidationError):
        DatabaseSettings(_env_file=None)  # pyright: ignore[reportCallIssue]


@pytest.mark.usefixtures("required_env")
@pytest.mark.parametrize("value", ["dev", "prod", "test"])
def test_env_accepts_the_documented_modes(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("ENV", value)

    assert Settings(_env_file=None).env == value  # pyright: ignore[reportCallIssue]


@pytest.mark.usefixtures("required_env")
def test_env_rejects_unknown_modes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENV", "staging")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # pyright: ignore[reportCallIssue]


@pytest.mark.usefixtures("required_env")
@pytest.mark.parametrize(("raw", "expected"), [("debug", "DEBUG"), (" Warning ", "WARNING")])
def test_log_level_is_normalized(monkeypatch: pytest.MonkeyPatch, raw: str, expected: str) -> None:
    monkeypatch.setenv("LOG_LEVEL", raw)

    assert Settings(_env_file=None).log_level == expected  # pyright: ignore[reportCallIssue]


@pytest.mark.usefixtures("required_env")
def test_log_level_rejects_unknown_names(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_LEVEL", "LOUD")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # pyright: ignore[reportCallIssue]


@pytest.mark.usefixtures("required_env")
def test_log_json_is_a_boolean(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOG_JSON", "true")

    assert Settings(_env_file=None).log_json is True  # pyright: ignore[reportCallIssue]


@pytest.mark.usefixtures("required_env")
def test_ai_backend_can_be_overridden(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_BACKEND", "my_pkg.llm:MyGenerator")

    assert Settings(_env_file=None).ai_backend == "my_pkg.llm:MyGenerator"  # pyright: ignore[reportCallIssue]


@pytest.mark.usefixtures("required_env")
@pytest.mark.parametrize(
    "value",
    ["FakeAIGenerator", "bot.ai.fake", "bot.ai.fake:", ":FakeAIGenerator", "bot-ai:Fake", "a:b:c"],
)
def test_malformed_ai_backend_is_rejected(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("AI_BACKEND", value)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # pyright: ignore[reportCallIssue]


@pytest.mark.usefixtures("required_env")
def test_unknown_variables_are_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_ECHO", "true")
    monkeypatch.setenv("THROTTLE_RATE_LIMIT", "1")
    monkeypatch.setenv("POSTGRES_PASSWORD", "shared-with-compose")

    settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]

    assert not hasattr(settings, "database_echo")
    assert not hasattr(settings, "throttle_rate_limit")
    assert not hasattr(settings, "postgres_password")


@pytest.mark.usefixtures("required_env")
def test_empty_redis_url_means_memory_storage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REDIS_URL", "")

    assert Settings(_env_file=None).redis_url is None  # pyright: ignore[reportCallIssue]


@pytest.mark.usefixtures("required_env")
def test_redis_url_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")

    assert Settings(_env_file=None).redis_url == "redis://localhost:6379/0"  # pyright: ignore[reportCallIssue]


@pytest.mark.usefixtures("required_env")
def test_long_polling_is_the_default() -> None:
    settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]

    assert not settings.webhook_enabled
    assert settings.webhook_url is None


@pytest.mark.usefixtures("required_env")
def test_webhook_requires_a_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WEBHOOK_BASE_URL", "https://bot.example.com")

    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None)  # pyright: ignore[reportCallIssue]

    assert "WEBHOOK_SECRET" in str(error.value)


@pytest.mark.usefixtures("required_env")
def test_webhook_url_is_built_from_base_url_and_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WEBHOOK_BASE_URL", "https://bot.example.com/")
    monkeypatch.setenv("WEBHOOK_SECRET", "s3cret")

    settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]

    assert settings.webhook_enabled
    assert settings.webhook_url == "https://bot.example.com/webhook"


@pytest.mark.usefixtures("required_env")
def test_webhook_path_can_be_customized(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WEBHOOK_BASE_URL", "https://bot.example.com")
    monkeypatch.setenv("WEBHOOK_SECRET", "s3cret")
    monkeypatch.setenv("WEBHOOK_PATH", "/tg/updates")

    assert Settings(_env_file=None).webhook_url == "https://bot.example.com/tg/updates"  # pyright: ignore[reportCallIssue]


@pytest.mark.usefixtures("required_env")
def test_webhook_path_must_start_with_a_slash(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WEBHOOK_PATH", "webhook")

    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # pyright: ignore[reportCallIssue]


@pytest.mark.usefixtures("required_env")
@pytest.mark.parametrize("port", ["0", "65536", "-1"])
def test_web_port_must_be_a_valid_port(monkeypatch: pytest.MonkeyPatch, port: str) -> None:
    monkeypatch.setenv("WEB_PORT", port)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)  # pyright: ignore[reportCallIssue]


@pytest.mark.usefixtures("required_env")
def test_webhook_secret_is_not_shown_in_repr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WEBHOOK_BASE_URL", "https://bot.example.com")
    monkeypatch.setenv("WEBHOOK_SECRET", "s3cret-value")

    assert "s3cret-value" not in repr(Settings(_env_file=None))  # pyright: ignore[reportCallIssue]


def test_settings_are_read_from_an_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        f"BOT_TOKEN=555:from-file\nDATABASE_URL={DATABASE_URL}\nADMIN_IDS=10,20\n",
        encoding="utf-8",
    )

    settings = Settings(_env_file=env_file)  # pyright: ignore[reportCallIssue]

    assert settings.bot_token.get_secret_value() == "555:from-file"
    assert settings.admin_ids == [10, 20]


@pytest.mark.usefixtures("required_env")
def test_bot_token_is_not_shown_in_repr() -> None:
    settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]

    assert "123:abc" not in repr(settings)
    assert "123:abc" not in str(settings)
