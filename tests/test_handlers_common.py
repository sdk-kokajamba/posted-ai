"""Tests for the commands and the navigation buttons, called directly."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram.fsm.context import FSMContext

from bot.exceptions.base import InternalError
from bot.handlers import common
from bot.handlers.common import (
    cmd_cancel,
    cmd_help,
    cmd_menu,
    cmd_start,
    nav_back,
    nav_cancel,
    nav_exit,
    nav_home,
    nav_noop,
    nav_stay,
)
from bot.keyboards.texts import HELP_TEXT, START_STUB_TEXT
from bot.states.session import FORM_KEY, NAV_KEY, SCREEN_KEY
from bot.ui.navigation import HOME_SCREEN_ID, UNSAVED_SCREEN_ID, NavPoint, NavStack, ScreenRegistry
from bot.ui.screens import NavMode, RenderMode, Screen, ScreenContext

USER_ID = 7


@pytest.fixture
def screens(monkeypatch: pytest.MonkeyPatch) -> ScreenRegistry:
    """A registry with a few test screens in place of the global one."""
    registry = ScreenRegistry()

    @registry.register(HOME_SCREEN_ID)
    async def home(ctx: ScreenContext) -> Screen:
        return Screen(id=HOME_SCREEN_ID, text="Меню", render=RenderMode.REPLACE, nav=NavMode.RESET)

    @registry.register(UNSAVED_SCREEN_ID)
    async def unsaved(ctx: ScreenContext) -> Screen:
        return Screen(id=UNSAVED_SCREEN_ID, text="Выйти?", nav=NavMode.REPLACE)

    @registry.register("S-LIST")
    async def listing(ctx: ScreenContext, p: int = 1) -> Screen:
        return Screen(id="S-LIST", text=f"Список {p}", args={"p": p}, nav=NavMode.PUSH)

    @registry.register("S-STEP", state="Form:name")
    async def step(ctx: ScreenContext) -> Screen:
        return Screen(id="S-STEP", text="Шаг", nav=NavMode.PUSH)

    monkeypatch.setattr(common, "registry", registry)
    return registry


@pytest.fixture
def ui() -> AsyncMock:
    return AsyncMock()


def make_callback() -> SimpleNamespace:
    return SimpleNamespace(answer=AsyncMock(), from_user=SimpleNamespace(id=USER_ID))


def make_message() -> SimpleNamespace:
    return SimpleNamespace(answer=AsyncMock(), chat=SimpleNamespace(id=USER_ID))


async def set_stack(state: FSMContext, *points: NavPoint) -> None:
    await state.update_data({NAV_KEY: NavStack(points).to_raw()})


async def stack_of(state: FSMContext) -> tuple[NavPoint, ...]:
    return NavStack.from_raw((await state.get_data()).get(NAV_KEY)).points


async def start_form(state: FSMContext, *, dirty: bool = False) -> None:
    await state.set_state("Form:name")
    await state.update_data(
        {FORM_KEY: {"name": "draft", "dirty": dirty}, SCREEN_KEY: {"id": "S-STEP"}}
    )


def shown(ui: AsyncMock) -> Screen:
    ui.show.assert_awaited_once()
    return ui.show.await_args.args[0]


# ------------------------------------------------------------------------------- commands


async def test_start_answers_with_the_stub_and_leaves_the_form(fsm_state: FSMContext) -> None:
    message = make_message()
    await start_form(fsm_state)
    await set_stack(fsm_state, NavPoint("S-LIST", {}))

    await cmd_start(message, fsm_state)  # type: ignore[arg-type]

    message.answer.assert_awaited_once_with(START_STUB_TEXT)
    data = await fsm_state.get_data()
    assert await fsm_state.get_state() is None
    assert FORM_KEY not in data
    assert NAV_KEY in data and SCREEN_KEY in data, "the session keys survive a reset of the form"


async def test_help_answers_with_the_help_text() -> None:
    message = make_message()

    await cmd_help(message)  # type: ignore[arg-type]

    message.answer.assert_awaited_once_with(HELP_TEXT)


def test_help_lists_every_registered_command() -> None:
    for command in ("/menu", "/cancel", "/help"):
        assert command in HELP_TEXT


async def test_menu_leaves_the_form_and_shows_the_main_menu(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry
) -> None:
    await start_form(fsm_state)

    await cmd_menu(make_message(), fsm_state, ui)  # type: ignore[arg-type]

    assert shown(ui).id == HOME_SCREEN_ID
    assert await fsm_state.get_state() is None
    assert FORM_KEY not in await fsm_state.get_data()


async def test_cancel_resets_the_form_and_shows_the_previous_screen(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry
) -> None:
    await start_form(fsm_state)
    await set_stack(fsm_state, NavPoint("S-LIST", {"p": 4}))

    await cmd_cancel(make_message(), fsm_state, ui)  # type: ignore[arg-type]

    screen = shown(ui)
    assert (screen.id, screen.text) == ("S-LIST", "Список 4")
    assert await fsm_state.get_state() is None
    assert FORM_KEY not in await fsm_state.get_data()


async def test_cancel_with_nothing_to_go_back_to_shows_the_main_menu(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry
) -> None:
    await start_form(fsm_state)

    await cmd_cancel(make_message(), fsm_state, ui)  # type: ignore[arg-type]

    assert shown(ui).id == HOME_SCREEN_ID


async def test_cancel_does_not_ask_about_unsaved_changes(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry
) -> None:
    await start_form(fsm_state, dirty=True)

    await cmd_cancel(make_message(), fsm_state, ui)  # type: ignore[arg-type]

    assert shown(ui).id != UNSAVED_SCREEN_ID


# --------------------------------------------------------------------------------- back


async def test_back_shows_the_previous_screen_rebuilt_from_its_args(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry
) -> None:
    callback = make_callback()
    await set_stack(fsm_state, NavPoint("S-LIST", {"p": 1}), NavPoint("S-LIST", {"p": 3}))

    await nav_back(callback, fsm_state, ui)  # type: ignore[arg-type]

    callback.answer.assert_awaited_once_with()
    screen = shown(ui)
    assert screen.text == "Список 3"
    assert screen.nav is NavMode.REPLACE, "going back must not push the screen being left"
    assert await stack_of(fsm_state) == (NavPoint("S-LIST", {"p": 1}),)


async def test_back_skips_screens_that_no_longer_exist(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry
) -> None:
    await set_stack(fsm_state, NavPoint("S-LIST", {"p": 2}), NavPoint("S-REMOVED", {}))

    await nav_back(make_callback(), fsm_state, ui)  # type: ignore[arg-type]

    assert shown(ui).text == "Список 2"
    assert await stack_of(fsm_state) == ()


async def test_back_from_an_empty_stack_goes_to_the_main_menu(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry
) -> None:
    await nav_back(make_callback(), fsm_state, ui)  # type: ignore[arg-type]

    assert shown(ui).id == HOME_SCREEN_ID


async def test_back_goes_to_the_main_menu_when_only_stale_entries_remain(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry
) -> None:
    await set_stack(fsm_state, NavPoint("S-GONE", {}), NavPoint("S-ALSO-GONE", {}))

    await nav_back(make_callback(), fsm_state, ui)  # type: ignore[arg-type]

    assert shown(ui).id == HOME_SCREEN_ID
    assert await stack_of(fsm_state) == ()


async def test_a_failing_screen_is_removed_from_the_stack_before_the_error(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry
) -> None:
    @screens.register("S-BROKEN")
    async def broken(ctx: ScreenContext) -> Screen:
        raise InternalError("the card was deleted")

    await set_stack(fsm_state, NavPoint("S-LIST", {"p": 1}), NavPoint("S-BROKEN", {}))

    with pytest.raises(InternalError):
        await nav_back(make_callback(), fsm_state, ui)  # type: ignore[arg-type]

    assert await stack_of(fsm_state) == (NavPoint("S-LIST", {"p": 1}),)


# ---------------------------------------------------------------------------------- home


async def test_home_resets_the_form_and_shows_the_main_menu(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry
) -> None:
    callback = make_callback()
    await start_form(fsm_state)

    await nav_home(callback, fsm_state, ui)  # type: ignore[arg-type]

    callback.answer.assert_awaited_once_with()
    screen = shown(ui)
    assert (screen.id, screen.nav) == (HOME_SCREEN_ID, NavMode.RESET)
    assert await fsm_state.get_state() is None
    assert FORM_KEY not in await fsm_state.get_data()


async def test_a_missing_main_menu_is_a_defect(
    fsm_state: FSMContext, ui: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(common, "registry", ScreenRegistry())

    with pytest.raises(InternalError, match="main menu"):
        await nav_home(make_callback(), fsm_state, ui)  # type: ignore[arg-type]


# --------------------------------------------------------------------------------- cancel


async def test_cancel_with_unsaved_changes_asks_first(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry
) -> None:
    await start_form(fsm_state, dirty=True)
    await set_stack(fsm_state, NavPoint("S-LIST", {"p": 1}))

    await nav_cancel(make_callback(), fsm_state, ui)  # type: ignore[arg-type]

    assert shown(ui).id == UNSAVED_SCREEN_ID
    assert await fsm_state.get_state() == "Form:name", "nothing is reset before the answer"
    assert (await fsm_state.get_data())[FORM_KEY]["name"] == "draft"
    assert await stack_of(fsm_state) == (NavPoint("S-LIST", {"p": 1}),)


async def test_cancel_without_changes_leaves_the_form_and_goes_back(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry
) -> None:
    await start_form(fsm_state, dirty=False)
    await set_stack(fsm_state, NavPoint("S-LIST", {"p": 2}))

    await nav_cancel(make_callback(), fsm_state, ui)  # type: ignore[arg-type]

    assert shown(ui).text == "Список 2"
    assert await fsm_state.get_state() is None
    assert FORM_KEY not in await fsm_state.get_data()


async def test_cancel_without_a_form_just_goes_back(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry
) -> None:
    await set_stack(fsm_state, NavPoint("S-LIST", {"p": 5}))

    await nav_cancel(make_callback(), fsm_state, ui)  # type: ignore[arg-type]

    assert shown(ui).text == "Список 5"


@pytest.mark.parametrize("dirty", [None, "yes", 1, 0])
async def test_only_a_true_dirty_flag_counts_as_unsaved(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry, dirty: object
) -> None:
    await fsm_state.set_state("Form:name")
    await fsm_state.update_data({FORM_KEY: {"dirty": dirty}})

    await nav_cancel(make_callback(), fsm_state, ui)  # type: ignore[arg-type]

    assert shown(ui).id == HOME_SCREEN_ID


async def test_cancel_with_a_missing_unsaved_screen_is_a_defect(
    fsm_state: FSMContext, ui: AsyncMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(common, "registry", ScreenRegistry())
    await start_form(fsm_state, dirty=True)

    with pytest.raises(InternalError, match="unsaved"):
        await nav_cancel(make_callback(), fsm_state, ui)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------- exit / stay


async def test_exit_throws_the_changes_away_and_goes_back(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry
) -> None:
    await start_form(fsm_state, dirty=True)
    await set_stack(fsm_state, NavPoint("S-LIST", {"p": 2}))

    await nav_exit(make_callback(), fsm_state, ui)  # type: ignore[arg-type]

    assert shown(ui).text == "Список 2"
    assert await fsm_state.get_state() is None
    assert FORM_KEY not in await fsm_state.get_data()


async def test_stay_redraws_the_step_of_the_form(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry
) -> None:
    callback = make_callback()
    await start_form(fsm_state, dirty=True)
    await set_stack(fsm_state, NavPoint("S-LIST", {"p": 1}))

    await nav_stay(callback, fsm_state, ui)  # type: ignore[arg-type]

    callback.answer.assert_awaited_once_with()
    screen = shown(ui)
    assert (screen.id, screen.nav) == ("S-STEP", NavMode.REPLACE)
    assert await fsm_state.get_state() == "Form:name"
    assert (await fsm_state.get_data())[FORM_KEY]["name"] == "draft"
    assert await stack_of(fsm_state) == (NavPoint("S-LIST", {"p": 1}),)


async def test_stay_without_a_known_step_goes_to_the_main_menu(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry
) -> None:
    await fsm_state.set_state("Form:unknown")

    await nav_stay(make_callback(), fsm_state, ui)  # type: ignore[arg-type]

    assert shown(ui).id == HOME_SCREEN_ID


async def test_stay_without_a_form_goes_to_the_main_menu(
    fsm_state: FSMContext, ui: AsyncMock, screens: ScreenRegistry
) -> None:
    await nav_stay(make_callback(), fsm_state, ui)  # type: ignore[arg-type]

    assert shown(ui).id == HOME_SCREEN_ID


# ---------------------------------------------------------------------------------- noop


async def test_noop_only_stops_the_spinner() -> None:
    callback = make_callback()

    await nav_noop(callback)  # type: ignore[arg-type]

    callback.answer.assert_awaited_once_with()
