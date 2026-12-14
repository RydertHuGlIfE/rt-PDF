"""Shared outline icons for document tools and workspace controls."""
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

PATHS = {
    "sliders": "M3 6h3m4 0h11M3 12h11m4 0h3M3 18h4m4 0h10 M10 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M18 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M11 18a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
    "pointer": "M4 3l6 18 2.5-7.5L20 11z",
    "home": "M2 11l10-9 10 9M5 9v12h5v-7h4v7h5V9",
    "downloads": "M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5",
    "desktop": "M2 4h20v13H2zM12 17v4m-4 0h8",
    "drive": "M3 14l3-10h12l3 10v6H3zM3 14h18m-4 3h1",
    "new_folder": "M3 5h7l2 3h9v12H3z M9 14h6 M12 11v6",
    "list": "M4 6h1m3 0h12M4 12h1m3 0h12M4 18h1m3 0h12",
    "question": "M12 2a10 10 0 1 1-.01 0 M9 9a3 3 0 1 1 4 2.83q-1 .4-1 2.17 M12 17h.01",
    "info": "M12 2a10 10 0 1 1-.01 0 M12 11v6 M12 7h.01",
    "warning": "M12 3 1 21h22z M12 10v4 M12 17h.01",
    "folder": "M3 5h7l2 3h9v12H3z",
    "back": "M20 12H4m7-7-7 7 7 7",
    "forward": "M4 12h16m-7-7 7 7-7 7",
    "up": "M12 20V4m-7 7 7-7 7 7",
    "chevron_up": "M5 15l7-7 7 7",
    "chevron_down": "M5 9l7 7 7-7",
    "italic": "M10 4h10M4 20h10M15 4 9 20",
    "trash": "M3 6h18M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7",
    "check": "M4 12l5 5L20 6",
    "bookmark": "M6 3h12v18l-6-4-6 4z",
    "note": "M4 3h16v12l-6 6H4z M14 21v-6h6 M8 8h8m-8 4h5",
    "swatch": "M12 3a9 9 0 1 0 .01 0 M12 5a7 7 0 1 0 .01 0 M12 7a5 5 0 1 0 .01 0 M12 9a3 3 0 1 0 .01 0",
    "hidden": "M2 12Q12 -4 22 12 12 28 2 12ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",

    "save_as": "M10 20H3V3h14l4 4v3M7 3v6h9V3M13 18l6-6 3 3-6 6-4 1z",
    "find": "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0m-2 5 6 6",
    "compare": "M2 4h8v16H2z M14 4h8v16h-8z",
    "dark": "M20.8 14A9 9 0 0 1 10 3.2 9 9 0 1 0 20.8 14Z",
    "spread": "M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14",
    "present": "M2 4h20M4 4v13h16V4M12 17v4m-4 0h8M10 8l5 3-5 3z",
    "tabs": "M3 4h18v16H3z M10 4v16 M3 9h7M3 14h7",
    "organize": "M3 2h7v9H3z M14 2h7v9h-7z M3 15h7v7H3z M14 18h7m-3-3 3 3-3 3",
    "stamp": "M8 14v-2c0-2 1-3 1-5a3 3 0 0 1 6 0c0 2 1 3 1 5v2M4 14h16v4H4zM5 21h14",
    "export": "M13 3H4v18h16v-9 M11 13 21 3m-7 0h7v7",
    "merge": "M4 4v3c0 4 8 3 8 8 M20 4v3c0 4-8 3-8 8 M12 14v7m-4-4 4 4 4-4",
    "split": "M12 21v-6c0-5-7-4-7-9V3m-3 3 3-3 3 3 M12 15c0-5 7-4 7-9V3m-3 3 3-3 3 3",
    "compress": "M3 3l6 6m-5 0h5V4 M21 3l-6 6m5 0h-5V4 M3 21l6-6m-5 0h5v5 M21 21l-6-6m5 0h-5v5",
    "pages": "M8 3h9l3 3v12H8z M4 7v15h12 M12 10h4m-4 4h4",
    "rotate": "M7 8a7 7 0 1 1-1 9 M3 8h5V3 M10 10h5v7h-5z",
    "handout": "M3 4h18v16H3z M6 7h5v4H6z M14 7h4m-4 3h4 M6 14h5v3H6z M14 14h4m-4 3h4",
    "text": "M5 2h9l5 5v15H5z M14 2v6h5 M8 12h8m-8 4h6",
    "images": "M3 5h18v14H3z M4 17l5-6 4 4 3-3 5 5 M15 9h.2",
    "convert": "M7 3h13v15H7z M3 7v15h13 M8 14l4-5 6 6",
    "security": "M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3",
    "sidebar": "M3 4h18v16H3z M9 4v16 M5.5 8h1m-1 4h1",
    "radial": "M12 2a10 10 0 1 0 .01 0 M12 8a4 4 0 1 0 .01 0 M12 2v6m10 4h-6m-4 10v-6M2 12h6",
    "smooth": "M4 8l4-4 4 4 M8 4v12 M12 16l4 4 4-4 M16 20V8",
    "tools": "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
    "close": "M6 6l12 12M18 6L6 18",
    "left": "M15 5l-7 7 7 7",
    "right": "M9 5l7 7-7 7",
    "save": "M4 3h13l4 4v14H3V3z M7 3v6h9V3 M7 21v-7h10v7",
    "new": "M12 5v14 M5 12h14",
    "document": "M5 2h9l5 5v15H5z M14 2v6h5",
    "recent": "M12 3a9 9 0 1 1-7.9 4.6 M2 4v5h5 M12 7v5l4 2",
    "open": "M3 18V5h7l2 3h8v3 M3 19l3-8h16l-3 8z",
}


@lru_cache(maxsize=128)
def icon(kind, color="#e3d7f4"):
    data = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
            f'<path d="{PATHS[kind]}" fill="none" stroke="{color}" stroke-width="1.65" '
            'stroke-linejoin="round" stroke-linecap="round"/></svg>')
    return _svg_icon(data)


@lru_cache(maxsize=1)
def brand_icon():
    for filename in ("logo.png", "logo.ico"):
        path = Path(__file__).with_name(filename)
        if path.is_file():
            custom = QIcon(str(path))
            if not custom.pixmap(42, 42).isNull():
                return custom
    return _svg_icon("""
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40">
          <path fill="#9365da" d="M2 9 24 2 33 31 11 38z"/>
          <path fill="#d6baff" d="M11 3h16l10 10v23H11z"/>
          <path fill="#fff0fc" d="M27 3v10h10z"/>
          <path fill="#552993" d="M16 17h16v3H16zm0 6h11v3H16z"/>
        </svg>
    """, size=256)


def _svg_icon(data, size=96):
    image = QPixmap(size, size)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    QSvgRenderer(QByteArray(data.encode())).render(painter)
    painter.end()
    return QIcon(image)
