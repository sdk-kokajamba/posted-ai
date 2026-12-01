"""``Screen``: the description of what the user should see, built by screen builders.

A builder is an async function ``(ctx, **args) -> Screen`` registered in
:mod:`bot.ui.navigation`. It re-reads whatever it shows, so the same ``id`` and ``args`` can
be rebuilt at any time (going back, repeating a step after an error).
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal

from aiogram.fsm.context import FSMContext
from aiogram.types import InlineKeyboardMarkup, ReplyKeyboardMarkup

MAX_ARGS = 4

type ArgValue = int | str


class RenderMode(StrEnum):
    """How the screen gets onto the chat."""

    EDIT = "edit"  # edit the current screen message in place
    REPLACE = "replace"  # send a new message, then delete the old one
    SEND = "send"  # send a new message and leave the current screen alone


class NavMode(StrEnum):
    """What happens to the back stack."""

    PUSH = "push"  # the screen being left goes onto the stack
    REPLACE = "replace"  # the stack stays as it is (the next step of the same flow)
    RESET = "reset"  # the stack is emptied (the main menu)


@dataclass(frozen=True, slots=True)
class MediaRef:
    """A photo or a video that is the body of the screen; the text becomes its caption."""

    kind: Literal["photo", "video"]
    file_id: str
    spoiler: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class Screen:
    """One screen of the bot.

    ``args`` identify what the screen shows (at most four ints or strings); together with
    ``id`` they are what the back stack stores. ``text`` is HTML. ``markup`` is an inline
    keyboard, or a reply keyboard for the main menu. ``error`` marks error screens: they are
    always sent as new messages and never pushed onto the stack.
    """

    id: str
    text: str
    args: Mapping[str, ArgValue] = field(default_factory=dict)
    markup: InlineKeyboardMarkup | ReplyKeyboardMarkup | None = None
    media: MediaRef | None = None
    render: RenderMode = RenderMode.EDIT
    nav: NavMode = NavMode.PUSH
    error: bool = False

    def __post_init__(self) -> None:
        if len(self.args) > MAX_ARGS:
            raise ValueError(f"A screen takes at most {MAX_ARGS} args, got {len(self.args)}")
        for name, value in self.args.items():
            if isinstance(value, bool) or not isinstance(value, int | str):
                raise ValueError(f"Screen arg {name!r} must be an int or a str")


@dataclass(frozen=True, slots=True, kw_only=True)
class ScreenContext:
    """What a screen builder may use besides its own args.

    ``extra`` carries the per-update objects of the middlewares (the service bundle, the user,
    the time zone) once they exist; builders read them from there.
    """

    state: FSMContext
    user_id: int
    extra: Mapping[str, Any] = field(default_factory=dict)
