"""User manual: one Markdown file per topic, with an index, a search and links."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QColor,
    QFont,
    QKeySequence,
    QShortcut,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextFrameFormat,
    QTextLength,
    QTextTable,
)
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from money_console.domain.text import fold
from money_console.presentation.cat_companions import GuideCat
from money_console.presentation.matrix_effects import CAPTION_ROLE, CaptionDelegate
from money_console.presentation.palettes import Tone
from money_console.presentation.theme import MATRIX_FONTS, ToneLabel, scaled, shown_look

FOLDER = Path(__file__).with_name("manual")
LINK_SCHEME = "tema"
INDEX: Mapping[str, tuple[str, ...]] = {
    "Para empezar": ("primeros-pasos", "kakeibo", "dudas"),
    "Día a día": ("inicio", "movimientos", "transferencias", "cuentas", "tarjetas"),
    "Planificación": ("presupuestos", "metas", "revision", "recurrentes", "plan"),
    "Análisis": ("reportes",),
    "Configuración": ("categorias", "etiquetas", "tasas", "usuarios", "ajustes", "atajos"),
    "Seguridad y datos": ("acceso", "historial", "respaldos", "csv", "conexion"),
}
SLUG_ROLE = CAPTION_ROLE + 1
INDEX_WIDTH = 230
HEADING_SCALES = {1: 1.7, 2: 1.25}
LINE_HEIGHT = 125  # Percent.


@dataclass(frozen=True, slots=True)
class Topic:
    slug: str
    title: str
    markdown: str
    searchable: str


@cache
def topics() -> Mapping[str, Topic]:
    """Return every topic in the order of the index."""
    result = {}
    for slug in (slug for slugs in INDEX.values() for slug in slugs):
        markdown = (FOLDER / f"{slug}.md").read_text(encoding="utf-8")
        document = QTextDocument()
        document.setMarkdown(markdown)
        title = document.firstBlock().text()
        result[slug] = Topic(slug, title, markdown, fold(document.toPlainText()))
    return result


def search(query: str) -> list[Topic]:
    """Return the topics with all the words: first in the title, then in a heading."""
    words = fold(query).split()

    def rank(topic: Topic) -> int:
        headings = [line for line in fold(topic.markdown).splitlines() if line.startswith("#")]
        found = [line for line in headings if all(word in line for word in words)]
        if not found:
            return 2
        return 0 if headings[0] in found else 1

    matches = (topic for topic in topics().values() if all(w in topic.searchable for w in words))
    return sorted(matches, key=rank)


class HelpWindow(QDialog):
    """Stays open next to the window that asked for it."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._slug = ""
        self._history: list[str] = []
        # Qt may announce a style while the rest of the window is being built.
        self._restyle_timer = QTimer(self)
        self._restyle_timer.setSingleShot(True)
        self._restyle_timer.timeout.connect(self._restyle)
        self.setWindowTitle("Manual de ayuda")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.resize(880, 640)

        self.search_edit = QLineEdit(self)
        self.search_edit.setPlaceholderText("Buscar en la ayuda")
        self.search_edit.setClearButtonEnabled(True)
        self.index = QListWidget(self)
        self.index.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.index.setItemDelegate(CaptionDelegate(self.index, indent=8))
        self.index.setObjectName("help_index")
        self.index.setAccessibleName("Temas")
        self.no_results = ToneLabel(Tone.MUTED, "Sin resultados. Prueba con otra palabra.", self)
        self.no_results.hide()
        self.back_button = QPushButton("Volver", self)
        self.back_button.setAutoDefault(False)
        self.back_button.setToolTip("Volver al tema anterior (Alt+Izquierda)")
        self.back_button.setShortcut(QKeySequence("Alt+Left"))
        self.text = QTextBrowser(self)
        self.text.setOpenLinks(False)
        self.text.document().setDocumentMargin(18)

        side = QVBoxLayout()
        for widget in (self.search_edit, self.no_results, self.index):
            widget.setFixedWidth(scaled(INDEX_WIDTH))
            side.addWidget(widget)
        self.guide = GuideCat(self)
        self.guide.setFixedWidth(scaled(INDEX_WIDTH))
        side.addWidget(self.guide)
        side.addWidget(self.back_button)
        side.setStretchFactor(self.index, 1)
        layout = QHBoxLayout(self)
        layout.setSpacing(12)
        layout.addLayout(side)
        layout.addWidget(self.text, 1)

        self.search_edit.textChanged.connect(self._search)
        self.search_edit.returnPressed.connect(self.index.setFocus)
        self.index.currentItemChanged.connect(self._open_item)
        self.text.anchorClicked.connect(self._open_link)
        self.back_button.clicked.connect(self._go_back)
        self.text.verticalScrollBar().valueChanged.connect(self._follow_reading)
        QShortcut(QKeySequence.StandardKey.Find, self, self.search_edit.setFocus)
        self.index.ensurePolished()  # The height of the rows depends on the style.
        self._fill_index()
        if isinstance(parent, QDialog):
            parent.finished.connect(self.close)

    @property
    def slug(self) -> str:
        return self._slug

    def open_topic(self, slug: str) -> None:
        """Show a topic asked for from outside, without what was being searched."""
        self.search_edit.clear()
        self._go_to(slug)

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.StyleChange:
            self._restyle_timer.start(0)  # A theme change sends several of these.

    def _go_to(self, slug: str) -> None:
        if slug == self._slug:
            return
        if self._slug:
            self._history.append(self._slug)
        self._show(slug)

    def _go_back(self) -> None:
        if self._history:
            self._show(self._history.pop())

    def _open_item(self, item: QListWidgetItem | None) -> None:
        if item is not None:
            self._go_to(item.data(SLUG_ROLE))

    def _open_link(self, url: QUrl) -> None:
        if url.scheme() == LINK_SCHEME:
            self._go_to(url.path())

    def _show(self, slug: str) -> None:
        self._slug = slug
        self.back_button.setEnabled(bool(self._history))
        self._render()
        self._mark_current()
        self._highlight()
        self.guide.open_page(next(part for part, slugs in INDEX.items() if slug in slugs))
        self._follow_reading()

    def _follow_reading(self) -> None:
        bar = self.text.verticalScrollBar()
        self.guide.read_to(bar.value() / bar.maximum() if bar.maximum() else 0.0)

    def _fill_index(self) -> None:
        query = self.search_edit.text()
        found = search(query)
        captions = {slugs[0]: caption for caption, slugs in INDEX.items()}
        self.index.blockSignals(True)
        self.index.clear()
        for topic in found:
            item = QListWidgetItem(topic.title, self.index)
            item.setData(SLUG_ROLE, topic.slug)
            if not query.strip() and topic.slug in captions:
                item.setData(CAPTION_ROLE, captions[topic.slug])
        self.index.blockSignals(False)
        self.no_results.setVisible(not found)
        self._mark_current()

    def _mark_current(self) -> None:
        self.index.blockSignals(True)
        self.index.setCurrentRow(-1)
        for row in range(self.index.count()):
            if self.index.item(row).data(SLUG_ROLE) == self._slug:
                self.index.setCurrentRow(row)
        self.index.blockSignals(False)

    def _search(self) -> None:
        self._fill_index()
        if self.search_edit.text().strip() and self.index.count():
            # Not through the history: every letter typed may change the first result.
            self._show(self.index.item(0).data(SLUG_ROLE))
        else:
            self._highlight()

    def _highlight(self) -> None:
        """Mark the searched words and move to the first one."""
        look = shown_look()
        style = QTextCharFormat()
        style.setBackground(QColor(look.selected))
        style.setForeground(QColor(look.selected_text))
        content = fold(self.text.document().toPlainText())
        marks = []
        for word in set(fold(self.search_edit.text()).split()):
            start = content.find(word)
            while start >= 0:
                mark = QTextEdit.ExtraSelection()
                mark.format = style
                mark.cursor = QTextCursor(self.text.document())
                mark.cursor.setPosition(start)
                mark.cursor.setPosition(start + len(word), QTextCursor.MoveMode.KeepAnchor)
                marks.append(mark)
                start = content.find(word, start + len(word))
        self.text.setExtraSelections(marks)
        if marks:
            first = min(marks, key=lambda mark: mark.cursor.selectionStart())
            place = QTextCursor(self.text.document())
            place.setPosition(first.cursor.selectionStart())
            self.text.setTextCursor(place)
            # Near the top, with some of the text above it.
            offset = self.text.cursorRect().top() - self.text.viewport().height() // 4
            bar = self.text.verticalScrollBar()
            bar.setValue(bar.value() + offset)

    def _restyle(self) -> None:
        """The colors are part of the text, so a new theme needs to write it again."""
        if self._slug:
            position = self.text.verticalScrollBar().value()
            self._render()
            self._highlight()
            self.text.verticalScrollBar().setValue(position)

    def _render(self) -> None:
        self.text.setMarkdown(topics()[self._slug].markdown)
        document = self.text.document()
        whole = QTextCursor(document)
        whole.select(QTextCursor.SelectionType.Document)
        spacing = QTextBlockFormat()
        spacing.setLineHeight(
            LINE_HEIGHT, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value
        )
        whole.mergeBlockFormat(spacing)
        self._style_text(document)
        for frame in document.rootFrame().childFrames():
            if isinstance(frame, QTextTable):
                self._style_table(frame)
        self.text.moveCursor(QTextCursor.MoveOperation.Start)

    def _style_text(self, document: QTextDocument) -> None:
        look = shown_look()
        code = QTextCharFormat()
        code.setBackground(QColor(look.hover))
        code.setForeground(QColor(look.heading))
        code.setFontFamilies(list(MATRIX_FONTS))
        block = document.begin()
        while block.isValid():
            cursor = QTextCursor(block)
            level = block.blockFormat().headingLevel()
            if level:
                heading = QTextCharFormat()
                heading.setForeground(QColor(look.heading))
                heading.setFontWeight(QFont.Weight.Bold)
                heading.setFontPointSize(self.text.font().pointSizeF() * HEADING_SCALES[level])
                # Selecting the block itself would also take the end of the previous one.
                cursor.movePosition(
                    QTextCursor.MoveOperation.EndOfBlock, QTextCursor.MoveMode.KeepAnchor
                )
                cursor.setCharFormat(heading)
                margins = QTextBlockFormat()
                margins.setTopMargin(0 if level == 1 else 16)
                margins.setBottomMargin(6)
                cursor.mergeBlockFormat(margins)
            else:
                spans = [
                    (part.fragment().position(), part.fragment().length())
                    for part in block
                    if part.fragment().charFormat().fontFixedPitch()
                ]
                for start, length in spans:
                    cursor.setPosition(start)
                    cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
                    cursor.mergeCharFormat(code)
            block = block.next()

    def _style_table(self, table: QTextTable) -> None:
        look = shown_look()
        style = table.format()
        style.setBorder(1)
        style.setBorderStyle(QTextFrameFormat.BorderStyle.BorderStyle_Solid)
        style.setBorderBrush(QColor(look.border))
        style.setBorderCollapse(True)
        style.setCellSpacing(0)
        style.setCellPadding(7)
        style.setTopMargin(6)
        style.setWidth(QTextLength(QTextLength.Type.PercentageLength, 100))
        table.setFormat(style)
        for column in range(table.columns()):
            cell = table.cellAt(0, column)
            header = cell.format()
            header.setBackground(QColor(look.alternate))
            cell.setFormat(header)


def open_help(parent: QWidget, slug: str) -> HelpWindow:
    """Show a topic in the help window of `parent`.

    It belongs to the window that asks: a dialog blocks any help opened from another one.
    """
    window = parent.findChild(HelpWindow, options=Qt.FindChildOption.FindDirectChildrenOnly)
    if window is None:
        window = HelpWindow(parent)
    window.open_topic(slug)
    window.show()
    window.raise_()
    window.activateWindow()
    return window


def add_help_key(dialog: QDialog) -> None:
    """Open with F1 the topic that the dialog names in `help_topic`."""
    QShortcut(QKeySequence(Qt.Key.Key_F1), dialog, lambda: open_help(dialog, dialog.help_topic))
