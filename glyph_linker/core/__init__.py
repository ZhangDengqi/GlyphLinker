"""Browser Chinese input core."""

from .clipboard import ClipboardInputEngine, ClipboardSession
from .engine import InputEngine, type_into_focused_browser
from .errors import (
    FocusLost,
    InputError,
    InputMethodError,
    RetryLimitExceeded,
    StopRequested,
    TargetError,
    UIAUnavailable,
    UnsupportedText,
    UnsafeState,
)
from .keyboard import Keyboard
from .planner import build_plan, find_unsupported, supported_scope_text
from .target import TargetSession

__all__ = [
    "ClipboardInputEngine",
    "ClipboardSession",
    "FocusLost",
    "InputEngine",
    "InputError",
    "InputMethodError",
    "Keyboard",
    "RetryLimitExceeded",
    "StopRequested",
    "TargetError",
    "TargetSession",
    "UIAUnavailable",
    "UnsafeState",
    "UnsupportedText",
    "build_plan",
    "find_unsupported",
    "supported_scope_text",
    "type_into_focused_browser",
]
