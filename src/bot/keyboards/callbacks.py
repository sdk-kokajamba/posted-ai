"""Callback data factories, one per section.

Telegram limits callback data to 64 bytes, so every factory has the same short fields:
``a`` is the action, ``id`` and ``ref`` are database ids, ``p`` is a page number and ``v`` is a
small variant or value. Unused fields keep their defaults. Never put free text, names or
timestamps into callback data.
"""

from typing import Annotated, Literal

from aiogram.filters.callback_data import CallbackData
from pydantic import Field

# At most 10 ASCII letters and underscores, e.g. ``list``, ``edit_post``.
Action = Annotated[str, Field(max_length=10, pattern=r"^[a-z_]+$")]

NavAction = Literal["back", "home", "cancel", "exit", "stay", "noop"]


class NavCb(CallbackData, prefix="nv"):
    """Navigation: back, to the main menu, cancel a form, leave without saving, stay, no-op."""

    a: NavAction


class OnbCb(CallbackData, prefix="ob"):
    """Onboarding."""

    a: Action
    id: int = 0
    ref: int = 0
    p: int = 1
    v: int = 0


class ChCb(CallbackData, prefix="ch"):
    """Channels."""

    a: Action
    id: int = 0
    ref: int = 0
    p: int = 1
    v: int = 0


class PrCb(CallbackData, prefix="pr"):
    """Prompts."""

    a: Action
    id: int = 0
    ref: int = 0
    p: int = 1
    v: int = 0


class ApCb(CallbackData, prefix="ap"):
    """Autoposts."""

    a: Action
    id: int = 0
    ref: int = 0
    p: int = 1
    v: int = 0


class PoCb(CallbackData, prefix="po"):
    """Posts."""

    a: Action
    id: int = 0
    ref: int = 0
    p: int = 1
    v: int = 0


class MnCb(CallbackData, prefix="mn"):
    """Manual post creation."""

    a: Action
    id: int = 0
    ref: int = 0
    p: int = 1
    v: int = 0


class MdCb(CallbackData, prefix="md"):
    """Moderation."""

    a: Action
    id: int = 0
    ref: int = 0
    p: int = 1
    v: int = 0


class StCb(CallbackData, prefix="st"):
    """Settings."""

    a: Action
    id: int = 0
    ref: int = 0
    p: int = 1
    v: int = 0
