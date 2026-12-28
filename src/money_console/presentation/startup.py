"""The first window on screen. It imports little, so it appears while the rest still loads."""

from __future__ import annotations

import sys
import tomllib
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEventLoop, QLibraryInfo, QLocale, Qt, QTranslator
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from money_console import __version__
from money_console.config.paths import get_app_paths
from money_console.presentation.motion import BusyLine, motion
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.theme import Heading, ThemeName, Tone, ToneLabel, apply_theme

ICON_FILE = Path(__file__).with_name("assets") / "icon.ico"
ICON_SIZE = 56


def create_application(argv: list[str] | None = None) -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv if argv is None else argv)
    app.setApplicationName("Personal Money Console")
    app.setOrganizationName("money_console")
    app.setWindowIcon(QIcon(str(ICON_FILE)))

    QLocale.setDefault(QLocale(QLocale.Language.Spanish, QLocale.Country.Chile))
    translator = QTranslator(app)
    translations = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if translator.load("qtbase_es", translations):
        app.installTranslator(translator)
    motion()
    return app


def apply_saved_look(app: QApplication, config_file: Path | None = None) -> None:
    """Use the theme of the last time; a wrong file is reported later, when it is validated."""
    ui: dict[str, object] = {}
    try:
        with (config_file or get_app_paths().config_file).open("rb") as file:
            ui = tomllib.load(file).get("ui", {})
        theme = ThemeName(ui.get("theme", ThemeName.SYSTEM))
    except (OSError, ValueError, AttributeError):
        theme = ThemeName.SYSTEM
    apply_theme(app, theme)
    motion().set_enabled(isinstance(ui, dict) and ui.get("animations", True) is not False)


class Splash(QWidget):
    """Tells what the application is doing while there is no other window."""

    def __init__(self) -> None:
        super().__init__(None, Qt.WindowType.SplashScreen | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setWindowTitle("Personal Money Console")
        self._runner = TaskRunner(self)

        card = QFrame(self)
        card.setObjectName("splash")
        icon = QLabel(card)
        icon.setPixmap(QIcon(str(ICON_FILE)).pixmap(ICON_SIZE, ICON_SIZE))
        self.stage_label = ToneLabel(Tone.MUTED, "Abriendo…", card)
        self.stage_label.setMinimumWidth(300)
        self.line = BusyLine(card)
        version = ToneLabel(Tone.MUTED, f"Versión {__version__}", card)
        version.setAlignment(Qt.AlignmentFlag.AlignRight)

        texts = QVBoxLayout()
        texts.setSpacing(4)
        texts.addWidget(Heading("Personal Money Console", card))
        texts.addWidget(self.stage_label)
        top = QHBoxLayout()
        top.setSpacing(16)
        top.addWidget(icon)
        top.addLayout(texts, 1)
        inside = QVBoxLayout(card)
        inside.setContentsMargins(26, 24, 26, 16)
        inside.setSpacing(14)
        inside.addLayout(top)
        inside.addWidget(self.line)
        inside.addWidget(version)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(card)

    def say(self, stage: str) -> None:
        """Show the window, if it was hidden, with what is happening now."""
        self.stage_label.setText(stage)
        if not self.isVisible():
            self.adjustSize()
            self.move(self.screen().availableGeometry().center() - self.rect().center())
            self.show()
        self.line.set_busy(True, delay=0)
        # What follows may keep this thread busy, so it has to be on screen before.
        QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)

    def wait_for[T](self, operation: Callable[[], T], stage: str) -> T:
        """Run something slow in another thread while the window keeps moving."""
        self.say(stage)
        loop = QEventLoop()
        results: list[T] = []
        errors: list[Exception] = []

        def finish(target: list, value: object) -> None:
            target.append(value)
            loop.quit()

        self._runner.run(
            operation,
            lambda result: finish(results, result),
            lambda exc: finish(errors, exc),
        )
        loop.exec()
        if errors:
            raise errors[0]
        return results[0]

    def leave(self) -> None:
        """Make room for a window that asks or shows something."""
        self.line.set_busy(False)
        self.hide()
