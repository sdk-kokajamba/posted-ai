"""User errors."""

from bot.exceptions.base import DomainError


class UserError(DomainError):
    """Base of user errors."""


class UserNotFoundError(UserError):
    user_message = "Пользователь не найден. Отправьте /start."

    def __init__(self, user_id: object = "") -> None:
        super().__init__(f"User {user_id} not found")
        self.user_id = user_id
