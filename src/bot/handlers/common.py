"""Commands ``/start /menu /help /cancel``.

Commands interrupt any FSM state, so every handler of this router matches ``StateFilter("*")``.
"""

from aiogram import Router
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from bot.keyboards.texts import HELP_TEXT, HOME_TEXT, START_STUB_TEXT

router = Router(name="common")
router.message.filter(StateFilter("*"))
router.callback_query.filter(StateFilter("*"))


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(START_STUB_TEXT)


@router.message(Command("menu"))
async def cmd_menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(HOME_TEXT)


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(HOME_TEXT)


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(HELP_TEXT)
