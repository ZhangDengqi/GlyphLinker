import os
import threading
import unittest
from contextlib import nullcontext
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from glyph_linker.core.errors import UIAUnavailable
from glyph_linker.ui import main_window as mw
from glyph_linker.ui.icon import ICON_PATH, app_icon
from glyph_linker.ui.main_window import MainWindow


class FakeRunningWorker:
    def isRunning(self):
        return True

    def wait(self, _timeout):
        return True


class FakeClipboardEngine:
    def __init__(
        self,
        text,
        session,
        keyboard,
        *,
        stop_event=None,
        on_progress=None,
        on_retry=None,
    ):
        self.text = text

    def run(self):
        return {"inserted": len(self.text), "retries": 0, "mode": "clipboard"}


class FakeClipboardSession:
    hwnd = 1

    def assert_target(self):
        pass


class MainWindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = MainWindow()
        self.window.show()

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()

    def test_window_icon_is_loaded(self):
        self.assertTrue(ICON_PATH.is_file())
        self.assertFalse(app_icon().isNull())
        self.assertFalse(self.window.windowIcon().isNull())

    def test_invalid_text_is_rejected_before_countdown(self):
        self.window.text_edit.setPlainText("abc😀")
        self.window._on_start()
        self.assertIn("无法开始", self.window.status_label.text())
        self.assertFalse(self.window._running)
        self.assertTrue(self.window.start_button.isEnabled())
        self.assertFalse(self.window._timer.isActive())

    def test_countdown_can_be_cancelled(self):
        self.window.text_edit.setPlainText("银行")
        self.window._on_start()
        self.assertTrue(self.window._running)
        self.assertFalse(self.window.start_button.isEnabled())
        self.assertTrue(self.window.stop_button.isEnabled())
        self.assertTrue(self.window.text_edit.isReadOnly())
        self.assertTrue(self.window._timer.isActive())
        self.assertEqual(self.window._countdown, 3)

        self.window._request_stop()
        self.assertFalse(self.window._running)
        self.assertTrue(self.window.start_button.isEnabled())
        self.assertFalse(self.window.stop_button.isEnabled())
        self.assertFalse(self.window.text_edit.isReadOnly())
        self.assertFalse(self.window._timer.isActive())
        self.assertEqual(self.window.status_label.text(), "已取消输入")

    def test_newline_text_is_accepted_and_starts(self):
        self.window.text_edit.setPlainText("银行\n第二行")
        self.window._on_start()
        self.assertTrue(self.window._running)
        self.assertTrue(self.window._timer.isActive())
        self.window._request_stop()

    def test_f9_rising_edge_requests_stop(self):
        stop_event = threading.Event()
        self.window._worker = FakeRunningWorker()
        self.window._stop_event = stop_event
        self.window._f9_down = False
        self.window._is_f9_down = lambda: True
        self.window._poll_hotkeys()
        self.assertTrue(stop_event.is_set())
        self.assertTrue(self.window._f9_down)
        self.assertIn("正在停止输入", self.window.status_label.text())

    def test_highlight_marks_stopped_character(self):
        self.window.text_edit.setPlainText("银行")
        self.window._highlight_stop(1)
        selections = self.window.text_edit.extraSelections()
        self.assertEqual(len(selections), 1)
        self.assertEqual(selections[0].cursor.selectedText(), "行")
        self.assertEqual(selections[0].format.background().color().name(), "#ffe066")

        self.window._highlight_stop(-1)
        self.assertEqual(self.window.text_edit.extraSelections(), [])

    def test_failure_status_and_highlight(self):
        self.window.text_edit.setPlainText("银行")
        self.window._on_failed(
            "第 2 个字“行”重试 3 次仍未成功",
            "RetryLimitExceeded",
            1,
            1,
            3,
        )
        selections = self.window.text_edit.extraSelections()
        self.assertEqual(len(selections), 1)
        self.assertEqual(selections[0].cursor.selectedText(), "行")
        status = self.window.status_label.text()
        self.assertIn("输入失败", status)
        self.assertIn("已输入 1 个字符", status)
        self.assertIn("黄色标记为停止位置", status)

        self.window._on_text_changed()
        self.assertEqual(self.window.text_edit.extraSelections(), [])

    def test_stop_status_uses_stopped_wording(self):
        self.window.text_edit.setPlainText("银行")
        self.window._on_failed("已按用户请求停止输入", "StopRequested", 0, 0, 0)
        status = self.window.status_label.text()
        self.assertEqual(status, "已停止输入，已输入 0 个字符。黄色标记为停止位置。")
        selections = self.window.text_edit.extraSelections()
        self.assertEqual(selections[0].cursor.selectedText(), "银")

    def test_success_status_clears_highlight(self):
        self.window.text_edit.setPlainText("银行")
        self.window._highlight_stop(0)
        self.window._on_succeeded({"inserted": 2, "retries": 1})
        self.assertEqual(self.window.status_label.text(), "输入完成：共 2 个字符，修正 1 处。")
        self.assertEqual(self.window.text_edit.extraSelections(), [])

    def test_clipboard_success_status(self):
        self.window._on_succeeded({"inserted": 3, "retries": 0, "mode": "clipboard"})
        status = self.window.status_label.text()
        self.assertIn("输入完成", status)
        self.assertIn("iframe 编辑器", status)
        self.assertIn("读回校验", status)

    def test_validation_chips_and_invalid_marks(self):
        self.window.text_edit.setPlainText("银行")
        self.window._validate_input()
        self.assertEqual(self.window.validation_chip.text(), "可输入")
        self.assertEqual(self.window.char_count_label.text(), "2 个字符")
        self.assertEqual(self.window.text_edit.extraSelections(), [])

        self.window.text_edit.setPlainText("a😀b\t")
        self.assertFalse(self.window._validate_input())
        self.assertEqual(self.window.validation_chip.text(), "暂不支持 2 个字符")
        selections = self.window.text_edit.extraSelections()
        self.assertEqual(len(selections), 2)
        self.assertEqual(selections[0].cursor.selectedText(), "😀")
        support = self.window.support_label.text()
        self.assertIn("暂不支持：第 2 个字符「😀」、第 4 个字符「制表符」", support)
        self.assertNotIn("当前版本支持", support)

    def test_mode_chip_updates_and_resets(self):
        self.window._on_mode_changed("clipboard")
        self.assertIn("iframe 读回", self.window.mode_chip.text())
        self.assertEqual(self.window.mode_chip.property("mode"), "clipboard")
        self.window._on_mode_changed("uia")
        self.assertIn("UIA 校验", self.window.mode_chip.text())
        self.assertEqual(self.window.mode_chip.property("mode"), "uia")
        self.window._set_mode_chip("auto")
        self.assertIn("自动检测", self.window.mode_chip.text())

    def test_progress_status_and_stages(self):
        with patch.object(mw, "animations_enabled", return_value=False):
            self.window._on_progress(1, 3, "A", 0)
            self.assertIn("已完成 1/3 个字符的键入", self.window.status_label.text())
            self.assertIn("1/3 字符", self.window.detail_label.text())
            self.assertEqual(self.window.progress_bar.value(), 33)
            self.assertEqual(self.window.stage_strip._states, ["done", "active", "pending"])

            self.window._on_progress(3, 3, "C", 0)
            self.assertIn("正在统一检查", self.window.status_label.text())
            self.assertIn("读回比对中", self.window.detail_label.text())
            self.assertEqual(self.window.progress_bar.value(), 100)
            self.assertEqual(self.window.stage_strip._states, ["done", "done", "active"])

            self.window._on_retrying(1, "行", "未找到候选", 1, 2)
            self.assertIn("修正中（第 1 次）", self.window.status_label.text())
            self.assertIn("本轮重试 1/3", self.window.detail_label.text())
            self.assertEqual(self.window.stage_strip._states, ["done", "done", "warning"])
            self.assertEqual(self.window.progress_bar.property("state"), "warning")

    def test_other_labels_do_not_shadow_status_probe(self):
        def looks_like_status(text):
            return bool(
                text
                and (
                    text.startswith("输入")
                    or text.startswith("已")
                    or text.startswith("就绪")
                    or "已完成" in text
                    or "倒计时" in text
                    or "正在" in text
                )
            )

        labels = [
            self.window.mode_chip,
            self.window.char_count_label,
            self.window.validation_chip,
            self.window.support_label,
            self.window.f9_hint,
            self.window.countdown_label,
            self.window.detail_label,
            self.window.locate_label,
        ]
        for label in labels:
            with self.subTest(label=label.objectName()):
                self.assertFalse(looks_like_status(label.text()))
        self.assertTrue(looks_like_status(self.window.status_label.text()))

    def test_worker_falls_back_to_clipboard_when_uia_cannot_capture(self):
        results = []
        modes = []
        worker = mw._InputWorker("银行", threading.Event())
        worker.succeeded.connect(results.append)
        worker.modeChanged.connect(modes.append)
        with (
            patch.object(mw.auto, "UIAutomationInitializerInThread", return_value=nullcontext()),
            patch.object(mw.TargetSession, "capture", side_effect=UIAUnavailable("无可用输入框")),
            patch.object(mw.ClipboardSession, "capture", return_value=FakeClipboardSession()),
            patch.object(mw, "ClipboardInputEngine", FakeClipboardEngine),
        ):
            worker.run()
        self.assertEqual(results, [{"inserted": 2, "retries": 0, "mode": "clipboard"}])
        self.assertEqual(modes, ["clipboard"])


if __name__ == "__main__":
    unittest.main()
