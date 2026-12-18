import ctypes
import threading

import uiautomation as auto
from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QThread, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QPalette, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from glyph_linker.core import (
    ClipboardInputEngine,
    ClipboardSession,
    InputEngine,
    InputError,
    Keyboard,
    TargetSession,
    UIAUnavailable,
    build_plan,
    find_unsupported,
    supported_scope_text,
)

from . import theme
from .icon import app_icon
from .motion import animations_enabled
from .widgets import StageStrip, StatusDot

F9_VK = 0x78
IDLE_DETAIL = "点击开始后 3 秒内切换到 Edge 或 Chrome 的网页输入框"
COUNTDOWN_DETAIL = "请切换到目标浏览器的输入框，片刻后自动开始"
GET_TARGET_DETAIL = "确认浏览器窗口在前台，不要移动焦点"
CHECKING_DETAIL = "读回比对中，请勿操作目标窗口"


def _repolish(widget):
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()


class _InputWorker(QThread):
    progress = Signal(int, int, str, int)
    retrying = Signal(int, str, str, int, int)
    succeeded = Signal(object)
    failed = Signal(str, str, int, int, int)
    modeChanged = Signal(str)

    def __init__(self, text, stop_event):
        super().__init__()
        self.text = text
        self.stop_event = stop_event

    def run(self):
        try:
            with auto.UIAutomationInitializerInThread():
                try:
                    session = TargetSession.capture()
                except UIAUnavailable:
                    session = None
                if session is None:
                    clipboard_session = ClipboardSession.capture()
                    self.modeChanged.emit("clipboard")
                    keyboard = Keyboard(guard=clipboard_session.assert_target)
                    engine = ClipboardInputEngine(
                        self.text,
                        clipboard_session,
                        keyboard,
                        stop_event=self.stop_event,
                        on_progress=lambda done, total, char, retries: self.progress.emit(
                            done, total, char, retries
                        ),
                        on_retry=lambda index, char, label, unit_retries, total_retries: self.retrying.emit(
                            index, char, label, unit_retries, total_retries
                        ),
                    )
                    result = engine.run()
                else:
                    self.modeChanged.emit("uia")
                    keyboard = Keyboard(guard=session.assert_target)
                    engine = InputEngine(
                        self.text,
                        session,
                        keyboard,
                        stop_event=self.stop_event,
                        on_progress=lambda done, total, char, retries: self.progress.emit(
                            done, total, char, retries
                        ),
                        on_retry=lambda index, char, label, unit_retries, total_retries: self.retrying.emit(
                            index, char, label, unit_retries, total_retries
                        ),
                    )
                    result = engine.run()
            self.succeeded.emit(result)
        except InputError as exc:
            unit_index = getattr(exc, "unit_index", None)
            inserted = getattr(exc, "inserted", 0) or 0
            total_retries = getattr(exc, "total_retries", 0) or 0
            self.failed.emit(
                str(exc),
                type(exc).__name__,
                -1 if unit_index is None else int(unit_index),
                int(inserted),
                int(total_retries),
            )
        except Exception as exc:
            self.failed.emit(f"发生未预期错误：{exc}", "UnexpectedError", -1, 0, 0)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("GlyphLinker")
        self.setWindowIcon(app_icon())
        self.setMinimumSize(720, 560)
        self.resize(880, 660)

        central = QWidget(self)
        central.setObjectName("centralWidget")
        root = QVBoxLayout(central)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(10)
        title = QLabel("GlyphLinker", central)
        title.setObjectName("appTitle")
        self.mode_chip = QLabel("运行方式：自动检测", central)
        self.mode_chip.setObjectName("modeChip")
        self.mode_chip.setProperty("mode", "auto")
        self.mode_chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.mode_chip.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.mode_chip.setToolTip("开始输入后显示实际使用的校验方式")
        header.addWidget(title)
        header.addStretch(1)
        header.addWidget(self.mode_chip)
        root.addLayout(header)

        input_card = QFrame(central)
        input_card.setObjectName("inputCard")
        input_card.setFrameShape(QFrame.Shape.NoFrame)
        input_layout = QVBoxLayout(input_card)
        input_layout.setContentsMargins(16, 14, 16, 14)
        input_layout.setSpacing(8)

        input_head = QHBoxLayout()
        input_head.setSpacing(8)
        input_title = QLabel("待输入文本", input_card)
        input_title.setObjectName("cardTitle")
        self.char_count_label = QLabel("0 个字符", input_card)
        self.char_count_label.setObjectName("charCountLabel")
        self.validation_chip = QLabel("等待输入", input_card)
        self.validation_chip.setObjectName("validationChip")
        self.validation_chip.setProperty("tone", "neutral")
        self.validation_chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.validation_chip.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        input_head.addWidget(input_title)
        input_head.addStretch(1)
        input_head.addWidget(self.char_count_label)
        input_head.addWidget(self.validation_chip)
        input_layout.addLayout(input_head)

        self.text_edit = QPlainTextEdit(input_card)
        self.text_edit.setObjectName("textEdit")
        self.text_edit.setPlaceholderText(
            "粘贴或输入待键入文本，支持中英混排、数字、常用标点和换行"
        )
        self.text_edit.setAccessibleName("待输入文本")
        self.text_edit.setMinimumHeight(200)
        self.text_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        palette = self.text_edit.palette()
        palette.setColor(QPalette.ColorRole.PlaceholderText, QColor("#6B7280"))
        self.text_edit.setPalette(palette)
        input_layout.addWidget(self.text_edit, 1)

        self.support_label = QLabel("支持范围：" + supported_scope_text(), input_card)
        self.support_label.setObjectName("supportLabel")
        self.support_label.setWordWrap(True)
        self.support_label.setTextFormat(Qt.TextFormat.PlainText)
        input_layout.addWidget(self.support_label)
        root.addWidget(input_card, 1)

        run_card = QFrame(central)
        run_card.setObjectName("runCard")
        run_card.setFrameShape(QFrame.Shape.NoFrame)
        run_layout = QVBoxLayout(run_card)
        run_layout.setContentsMargins(16, 14, 16, 14)
        run_layout.setSpacing(10)

        action_row = QHBoxLayout()
        action_row.setSpacing(10)
        self.start_button = QPushButton("开始输入", run_card)
        self.start_button.setObjectName("startButton")
        self.start_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_button = QPushButton("停止", run_card)
        self.stop_button.setObjectName("stopButton")
        self.stop_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_button.setEnabled(False)
        self.f9_hint = QLabel("F9 可停止", run_card)
        self.f9_hint.setObjectName("f9Hint")
        self.stage_strip = StageStrip(run_card)
        action_row.addWidget(self.start_button)
        action_row.addWidget(self.stop_button)
        action_row.addWidget(self.f9_hint)
        action_row.addStretch(1)
        action_row.addWidget(self.stage_strip)
        run_layout.addLayout(action_row)

        self.progress_bar = QProgressBar(run_card)
        self.progress_bar.setObjectName("progressBar")
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(6)
        self.progress_bar.setProperty("state", "normal")
        self.progress_bar.setAccessibleName("键入进度")
        run_layout.addWidget(self.progress_bar)

        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        self.status_dot = StatusDot(run_card)
        self.status_label = QLabel("就绪", run_card)
        self.status_label.setObjectName("statusLabel")
        self.status_label.setWordWrap(True)
        self.status_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.status_label.setProperty("level", "idle")
        self.countdown_label = QLabel("", run_card)
        self.countdown_label.setObjectName("countdownLabel")
        self.countdown_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.countdown_label.setMinimumWidth(30)
        self.countdown_label.hide()
        status_row.addWidget(self.status_dot)
        status_row.addWidget(self.status_label, 1)
        status_row.addWidget(self.countdown_label)
        run_layout.addLayout(status_row)

        self.detail_label = QLabel(IDLE_DETAIL, run_card)
        self.detail_label.setObjectName("detailLabel")
        self.detail_label.setWordWrap(True)
        self.detail_label.setTextFormat(Qt.TextFormat.PlainText)
        run_layout.addWidget(self.detail_label)

        self.locator_bar = QFrame(run_card)
        self.locator_bar.setObjectName("locatorBar")
        self.locator_bar.setFrameShape(QFrame.Shape.NoFrame)
        locator_layout = QHBoxLayout(self.locator_bar)
        locator_layout.setContentsMargins(10, 6, 8, 6)
        locator_layout.setSpacing(8)
        self.locate_label = QLabel("", self.locator_bar)
        self.locate_label.setObjectName("locateLabel")
        self.locate_label.setWordWrap(True)
        self.locate_button = QPushButton("定位", self.locator_bar)
        self.locate_button.setObjectName("locateButton")
        self.locate_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.locate_button.setAccessibleName("定位停止位置")
        locator_layout.addWidget(self.locate_label, 1)
        locator_layout.addWidget(self.locate_button)
        self.locator_bar.hide()
        run_layout.addWidget(self.locator_bar)
        root.addWidget(run_card)

        self._locator_effect = QGraphicsOpacityEffect(self.locator_bar)
        self._locator_effect.setOpacity(1.0)
        self.locator_bar.setGraphicsEffect(self._locator_effect)
        self._locator_anim = QPropertyAnimation(self._locator_effect, b"opacity", self)
        self._locator_anim.setDuration(160)
        self._locator_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._locator_anim.setEndValue(1.0)

        self._progress_anim = QPropertyAnimation(self.progress_bar, b"value", self)
        self._progress_anim.setDuration(140)
        self._progress_anim.setEasingCurve(QEasingCurve.OutCubic)

        self.setCentralWidget(central)
        self.setStyleSheet(theme.STYLESHEET)

        self._worker = None
        self._stop_event = None
        self._running = False
        self._outcome = None
        self._countdown = 0
        self._f9_down = False
        self._done_units = 0
        self._total_units = 0
        self._active_stage = 0
        self._last_stop_index = None

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick_countdown)

        self._hotkey_timer = QTimer(self)
        self._hotkey_timer.setInterval(30)
        self._hotkey_timer.timeout.connect(self._poll_hotkeys)

        self._validate_timer = QTimer(self)
        self._validate_timer.setSingleShot(True)
        self._validate_timer.setInterval(250)
        self._validate_timer.timeout.connect(self._validate_input)

        self.start_button.clicked.connect(self._on_start)
        self.stop_button.clicked.connect(self._request_stop)
        self.text_edit.textChanged.connect(self._on_text_changed)
        self.locate_button.clicked.connect(self._on_locate_clicked)

        self.setTabOrder(self.text_edit, self.start_button)
        self.setTabOrder(self.start_button, self.stop_button)
        self.setTabOrder(self.stop_button, self.locate_button)

        self._set_status("就绪", level="idle")
        self._set_detail(IDLE_DETAIL)
        self._set_stages(["pending", "pending", "pending"])
        self._set_progress_value(0, animate=False)
        self._set_progress_state("normal")
        self._set_mode_chip("auto")
        self._set_validation_chip("等待输入", "neutral")
        self.text_edit.setFocus()

    def _is_f9_down(self):
        return bool(ctypes.windll.user32.GetAsyncKeyState(F9_VK) & 0x8000)

    def _set_status(self, text, error=False, level=None):
        if level is None:
            level = "error" if error else "info"
        self.status_label.setText(text)
        self.status_label.setProperty("level", level)
        _repolish(self.status_label)
        self.status_dot.set_level(level)

    def _set_detail(self, text):
        self.detail_label.setText(text)

    def _set_stages(self, states):
        self.stage_strip.set_states(states)

    def _set_progress_state(self, state):
        self.progress_bar.setProperty("state", state)
        _repolish(self.progress_bar)

    def _set_progress_value(self, value, animate=True):
        self._progress_anim.stop()
        was_busy = self.progress_bar.minimum() == 0 and self.progress_bar.maximum() == 0
        self.progress_bar.setRange(0, 100)
        if was_busy:
            self.progress_bar.setValue(0)
        value = max(0, min(100, int(value)))
        if animate and animations_enabled():
            self._progress_anim.setStartValue(self.progress_bar.value())
            self._progress_anim.setEndValue(value)
            self._progress_anim.start()
        else:
            self.progress_bar.setValue(value)

    def _set_progress_busy(self):
        self._progress_anim.stop()
        self.progress_bar.setRange(0, 0)

    def _set_mode_chip(self, mode):
        if mode == "clipboard":
            self.mode_chip.setText("运行方式：iframe 读回（追加到末尾）")
        elif mode == "uia":
            self.mode_chip.setText("运行方式：UIA 校验")
        else:
            mode = "auto"
            self.mode_chip.setText("运行方式：自动检测")
        self.mode_chip.setProperty("mode", mode)
        _repolish(self.mode_chip)

    def _set_validation_chip(self, text, tone):
        self.validation_chip.setText(text)
        self.validation_chip.setProperty("tone", tone)
        _repolish(self.validation_chip)

    def _set_busy(self, busy):
        self._running = busy
        self.start_button.setEnabled(not busy)
        self.stop_button.setEnabled(busy)
        self.text_edit.setReadOnly(busy)
        self.text_edit.setProperty("locked", busy)
        _repolish(self.text_edit)

    def _clear_highlight(self):
        self._locator_anim.stop()
        self._locator_effect.setOpacity(1.0)
        self.locator_bar.hide()
        self._last_stop_index = None
        self.text_edit.setExtraSelections([])

    def _highlight_stop(self, index):
        text = self.text_edit.toPlainText()
        if index < 0 or index >= len(text):
            self._clear_highlight()
            return
        doc = self.text_edit.document()
        selection = QTextEdit.ExtraSelection()
        cursor = QTextCursor(doc)
        cursor.setPosition(index)
        cursor.movePosition(
            QTextCursor.MoveOperation.NextCharacter,
            QTextCursor.MoveMode.KeepAnchor,
        )
        selection.cursor = cursor
        selection.format.setBackground(QColor(theme.STOP_HIGHLIGHT))
        self.text_edit.setExtraSelections([selection])

        view_cursor = QTextCursor(doc)
        view_cursor.setPosition(index)
        self.text_edit.setTextCursor(view_cursor)
        self.text_edit.ensureCursorVisible()

        self._last_stop_index = index
        self.locate_label.setText(f"停止位置：第 {index + 1} 个字符「{text[index]}」")
        self._locator_anim.stop()
        if animations_enabled():
            self._locator_effect.setOpacity(0.0)
            self.locator_bar.show()
            self._locator_anim.start()
        else:
            self._locator_effect.setOpacity(1.0)
            self.locator_bar.show()

    def _show_invalid_marks(self, bad):
        doc = self.text_edit.document()
        text = self.text_edit.toPlainText()
        selections = []
        for index, ch in bad:
            start = len(text[:index].encode("utf-16-le")) // 2
            length = len(ch.encode("utf-16-le")) // 2
            cursor = QTextCursor(doc)
            cursor.setPosition(start)
            cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
            selection = QTextEdit.ExtraSelection()
            selection.cursor = cursor
            selection.format.setBackground(QColor(theme.INVALID_BG))
            selection.format.setForeground(QColor(theme.INVALID_FG))
            selection.format.setUnderlineStyle(QTextCharFormat.UnderlineStyle.WaveUnderline)
            selection.format.setUnderlineColor(QColor(theme.INVALID_LINE))
            selections.append(selection)
        self.text_edit.setExtraSelections(selections)

    def _validate_input(self):
        if self._running:
            return False
        self._validate_timer.stop()
        text = self.text_edit.toPlainText()
        self.char_count_label.setText(f"{len(text)} 个字符")
        self._clear_highlight()
        if not text:
            self._set_validation_chip("等待输入", "neutral")
            self.support_label.setText("支持范围：" + supported_scope_text())
            return False
        try:
            build_plan(text)
        except InputError as exc:
            bad = find_unsupported(text)
            self._set_validation_chip(
                f"暂不支持 {len(bad)} 个字符" if bad else "暂不支持",
                "error",
            )
            if bad:
                names = {
                    "\n": "换行",
                    "\r": "回车",
                    "\t": "制表符",
                }
                shown = []
                for index, ch in bad[:3]:
                    label = names.get(ch, ch)
                    shown.append(f"第 {index + 1} 个字符「{label}」")
                detail = "暂不支持：" + "、".join(shown)
                if len(bad) > 3:
                    detail += f" 等 {len(bad)} 个字符"
            else:
                detail = str(exc)
            self.support_label.setText(
                "支持范围：" + supported_scope_text() + "\n" + detail
            )
            if bad:
                self._show_invalid_marks(bad)
            return False
        self._set_validation_chip("可输入", "success")
        self.support_label.setText("支持范围：" + supported_scope_text())
        return True

    def _on_text_changed(self):
        text = self.text_edit.toPlainText()
        self.char_count_label.setText(f"{len(text)} 个字符")
        if self._running:
            return
        self._validate_timer.stop()
        self._outcome = None
        self._countdown = 0
        self._done_units = 0
        self._total_units = 0
        self._active_stage = 0
        self.countdown_label.hide()
        self._clear_highlight()
        self._set_mode_chip("auto")
        self._set_status("就绪", level="idle")
        self._set_detail(IDLE_DETAIL)
        self._set_stages(["pending", "pending", "pending"])
        self._set_progress_value(0, animate=False)
        self._set_progress_state("normal")
        self._validate_timer.start()

    def _on_start(self):
        if self._running:
            return
        self._validate_timer.stop()
        text = self.text_edit.toPlainText()
        try:
            build_plan(text)
        except InputError as exc:
            bad = find_unsupported(text)
            self._validate_input()
            self._outcome = None
            self._countdown = 0
            self._active_stage = 0
            self.countdown_label.hide()
            self._set_busy(False)
            reason = (
                "存在暂不支持的字符，请查看输入框中的红色标记"
                if bad
                else str(exc)
            )
            self._set_status(f"无法开始：{reason}", level="error")
            self._set_detail("开始前检查未通过，请查看上方提示")
            self._set_stages(["pending", "pending", "pending"])
            self._set_progress_value(0, animate=False)
            self._set_progress_state("normal")
            return

        self._validate_input()
        self._outcome = None
        self._countdown = 3
        self._done_units = 0
        self._total_units = len(text)
        self._active_stage = 0
        self._f9_down = self._is_f9_down()
        self._set_mode_chip("auto")
        self.countdown_label.setText("3")
        self.countdown_label.show()
        self._set_busy(True)
        self._set_status("3 秒后开始输入，请切换到浏览器输入框", level="info")
        self._set_detail(COUNTDOWN_DETAIL)
        self._set_stages(["active", "pending", "pending"])
        self._set_progress_value(0, animate=False)
        self._set_progress_state("normal")
        self._hotkey_timer.start()
        self._timer.start()

    def _tick_countdown(self):
        if self._countdown > 1:
            self._countdown -= 1
            self.countdown_label.setText(str(self._countdown))
            self._set_status(f"{self._countdown} 秒后开始输入，请切换到浏览器输入框", level="info")
            return
        self._timer.stop()
        self.countdown_label.hide()
        self._start_worker()

    def _start_worker(self):
        self._stop_event = threading.Event()
        self._worker = _InputWorker(
            self.text_edit.toPlainText(),
            self._stop_event,
        )
        self._worker.progress.connect(self._on_progress)
        self._worker.retrying.connect(self._on_retrying)
        self._worker.succeeded.connect(self._on_succeeded)
        self._worker.failed.connect(self._on_failed)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.modeChanged.connect(self._on_mode_changed)
        self._active_stage = 0
        self._set_status("正在获取浏览器输入框…", level="info")
        self._set_detail(GET_TARGET_DETAIL)
        self._set_stages(["active", "pending", "pending"])
        self._set_progress_busy()
        self._set_progress_state("normal")
        self._worker.start()

    def _on_mode_changed(self, kind):
        self._set_mode_chip("clipboard" if kind == "clipboard" else "uia")

    def _on_locate_clicked(self):
        if self._last_stop_index is not None:
            self._highlight_stop(self._last_stop_index)

    def _request_stop(self):
        if self._timer.isActive():
            self._timer.stop()
            self._hotkey_timer.stop()
            self._set_busy(False)
            self._countdown = 0
            self._active_stage = 0
            self._outcome = None
            self.countdown_label.hide()
            self._set_status("已取消输入", level="idle")
            self._set_detail(IDLE_DETAIL)
            self._set_stages(["pending", "pending", "pending"])
            self._set_progress_value(0, animate=False)
            self._set_progress_state("normal")
            return
        if self._worker is not None and self._worker.isRunning():
            if self._stop_event is not None:
                self._stop_event.set()
            self._hotkey_timer.stop()
            self._set_status("正在停止输入…", level="warning")
            self._set_detail("等待当前按键处理完成后停止")

    def _poll_hotkeys(self):
        down = self._is_f9_down()
        if down and not self._f9_down:
            self._f9_down = down
            self._request_stop()
            return
        self._f9_down = down

    def _on_progress(self, done, total, char, total_retries):
        self._done_units = done
        self._total_units = total
        self._set_progress_state("normal")
        if done >= total:
            self._active_stage = 2
            self._set_detail(CHECKING_DETAIL)
            self._set_stages(["done", "done", "active"])
            self._set_progress_value(100, animate=True)
            self._set_status(
                f"已完成 {done}/{total} 个字符的键入，正在统一检查…",
                level="info",
            )
            return
        self._active_stage = 1
        percent = int(done * 100 / total) if total else 0
        self._set_detail(f"{done}/{total} 字符 · {percent}% · 修正 {total_retries} 次")
        self._set_stages(["done", "active", "pending"])
        self._set_progress_value(percent, animate=True)
        self._set_status(f"已完成 {done}/{total} 个字符的键入", level="info")

    def _on_retrying(self, index, char, label, unit_retries, total_retries):
        self._active_stage = 2
        self._set_progress_state("warning")
        self._set_detail(f"第 {index + 1} 个字符 · 本轮重试 {unit_retries}/3 · 累计修正 {total_retries} 次")
        self._set_stages(["done", "done", "warning"])
        self._set_status(
            f"第 {index + 1} 个字符“{char}”修正中（第 {unit_retries} 次）：{label}。"
            f"累计修正 {total_retries} 次",
            level="warning",
        )

    def _on_succeeded(self, result):
        self._validate_timer.stop()
        self._clear_highlight()
        self._outcome = ("success", None)
        self.countdown_label.hide()
        self._active_stage = 2
        self._set_progress_state("success")
        self._set_progress_value(100, animate=False)
        self._set_stages(["done", "done", "done"])
        self._set_detail(f"共 {result['inserted']} 个字符 · 修正 {result['retries']} 处")
        if result.get("mode") == "clipboard":
            self._set_status(
                f"输入完成：共 {result['inserted']} 个字符，修正 {result['retries']} 处"
                "（iframe 编辑器，已读回校验，输入追加在末尾）。",
                level="success",
            )
        else:
            self._set_status(
                f"输入完成：共 {result['inserted']} 个字符，修正 {result['retries']} 处。",
                level="success",
            )

    def _terminal_stages(self, level):
        stage = min(2, max(0, self._active_stage))
        return ["done"] * stage + [level] + ["pending"] * (2 - stage)

    def _on_failed(self, message, kind, unit_index, inserted, total_retries):
        self._highlight_stop(unit_index)
        self._outcome = ("failure", kind)
        self.countdown_label.hide()
        total = self._total_units or len(self.text_edit.toPlainText())
        percent = int(min(max(inserted, 0), total) * 100 / total) if total else 0
        self._set_progress_value(percent, animate=False)
        if kind == "StopRequested":
            self._set_progress_state("warning")
            self._set_stages(self._terminal_stages("warning"))
            self._set_status(f"已停止输入，已输入 {inserted} 个字符。黄色标记为停止位置。", level="warning")
            self._set_detail(f"共键入 {inserted} 个字符，停在黄色标记处")
            return
        self._set_progress_state("error")
        self._set_stages(self._terminal_stages("error"))
        extra = []
        if inserted:
            extra.append(f"已输入 {inserted} 个字符")
        if unit_index >= 0:
            extra.append("黄色标记为停止位置")
        suffix = f"（{'，'.join(extra)}）" if extra else ""
        self._set_detail(
            f"停止于第 {unit_index + 1} 个字符" if unit_index >= 0 else "停止于未知位置"
        )
        self._set_status(f"输入失败：{message}{suffix}", level="error")

    def _on_worker_finished(self):
        worker = self._worker
        if worker is not None:
            worker.deleteLater()
        self._worker = None
        self._stop_event = None
        self._hotkey_timer.stop()
        self._set_busy(False)

        outcome = self._outcome
        self._outcome = None
        if outcome is None:
            return
        if outcome[0] == "failure" and outcome[1] != "StopRequested":
            QApplication.beep()
            QApplication.alert(self, 3000)

    def closeEvent(self, event):
        self._timer.stop()
        self._validate_timer.stop()
        if self._worker is not None and self._worker.isRunning():
            if self._stop_event is not None:
                self._stop_event.set()
            if not self._worker.wait(2000):
                self._set_status("正在停止输入，请稍候再关闭窗口…", error=True)
                event.ignore()
                return
        self._hotkey_timer.stop()
        event.accept()
