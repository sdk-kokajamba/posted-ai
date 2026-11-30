"""Middlewares in the order they are registered (see ``bot.factory.build_dispatcher``)."""

from bot.middlewares.db import DbMiddleware
from bot.middlewares.services import ServicesMiddleware
from bot.middlewares.streak import StreakMiddleware
from bot.middlewares.throttling import ThrottlingMiddleware
from bot.middlewares.user import UserMiddleware

__all__ = [
    "DbMiddleware",
    "ServicesMiddleware",
    "StreakMiddleware",
    "ThrottlingMiddleware",
    "UserMiddleware",
]
