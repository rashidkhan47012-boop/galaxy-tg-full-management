"""Application entry point for the Telegram monitor desktop app."""

from __future__ import annotations

import sys

from PySide6.QtWidgets import QApplication

from app.data.database import init_db
from app.ui import MainWindow
from app.utils import configure_logging


def main() -> int:
    configure_logging()
    init_db()

    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
