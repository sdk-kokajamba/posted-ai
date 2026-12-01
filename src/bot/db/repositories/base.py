"""Base repository: shared session/dialect/error-translation plumbing."""

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.errors import ErrorContext, translate_db_error
from bot.exceptions.base import BotError


class BaseRepository:
    """Shared infrastructure for repositories.

    Why a base class: every repository needs the same things -- a session handle, the dialect
    name for constraint mapping, and the database error translation. Keeping them here means
    each repository file shows only its own business logic.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    @property
    def _dialect(self) -> str:
        """Dialect name for error mapping ('postgresql' or 'sqlite')."""
        return self._session.get_bind().dialect.name

    def _translate_error(self, exc: SQLAlchemyError, ctx: ErrorContext) -> BotError:
        """Translate a database error. Build ``ctx`` with ``dialect=self._dialect``."""
        return translate_db_error(exc, ctx)
