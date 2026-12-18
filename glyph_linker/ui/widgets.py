"""Small custom-painted UI widgets for the input panel."""
from PySide6.QtCore import QAbstractAnimation, QEasingCurve, QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QWidget

from . import theme
from .motion import animations_enabled


class StatusDot(QWidget):
    """A small colored dot with a restrained color fade and optional breathing."""

    _COLORS = {
        "idle": theme.IDLE_DOT,
        "info": theme.PRIMARY,
        "warning": theme.WARNING,
        "success": theme.SUCCESS,
        "error": theme.ERROR,
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(12, 12)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self._level = "idle"
        self._color = QColor(self._COLORS["idle"])
        self._opacity = 1.0

        self._color_anim = QVariantAnimation(self)
        self._color_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._color_anim.valueChanged.connect(self._on_color)

        self._pulse_anim = QVariantAnimation(self)
        self._pulse_anim.setStartValue(1.0)
        self._pulse_anim.setKeyValueAt(0.5, 0.45)
        self._pulse_anim.setEndValue(1.0)
        self._pulse_anim.setDuration(1800)
        self._pulse_anim.setLoopCount(-1)
        self._pulse_anim.setEasingCurve(QEasingCurve.InOutSine)
        self._pulse_anim.valueChanged.connect(self._on_opacity)

    def _on_color(self, value):
        self._color = QColor(value)
        self.update()

    def _on_opacity(self, value):
        self._opacity = float(value)
        self.update()

    def set_level(self, level, pulse=None):
        if level not in self._COLORS:
            level = "idle"
        previous = self._level
        self._level = level
        target = QColor(self._COLORS[level])
        self._color_anim.stop()
        if animations_enabled() and self._color != target:
            self._color_anim.setStartValue(self._color)
            self._color_anim.setEndValue(target)
            self._color_anim.setDuration(160)
            self._color_anim.start()
        else:
            self._color = target
            self.update()

        if pulse is None:
            pulse = level == "info"
        if animations_enabled() and pulse:
            if previous != level or self._pulse_anim.state() != QAbstractAnimation.Running:
                self._pulse_anim.stop()
                self._pulse_anim.start()
        else:
            self._pulse_anim.stop()
            self._opacity = 1.0
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        color = QColor(self._color)
        color.setAlphaF(max(0.0, min(1.0, self._opacity)))
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(QRectF(1.5, 1.5, 9.0, 9.0))


class StageStrip(QWidget):
    """Three compact stages: 准备 / 键入 / 校验."""

    STAGES = ("准备", "键入", "校验")

    _NODE = {
        "pending": QColor("#C9D2DC"),
        "active": QColor(theme.PRIMARY),
        "done": QColor(theme.PRIMARY),
        "warning": QColor("#D97706"),
        "error": QColor("#DC2626"),
    }
    _TEXT = {
        "pending": QColor("#8A94A3"),
        "active": QColor(theme.TEXT),
        "done": QColor(theme.TEXT),
        "warning": QColor(theme.WARNING_TEXT),
        "error": QColor(theme.ERROR),
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self._states = ["pending", "pending", "pending"]
        self._font = QFont("Microsoft YaHei UI")
        self._font.setPixelSize(12)
        self.setFixedSize(210, 24)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)

    def set_states(self, states):
        self._states = list(states)[:3] + ["pending"] * (3 - len(states))
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setFont(self._font)
        metrics = QFontMetrics(self._font)
        slot = self.width() / 3.0
        center_y = self.height() / 2.0
        groups = []
        for index, label in enumerate(self.STAGES):
            text_width = metrics.horizontalAdvance(label)
            group_width = 10 + 6 + text_width
            x = index * slot + (slot - group_width) / 2.0
            groups.append((x, text_width))

        for index in range(2):
            start = groups[index][0] + 10 + 6 + groups[index][1] + 5
            end = groups[index + 1][0] - 5
            if end > start:
                pen = QPen(
                    QColor(theme.PRIMARY)
                    if self._states[index] in ("done", "active")
                    else QColor(theme.BORDER)
                )
                pen.setWidthF(1.4)
                painter.setPen(pen)
                painter.drawLine(QPointF(start, center_y), QPointF(end, center_y))

        for index, label in enumerate(self.STAGES):
            state = self._states[index]
            if state not in self._NODE:
                state = "pending"
            x, _ = groups[index]
            node_x = x + 5
            radius = 5.0 if state == "active" else 4.2
            painter.setPen(Qt.NoPen)
            painter.setBrush(self._NODE[state])
            painter.drawEllipse(QPointF(node_x, center_y), radius, radius)
            if state == "active":
                painter.setBrush(QColor("#FFFFFF"))
                painter.drawEllipse(QPointF(node_x, center_y), 1.9, 1.9)
            elif state == "done":
                pen = QPen(QColor("#FFFFFF"))
                pen.setWidthF(1.5)
                pen.setCapStyle(Qt.RoundCap)
                painter.setPen(pen)
                painter.drawLine(
                    QPointF(node_x - 2.0, center_y),
                    QPointF(node_x - 0.4, center_y + 1.6),
                )
                painter.drawLine(
                    QPointF(node_x - 0.4, center_y + 1.6),
                    QPointF(node_x + 2.2, center_y - 1.7),
                )
            painter.setPen(self._TEXT[state])
            painter.drawText(
                QPointF(x + 16, center_y + metrics.ascent() / 2.0 - 1),
                label,
            )
