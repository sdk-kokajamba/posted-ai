"""Tests for Screen, the back stack and the registry of screen builders."""

import pytest
from aiogram.fsm.context import FSMContext

from bot.ui.navigation import (
    HOME_SCREEN_ID,
    MAX_DEPTH,
    UNSAVED_SCREEN_ID,
    NavPoint,
    NavStack,
    ScreenRegistry,
    registry,
)
from bot.ui.screens import NavMode, RenderMode, Screen, ScreenContext


def point(screen_id: str, **args: int | str) -> NavPoint:
    return NavPoint(screen_id, dict(args))


def test_screen_defaults() -> None:
    screen = Screen(id="S-X", text="Текст")

    assert screen.render is RenderMode.EDIT
    assert screen.nav is NavMode.PUSH
    assert screen.markup is None
    assert screen.media is None
    assert screen.error is False
    assert dict(screen.args) == {}


def test_screen_accepts_up_to_four_args() -> None:
    Screen(id="S-X", text="t", args={"a": 1, "b": "x", "c": 3, "d": 4})

    with pytest.raises(ValueError, match="at most 4"):
        Screen(id="S-X", text="t", args={"a": 1, "b": 2, "c": 3, "d": 4, "e": 5})


@pytest.mark.parametrize("value", [1.5, None, [1], True, {"a": 1}])
def test_screen_args_must_be_ints_or_strings(value: object) -> None:
    with pytest.raises(ValueError, match="int or a str"):
        Screen(id="S-X", text="t", args={"a": value})  # type: ignore[dict-item]


def test_stack_is_last_in_first_out() -> None:
    stack = NavStack()
    stack.push(point("A"))
    stack.push(point("B", id=2))

    assert len(stack) == 2
    assert stack.pop() == point("B", id=2)
    assert stack.pop() == point("A")
    assert stack.pop() is None
    assert not stack


def test_stack_drops_the_oldest_point_when_full() -> None:
    stack = NavStack()
    for number in range(MAX_DEPTH + 3):
        stack.push(point(f"S{number}"))

    assert len(stack) == MAX_DEPTH
    assert stack.points[0] == point("S3")
    assert stack.points[-1] == point(f"S{MAX_DEPTH + 2}")


def test_stack_limits_the_points_it_is_created_with() -> None:
    stack = NavStack(point(f"S{n}") for n in range(MAX_DEPTH + 2))

    assert len(stack) == MAX_DEPTH


def test_clear_empties_the_stack() -> None:
    stack = NavStack([point("A"), point("B")])

    stack.clear()

    assert len(stack) == 0


def test_stack_survives_a_round_trip_through_fsm_data() -> None:
    stack = NavStack([point("A", id=1, name="x"), point("B")])

    restored = NavStack.from_raw(stack.to_raw())

    assert restored.points == stack.points


def test_raw_stack_is_plain_json() -> None:
    raw = NavStack([point("A", id=1)]).to_raw()

    assert raw == [{"id": "A", "args": {"id": 1}}]


@pytest.mark.parametrize("raw", [None, "x", 5, {"id": "A"}, [None], [{"id": 1, "args": {}}]])
def test_malformed_stack_data_gives_an_empty_stack(raw: object) -> None:
    assert len(NavStack.from_raw(raw)) == 0


def test_invalid_points_are_skipped_but_valid_ones_kept() -> None:
    raw = [
        {"id": "A", "args": {"id": 1}},
        {"id": "B", "args": {"id": 1.5}},
        "garbage",
        {"id": "C", "args": {}},
    ]

    assert NavStack.from_raw(raw).points == (point("A", id=1), point("C"))


async def test_registry_builds_a_screen_from_its_id_and_args(fsm_state: FSMContext) -> None:
    screens = ScreenRegistry()

    @screens.register("S-CARD")
    async def build_card(ctx: ScreenContext, id: int) -> Screen:
        return Screen(id="S-CARD", text=f"Карточка {id} для {ctx.user_id}", args={"id": id})

    ctx = ScreenContext(state=fsm_state, user_id=7)
    screen = await screens.build("S-CARD", ctx, {"id": 5})

    assert screen is not None
    assert screen.text == "Карточка 5 для 7"
    assert dict(screen.args) == {"id": 5}


async def test_registry_returns_none_for_unknown_ids(fsm_state: FSMContext) -> None:
    ctx = ScreenContext(state=fsm_state, user_id=7)

    assert await ScreenRegistry().build("S-GONE", ctx) is None


def test_registry_rejects_duplicate_ids() -> None:
    screens = ScreenRegistry()

    @screens.register("S-X")
    async def first(ctx: ScreenContext) -> Screen:
        return Screen(id="S-X", text="1")

    with pytest.raises(ValueError, match="already registered"):

        @screens.register("S-X")
        async def second(ctx: ScreenContext) -> Screen:
            return Screen(id="S-X", text="2")


def test_form_screens_are_found_by_fsm_state() -> None:
    screens = ScreenRegistry()

    @screens.register("S-STEP", state="Form:name")
    async def step(ctx: ScreenContext) -> Screen:
        return Screen(id="S-STEP", text="Шаг")

    assert screens.screen_for_state("Form:name") == "S-STEP"
    assert screens.screen_for_state("Form:other") is None
    assert screens.screen_for_state(None) is None
    assert "S-STEP" in screens
    assert "S-OTHER" not in screens


def test_one_fsm_state_belongs_to_one_screen() -> None:
    screens = ScreenRegistry()

    @screens.register("S-ONE", state="Form:name")
    async def one(ctx: ScreenContext) -> Screen:
        return Screen(id="S-ONE", text="1")

    with pytest.raises(ValueError, match="already tied"):

        @screens.register("S-TWO", state="Form:name")
        async def two(ctx: ScreenContext) -> Screen:
            return Screen(id="S-TWO", text="2")


async def test_home_screen_resets_the_stack_and_replaces_the_message(fsm_state: FSMContext) -> None:
    screen = await registry.build(HOME_SCREEN_ID, ScreenContext(state=fsm_state, user_id=1))

    assert screen is not None
    assert screen.id == HOME_SCREEN_ID
    assert screen.nav is NavMode.RESET
    assert screen.render is RenderMode.REPLACE


async def test_unsaved_screen_asks_before_leaving(fsm_state: FSMContext) -> None:
    screen = await registry.build(UNSAVED_SCREEN_ID, ScreenContext(state=fsm_state, user_id=1))

    assert screen is not None
    assert screen.nav is NavMode.REPLACE
    assert screen.markup is not None
    callbacks = [
        button.callback_data
        for row in screen.markup.inline_keyboard  # type: ignore[union-attr]
        for button in row
    ]
    assert callbacks == ["nv:exit", "nv:stay"]
