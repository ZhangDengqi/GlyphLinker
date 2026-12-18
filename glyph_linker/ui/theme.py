"""Light theme tokens and Qt stylesheet for the input panel."""

# Colors are also consumed by custom-painted widgets.
CANVAS = "#F5F7FA"
SURFACE = "#FFFFFF"
SURFACE_MUTED = "#F3F4F6"
BORDER = "#DCE3EA"
BORDER_STRONG = "#C9D2DC"
TEXT = "#1F2937"
TEXT_SECONDARY = "#5B6573"
TEXT_DISABLED = "#9CA3AF"
PRIMARY = "#2563EB"
PRIMARY_HOVER = "#1D4ED8"
PRIMARY_PRESSED = "#1E40AF"
PRIMARY_TEXT = "#1D4ED8"
PRIMARY_SOFT = "#EAF1FF"
SUCCESS = "#15803D"
SUCCESS_TEXT = "#166534"
SUCCESS_SOFT = "#DCFCE7"
WARNING = "#B45309"
WARNING_TEXT = "#92400E"
WARNING_SOFT = "#FEF3C7"
ERROR = "#B91C1C"
ERROR_SOFT = "#FEE2E2"
STOP_HIGHLIGHT = "#FFE066"
INVALID_BG = "#FEE2E2"
INVALID_FG = "#991B1B"
INVALID_LINE = "#DC2626"
TRACK = "#E5E7EB"
IDLE_DOT = "#8A94A3"

STYLESHEET = """
QMainWindow {
    background: #F5F7FA;
}
QWidget#centralWidget {
    background: #F5F7FA;
}
QLabel {
    color: #1F2937;
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", sans-serif;
    background: transparent;
}
QLabel#appTitle {
    font-size: 18px;
    font-weight: 600;
}
QLabel#cardTitle {
    font-size: 14px;
    font-weight: 600;
}
QLabel#charCountLabel {
    font-size: 12px;
    color: #5B6573;
}
QLabel#supportLabel {
    font-size: 12px;
    color: #5B6573;
}
QLabel#f9Hint {
    font-size: 12px;
    color: #5B6573;
}
QLabel#detailLabel {
    font-size: 12px;
    color: #5B6573;
}
QLabel#statusLabel {
    font-size: 14px;
    font-weight: 500;
    color: #1F2937;
}
QLabel#statusLabel[level="error"] {
    color: #B91C1C;
}
QLabel#statusLabel[level="warning"] {
    color: #92400E;
}
QLabel#statusLabel[level="success"] {
    color: #166534;
}
QLabel#statusLabel[level="info"] {
    color: #1F2937;
}
QLabel#countdownLabel {
    font-size: 24px;
    font-weight: 600;
    color: #2563EB;
}
QLabel#modeChip, QLabel#validationChip {
    font-size: 12px;
    border-radius: 11px;
    padding: 2px 10px;
    background: #EEF1F5;
    color: #4B5563;
}
QLabel#modeChip {
    background: #EAF1FF;
    color: #1D4ED8;
}
QLabel#modeChip[mode="clipboard"] {
    background: #FEF3C7;
    color: #92400E;
}
QLabel#validationChip[tone="success"] {
    background: #DCFCE7;
    color: #166534;
}
QLabel#validationChip[tone="error"] {
    background: #FEE2E2;
    color: #B91C1C;
}
QLabel#validationChip[tone="info"] {
    background: #EAF1FF;
    color: #1D4ED8;
}
QLabel#locateLabel {
    font-size: 13px;
    color: #92400E;
}
QFrame#inputCard, QFrame#runCard {
    background: #FFFFFF;
    border: 1px solid #DCE3EA;
    border-radius: 10px;
}
QFrame#locatorBar {
    background: #FFFBEB;
    border: 1px solid #FDE68A;
    border-radius: 6px;
}
QPlainTextEdit#textEdit {
    background: #FFFFFF;
    color: #1F2937;
    border: 1px solid #D6DDE6;
    border-radius: 8px;
    padding: 10px 12px;
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", sans-serif;
    font-size: 15px;
    selection-background-color: #DBEAFE;
    selection-color: #1F2937;
}
QPlainTextEdit#textEdit:focus {
    border: 2px solid #2563EB;
    padding: 9px 11px;
}
QPlainTextEdit#textEdit[locked="true"] {
    background: #F3F4F6;
    color: #4B5563;
    border: 1px solid #E5E7EB;
}
QPushButton#startButton {
    font-size: 14px;
    font-weight: 600;
    color: #FFFFFF;
    background: #2563EB;
    border: 1px solid #2563EB;
    border-radius: 6px;
    min-height: 34px;
    padding: 0 18px;
}
QPushButton#startButton:hover {
    background: #1D4ED8;
    border-color: #1D4ED8;
}
QPushButton#startButton:pressed {
    background: #1E40AF;
    border-color: #1E40AF;
}
QPushButton#startButton:focus {
    border: 2px solid #93C5FD;
    padding: 0 17px;
}
QPushButton#startButton:disabled {
    background: #E5E7EB;
    border-color: #E5E7EB;
    color: #9CA3AF;
}
QPushButton#stopButton {
    font-size: 13px;
    font-weight: 600;
    color: #B91C1C;
    background: #FFFFFF;
    border: 1px solid #FCA5A5;
    border-radius: 6px;
    min-height: 34px;
    padding: 0 16px;
}
QPushButton#stopButton:hover {
    background: #FEF2F2;
}
QPushButton#stopButton:pressed {
    background: #FEE2E2;
}
QPushButton#stopButton:focus {
    border: 2px solid #2563EB;
    padding: 0 15px;
}
QPushButton#stopButton:disabled {
    color: #9CA3AF;
    border-color: #D1D5DB;
    background: #FFFFFF;
}
QPushButton#locateButton {
    font-size: 12px;
    font-weight: 600;
    color: #1D4ED8;
    background: transparent;
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 2px 8px;
}
QPushButton#locateButton:hover {
    background: #EAF1FF;
}
QPushButton#locateButton:focus {
    border: 2px solid #2563EB;
}
QProgressBar#progressBar {
    background: #E5E7EB;
    border: none;
    border-radius: 3px;
    min-height: 6px;
    max-height: 6px;
}
QProgressBar#progressBar::chunk {
    background: #2563EB;
    border-radius: 3px;
}
QProgressBar#progressBar[state="success"]::chunk {
    background: #16A34A;
}
QProgressBar#progressBar[state="warning"]::chunk {
    background: #D97706;
}
QProgressBar#progressBar[state="error"]::chunk {
    background: #DC2626;
}
"""
