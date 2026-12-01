"""Tests for the Renderer, with a mocked bot and a real FSM context."""

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiogram import types
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.fsm.context import FSMContext
from aiogram.methods import DeleteMessage, EditMessageText

from bot.states.session import NAV_KEY, SCREEN_KEY
from bot.ui.navigation import NavPoint, NavStack
from bot.ui.renderer import Renderer, ScreenRef
from bot.ui.screens import MediaRef, NavMode, RenderMode, Screen

CHAT_ID = 100


def sent_message(message_id: int) -> MagicMock:
    message = MagicMock(spec=types.Message)
    message.message_id = message_id
    message.chat = MagicMock(id=CHAT_ID)
    return message


def make_bot(*message_ids: int) -> AsyncMock:
    """A bot whose send_* methods return messages with the given ids, one after another."""
    bot = AsyncMock()
    messages = [sent_message(number) for number in message_ids]
    bot.send_message.side_effect = list(messages)
    bot.send_photo.side_effect = list(messages)
    bot.send_video.side_effect = list(messages)
    return bot


def user_message(chat_id: int = CHAT_ID) -> MagicMock:
    message = MagicMock(spec=types.Message)
    message.chat = MagicMock(id=chat_id)
    message.delete = AsyncMock()
    return message


def button_press(chat_id: int = CHAT_ID) -> MagicMock:
    callback = MagicMock(spec=types.CallbackQuery)
    callback.message = MagicMock(spec=types.Message)
    callback.message.chat = MagicMock(id=chat_id)
    callback.from_user = MagicMock(id=chat_id)
    return callback


def text_screen(screen_id: str = "S-A", **overrides: Any) -> Screen:
    return Screen(id=screen_id, text=f"Экран {screen_id}", **overrides)


def bad_request(message: str) -> TelegramBadRequest:
    return TelegramBadRequest(method=EditMessageText(text="x"), message=f"Bad Request: {message}")


async def remember(state: FSMContext, reference: ScreenRef, *nav: NavPoint) -> None:
    await state.update_data({SCREEN_KEY: reference.to_raw(), NAV_KEY: NavStack(nav).to_raw()})


def reference(message_id: int = 10, **overrides: Any) -> ScreenRef:
    values: dict[str, Any] = {
        "chat_id": CHAT_ID,
        "message_id": message_id,
        "kind": "text",
        "id": "S-OLD",
        "args": {},
    }
    return ScreenRef(**{**values, **overrides})


async def stored_reference(state: FSMContext) -> ScreenRef | None:
    return ScreenRef.from_raw((await state.get_data()).get(SCREEN_KEY))


async def stored_stack(state: FSMContext) -> NavStack:
    return NavStack.from_raw((await state.get_data()).get(NAV_KEY))


def test_reference_round_trip() -> None:
    original = reference(5, kind="photo", file_id="abc", spoiler=True, reply=True, error=True)

    assert ScreenRef.from_raw(original.to_raw()) == original


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "x",
        {},
        {"chat_id": 1, "message_id": 2, "kind": "gif", "id": "S", "args": {}},
        {"chat_id": "1", "message_id": 2, "kind": "text", "id": "S", "args": {}},
        {"chat_id": 1, "message_id": 2, "kind": "text", "id": 5, "args": {}},
        {"chat_id": 1, "message_id": 2, "kind": "text", "id": "S", "args": {"a": 1.5}},
        {"chat_id": 1, "message_id": 2, "kind": "text", "id": "S"},
    ],
)
def test_malformed_reference_is_ignored(raw: object) -> None:
    assert ScreenRef.from_raw(raw) is None


async def test_first_screen_is_sent_and_remembered(fsm_state: FSMContext) -> None:
    bot = make_bot(11)

    result = await Renderer(bot, button_press(), fsm_state).show(text_screen("S-A", args={"id": 3}))

    bot.send_message.assert_awaited_once()
    assert bot.send_message.await_args.kwargs["chat_id"] == CHAT_ID
    assert bot.send_message.await_args.kwargs["text"] == "Экран S-A"
    bot.edit_message_text.assert_not_awaited()
    stored = await stored_reference(fsm_state)
    assert stored == result == reference(11, id="S-A", args={"id": 3})


async def test_markup_is_sent_with_the_screen(fsm_state: FSMContext) -> None:
    bot = make_bot(11)
    markup = types.InlineKeyboardMarkup(inline_keyboard=[])

    await Renderer(bot, button_press(), fsm_state).show(text_screen(markup=markup))

    assert bot.send_message.await_args.kwargs["reply_markup"] is markup


async def test_screen_is_edited_in_place(fsm_state: FSMContext) -> None:
    await remember(fsm_state, reference(10))
    bot = make_bot()

    result = await Renderer(bot, button_press(), fsm_state).show(text_screen("S-NEW"))

    bot.edit_message_text.assert_awaited_once_with(
        text="Экран S-NEW", chat_id=CHAT_ID, message_id=10, reply_markup=None
    )
    bot.send_message.assert_not_awaited()
    bot.delete_message.assert_not_awaited()
    assert result == reference(10, id="S-NEW")
    assert await stored_reference(fsm_state) == result


async def test_a_media_screen_edits_the_caption(fsm_state: FSMContext) -> None:
    media = MediaRef("photo", "file-1")
    await remember(fsm_state, reference(10, kind="photo", file_id="file-1"))
    bot = make_bot()

    await Renderer(bot, button_press(), fsm_state).show(text_screen(media=media))

    bot.edit_message_caption.assert_awaited_once()
    assert bot.edit_message_caption.await_args.kwargs["caption"] == "Экран S-A"
    bot.edit_message_text.assert_not_awaited()


async def test_unmodified_message_counts_as_shown(fsm_state: FSMContext) -> None:
    await remember(fsm_state, reference(10))
    bot = make_bot()
    bot.edit_message_text.side_effect = bad_request("message is not modified: same content")

    result = await Renderer(bot, button_press(), fsm_state).show(text_screen("S-NEW"))

    bot.send_message.assert_not_awaited()
    assert result == reference(10, id="S-NEW")


@pytest.mark.parametrize("reason", ["message to edit not found", "message can't be edited"])
async def test_a_message_that_cannot_be_edited_is_replaced(
    fsm_state: FSMContext, reason: str
) -> None:
    await remember(fsm_state, reference(10))
    bot = make_bot(11)
    bot.edit_message_text.side_effect = bad_request(reason)

    result = await Renderer(bot, button_press(), fsm_state).show(text_screen("S-NEW"))

    bot.send_message.assert_awaited_once()
    bot.delete_message.assert_awaited_once_with(chat_id=CHAT_ID, message_id=10)
    assert result == reference(11, id="S-NEW")


async def test_other_edit_errors_are_not_hidden(fsm_state: FSMContext) -> None:
    await remember(fsm_state, reference(10))
    bot = make_bot(11)
    bot.edit_message_text.side_effect = bad_request("can't parse entities")

    with pytest.raises(TelegramBadRequest):
        await Renderer(bot, button_press(), fsm_state).show(text_screen())

    bot.send_message.assert_not_awaited()
    assert await stored_reference(fsm_state) == reference(10), "nothing is remembered on failure"


@pytest.mark.parametrize(
    ("current", "screen"),
    [
        pytest.param(None, text_screen(), id="no screen yet"),
        pytest.param(reference(10), text_screen(error=True), id="error screen"),
        pytest.param(reference(10, reply=True), text_screen(), id="old message has reply keyboard"),
        pytest.param(
            reference(10),
            text_screen(markup=types.ReplyKeyboardMarkup(keyboard=[])),
            id="new screen has reply keyboard",
        ),
        pytest.param(reference(10, chat_id=555), text_screen(), id="other chat"),
        pytest.param(
            reference(10, kind="photo", file_id="f"), text_screen(), id="media becomes text"
        ),
        pytest.param(
            reference(10), text_screen(media=MediaRef("photo", "f")), id="text becomes media"
        ),
        pytest.param(
            reference(10, kind="photo", file_id="f"),
            text_screen(media=MediaRef("video", "f")),
            id="photo becomes video",
        ),
        pytest.param(
            reference(10, kind="photo", file_id="old"),
            text_screen(media=MediaRef("photo", "new")),
            id="other file",
        ),
        pytest.param(
            reference(10, kind="photo", file_id="f", spoiler=False),
            text_screen(media=MediaRef("photo", "f", spoiler=True)),
            id="spoiler changed",
        ),
    ],
)
async def test_edit_is_replaced_by_sending_when_it_cannot_work(
    fsm_state: FSMContext, current: ScreenRef | None, screen: Screen
) -> None:
    if current is not None:
        await remember(fsm_state, current)
    bot = make_bot(11)

    await Renderer(bot, button_press(), fsm_state).show(screen)

    bot.edit_message_text.assert_not_awaited()
    bot.edit_message_caption.assert_not_awaited()
    sent = bot.send_message if screen.media is None else getattr(bot, f"send_{screen.media.kind}")
    sent.assert_awaited_once()


async def test_replacing_sends_first_and_then_deletes_the_old_message(
    fsm_state: FSMContext,
) -> None:
    await remember(fsm_state, reference(10))
    bot = make_bot(11)
    order: list[str] = []
    bot.send_message.side_effect = lambda **kwargs: (order.append("send"), sent_message(11))[1]
    bot.delete_message.side_effect = lambda **kwargs: order.append("delete")

    await Renderer(bot, button_press(), fsm_state).show(text_screen(render=RenderMode.REPLACE))

    assert order == ["send", "delete"]
    bot.delete_message.assert_awaited_once_with(chat_id=CHAT_ID, message_id=10)


async def test_failing_to_delete_the_old_message_is_not_an_error(fsm_state: FSMContext) -> None:
    await remember(fsm_state, reference(10))
    bot = make_bot(11)
    bot.delete_message.side_effect = TelegramAPIError(
        method=DeleteMessage(chat_id=1, message_id=1), message="message can't be deleted"
    )

    result = await Renderer(bot, button_press(), fsm_state).show(
        text_screen(render=RenderMode.REPLACE)
    )

    assert result == reference(11, id="S-A")


async def test_media_screens_are_sent_with_a_caption_and_spoiler(fsm_state: FSMContext) -> None:
    bot = make_bot(11, 12)
    renderer = Renderer(bot, button_press(), fsm_state)

    await renderer.show(text_screen(media=MediaRef("photo", "p1", spoiler=True)))
    await renderer.show(text_screen(media=MediaRef("video", "v1"), render=RenderMode.REPLACE))

    bot.send_photo.assert_awaited_once()
    assert bot.send_photo.await_args.kwargs["photo"] == "p1"
    assert bot.send_photo.await_args.kwargs["caption"] == "Экран S-A"
    assert bot.send_photo.await_args.kwargs["has_spoiler"] is True
    bot.send_video.assert_awaited_once()
    assert bot.send_video.await_args.kwargs["video"] == "v1"
    stored = await stored_reference(fsm_state)
    assert (stored.kind, stored.file_id, stored.spoiler) == ("video", "v1", False)  # type: ignore[union-attr]


async def test_reply_keyboard_screen_is_remembered_as_such(fsm_state: FSMContext) -> None:
    bot = make_bot(11)
    markup = types.ReplyKeyboardMarkup(keyboard=[])

    await Renderer(bot, button_press(), fsm_state).show(text_screen(markup=markup))

    stored = await stored_reference(fsm_state)
    assert stored is not None
    assert stored.reply is True


async def test_send_mode_leaves_the_current_screen_alone(fsm_state: FSMContext) -> None:
    await remember(fsm_state, reference(10), NavPoint("S-BACK", {}))
    bot = make_bot(20)

    result = await Renderer(bot, button_press(), fsm_state).show(
        text_screen("S-PUSH", render=RenderMode.SEND)
    )

    assert result is None
    bot.send_message.assert_awaited_once()
    bot.delete_message.assert_not_awaited()
    assert await stored_reference(fsm_state) == reference(10)
    assert (await stored_stack(fsm_state)).points == (NavPoint("S-BACK", {}),)


async def test_push_puts_the_screen_being_left_on_the_stack(fsm_state: FSMContext) -> None:
    await remember(fsm_state, reference(10, id="S-LIST", args={"p": 2}))
    bot = make_bot()

    await Renderer(bot, button_press(), fsm_state).show(text_screen("S-CARD", nav=NavMode.PUSH))

    assert (await stored_stack(fsm_state)).points == (NavPoint("S-LIST", {"p": 2}),)


async def test_replace_keeps_the_stack(fsm_state: FSMContext) -> None:
    await remember(fsm_state, reference(10), NavPoint("S-BASE", {}))
    bot = make_bot()

    await Renderer(bot, button_press(), fsm_state).show(text_screen("S-STEP", nav=NavMode.REPLACE))

    assert (await stored_stack(fsm_state)).points == (NavPoint("S-BASE", {}),)


async def test_reset_empties_the_stack(fsm_state: FSMContext) -> None:
    await remember(fsm_state, reference(10), NavPoint("S-A", {}), NavPoint("S-B", {}))
    bot = make_bot(11)

    await Renderer(bot, button_press(), fsm_state).show(
        text_screen("S-HOME", nav=NavMode.RESET, render=RenderMode.REPLACE)
    )

    assert len(await stored_stack(fsm_state)) == 0


async def test_the_first_screen_pushes_nothing(fsm_state: FSMContext) -> None:
    bot = make_bot(11)

    await Renderer(bot, button_press(), fsm_state).show(text_screen(nav=NavMode.PUSH))

    assert len(await stored_stack(fsm_state)) == 0


async def test_an_error_screen_is_never_pushed(fsm_state: FSMContext) -> None:
    await remember(fsm_state, reference(10, id="S-ERROR", error=True), NavPoint("S-REAL", {}))
    bot = make_bot(11)

    await Renderer(bot, button_press(), fsm_state).show(
        text_screen("S-ERROR2", error=True, render=RenderMode.REPLACE, nav=NavMode.PUSH)
    )

    assert (await stored_stack(fsm_state)).points == (NavPoint("S-REAL", {}),)


async def test_error_screen_pushes_the_screen_where_the_error_happened(
    fsm_state: FSMContext,
) -> None:
    await remember(fsm_state, reference(10, id="S-CARD", args={"id": 4}))
    bot = make_bot(11)

    await Renderer(bot, button_press(), fsm_state).show(
        text_screen("S-ERROR", error=True, render=RenderMode.REPLACE, nav=NavMode.PUSH)
    )

    assert (await stored_stack(fsm_state)).points == (NavPoint("S-CARD", {"id": 4}),)
    assert (await stored_reference(fsm_state)).error is True  # type: ignore[union-attr]


async def test_the_same_screen_is_not_pushed_onto_itself(fsm_state: FSMContext) -> None:
    await remember(fsm_state, reference(10, id="S-LIST", args={"p": 1}))
    bot = make_bot()

    await Renderer(bot, button_press(), fsm_state).show(
        text_screen("S-LIST", args={"p": 1}, nav=NavMode.PUSH)
    )

    assert len(await stored_stack(fsm_state)) == 0


async def test_the_message_of_the_user_is_deleted(fsm_state: FSMContext) -> None:
    event = user_message()
    bot = make_bot(11)

    await Renderer(bot, event, fsm_state).show(text_screen())

    event.delete.assert_awaited_once()


async def test_failing_to_delete_the_user_message_is_not_an_error(fsm_state: FSMContext) -> None:
    event = user_message()
    event.delete.side_effect = TelegramAPIError(
        method=DeleteMessage(chat_id=1, message_id=1), message="message can't be deleted"
    )

    result = await Renderer(make_bot(11), event, fsm_state).show(text_screen())

    assert result is not None


async def test_a_button_press_has_no_message_to_delete(fsm_state: FSMContext) -> None:
    event = button_press()
    bot = make_bot(11)

    await Renderer(bot, event, fsm_state).show(text_screen())

    event.message.delete.assert_not_called()


async def test_chat_of_a_callback_without_a_message_is_the_chat_of_the_user(
    fsm_state: FSMContext,
) -> None:
    event = MagicMock(spec=types.CallbackQuery)
    event.message = None
    event.from_user = MagicMock(id=CHAT_ID)
    bot = make_bot(11)

    await Renderer(bot, event, fsm_state).show(text_screen())

    assert bot.send_message.await_args.kwargs["chat_id"] == CHAT_ID


async def test_a_stale_session_reference_is_replaced_by_a_fresh_one(fsm_state: FSMContext) -> None:
    await fsm_state.update_data({SCREEN_KEY: {"chat_id": "broken"}, NAV_KEY: "broken"})
    bot = make_bot(11)

    result = await Renderer(bot, button_press(), fsm_state).show(text_screen())

    bot.send_message.assert_awaited_once()
    assert result == reference(11, id="S-A")
