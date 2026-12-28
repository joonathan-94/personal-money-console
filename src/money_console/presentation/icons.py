"""Line icons of the sections, drawn in the colors of the theme on screen."""

from __future__ import annotations

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

# Paths on a 24 x 24 grid.
PATHS = {
    "Inicio": "M3 11 12 3l9 8M5 9.5V21h5v-6h4v6h5V9.5",
    "Movimientos": "M4 8h14l-4-4M20 16H6l4 4",
    "Cuentas": "M3 7h15a3 3 0 0 1 3 3v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2ZM3 7l12-3v3M16 14h2",
    "Categorías": "M4 4h7v7H4ZM13 4h7v7h-7ZM4 13h7v7H4ZM13 13h7v7h-7Z",
    "Etiquetas": "M3 12V4h8l10 10-8 8ZM7.5 8.5h.1",
    "Tasas": "M3 17l6-6 4 4 8-8M15 7h6v6",
    "Presupuestos": "M12 3a9 9 0 1 0 9 9h-9ZM15 3.5V9h5.5A9 9 0 0 0 15 3.5Z",
    "Metas": "M12 3a9 9 0 1 0 .1 0ZM12 8a4 4 0 1 0 .1 0ZM12 12h.1",
    "Recurrentes": "M4 11a8 8 0 0 1 14-4l2 2M20 4v5h-5M20 13a8 8 0 0 1-14 4l-2-2M4 20v-5h5",
    "Revisión Kakeibo": "M5 3h11l3 3v15H5ZM8 9h8M8 13h8M8 17l2 2 4-4",
    "Plan del mes": "M4 5h16v16H4ZM4 10h16M8 3v4M16 3v4M9 15l2 2 4-4",
    "Reportes": "M4 20V4M4 20h16M8 17v-5M12 17V8M16 17v-7",
    "Usuarios": "M9 11a4 4 0 1 0-.1 0ZM2 21a7 7 0 0 1 14 0M17 4a4 4 0 0 1 0 7M18 14a7 7 0 0 1 4 7",
}
SIZE = 18
SCALE = 3  # Sharp on screens with scaling.


def _pixmap(path: str, color: QColor) -> QPixmap:
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
        f'stroke="{color.name()}" stroke-width="1.8" stroke-linecap="round" '
        f'stroke-linejoin="round"><path d="{path}"/></svg>'
    )
    pixmap = QPixmap(SIZE * SCALE, SIZE * SCALE)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(svg.encode())).render(painter, QRectF(pixmap.rect()))
    painter.end()
    pixmap.setDevicePixelRatio(SCALE)
    return pixmap


def section_icon(title: str, normal: QColor, selected: QColor) -> QIcon:
    path = PATHS.get(title)
    icon = QIcon()
    if path:
        icon.addPixmap(_pixmap(path, normal), QIcon.Mode.Normal)
        icon.addPixmap(_pixmap(path, selected), QIcon.Mode.Selected)
    return icon
