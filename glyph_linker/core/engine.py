import time
from difflib import SequenceMatcher

from .candidates import read_candidate_items
from .errors import (
    InputError,
    InputMethodError,
    RetryLimitExceeded,
    StopRequested,
    TargetError,
    UnsafeState,
)
from .keyboard import Keyboard
from .planner import build_plan
from .target import TargetSession


def _inserted_range(before, after):
    prefix = 0
    limit = min(len(before), len(after))
    while prefix < limit and before[prefix] == after[prefix]:
        prefix += 1
    max_suffix = min(len(before) - prefix, len(after) - prefix)
    suffix = 0
    while suffix < max_suffix and before[-1 - suffix] == after[-1 - suffix]:
        suffix += 1
    if before != after[:prefix] + after[len(after) - suffix:]:
        return None
    return prefix, after[prefix:len(after) - suffix]


class InputEngine:
    def __init__(
        self,
        text,
        session,
        keyboard,
        *,
        max_retries_per_unit=3,
        max_retries_total=10,
        max_same_error=3,
        max_candidate_pages=5,
        stop_event=None,
        on_progress=None,
        on_retry=None,
        candidate_timeout=1.5,
        commit_timeout=1.2,
        mode_timeout=0.5,
        mode_toggle_delay=0.3,
        max_repair_rounds=3,
    ):
        self.text = text
        self.session = session
        self.keyboard = keyboard
        self.max_retries_per_unit = max_retries_per_unit
        self.max_retries_total = max_retries_total
        self.max_same_error = max_same_error
        self.max_candidate_pages = max_candidate_pages
        self.stop_event = stop_event
        self.on_progress = on_progress
        self.on_retry = on_retry
        self.candidate_timeout = candidate_timeout
        self.commit_timeout = commit_timeout
        self.mode_timeout = mode_timeout
        self.mode_toggle_delay = mode_toggle_delay
        self.max_repair_rounds = max_repair_rounds
        self._units = []
        self._typed_count = 0
        self._total_repairs = 0
        self._repair_counts = {}
        self._current_index = None
        self._current_unit = None
        self._before_text = ""
        self._insert_at = None
        self._prefix = ""
        self._suffix = ""
        self._initial_ime_mode = "zh"
        self._ime_mode = "zh"
        self._mode_detected = False

    def _check_stop(self):
        if self.stop_event is not None and self.stop_event.is_set():
            raise StopRequested("已按用户请求停止输入")

    def _wait_for_text_change(self, before, timeout):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.session.assert_target()
            if self.session.read_text() != before:
                return True
            time.sleep(0.03)
        return False

    def _detect_ime_mode(self):
        before = self.session.stable_text()
        self._check_stop()
        started = time.monotonic()
        self.keyboard.type_literal("a")
        saw_text = False
        while time.monotonic() - started < self.mode_timeout:
            self._check_stop()
            self.session.assert_target()
            items = read_candidate_items(self.session.caret_rects(), self.session.hwnd)
            if items:
                self.keyboard.esc()
                restored = self.session.stable_text(timeout=0.8)
                if restored != before:
                    self._rollback(before, restored)
                self._check_stop()
                return "zh"
            if self.session.read_text() != before:
                saw_text = True
            time.sleep(0.03)
        if saw_text:
            current = self.session.stable_text(timeout=0.6)
            inserted = _inserted_range(before, current)
            if inserted is None or not inserted[1]:
                raise UnsafeState("模式检测时读回异常，已停止输入，请检查输入框")
            self._rollback(before, current)
            self._check_stop()
            return "en"
        self.keyboard.esc()
        restored = self.session.stable_text(timeout=0.8)
        if restored != before:
            self._rollback(before, restored)
        self._check_stop()
        return "zh"

    def _ensure_mode(self, mode):
        if self._ime_mode == mode:
            return
        if not self._mode_detected:
            raise InputMethodError("无法切换输入法模式，请确认微软拼音设置")
        self._check_stop()
        self.session.assert_target()
        actual = self._ime_mode
        for _ in range(3):
            self.keyboard.toggle_ime_mode()
            time.sleep(self.mode_toggle_delay)
            actual = self._detect_ime_mode()
            if actual == mode:
                self._ime_mode = actual
                return
        self._ime_mode = actual
        raise InputMethodError("无法切换输入法模式，请确认微软拼音设置")

    def _restore_ime_mode(self):
        if not self._mode_detected or self._ime_mode == self._initial_ime_mode:
            return
        try:
            self.keyboard.toggle_ime_mode()
            time.sleep(self.mode_toggle_delay)
        except InputError:
            return
        self._ime_mode = self._initial_ime_mode

    def _annotate(self, exc, index, unit, inserted, total_retries):
        if unit is not None:
            if getattr(exc, "unit_index", None) is None:
                exc.unit_index = index
            if getattr(exc, "char", None) is None:
                exc.char = unit.char
        if not hasattr(exc, "inserted"):
            exc.inserted = inserted
        if not hasattr(exc, "total_retries"):
            exc.total_retries = total_retries

    def _prove_focus(self):
        pass

    def _prepare_baseline(self):
        before = self.session.stable_text()
        caret_offset = getattr(self.session, "caret_offset", None)
        try:
            offset = caret_offset() if caret_offset is not None else None
        except Exception:
            offset = None
        if offset is not None and 0 <= offset <= len(before):
            return before, offset
        return before, None

    def _read_current_text(self):
        time.sleep(0.12)
        return self.session.stable_text()

    def _split_inserted(self, actual):
        if len(actual) < len(self._prefix) + len(self._suffix):
            return None
        if not actual.startswith(self._prefix) or not actual.endswith(self._suffix):
            return None
        end = len(actual) - len(self._suffix) if self._suffix else len(actual)
        return actual[len(self._prefix):end]

    def _display_index(self, index):
        if not self.text:
            return 0
        return min(index, len(self.text) - 1)

    def _mismatch_spans(self, expected, actual):
        matcher = SequenceMatcher(None, expected, actual, autojunk=False)
        return [
            (j1, j2, i1, i2)
            for tag, i1, i2, j1, j2 in matcher.get_opcodes()
            if tag != "equal"
        ]

    def run(self):
        units = build_plan(self.text)
        self._units = units
        self._typed_count = 0
        self._total_repairs = 0
        self._repair_counts = {}
        self._current_index = None
        self._current_unit = None
        self._before_text = ""
        self._insert_at = None
        self._prefix = ""
        self._suffix = ""

        self.keyboard.guard = self.session.assert_target
        self.session.assert_target()
        if self.session.selection_text():
            raise TargetError("请先取消文本选择，只保留光标")

        self._initial_ime_mode = "zh"
        self._ime_mode = "zh"
        self._mode_detected = False
        try:
            self._initial_ime_mode = self._detect_ime_mode()
            self._ime_mode = self._initial_ime_mode
            self._mode_detected = True
            self._prove_focus()
            self._before_text, self._insert_at = self._prepare_baseline()
            if self._insert_at is not None:
                self._prefix = self._before_text[:self._insert_at]
                self._suffix = self._before_text[self._insert_at:]
            for index, unit in enumerate(units):
                self._current_index = index
                self._current_unit = unit
                self._check_stop()
                self._type_unit(unit)
                self._typed_count += 1
                if self.on_progress is not None:
                    self.on_progress(self._typed_count, len(units), unit.char, self._total_repairs)
            self._current_index = None
            self._current_unit = None
            self._verify_and_repair()
            return {"inserted": self._typed_count, "retries": self._total_repairs}
        except InputError as exc:
            self._annotate(exc, self._current_index, self._current_unit, self._typed_count, self._total_repairs)
            raise
        finally:
            self._restore_ime_mode()

    def _verify_and_repair(self):
        self._check_stop()
        self.session.assert_target()
        actual = self._read_current_text()
        if self._insert_at is None:
            inserted = _inserted_range(self._before_text, actual)
            if inserted is None:
                raise UnsafeState("输入完成后读回文本与输入前不一致，无法安全定位，已停止，请人工检查")
            self._insert_at = inserted[0]
            self._prefix = self._before_text[:self._insert_at]
            self._suffix = self._before_text[self._insert_at:]
        expected_full = self._prefix + self.text + self._suffix
        rounds = 0
        while actual != expected_full:
            self._check_stop()
            self.session.assert_target()
            actual_inserted = self._split_inserted(actual)
            if actual_inserted is None:
                raise UnsafeState("输入完成后读回的前后文与输入前不一致，已停止，请人工检查")
            repairs = self._mismatch_spans(self.text, actual_inserted)
            if not repairs:
                raise UnsafeState("总检查未能定位文本差异，已停止，请人工检查")
            if rounds >= self.max_repair_rounds:
                j1, j2, i1, i2 = repairs[0]
                index = self._display_index(i1)
                char = self.text[index] if self.text else ""
                raise RetryLimitExceeded(
                    f"总检查发现第 {index + 1} 个字符“{char}”仍不一致，已修正 {rounds} 轮仍未通过",
                    unit_index=index,
                    char=char,
                    retries=rounds,
                    reason="verify_mismatch",
                )
            rounds += 1
            self._apply_repairs(repairs, len(actual))
            actual = self._read_current_text()

    def _apply_repairs(self, repairs, current_len):
        for j1, j2, i1, i2 in reversed(repairs):
            self._check_stop()
            self.session.assert_target()
            index = self._display_index(i1)
            char = self.text[index] if self.text else ""
            count = self._repair_counts.get(i1, 0) + 1
            if self._total_repairs >= self.max_retries_total:
                raise RetryLimitExceeded(
                    f"累计修正 {self._total_repairs} 处已达到上限，停在第 {index + 1} 个字符“{char}”",
                    unit_index=index,
                    char=char,
                    retries=self._total_repairs,
                    reason="repair_limit",
                )
            if count > self.max_retries_per_unit:
                raise RetryLimitExceeded(
                    f"第 {index + 1} 个字符“{char}”已修正 {self.max_retries_per_unit} 次仍未通过总检查",
                    unit_index=index,
                    char=char,
                    retries=count - 1,
                    reason="repair_limit",
                )
            self._repair_counts[i1] = count
            self._total_repairs += 1
            self._current_index = index
            self._current_unit = self._units[index] if self._units else None
            if self.on_retry is not None:
                self.on_retry(
                    index,
                    char,
                    "总检查发现文本不一致，正在定位修正",
                    count,
                    self._total_repairs,
                )
            self._move_caret(len(self._prefix) + j1, current_len)
            actual_len = j2 - j1
            if actual_len:
                self.keyboard.press_delete(actual_len)
            for unit in self._units[i1:i2]:
                self._check_stop()
                self._type_unit(unit)
            current_len += (i2 - i1) - actual_len

    def _move_caret(self, index, current_len):
        self._check_stop()
        self.session.assert_target()
        if index <= current_len - index:
            self.keyboard.press_ctrl_home()
            for _ in range(index):
                self._check_stop()
                self.keyboard.press_right()
        else:
            self.keyboard.press_ctrl_end()
            for _ in range(current_len - index):
                self._check_stop()
                self.keyboard.press_left()

    def _type_unit(self, unit):
        if unit.kind == "ascii":
            self._ensure_mode("en")
            self.keyboard.type_literal(unit.char)
        elif unit.kind in ("punct", "punct_trim"):
            self._ensure_mode("zh")
            self.keyboard.type_literal(unit.key)
            if unit.kind == "punct_trim":
                self.keyboard.backspace(1)
        elif unit.kind == "newline":
            self._ensure_mode("en")
            self.keyboard.press_soft_enter()
        else:
            self._type_cjk(unit)

    def _wait_for_candidates(self):
        deadline = time.monotonic() + self.candidate_timeout
        last = None
        while time.monotonic() < deadline:
            self._check_stop()
            self.session.assert_target()
            items = read_candidate_items(self.session.caret_rects(), self.session.hwnd)
            if items:
                if items == last:
                    return items
                last = items
            else:
                last = None
            time.sleep(0.05)
        return []

    def _wait_for_candidate_close(self):
        deadline = time.monotonic() + 0.8
        while time.monotonic() < deadline:
            self._check_stop()
            self.session.assert_target()
            if not read_candidate_items(self.session.caret_rects(), self.session.hwnd):
                return
            time.sleep(0.03)
        raise InputMethodError("选择候选后候选窗未关闭，已停止输入，请人工检查输入框")

    def _fail_no_candidates(self, pinyin):
        self.keyboard.esc()
        if self._insert_at is None:
            raise InputMethodError("未检测到候选窗，请确认使用微软拼音并处于中文模式")
        current = self._read_current_text()
        completed = "".join(unit.char for unit in self._units[:self._typed_count])
        expected = self._prefix + completed + self._suffix
        with_pinyin = self._prefix + completed + pinyin + self._suffix
        if current == with_pinyin:
            self.keyboard.backspace(len(pinyin))
            time.sleep(0.15)
            if self._read_current_text() != expected:
                raise UnsafeState("未能安全清除残留拼音，已停止，请人工检查输入框")
        elif current != expected:
            raise UnsafeState("未检测到候选窗，且输入内容与预期不一致，已停止，请人工检查输入框")
        raise InputMethodError("未检测到候选窗，请确认使用微软拼音并处于中文模式")

    def _type_cjk(self, unit):
        self._ensure_mode("zh")
        self.keyboard.type_ascii(unit.pinyin)
        try:
            items = self._wait_for_candidates()
            if not items:
                self._fail_no_candidates(unit.pinyin)
            chosen = False
            for page in range(self.max_candidate_pages):
                self._check_stop()
                for index, item in enumerate(items[:9]):
                    if item == unit.char:
                        self.keyboard.press_digit(index + 1)
                        chosen = True
                        break
                if chosen or page == self.max_candidate_pages - 1:
                    break
                self.keyboard.page_down()
                time.sleep(0.1)
                items = self._wait_for_candidates()
                if not items:
                    break
            if not chosen:
                if not items:
                    self._fail_no_candidates(unit.pinyin)
                self.keyboard.press_digit(1)
        except StopRequested:
            self.keyboard.esc()
            raise
        self._wait_for_candidate_close()

    def _rollback(self, before, after):
        if after == before:
            return
        inserted = _inserted_range(before, after)
        if inserted is None or not inserted[1]:
            raise UnsafeState("检测到非本次插入的文本变化，已停止，未自动删除")
        self.keyboard.backspace(len(inserted[1]))
        restored = self.session.stable_text(timeout=1.0)
        if restored != before:
            raise UnsafeState("回滚后文本与输入前不一致，已停止，请人工检查")


def type_into_focused_browser(text, **kwargs):
    session = TargetSession.capture()
    keyboard = Keyboard(guard=session.assert_target)
    return InputEngine(text, session, keyboard, **kwargs).run()
