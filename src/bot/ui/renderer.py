"""``Renderer``: puts a ``Screen`` into the chat, keeping one "screen message" per user.

The bot works in one message that is edited from screen to screen. The FSM data key ``screen``
remembers which message that is (``ScreenRef``), the key ``nav`` holds the back stack.

Editing is replaced by sending a new message (and deleting the old one) whenever it cannot or
should not be done: there is no known screen message yet, the old message carries the reply
keyboard, the kind of content or the media changes, the new screen is an error screen, or
Telegram refuses the edit.
"""

import logging
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Any, Literal, Self

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardMarkup,
)

from bot.states.session import NAV_KEY, SCREEN_KEY
from bot.ui.navigation import NavPoint, NavStack
from bot.ui.screens import ArgValue, NavMode, RenderMode, Screen

logger = logging.getLogger(__name__)

type Kind = Literal["text", "photo", "video"]

_KINDS = ("text", "photo", "video")


@dataclass(frozen=True, slots=True)
class ScreenRef:
    """The message that currently shows a screen (the FSM data key ``screen``)."""

    chat_id: int
    message_id: int
    kind: Kind
    id: str
    args: dict[str, ArgValue] = field(default_factory=dict)
    file_id: str | None = None
    spoiler: bool = False
    reply: bool = False  # the message was sent together with the reply keyboard
    error: bool = False  # the message shows an error screen

    def to_raw(self) -> dict[str, Any]:
        return {
            "chat_id": self.chat_id,
            "message_id": self.message_id,
            "kind": self.kind,
            "id": self.id,
            "args": dict(self.args),
            "file_id": self.file_id,
            "spoiler": self.spoiler,
            "reply": self.reply,
            "error": self.error,
        }

    @classmethod
    def from_raw(cls, raw: object) -> Self | None:
        """Read the reference from FSM data; ``None`` if it is missing or malformed."""
        if not isinstance(raw, dict):
            return None
        try:
            chat_id, message_id = raw["chat_id"], raw["message_id"]
            kind, screen_id, args = raw["kind"], raw["id"], raw["args"]
        except KeyError:
            return None
        if not (isinstance(chat_id, int) and isinstance(message_id, int)):
            return None
        if kind not in _KINDS or not isinstance(screen_id, str) or not isinstance(args, dict):
            return None
        if not all(isinstance(k, str) and isinstance(v, int | str) for k, v in args.items()):
            return None
        return cls(
            chat_id=chat_id,
            message_id=message_id,
            kind=kind,
            id=screen_id,
            args=dict(args),
            file_id=raw.get("file_id") if isinstance(raw.get("file_id"), str) else None,
            spoiler=raw.get("spoiler") is True,
            reply=raw.get("reply") is True,
            error=raw.get("error") is True,
        )


def _kind(screen: Screen) -> Kind:
    return "text" if screen.media is None else screen.media.kind


class Renderer:
    """Shows screens for one incoming event (a message or a button press)."""

    def __init__(self, bot: Bot, event: Message | CallbackQuery, state: FSMContext) -> None:
        self._bot = bot
        self._event = event
        self._state = state

    @property
    def _chat_id(self) -> int:
        if isinstance(self._event, Message):
            return self._event.chat.id
        if self._event.message is not None:
            return self._event.message.chat.id
        return self._event.from_user.id  # in a private chat the chat id is the user id

    async def show(self, screen: Screen) -> ScreenRef | None:
        """Show ``screen`` and update the ``screen`` and ``nav`` keys of the FSM data.

        Returns the reference of the screen message, ``None`` for ``RenderMode.SEND`` which
        leaves the current screen alone.
        """
        data = await self._state.get_data()
        current = ScreenRef.from_raw(data.get(SCREEN_KEY))
        mode = self._effective_mode(screen, current)

        if (
            mode is RenderMode.EDIT
            and current is not None
            and not await self._edit(screen, current)
        ):
            mode = RenderMode.REPLACE

        reference: ScreenRef | None = None
        if mode is RenderMode.EDIT and current is not None:
            reference = self._reference(screen, current.message_id)
        elif mode is RenderMode.REPLACE:
            sent = await self._send(screen)
            reference = self._reference(screen, sent.message_id)
            await self._delete_old(current, sent)
        else:
            await self._send(screen)

        await self._remember(screen, current, reference, data)
        await self._delete_user_message()
        return reference

    def _effective_mode(self, screen: Screen, current: ScreenRef | None) -> RenderMode:
        """Downgrade ``EDIT`` to ``REPLACE`` where editing is impossible."""
        if screen.render is not RenderMode.EDIT:
            return screen.render
        must_replace = (
            current is None
            or screen.error
            or current.reply
            or isinstance(screen.markup, ReplyKeyboardMarkup)
            or current.chat_id != self._chat_id
            or current.kind != _kind(screen)
            or self._media_changed(screen, current)
        )
        return RenderMode.REPLACE if must_replace else RenderMode.EDIT

    @staticmethod
    def _media_changed(screen: Screen, current: ScreenRef) -> bool:
        if screen.media is None:
            return False
        return (screen.media.file_id, screen.media.spoiler) != (current.file_id, current.spoiler)

    async def _edit(self, screen: Screen, current: ScreenRef) -> bool:
        """Edit the screen message. ``False`` means "send a new message instead"."""
        markup = screen.markup
        if markup is not None and not isinstance(markup, InlineKeyboardMarkup):
            return False
        try:
            if screen.media is None:
                await self._bot.edit_message_text(
                    text=screen.text,
                    chat_id=current.chat_id,
                    message_id=current.message_id,
                    reply_markup=markup,
                )
            else:
                await self._bot.edit_message_caption(
                    caption=screen.text,
                    chat_id=current.chat_id,
                    message_id=current.message_id,
                    reply_markup=markup,
                )
        except TelegramBadRequest as exc:
            reason = exc.message.lower()
            if "message is not modified" in reason:
                return True
            if "message to edit not found" in reason or "message can't be edited" in reason:
                return False
            raise
        return True

    async def _send(self, screen: Screen) -> Message:
        media = screen.media
        if media is None:
            return await self._bot.send_message(
                chat_id=self._chat_id, text=screen.text, reply_markup=screen.markup
            )
        if media.kind == "photo":
            return await self._bot.send_photo(
                chat_id=self._chat_id,
                photo=media.file_id,
                caption=screen.text,
                has_spoiler=media.spoiler,
                reply_markup=screen.markup,
            )
        return await self._bot.send_video(
            chat_id=self._chat_id,
            video=media.file_id,
            caption=screen.text,
            has_spoiler=media.spoiler,
            reply_markup=screen.markup,
        )

    def _reference(self, screen: Screen, message_id: int) -> ScreenRef:
        media = screen.media
        return ScreenRef(
            chat_id=self._chat_id,
            message_id=message_id,
            kind=_kind(screen),
            id=screen.id,
            args=dict(screen.args),
            file_id=media.file_id if media else None,
            spoiler=media.spoiler if media else False,
            reply=isinstance(screen.markup, ReplyKeyboardMarkup),
            error=screen.error,
        )

    async def _delete_old(self, current: ScreenRef | None, sent: Message) -> None:
        if current is None:
            return
        if (current.chat_id, current.message_id) == (sent.chat.id, sent.message_id):
            return
        with suppress(TelegramAPIError):
            await self._bot.delete_message(chat_id=current.chat_id, message_id=current.message_id)

    async def _remember(
        self,
        screen: Screen,
        current: ScreenRef | None,
        reference: ScreenRef | None,
        data: dict[str, Any],
    ) -> None:
        """Write the new ``screen`` reference and apply the navigation mode."""
        if reference is None:  # RenderMode.SEND: the current screen and the stack stay as they are
            return
        nav = NavStack.from_raw(data.get(NAV_KEY))
        if screen.nav is NavMode.RESET:
            nav.clear()
        elif screen.nav is NavMode.PUSH and (point := self._point_to_push(current, reference)):
            nav.push(point)
        await self._state.update_data({SCREEN_KEY: reference.to_raw(), NAV_KEY: nav.to_raw()})

    @staticmethod
    def _point_to_push(current: ScreenRef | None, new: ScreenRef) -> NavPoint | None:
        """The screen being left, unless going back to it would make no sense.

        Error screens cannot be rebuilt, and the same screen twice is no step back.
        """
        if current is None or current.error:
            return None
        if (current.id, current.args) == (new.id, new.args):
            return None
        return NavPoint(current.id, dict(current.args))

    async def _delete_user_message(self) -> None:
        """Keep the chat tidy: the message that caused the screen is removed."""
        if isinstance(self._event, Message):
            with suppress(TelegramAPIError):
                await self._event.delete()
