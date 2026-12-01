"""Keys of the FSM data shared by the whole bot and the helpers that reset parts of it.

The FSM data has two layers. The session keys live as long as the user talks to the bot and
survive a reset of the form: ``screen`` (the message the bot edits), ``nav`` (the back stack),
``streak`` (repeating errors). The ``form`` key is the draft of the form being filled in, and
together with the FSM state it is cleared when a form is left.

Everything stored here must be serializable (int, str, bool, list, dict).
"""

from typing import Final

from aiogram.fsm.context import FSMContext

SCREEN_KEY: Final = "screen"
NAV_KEY: Final = "nav"
FORM_KEY: Final = "form"
STREAK_KEY: Final = "streak"


async def clear_form(state: FSMContext) -> None:
    """Reset the FSM state and the form draft; the session keys stay."""
    await state.set_state(None)
    data = await state.get_data()
    if FORM_KEY in data:
        del data[FORM_KEY]
        await state.set_data(data)
