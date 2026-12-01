"""Database errors."""

from bot.exceptions.base import InternalError


class DatabaseError(InternalError):
    """A ``SQLAlchemyError`` that is not an ``IntegrityError``."""


class UnmappedConstraintError(InternalError):
    """An ``IntegrityError`` that has no entry in the constraint mapping."""


class UpdateDataValidationError(InternalError):
    """``UpdateDataBase.to_changes()`` found ``None`` in a not-null field."""
