import unittest
from unittest.mock import MagicMock, patch

from glyph_linker.core import clipboard
from glyph_linker.core.clipboard import (
    ClipboardInputEngine,
    ClipboardSession,
    normalize_text,
    probe_ime_mode,
)
from glyph_linker.core.errors import TargetError, UnsafeState


class FakeModeTarget:
    hwnd = 1


class FakeModeKeyboard:
    def __init__(self):
        self.typed = []
        self.esc_count = 0
        self.backspace_count = 0

    def type_literal(self, ch):
        self.typed.append(ch)

    def esc(self):
        self.esc_count += 1

    def backspace(self, count=1):
        self.backspace_count += count


class FakeSession:
    def __init__(self, text=""):
        self.text = text
        self.hwnd = 1
        self.keyboard = None
        self.begin_count = 0
        self.end_count = 0

    def begin(self):
        self.begin_count += 1

    def end(self):
        self.end_count += 1

    def read_text(self):
        return self.text

    def stable_text(self, timeout=0.8):
        return self.read_text()

    def assert_target(self):
        pass

    def selection_text(self):
        return ""


class FakeFocusKeyboard:
    def __init__(self, session):
        self.session = session
        self.guard = None

    def type_literal(self, ch):
        self.session.text += ch

    def backspace(self, count=1):
        self.session.text = self.session.text[:-count]


class ClipboardTests(unittest.TestCase):
    def test_normalize_text(self):
        self.assertEqual(normalize_text("A\r\nB\u200b\rC"), "A\nB\nC")

    def test_probe_ime_mode_detects_chinese_candidates(self):
        keyboard = FakeModeKeyboard()
        with patch.object(clipboard, "read_candidate_items", side_effect=[[], ["啊", "阿"]]):
            mode = probe_ime_mode(FakeModeTarget(), keyboard, timeout=0.2)
        self.assertEqual(mode, "zh")
        self.assertEqual(keyboard.esc_count, 1)
        self.assertEqual(keyboard.backspace_count, 0)

    def test_probe_ime_mode_removes_english_test_letter(self):
        keyboard = FakeModeKeyboard()
        with patch.object(clipboard, "read_candidate_items", return_value=[]):
            mode = probe_ime_mode(FakeModeTarget(), keyboard, timeout=0.05)
        self.assertEqual(mode, "en")
        self.assertEqual(keyboard.esc_count, 0)
        self.assertEqual(keyboard.backspace_count, 1)

    def test_read_text_uses_copy_only_and_normalizes(self):
        session = ClipboardSession(123)
        state = {"text": "old"}
        calls = []

        class FakeKeyboard:
            def select_all(self):
                calls.append("select_all")

            def copy(self):
                calls.append("copy")
                state["text"] = " A\r\nB\u200b "

            def press_right(self):
                calls.append("right")

        session.keyboard = FakeKeyboard()
        pyperclip = MagicMock()
        pyperclip.paste.side_effect = lambda: state["text"]
        pyperclip.copy.side_effect = lambda value: state.__setitem__("text", value)
        with patch.object(clipboard, "pyperclip", pyperclip):
            self.assertEqual(session.read_text(), " A\nB ")
        self.assertEqual(calls, ["select_all", "copy", "right"])
        self.assertEqual(pyperclip.copy.call_args.args, ("",))

    def test_saved_clipboard_is_restored(self):
        session = ClipboardSession(123)
        pyperclip = MagicMock()
        pyperclip.paste.return_value = "previous"
        with patch.object(clipboard, "pyperclip", pyperclip):
            session.begin()
            session.end()
        pyperclip.copy.assert_called_once_with("previous")

    def test_prove_focus_keeps_text_unchanged(self):
        session = FakeSession("已有内容")
        keyboard = FakeFocusKeyboard(session)
        engine = ClipboardInputEngine("银", session, keyboard, mode_timeout=0.01)
        engine._ime_mode = "en"
        engine._mode_detected = True
        engine._initial_ime_mode = "en"
        engine._prove_focus()
        self.assertEqual(session.text, "已有内容")

    def test_prove_focus_fails_when_sentinel_is_not_read_back(self):
        session = FakeSession("")
        keyboard = FakeFocusKeyboard(session)
        engine = ClipboardInputEngine("银", session, keyboard, mode_timeout=0.01)
        engine._ime_mode = "en"
        engine._mode_detected = True
        engine._initial_ime_mode = "en"
        session.read_text = lambda: ""
        with self.assertRaises(TargetError):
            engine._prove_focus()

    def test_prove_focus_stops_when_rollback_does_not_restore_previous_text(self):
        session = FakeSession("")
        keyboard = FakeFocusKeyboard(session)
        engine = ClipboardInputEngine("银", session, keyboard, mode_timeout=0.01)
        engine._ime_mode = "en"
        engine._mode_detected = True
        engine._initial_ime_mode = "en"
        reads = iter(["", "pxq", "z"])
        session.read_text = lambda: next(reads)
        with self.assertRaises(UnsafeState):
            engine._prove_focus()

    def test_run_wraps_clipboard_save_and_restore(self):
        session = FakeSession("")
        keyboard = FakeFocusKeyboard(session)
        engine = ClipboardInputEngine("银", session, keyboard, mode_timeout=0.01)
        with patch("glyph_linker.core.engine.InputEngine.run", return_value={"inserted": 1, "retries": 0}):
            result = engine.run()
        self.assertEqual(result, {"inserted": 1, "retries": 0, "mode": "clipboard"})
        self.assertEqual((session.begin_count, session.end_count), (1, 1))


if __name__ == "__main__":
    unittest.main()
