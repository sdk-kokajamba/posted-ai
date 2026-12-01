"""Factories of the long-lived objects: ``Bot`` and ``Dispatcher``."""

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.base import BaseStorage, DefaultKeyBuilder
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.storage.redis import RedisStorage
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from bot.clock import Clock
from bot.config import Settings
from bot.handlers import errors
from bot.handlers import router as root_router
from bot.lifecycle import on_shutdown, on_startup
from bot.middlewares import (
    DbMiddleware,
    ServicesMiddleware,
    StreakMiddleware,
    ThrottlingMiddleware,
    UserMiddleware,
)


def build_bot(config: Settings) -> Bot:
    """Create a ``Bot`` that renders messages as HTML by default."""
    return Bot(
        token=config.bot_token.get_secret_value(),
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )


def build_storage(config: Settings) -> BaseStorage:
    """Use Redis for FSM data when configured, so conversation state survives restarts.

    Without ``REDIS_URL`` the state lives in process memory and is lost on restart. Redis
    stores FSM data as JSON, so forms must keep only JSON-serializable values in it.
    """
    if config.redis_url:
        return RedisStorage.from_url(
            config.redis_url,
            key_builder=DefaultKeyBuilder(with_bot_id=True),
        )
    return MemoryStorage()


def build_dispatcher(
    config: Settings,
    *,
    engine: AsyncEngine,
    session_factory: async_sessionmaker[AsyncSession],
    clock: Clock,
) -> Dispatcher:
    """Create a ``Dispatcher`` with the DI singletons, middlewares, routers and hooks.

    Call it once per process: the routers are module-level objects and aiogram allows a router
    to be attached to only one parent.
    """
    dispatcher = Dispatcher(storage=build_storage(config))

    # "Workflow data": handlers, filters, middlewares and lifecycle hooks receive these objects
    # by declaring a parameter with the same name. ``engine`` is only for the lifecycle hooks.
    dispatcher.workflow_data.update(
        config=config,
        engine=engine,
        session_factory=session_factory,
        clock=clock,
    )

    # Outer chain, outermost first. aiogram registers its FSM middleware before ours, so
    # ``state: FSMContext`` is available to everything below.
    dispatcher.update.outer_middleware(ThrottlingMiddleware())
    dispatcher.update.outer_middleware(DbMiddleware(session_factory))
    dispatcher.update.outer_middleware(ServicesMiddleware())
    dispatcher.update.outer_middleware(UserMiddleware())

    streak = StreakMiddleware()
    dispatcher.message.middleware(streak)
    dispatcher.callback_query.middleware(streak)

    dispatcher.include_router(root_router)
    dispatcher.errors.register(errors.on_error)

    dispatcher.startup.register(on_startup)
    dispatcher.shutdown.register(on_shutdown)
    return dispatcher
