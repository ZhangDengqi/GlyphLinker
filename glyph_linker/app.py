import sys

from PySide6.QtWidgets import QApplication

from . import __version__
from .ui.icon import app_icon
from .ui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("GlyphLinker")
    app.setApplicationVersion(__version__)
    app.setWindowIcon(app_icon())
    window = MainWindow()
    window.show()
    return app.exec()
