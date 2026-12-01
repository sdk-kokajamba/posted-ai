"""Tests for the assembly of the Bot and the Dispatcher.

``build_dispatcher`` attaches the module-level routers, which aiogram allows only once per
process, so the dispatcher is built once for the whole module.
"""

import pytest
from aiogram import Dispatcher
from aiogram.enums import ParseMode
from aiogram.fsm.middleware import FSMContextMiddleware
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.storage.redis import RedisStorage
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from bot.clock import SystemClock
from bot.config import Settings
from bot.db.engine import create_engine, create_session_factory
from bot.factory import build_bot, build_dispatcher, build_storage
from bot.handlers import router as root_router
from bot.handlers.errors import on_error
from bot.lifecycle import on_shutdown, on_startup
from bot.middlewares import (
    DbMiddleware,
    ServicesMiddleware,
    StreakMiddleware,
    ThrottlingMiddleware,
    UserMiddleware,
)

EXPECTED_ROUTERS = [
    "membership",
    "common",
    "onboarding",
    "channels",
    "prompts",
    "autoposts",
    "posts",
    "moderation",
    "settings",
    "admin",
    "fallback",
]


@pytest.fixture(scope="module")
def config() -> Settings:
    return Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        bot_token="123456:ABC-DEF",  # type: ignore[arg-type]
        database_url="sqlite+aiosqlite:///:memory:",
        admin_ids=[1],  # type: ignore[arg-type]
        env="test",
    )


@pytest.fixture(scope="module")
def engine_and_factory() -> tuple[AsyncEngine, async_sessionmaker[AsyncSession]]:
    # Creating an engine does not connect, so there is nothing to dispose of.
    engine = create_engine("sqlite+aiosqlite:///:memory:")
    return engine, create_session_factory(engine)


@pytest.fixture(scope="module")
def dispatcher(
    config: Settings,
    engine_and_factory: tuple[AsyncEngine, async_sessionmaker[AsyncSession]],
) -> Dispatcher:
    engine, session_factory = engine_and_factory
    return build_dispatcher(
        config,
        engine=engine,
        session_factory=session_factory,
        clock=SystemClock(),
    )


def test_outer_middlewares_are_in_the_documented_order(dispatcher: Dispatcher) -> None:
    chain = [type(middleware) for middleware in dispatcher.update.outer_middleware]

    assert chain[-4:] == [
        ThrottlingMiddleware,
        DbMiddleware,
        ServicesMiddleware,
        UserMiddleware,
    ]


def test_fsm_middleware_runs_before_our_chain(dispatcher: Dispatcher) -> None:
    chain = [type(middleware) for middleware in dispatcher.update.outer_middleware]

    assert chain.index(FSMContextMiddleware) < chain.index(ThrottlingMiddleware)


@pytest.mark.parametrize("observer_name", ["message", "callback_query"])
def test_streak_middleware_is_an_inner_middleware(
    dispatcher: Dispatcher, observer_name: str
) -> None:
    observer = getattr(dispatcher, observer_name)

    chain = [type(middleware) for middleware in observer.middleware]

    assert chain.count(StreakMiddleware) == 1


def test_workflow_data_holds_the_di_singletons(
    dispatcher: Dispatcher,
    config: Settings,
    engine_and_factory: tuple[AsyncEngine, async_sessionmaker[AsyncSession]],
) -> None:
    engine, session_factory = engine_and_factory
    data = dispatcher.workflow_data

    assert data["config"] is config
    assert data["engine"] is engine
    assert data["session_factory"] is session_factory
    assert isinstance(data["clock"], SystemClock)


def test_routers_are_included_in_the_documented_order(dispatcher: Dispatcher) -> None:
    assert [router.name for router in dispatcher.sub_routers] == ["root"]
    assert [router.name for router in root_router.sub_routers] == EXPECTED_ROUTERS


def test_fsm_state_is_kept_in_memory_without_redis(dispatcher: Dispatcher) -> None:
    assert isinstance(dispatcher.storage, MemoryStorage)


def test_storage_is_in_memory_when_redis_is_not_configured(config: Settings) -> None:
    assert isinstance(build_storage(config), MemoryStorage)


async def test_storage_is_redis_when_redis_url_is_set(config: Settings) -> None:
    redis_config = config.model_copy(update={"redis_url": "redis://localhost:6379/0"})

    storage = build_storage(redis_config)

    try:
        assert isinstance(storage, RedisStorage)
    finally:
        await storage.close()


def test_error_handler_is_registered_on_the_dispatcher(dispatcher: Dispatcher) -> None:
    assert on_error in [handler.callback for handler in dispatcher.errors.handlers]


def test_lifecycle_hooks_are_registered(dispatcher: Dispatcher) -> None:
    assert on_startup in [handler.callback for handler in dispatcher.startup.handlers]
    assert on_shutdown in [handler.callback for handler in dispatcher.shutdown.handlers]


async def test_bot_renders_html_by_default(config: Settings) -> None:
    bot = build_bot(config)

    try:
        assert bot.token == "123456:ABC-DEF"
        assert bot.default.parse_mode == ParseMode.HTML
    finally:
        await bot.session.close()
