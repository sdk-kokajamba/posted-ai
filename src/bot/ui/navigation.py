"""Back stack and the registry of screen builders.

``NavStack`` is a list of ``NavPoint`` (screen id and args) kept in the FSM data under ``nav``.
Going back pops a point and asks the registry to build that screen again, so the data is read
anew. Screens of forms may also be registered together with the FSM state they belong to,
which lets the bot redraw the current step of a form from the state alone.
"""

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Any, Final, Self

from bot.keyboards.inline import unsaved_keyboard
from bot.keyboards.texts import HOME_TEXT, UNSAVED_TEXT
from bot.ui.screens import ArgValue, NavMode, RenderMode, Screen, ScreenContext

MAX_DEPTH: Final = 8

HOME_SCREEN_ID: Final = "S-HOME"
UNSAVED_SCREEN_ID: Final = "S-UNSAVED"
ERROR_SCREEN_ID: Final = "S-ERROR"

type ScreenBuilder = Callable[..., Awaitable[Screen]]


@dataclass(frozen=True, slots=True)
class NavPoint:
    """A screen to return to."""

    screen_id: str
    args: dict[str, ArgValue]

    def to_raw(self) -> dict[str, Any]:
        return {"id": self.screen_id, "args": dict(self.args)}

    @classmethod
    def from_raw(cls, raw: object) -> Self | None:
        """Read a point from FSM data; ``None`` if the data is not a valid point."""
        if not isinstance(raw, dict):
            return None
        screen_id, args = raw.get("id"), raw.get("args")
        if not isinstance(screen_id, str) or not isinstance(args, dict):
            return None
        if not all(isinstance(k, str) and isinstance(v, int | str) for k, v in args.items()):
            return None
        return cls(screen_id, dict(args))


class NavStack:
    """A bounded stack of ``NavPoint``; the oldest point is dropped when it overflows."""

    def __init__(self, points: Iterable[NavPoint] = ()) -> None:
        self._points: list[NavPoint] = list(points)[-MAX_DEPTH:]

    def __len__(self) -> int:
        return len(self._points)

    def __bool__(self) -> bool:
        return bool(self._points)

    @property
    def points(self) -> tuple[NavPoint, ...]:
        return tuple(self._points)

    def push(self, point: NavPoint) -> None:
        self._points.append(point)
        del self._points[:-MAX_DEPTH]

    def pop(self) -> NavPoint | None:
        return self._points.pop() if self._points else None

    def clear(self) -> None:
        self._points.clear()

    def to_raw(self) -> list[dict[str, Any]]:
        return [point.to_raw() for point in self._points]

    @classmethod
    def from_raw(cls, raw: object) -> Self:
        """Read the stack from FSM data, skipping anything that is not a valid point."""
        if not isinstance(raw, list):
            return cls()
        points = (NavPoint.from_raw(item) for item in raw)
        return cls(point for point in points if point is not None)


class ScreenRegistry:
    """Screen builders by screen id, and the form screens by FSM state name."""

    def __init__(self) -> None:
        self._builders: dict[str, ScreenBuilder] = {}
        self._screens_by_state: dict[str, str] = {}

    def register[B: ScreenBuilder](
        self, screen_id: str, *, state: str | None = None
    ) -> Callable[[B], B]:
        """Decorator that registers a builder; ``state`` ties it to an FSM state of a form."""

        def decorator(builder: B) -> B:
            if screen_id in self._builders:
                raise ValueError(f"Screen {screen_id!r} is already registered")
            self._builders[screen_id] = builder
            if state is not None:
                if state in self._screens_by_state:
                    raise ValueError(f"FSM state {state!r} is already tied to a screen")
                self._screens_by_state[state] = screen_id
            return builder

        return decorator

    def __contains__(self, screen_id: object) -> bool:
        return screen_id in self._builders

    def screen_for_state(self, state_name: str | None) -> str | None:
        """The screen of the form step that belongs to an FSM state."""
        return self._screens_by_state.get(state_name) if state_name else None

    async def build(
        self, screen_id: str, ctx: ScreenContext, args: dict[str, ArgValue] | None = None
    ) -> Screen | None:
        """Build a registered screen; ``None`` if the id is unknown (a stale stack entry)."""
        builder = self._builders.get(screen_id)
        if builder is None:
            return None
        return await builder(ctx, **(args or {}))


registry = ScreenRegistry()


@registry.register(HOME_SCREEN_ID)
async def build_home(ctx: ScreenContext) -> Screen:
    """The main menu. A placeholder text until the menu itself is built."""
    return Screen(
        id=HOME_SCREEN_ID,
        text=HOME_TEXT,
        render=RenderMode.REPLACE,
        nav=NavMode.RESET,
    )


@registry.register(UNSAVED_SCREEN_ID)
async def build_unsaved(ctx: ScreenContext) -> Screen:
    """Asks whether a form with changes may be left."""
    return Screen(
        id=UNSAVED_SCREEN_ID,
        text=UNSAVED_TEXT,
        markup=unsaved_keyboard(),
        render=RenderMode.EDIT,
        nav=NavMode.REPLACE,
    )
