import time

import pyperclip

from .candidates import read_candidate_items
from .engine import InputEngine
from .errors import FocusLost, InputError, TargetError, UnsafeState
from .target import _BROWSER_EXES, _process_basename, user32


def normalize_text(text):
    return text.replace("\u200b", "").replace("\r\n", "\n").replace("\r", "\n")


def probe_ime_mode(target, keyboard, timeout=0.8):
    """Detect the IME mode by observing the candidate window after typing ``a``."""
    hwnd = getattr(target, "hwnd", None)
    if not hwnd:
        return "en"
    keyboard.type_literal("a")
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if read_candidate_items([], hwnd):
            keyboard.esc()
            time.sleep(0.15)
            return "zh"
        time.sleep(0.03)
    keyboard.backspace(1)
    time.sleep(0.1)
    return "en"


class ClipboardSession:
    """Read the focused editor back through Ctrl+A/C.

    The clipboard is only used for copying, never for pasting. The previous
    clipboard text is restored when the engine finishes.
    """

    def __init__(self, hwnd):
        self.hwnd = hwnd
        self.keyboard = None
        self._saved_clipboard = None

    @classmethod
    def capture(cls):
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            raise TargetError("未找到前台窗口")
        if _process_basename(hwnd) not in _BROWSER_EXES:
            raise TargetError("请先在 Edge 或 Chrome 的网页输入框中定位光标")
        if user32.GetKeyState(0x14) & 1:
            raise TargetError("Caps Lock 已开启，请关闭后重试")
        return cls(hwnd)

    def assert_target(self):
        if user32.GetForegroundWindow() != self.hwnd:
            raise FocusLost("目标浏览器已不在前台，已停止输入")
        if user32.GetKeyState(0x14) & 1:
            raise TargetError("Caps Lock 已开启，已停止输入")

    def begin(self):
        try:
            self._saved_clipboard = pyperclip.paste()
        except Exception:
            self._saved_clipboard = None

    def end(self):
        if self._saved_clipboard is not None:
            try:
                pyperclip.copy(self._saved_clipboard)
            except Exception:
                pass

    def selection_text(self):
        return ""

    def caret_rects(self):
        return []

    def read_text(self):
        if self.keyboard is None:
            raise TargetError("剪贴板读回尚未初始化")
        try:
            pyperclip.copy("")
            self.keyboard.select_all()
            time.sleep(0.08)
            self.keyboard.copy()
            time.sleep(0.25)
            text = pyperclip.paste()
            self.keyboard.press_right()
            time.sleep(0.05)
        except InputError:
            raise
        except Exception as exc:
            raise TargetError("通过剪贴板读取编辑器文本失败") from exc
        return normalize_text(text)

    def stable_text(self, timeout=0.8):
        return self.read_text()


class ClipboardInputEngine(InputEngine):
    """Keyboard input engine with clipboard-based verification for iframe editors."""

    def __init__(self, text, session, keyboard, **kwargs):
        super().__init__(text, session, keyboard, **kwargs)
        session.keyboard = keyboard
        self._baseline_text = None

    def _detect_ime_mode(self):
        return probe_ime_mode(self.session, self.keyboard, timeout=self.mode_timeout)

    def _prove_focus(self):
        self._ensure_mode("en")
        self._check_stop()
        old = self.session.read_text()
        sentinel = "pxq"
        for ch in sentinel:
            self.keyboard.type_literal(ch)
        new = self.session.read_text()
        if new != old + sentinel:
            raise TargetError("无法确认输入焦点在可编辑区域内，已停止输入，未自动删除")
        self.keyboard.backspace(len(sentinel))
        restored = self.session.read_text()
        if restored != old:
            raise UnsafeState("输入焦点确认失败，已停止输入，请人工检查编辑器内容")
        self._baseline_text = old
        self._check_stop()

    def _prepare_baseline(self):
        if self._baseline_text is None:
            self._baseline_text = self.session.read_text()
        return self._baseline_text, len(self._baseline_text)

    def _read_current_text(self):
        time.sleep(0.12)
        return self.session.read_text()

    def run(self):
        self.session.begin()
        try:
            self._baseline_text = None
            result = super().run()
        finally:
            self.session.end()
        result["mode"] = "clipboard"
        return result
