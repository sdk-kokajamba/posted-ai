"""Tests for the callback data factories."""

import pytest
from aiogram.filters.callback_data import CallbackData
from pydantic import ValidationError

from bot.keyboards.callbacks import (
    ApCb,
    ChCb,
    MdCb,
    MnCb,
    NavCb,
    OnbCb,
    PoCb,
    PrCb,
    StCb,
)

DOMAIN_FACTORIES = [OnbCb, ChCb, PrCb, ApCb, PoCb, MnCb, MdCb, StCb]
ALL_FACTORIES: list[type[CallbackData]] = [NavCb, *DOMAIN_FACTORIES]


def test_prefixes_are_unique_two_letter_words() -> None:
    prefixes = [factory.__prefix__ for factory in ALL_FACTORIES]

    assert len(set(prefixes)) == len(prefixes)
    assert all(len(prefix) == 2 and prefix.islower() for prefix in prefixes)


@pytest.mark.parametrize("factory", DOMAIN_FACTORIES, ids=lambda f: f.__name__)
def test_the_longest_instance_fits_into_64_bytes(factory: type[CallbackData]) -> None:
    longest = factory(a="a" * 10, id=999_999_999_999, ref=999_999_999_999, p=999, v=9999)  # type: ignore[call-arg]

    assert len(longest.pack().encode()) <= 64


def test_nav_callbacks_are_short() -> None:
    assert NavCb(a="cancel").pack() == "nv:cancel"
    assert len(NavCb(a="cancel").pack()) < 20


@pytest.mark.parametrize("factory", DOMAIN_FACTORIES, ids=lambda f: f.__name__)
def test_round_trip(factory: type[CallbackData]) -> None:
    original = factory(a="edit_post", id=42, ref=7, p=3, v=2)  # type: ignore[call-arg]

    assert factory.unpack(original.pack()) == original


@pytest.mark.parametrize("factory", DOMAIN_FACTORIES, ids=lambda f: f.__name__)
def test_unused_fields_have_neutral_defaults(factory: type[CallbackData]) -> None:
    callback = factory(a="list")  # type: ignore[call-arg]

    assert (callback.id, callback.ref, callback.p, callback.v) == (0, 0, 1, 0)  # type: ignore[attr-defined]
    assert callback.pack() == f"{factory.__prefix__}:list:0:0:1:0"


@pytest.mark.parametrize("action", ["", "toolongaction", "Upper", "with-dash", "digit1", "пост"])
def test_actions_must_be_short_lowercase_ascii_words(action: str) -> None:
    with pytest.raises(ValidationError):
        ChCb(a=action)


@pytest.mark.parametrize("action", ["list", "edit_post", "rep_custom", "ok"])
def test_valid_actions(action: str) -> None:
    assert ChCb(a=action).a == action


@pytest.mark.parametrize("action", ["back", "home", "cancel", "exit", "stay", "noop"])
def test_navigation_actions(action: str) -> None:
    assert NavCb.unpack(NavCb(a=action).pack()).a == action  # type: ignore[arg-type]


def test_unknown_navigation_action_is_rejected() -> None:
    with pytest.raises(ValidationError):
        NavCb(a="teleport")  # type: ignore[arg-type]


def test_factories_do_not_collide_on_unpack() -> None:
    packed = ChCb(a="list").pack()

    with pytest.raises(ValueError, match="prefix"):
        PrCb.unpack(packed)
