from __future__ import annotations

import sys

import matplotlib
import psycopg  # noqa: F401
import sqlalchemy  # noqa: F401
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QLabel, QWidget

matplotlib.use("Agg")


def main() -> int:
    app = QApplication(sys.argv)
    window = QWidget()
    window.setWindowTitle("Personal Money Console — Smoke")
    window.resize(420, 180)

    label = QLabel("Smoke test OK", window)
    label.move(140, 70)
    window.show()

    QTimer.singleShot(1500, app.quit)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
