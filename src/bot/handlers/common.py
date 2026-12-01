"""Commands ``/start /menu /help /cancel`` and the ``Nav:*`` buttons.

Commands and navigation interrupt any form, so every handler of this router matches
``StateFilter("*")``. Leaving a form resets the FSM state and the ``form`` key only; the
session keys (``screen``, ``nav``, ...) stay, see :mod:`bot.states.session`.
"""

import dataclasses

from aiogram import F, Router
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.exceptions.base import InternalError
from bot.keyboards.callbacks import NavCb
from bot.keyboards.texts import HELP_TEXT, START_STUB_TEXT
from bot.states.session import FORM_KEY, NAV_KEY, clear_form
from bot.ui.navigation import HOME_SCREEN_ID, UNSAVED_SCREEN_ID, NavStack, registry
from bot.ui.renderer import Renderer
from bot.ui.screens import NavMode, ScreenContext

router = Router(name="common")
router.message.filter(StateFilter("*"))
router.callback_query.filter(StateFilter("*"))


async def show_home(ctx: ScreenContext, ui: Renderer) -> None:
    """Leave any form and show the main menu."""
    await clear_form(ctx.state)
    screen = await registry.build(HOME_SCREEN_ID, ctx)
    if screen is None:
        raise InternalError("The main menu screen is not registered")
    await ui.show(screen)


async def go_back(ctx: ScreenContext, ui: Renderer) -> None:
    """Show the previous screen of the stack, rebuilt from the registry.

    Every pop is saved before the screen is built: if the builder fails, the failing entry is
    gone and the error screen leads back to a working one. Entries of screens that no longer
    exist are skipped; an empty stack means the main menu.
    """
    stack = NavStack.from_raw((await ctx.state.get_data()).get(NAV_KEY))
    while (point := stack.pop()) is not None:
        await ctx.state.update_data({NAV_KEY: stack.to_raw()})
        screen = await registry.build(point.screen_id, ctx, point.args)
        if screen is not None:
            await ui.show(dataclasses.replace(screen, nav=NavMode.REPLACE))
            return
    await show_home(ctx, ui)


async def stay_in_form(ctx: ScreenContext, ui: Renderer) -> None:
    """Redraw the current step of the form, found by the FSM state."""
    screen_id = registry.screen_for_state(await ctx.state.get_state())
    screen = await registry.build(screen_id, ctx) if screen_id else None
    if screen is None:
        await show_home(ctx, ui)
        return
    await ui.show(dataclasses.replace(screen, nav=NavMode.REPLACE))


async def cancel_form(ctx: ScreenContext, ui: Renderer) -> None:
    """Leave the form; ask first if it holds unsaved changes."""
    form = (await ctx.state.get_data()).get(FORM_KEY)
    if isinstance(form, dict) and form.get("dirty") is True:
        screen = await registry.build(UNSAVED_SCREEN_ID, ctx)
        if screen is None:
            raise InternalError("The unsaved changes screen is not registered")
        await ui.show(screen)
        return
    await clear_form(ctx.state)
    await go_back(ctx, ui)


def _context(user_id: int, state: FSMContext) -> ScreenContext:
    return ScreenContext(state=state, user_id=user_id)


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await clear_form(state)
    await message.answer(START_STUB_TEXT)


@router.message(Command("menu"))
async def cmd_menu(message: Message, state: FSMContext, ui: Renderer) -> None:
    await show_home(_context(message.chat.id, state), ui)


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext, ui: Renderer) -> None:
    """Reset the form and return to the previous screen (the main menu if there is none)."""
    await clear_form(state)
    await go_back(_context(message.chat.id, state), ui)


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(HELP_TEXT)


@router.callback_query(NavCb.filter(F.a == "back"))
async def nav_back(callback: CallbackQuery, state: FSMContext, ui: Renderer) -> None:
    await callback.answer()
    await go_back(_context(callback.from_user.id, state), ui)


@router.callback_query(NavCb.filter(F.a == "home"))
async def nav_home(callback: CallbackQuery, state: FSMContext, ui: Renderer) -> None:
    await callback.answer()
    await show_home(_context(callback.from_user.id, state), ui)


@router.callback_query(NavCb.filter(F.a == "cancel"))
async def nav_cancel(callback: CallbackQuery, state: FSMContext, ui: Renderer) -> None:
    await callback.answer()
    await cancel_form(_context(callback.from_user.id, state), ui)


@router.callback_query(NavCb.filter(F.a == "exit"))
async def nav_exit(callback: CallbackQuery, state: FSMContext, ui: Renderer) -> None:
    await callback.answer()
    ctx = _context(callback.from_user.id, state)
    await clear_form(state)
    await go_back(ctx, ui)


@router.callback_query(NavCb.filter(F.a == "stay"))
async def nav_stay(callback: CallbackQuery, state: FSMContext, ui: Renderer) -> None:
    await callback.answer()
    await stay_in_form(_context(callback.from_user.id, state), ui)


@router.callback_query(NavCb.filter(F.a == "noop"))
async def nav_noop(callback: CallbackQuery) -> None:
    await callback.answer()
