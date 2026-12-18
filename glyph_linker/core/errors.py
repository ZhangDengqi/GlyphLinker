class InputError(Exception):
    """Base class for input failures."""


class TargetError(InputError):
    """The focused target cannot be used safely."""


class UIAUnavailable(TargetError):
    """The page does not expose a readable UIA input target; blind input may be used."""


class UnsupportedText(InputError):
    """The requested text is outside what the current version supports."""


class InputMethodError(InputError):
    """The input method did not behave as required."""


class FocusLost(InputError):
    """The browser or its input focus changed; no more keys may be sent."""


class StopRequested(InputError):
    """The user asked to stop input."""


class UnsafeState(InputError):
    """The text changed in a way that cannot be rolled back safely."""


class RetryLimitExceeded(InputError):
    def __init__(self, message, *, unit_index=None, char=None, retries=0, reason=None):
        super().__init__(message)
        self.unit_index = unit_index
        self.char = char
        self.retries = retries
        self.reason = reason
