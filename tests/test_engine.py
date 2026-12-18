import threading
import unittest
from unittest.mock import patch

from glyph_linker.core.engine import InputEngine, _inserted_range
from glyph_linker.core.errors import (
    InputMethodError,
    RetryLimitExceeded,
    StopRequested,
)
from glyph_linker.core.planner import CN_PUNCT_KEYS


class FakeSession:
    def __init__(self, candidates_by_pinyin=None, text="", caret=None):
        self.text = text
        self.caret = len(text) if caret is None else caret
        self.hwnd = 1
        self.candidates_by_pinyin = candidates_by_pinyin or {}
        self.attempts_by_pinyin = {}
        self.overrides_by_pinyin = {}
        self.current_pinyin = None
        self.candidates = []
        self.typed_attempts = 0
        self.esc_presses = 0
        self.backspaces = 0
        self.soft_enters = 0
        self.read_calls = 0
        self.read_candidates_calls = 0
        self.on_candidates_read = None
        self.assert_target_calls = 0
        self.ime_mode = "zh"
        self.mode_toggles = 0
        self.ctrl_home_calls = 0
        self.ctrl_end_calls = 0
        self.right_presses = 0
        self.left_presses = 0
        self.delete_presses = 0

    def set_sequence(self, pinyin, candidates_sequence, overrides=None):
        self.candidates_by_pinyin[pinyin] = candidates_sequence
        if overrides is not None:
            self.overrides_by_pinyin[pinyin] = overrides

    def _current_attempt(self, pinyin):
        return self.attempts_by_pinyin.get(pinyin, 1)

    def _current_candidates(self, pinyin):
        seq = self.candidates_by_pinyin.get(pinyin, [])
        if not seq:
            return []
        if not isinstance(seq[0], list):
            return list(seq)
        index = min(self._current_attempt(pinyin) - 1, len(seq) - 1)
        return list(seq[index])

    def assert_target(self):
        self.assert_target_calls += 1

    def selection_text(self):
        return ""

    def caret_offset(self):
        return self.caret

    def read_text(self):
        self.read_calls += 1
        return self.text

    def stable_text(self, timeout=0.8):
        self.read_calls += 1
        return self.text

    def caret_rects(self):
        return [(0, 0, 10, 10)]

    def current_candidates(self):
        self.read_candidates_calls += 1
        if self.on_candidates_read is not None:
            self.on_candidates_read()
        return list(self.candidates)


class FakeKeyboard:
    def __init__(self, session):
        self.session = session
        self.guard = None
        self.punct_by_key = {key: char for char, key in CN_PUNCT_KEYS.items()}

    def _insert(self, value):
        session = self.session
        session.text = session.text[:session.caret] + value + session.text[session.caret:]
        session.caret += len(value)

    def type_ascii(self, pinyin):
        session = self.session
        session.typed_attempts += 1
        session.current_pinyin = pinyin
        session.attempts_by_pinyin[pinyin] = session.attempts_by_pinyin.get(pinyin, 0) + 1
        if session.candidates_by_pinyin.get("__english__"):
            self._insert(pinyin)
            session.candidates = []
        else:
            session.candidates = session._current_candidates(pinyin)

    def type_literal(self, ch):
        if self.session.ime_mode == "en":
            self._insert(ch)
        elif ch == "^":
            self._insert("……")
        elif ch == "_":
            self._insert("——")
        elif ch == "`":
            self._insert("·")
        elif ch in self.punct_by_key:
            self._insert(self.punct_by_key[ch])
        else:
            self.session.candidates = ["啊"]

    def toggle_ime_mode(self):
        self.session.ime_mode = "zh" if self.session.ime_mode == "en" else "en"
        self.session.mode_toggles += 1

    def press_digit(self, digit):
        session = self.session
        if not session.candidates:
            return
        override_seq = session.overrides_by_pinyin.get(session.current_pinyin, [])
        attempt = session._current_attempt(session.current_pinyin) - 1
        if override_seq:
            override = override_seq[min(attempt, len(override_seq) - 1)]
            if override is not None:
                self._insert(override)
                session.candidates = []
                return
        self._insert(session.candidates[digit - 1])
        session.candidates = []

    def page_down(self):
        pass

    def press_soft_enter(self):
        self.session.soft_enters += 1
        self._insert("\n")

    def backspace(self, count=1):
        session = self.session
        session.backspaces += count
        start = max(0, session.caret - count)
        session.text = session.text[:start] + session.text[session.caret:]
        session.caret = start

    def press_delete(self, count=1):
        session = self.session
        session.delete_presses += count
        session.text = session.text[:session.caret] + session.text[session.caret + count:]

    def press_ctrl_home(self):
        self.session.ctrl_home_calls += 1
        self.session.caret = 0

    def press_ctrl_end(self):
        self.session.ctrl_end_calls += 1
        self.session.caret = len(self.session.text)

    def press_right(self):
        self.session.right_presses += 1
        if self.session.caret < len(self.session.text):
            self.session.caret += 1

    def press_left(self):
        self.session.left_presses += 1
        if self.session.caret > 0:
            self.session.caret -= 1

    def esc(self):
        self.session.esc_presses += 1
        self.session.candidates = []


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.session = FakeSession()
        self.keyboard = FakeKeyboard(self.session)
        self.patcher = patch(
            "glyph_linker.core.engine.read_candidate_items",
            side_effect=lambda *_args: self.session.current_candidates(),
        )
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def make_engine(self, text, **kwargs):
        kwargs.setdefault("mode_timeout", 0.01)
        kwargs.setdefault("mode_toggle_delay", 0)
        return InputEngine(text, self.session, self.keyboard, **kwargs)

    def test_inserted_range_locates_middle_insertion(self):
        self.assertEqual(_inserted_range("ab", "aXb"), (1, "X"))
        self.assertEqual(_inserted_range("aa", "aaa"), (2, "a"))
        self.assertIsNone(_inserted_range("ab", "ba"))

    def test_bulk_input_reads_document_only_once_after_typing(self):
        self.session.candidates_by_pinyin = {
            "yin": ["因", "银"],
            "hang": ["航", "行"],
        }
        progress = []
        reads = []
        result = self.make_engine(
            "银行",
            on_progress=lambda done, total, char, retries: (
                progress.append((done, total, char, retries)),
                reads.append(self.session.read_calls),
            ),
        ).run()
        self.assertEqual(result, {"inserted": 2, "retries": 0})
        self.assertEqual(self.session.text, "银行")
        self.assertEqual(progress, [(1, 2, "银", 0), (2, 2, "行", 0)])
        self.assertEqual(len(set(reads)), 1)
        self.assertEqual(self.session.read_calls, reads[-1] + 1)

    def test_input_is_inserted_at_current_caret(self):
        self.session = FakeSession(text="ab", caret=1)
        self.keyboard = FakeKeyboard(self.session)
        self.session.candidates_by_pinyin = {"yin": ["因", "银"]}
        result = self.make_engine("银").run()
        self.assertEqual(result, {"inserted": 1, "retries": 0})
        self.assertEqual(self.session.text, "a银b")

    def test_wrong_candidate_is_corrected_by_local_repair(self):
        self.session.set_sequence("yin", [["因", "银"]], overrides=["错", None])
        retries = []
        result = self.make_engine("a银b", on_retry=lambda *args: retries.append(args)).run()
        self.assertEqual(result, {"inserted": 3, "retries": 1})
        self.assertEqual(self.session.text, "a银b")
        self.assertEqual(len(retries), 1)
        self.assertEqual(retries[0][:2], (1, "银"))
        self.assertEqual(self.session.delete_presses, 1)
        self.assertEqual(self.session.ctrl_home_calls, 1)
        self.assertEqual(self.session.right_presses, 1)

    def test_candidate_not_found_is_left_for_final_check_and_bounded(self):
        self.session.set_sequence("yin", [["因"]])
        with self.assertRaises(RetryLimitExceeded) as ctx:
            self.make_engine(
                "银",
                max_candidate_pages=1,
                max_repair_rounds=1,
            ).run()
        exc = ctx.exception
        self.assertEqual(exc.reason, "verify_mismatch")
        self.assertEqual(exc.unit_index, 0)
        self.assertEqual(exc.retries, 1)
        self.assertEqual(self.session.text, "因")

    def test_repair_attempts_are_bounded_per_character(self):
        self.session.set_sequence("yin", [["因"]])
        with self.assertRaises(RetryLimitExceeded) as ctx:
            self.make_engine(
                "银",
                max_candidate_pages=1,
                max_repair_rounds=10,
                max_retries_per_unit=2,
            ).run()
        exc = ctx.exception
        self.assertEqual(exc.reason, "repair_limit")
        self.assertEqual(exc.retries, 2)
        self.assertEqual(self.session.text, "因")

    def test_mixed_ascii_and_chinese_input(self):
        self.session.candidates_by_pinyin = {"yin": ["因", "银"]}
        text = "A1 银-!a"
        result = self.make_engine(text).run()
        self.assertEqual(result, {"inserted": len(text), "retries": 0})
        self.assertEqual(self.session.text, text)
        self.assertEqual(self.session.ime_mode, "zh")
        self.assertEqual(self.session.mode_toggles, 4)

    def test_ascii_only_restores_chinese_mode(self):
        result = self.make_engine("Ab1!").run()
        self.assertEqual(result, {"inserted": 4, "retries": 0})
        self.assertEqual(self.session.text, "Ab1!")
        self.assertEqual(self.session.ime_mode, "zh")
        self.assertEqual(self.session.mode_toggles, 2)

    def test_newline_and_chinese_punctuation_round_trip(self):
        self.session.candidates_by_pinyin = {
            "yin": ["因", "银"],
            "hang": ["航", "行"],
        }
        text = "A\n银行，。！"
        result = self.make_engine(text).run()
        self.assertEqual(result, {"inserted": len(text), "retries": 0})
        self.assertEqual(self.session.text, text)
        self.assertEqual(self.session.ime_mode, "zh")
        self.assertEqual(self.session.soft_enters, 1)
        self.assertEqual(self.session.mode_toggles, 2)

    def test_extended_chinese_punctuation_round_trip(self):
        text = "……——·"
        result = self.make_engine(text).run()
        self.assertEqual(result, {"inserted": len(text), "retries": 0})
        self.assertEqual(self.session.text, text)
        self.assertEqual(self.session.ime_mode, "zh")
        self.assertEqual(self.session.backspaces, 4)

    def test_initial_english_mode_is_detected(self):
        self.session.ime_mode = "en"
        result = self.make_engine("Ab").run()
        self.assertEqual(result, {"inserted": 2, "retries": 0})
        self.assertEqual(self.session.text, "Ab")
        self.assertEqual(self.session.ime_mode, "en")
        self.assertEqual(self.session.mode_toggles, 0)
        self.assertEqual(self.session.backspaces, 1)

    def test_pure_chinese_switches_from_english_and_restores(self):
        self.session.ime_mode = "en"
        self.session.candidates_by_pinyin = {"yin": ["因", "银"]}
        result = self.make_engine("银").run()
        self.assertEqual(result, {"inserted": 1, "retries": 0})
        self.assertEqual(self.session.text, "银")
        self.assertEqual(self.session.ime_mode, "en")
        self.assertEqual(self.session.mode_toggles, 2)
        self.assertEqual(self.session.backspaces, 1)

    def test_stop_requested_between_characters(self):
        self.session.candidates_by_pinyin = {
            "yin": ["因", "银"],
            "hang": ["航", "行"],
        }
        stop_event = threading.Event()

        def on_progress(done, total, char, retries):
            if done == 1:
                stop_event.set()

        with self.assertRaises(StopRequested) as ctx:
            self.make_engine("银行", stop_event=stop_event, on_progress=on_progress).run()
        exc = ctx.exception
        self.assertEqual(exc.unit_index, 1)
        self.assertEqual(exc.inserted, 1)
        self.assertEqual(self.session.text, "银")

    def test_stop_requested_while_waiting_for_candidates_cancels_composition(self):
        self.session.set_sequence("yin", [[]])
        stop_event = threading.Event()
        self.session.on_candidates_read = (
            lambda: stop_event.set() if self.session.typed_attempts else None
        )
        with self.assertRaises(StopRequested) as ctx:
            self.make_engine(
                "银",
                stop_event=stop_event,
                candidate_timeout=0.3,
            ).run()
        exc = ctx.exception
        self.assertEqual(exc.unit_index, 0)
        self.assertEqual(exc.inserted, 0)
        self.assertEqual(self.session.text, "")
        self.assertEqual(self.session.esc_presses, 2)

    def test_english_mode_pinyin_is_reported_and_removed(self):
        self.session.candidates_by_pinyin = {"__english__": True, "yin": []}
        with self.assertRaises(InputMethodError) as ctx:
            self.make_engine("银", candidate_timeout=0.06).run()
        self.assertIn("微软拼音", str(ctx.exception))
        self.assertEqual(self.session.text, "")
        self.assertEqual(self.session.backspaces, 3)
        self.assertEqual(self.session.typed_attempts, 1)


if __name__ == "__main__":
    unittest.main()
