"""Tests for the entry point."""

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram import Bot, Dispatcher
from aiohttp.test_utils import TestClient, TestServer
from pydantic import ValidationError

from bot import main as bot_main
from bot.config import Settings
from bot.lifecycle import ALLOWED_UPDATES

SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"


def make_config(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "bot_token": "123456:ABC-DEF",
        "database_url": "sqlite+aiosqlite:///:memory:",
    }
    return Settings(_env_file=None, **{**values, **overrides})  # type: ignore[arg-type]


@pytest.fixture
def config() -> Settings:
    return make_config()


@pytest.fixture
def update_payload() -> dict:
    return {
        "update_id": 1,
        "message": {
            "message_id": 1,
            "date": 1234567890,
            "chat": {
                "id": 123456789,
                "type": "private",
            },
            "text": "Hello",
        },
    }


@pytest.fixture
def webhook_config() -> Settings:
    return make_config(webhook_base_url="https://bot.example.com", webhook_secret="s3cret")


@pytest.fixture
def engine() -> MagicMock:
    return MagicMock(dispose=AsyncMock())


@pytest.fixture
def fake_assembly(monkeypatch: pytest.MonkeyPatch, engine: MagicMock) -> dict[str, MagicMock]:
    """Replace everything ``_assemble`` creates; the bot and the dispatcher are real objects."""
    bot = Bot(token="123456:ABC-DEF")
    parts = {
        "create_engine": MagicMock(return_value=engine),
        "check_database": AsyncMock(),
        "create_session_factory": MagicMock(),
        "build_bot": MagicMock(return_value=bot),
        "build_dispatcher": MagicMock(return_value=Dispatcher()),
    }
    for name, replacement in parts.items():
        monkeypatch.setattr(bot_main, name, replacement)
    return parts


def test_config_errors_name_the_variables() -> None:
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None)  # pyright: ignore[reportCallIssue]

    text = bot_main.format_config_errors(error.value)

    assert text.startswith("Invalid configuration:")
    assert "BOT_TOKEN" in text
    assert "DATABASE_URL" in text


def test_config_errors_do_not_echo_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "123456:ABC-DEF")
    monkeypatch.setenv("DATABASE_URL", "mysql://user:hunter2@db/bot")

    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None)  # pyright: ignore[reportCallIssue]

    text = bot_main.format_config_errors(error.value)

    assert "DATABASE_URL" in text
    assert "hunter2" not in text
    assert "ABC-DEF" not in text


def test_main_exits_with_a_readable_message_on_invalid_configuration(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # No .env file and no variables: the settings cannot be loaded.
    monkeypatch.chdir(tmp_path)

    with pytest.raises(SystemExit) as exit_info:
        bot_main.main()

    assert "BOT_TOKEN" in str(exit_info.value)


@pytest.fixture
def env_without_dotenv(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> pytest.MonkeyPatch:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("BOT_TOKEN", "123456:ABC-DEF")
    monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite:///:memory:")
    monkeypatch.setattr(bot_main.bot_logger, "setup", MagicMock())
    return monkeypatch


def test_main_runs_long_polling_by_default(env_without_dotenv: pytest.MonkeyPatch) -> None:
    run_polling, run_app, asyncio_run = MagicMock(), MagicMock(), MagicMock()
    env_without_dotenv.setattr(bot_main, "run_polling", run_polling)
    env_without_dotenv.setattr(bot_main.web, "run_app", run_app)
    env_without_dotenv.setattr(bot_main.asyncio, "run", asyncio_run)

    bot_main.main()

    asyncio_run.assert_called_once_with(run_polling.return_value)
    run_app.assert_not_called()


def test_main_runs_the_web_application_when_a_webhook_is_configured(
    env_without_dotenv: pytest.MonkeyPatch,
) -> None:
    env_without_dotenv.setenv("WEBHOOK_BASE_URL", "https://bot.example.com")
    env_without_dotenv.setenv("WEBHOOK_SECRET", "s3cret")
    env_without_dotenv.setenv("WEB_HOST", "127.0.0.1")
    env_without_dotenv.setenv("WEB_PORT", "9090")
    create_web_app, run_app, asyncio_run = MagicMock(), MagicMock(), MagicMock()
    env_without_dotenv.setattr(bot_main, "create_web_app", create_web_app)
    env_without_dotenv.setattr(bot_main.web, "run_app", run_app)
    env_without_dotenv.setattr(bot_main.asyncio, "run", asyncio_run)

    bot_main.main()

    run_app.assert_called_once_with(
        create_web_app.return_value, host="127.0.0.1", port=9090, print=None
    )
    asyncio_run.assert_not_called()


def test_main_does_not_fail_on_keyboard_interrupt(env_without_dotenv: pytest.MonkeyPatch) -> None:
    env_without_dotenv.setattr(bot_main, "run_polling", MagicMock())
    env_without_dotenv.setattr(bot_main.asyncio, "run", MagicMock(side_effect=KeyboardInterrupt))

    bot_main.main()


async def test_polling_starts_with_the_allowed_updates_and_disposes_the_engine(
    config: Settings, fake_assembly: dict[str, MagicMock], engine: MagicMock
) -> None:
    dispatcher = MagicMock(start_polling=AsyncMock())
    bot = MagicMock()
    fake_assembly["build_bot"].return_value = bot
    fake_assembly["build_dispatcher"].return_value = dispatcher

    await bot_main.run_polling(config)

    dispatcher.start_polling.assert_awaited_once_with(bot, allowed_updates=ALLOWED_UPDATES)
    engine.dispose.assert_awaited_once()


async def test_polling_disposes_the_engine_when_it_fails(
    config: Settings, fake_assembly: dict[str, MagicMock], engine: MagicMock
) -> None:
    dispatcher = MagicMock(start_polling=AsyncMock(side_effect=RuntimeError("boom")))
    fake_assembly["build_dispatcher"].return_value = dispatcher

    with pytest.raises(RuntimeError, match="boom"):
        await bot_main.run_polling(config)

    engine.dispose.assert_awaited_once()


async def test_nothing_is_built_when_the_database_is_down(
    config: Settings, fake_assembly: dict[str, MagicMock], engine: MagicMock
) -> None:
    fake_assembly["check_database"].side_effect = ConnectionError("down")

    with pytest.raises(ConnectionError):
        await bot_main.run_polling(config)

    fake_assembly["build_bot"].assert_not_called()
    fake_assembly["build_dispatcher"].assert_not_called()
    engine.dispose.assert_awaited_once()


async def test_engine_is_disposed_when_the_dispatcher_cannot_be_built(
    config: Settings, fake_assembly: dict[str, MagicMock], engine: MagicMock
) -> None:
    fake_assembly["build_dispatcher"].side_effect = RuntimeError("router already attached")

    with pytest.raises(RuntimeError, match="router already attached"):
        await bot_main.run_polling(config)

    engine.dispose.assert_awaited_once()


async def test_web_app_serves_the_health_check_and_the_webhook_route(
    webhook_config: Settings, fake_assembly: dict[str, MagicMock]
) -> None:
    app = await bot_main.create_web_app(webhook_config)

    routes = {(route.method, route.resource.canonical) for route in app.router.routes()}  # pyright: ignore[reportOptionalMemberAccess]

    assert ("GET", "/health") in routes
    assert ("POST", "/webhook") in routes


async def test_health_check_answers_ok(
    webhook_config: Settings, fake_assembly: dict[str, MagicMock]
) -> None:
    app = await bot_main.create_web_app(webhook_config)

    async with TestClient(TestServer(app)) as client:
        response = await client.get("/health")

        assert response.status == 200
        assert await response.json() == {"status": "ok"}


async def test_webhook_rejects_calls_without_the_secret(
    webhook_config: Settings, fake_assembly: dict[str, MagicMock]
) -> None:
    app = await bot_main.create_web_app(webhook_config)

    async with TestClient(TestServer(app)) as client:
        missing = await client.post("/webhook", json={"update_id": 1})
        wrong = await client.post("/webhook", json={"update_id": 1}, headers={SECRET_HEADER: "no"})

        assert missing.status == 401
        assert wrong.status == 401


async def test_webhook_accepts_calls_with_the_secret(
    webhook_config: Settings, fake_assembly: dict[str, MagicMock], update_payload: dict
) -> None:
    app = await bot_main.create_web_app(webhook_config)

    async with TestClient(TestServer(app)) as client:
        response = await client.post(
            "/webhook", json=update_payload, headers={SECRET_HEADER: "s3cret"}
        )

        assert response.status == 200


async def test_web_app_uses_the_configured_webhook_path(
    fake_assembly: dict[str, MagicMock], update_payload: dict
) -> None:
    config = make_config(
        webhook_base_url="https://bot.example.com",
        webhook_secret="s3cret",
        webhook_path="/tg/updates",
    )
    app = await bot_main.create_web_app(config)

    async with TestClient(TestServer(app)) as client:
        response = await client.post(
            "/tg/updates", json=update_payload, headers={SECRET_HEADER: "s3cret"}
        )

        assert response.status == 200


async def test_web_app_disposes_the_engine_on_cleanup(
    webhook_config: Settings, fake_assembly: dict[str, MagicMock], engine: MagicMock
) -> None:
    app = await bot_main.create_web_app(webhook_config)

    async with TestClient(TestServer(app)):
        engine.dispose.assert_not_awaited()

    engine.dispose.assert_awaited_once()


async def test_web_app_is_not_created_when_the_database_is_down(
    webhook_config: Settings, fake_assembly: dict[str, MagicMock], engine: MagicMock
) -> None:
    fake_assembly["check_database"].side_effect = ConnectionError("down")

    with pytest.raises(ConnectionError):
        await bot_main.create_web_app(webhook_config)

    engine.dispose.assert_awaited_once()
