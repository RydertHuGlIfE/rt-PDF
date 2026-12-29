"""Shared outline icons for document tools and workspace controls."""
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from appearance import theme

PATHS = {
    "audio": "M3 9h4l5-4v14l-5-4H3zM16 8q4 4 0 8M19 5q7 7 0 14",
    "signature": "M3 17q4-3 7-10c3-7 6-1 1 5-6 8-7 2 0 1q2-1 2 2l3-3q0 4 5 1M3 20h18",
    "print": "M6 8V3h12v5M6 17H4q-2 0-2-2v-5q0-2 2-2h16q2 0 2 2v5q0 2-2 2h-2M6 14h12v7H6zM17 11h1",
    "focus": "M9 3H5q-2 0-2 2v4M15 3h4q2 0 2 2v4M3 15v4q0 2 2 2h4M21 15v4q0 2-2 2h-4",
    "settings": "M10 2h4l.6 2.7 2 .9 2.4-1.3 2.8 4-2.1 1.9v3.6l2.1 1.9-2.8 4-2.4-1.3-2 .9L14 22h-4l-.6-2.7-2-.9L5 19.7l-2.8-4 2.1-1.9v-3.6L2.2 8.3l2.8-4 2.4 1.3 2-.9z M15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0",
    "palette": "M12 2a10 10 0 0 0 0 20c2 0 3-2 2-3.5-1.4-2.3.3-4 2.4-4h2.1c5.9 0 4.3-12.5-6.5-12.5z M7 10h.5M10 6.8h.5M15 7h.5M17.7 10h.5M6.5 14.5h.5",
    "shapes": "M3 3h7v7H3z M17 2l5 8H12z M10 17.5a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0 M17 13l4.5 4.5L17 22l-4.5-4.5z",
    "layout": "M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2zM3 9h18M10 9v12",
    "reset": "M3 4v6h6M3 10a9 9 0 1 1 2 8",
    "text_edit": "M4 7V4h16v3 M12 4v15 M8 19h8 M3 22h18",
    "text_add": "M3 7V5h13v2M9.5 5v14M6 19h7M18 11v8M14 15h8",
    "move": "M12 2v20M2 12h20M8.5 5.5 12 2l3.5 3.5M8.5 18.5 12 22l3.5-3.5M5.5 8.5 2 12l3.5 3.5M18.5 8.5 22 12l-3.5 3.5",
    "pen": "M4 13l11-10q1-1 2 0l4 4q1 1 0 2L11 20l-8 1zM4 13l7 7M3 21l4-4M13 5l6 6",
    "highlighter": "M3 21h15M5 17l2-3-1-1L16 3q1-1 2 0l3 3q1 1 0 2L11 18l-1-1-3 2zM9 10l5 5",
    "eraser": "M3 13l10-10q1-1 2 0l6 6q1 1 0 2l-9 9H8l-5-5q-1-1 0-2z M8 8l8 8 M12 20h9",
    "rect": "M6 5h12q3 0 3 3v8q0 3-3 3H6q-3 0-3-3V8q0-3 3-3z",
    "undo": "M8 5l-5 5 5 5M3 10h10q8 0 8 9",
    "redo": "M16 5l5 5-5 5M21 10H11q-8 0-8 9",
    "sliders": "M3 6h3m4 0h11M3 12h11m4 0h3M3 18h4m4 0h10 M10 6a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M18 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M11 18a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
    "pointer": "M4 3l16 7-7 3-3 7z M13 13l7 7",
    "home": "M3 10l9-8 9 8v9q0 2-2 2h-5v-7h-4v7H5q-2 0-2-2z",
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
    "compare": "M8 4H5q-2 0-2 2v12q0 2 2 2h3M16 4h3q2 0 2 2v12q0 2-2 2h-3M12 3v18",
    "dark": "M20.8 14A9 9 0 0 1 10 3.2 9 9 0 1 0 20.8 14Z",
    "spread": "M12 6Q8 3 2 5v14q6-2 10 1 4-3 10-1V5q-6-2-10 1v14",
    "present": "M2 4h20M4 4v13h16V4M12 17v4m-4 0h8M10 8l5 2.5-5 2.5z",
    "tabs": "M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2zM10 3v18M6.5 8h.1M6.5 12h.1",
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
    "radial": "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0M12 2v6 M3 8l5 2 M6 20l4-5 M18 20l-4-5 M21 8l-5 2",
    "smooth": "M5 7l4-4 4 4M9 3v12M11 17l4 4 4-4M15 21V9",
    "tools": "M3 3h7v7H3zM14 6.5a3.5 3.5 0 1 1 7 0 3.5 3.5 0 1 1-7 0 M6.5 13l4 4-4 4-4-4zM14 14h7v7h-7z",
    "close": "M6 6l12 12M18 6L6 18",
    "left": "M15 5l-7 7 7 7",
    "right": "M9 5l7 7-7 7",
    "save": "M4 3h13l4 4v14H3V3z M7 3v6h9V3 M7 21v-7h10v7",
    "new": "M12 5v14 M5 12h14",
    "document": "M5 4q0-2 2-2h7l5 5v13q0 2-2 2H7q-2 0-2-2zM14 2v6h5M9 12h6M9 16h4",
    "recent": "M12 3a9 9 0 1 1-7.9 4.6 M2 4v5h5 M12 7v5l4 2",
    "open": "M3 18V6q0-2 2-2h5l2.5 3H19q2 0 2 2M3 19l3.5-8H22l-3.5 8z",
}


def icon(kind, color="#e3d7f4"):
    # Color swatches represent real annotation colors.
    tone = color if kind == "swatch" else theme.color(color)
    return _glyph(kind, tone, theme["icons"])


@lru_cache(maxsize=256)
def _glyph(kind, color, variant):
    weight = {"Rounded": 1.9, "Bold": 2.55, "Sharp": 1.65}[variant]
    cap, join = ("square", "miter") if variant == "Sharp" else ("round", "round")
    data = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
            f'<path d="{PATHS[kind]}" fill="none" stroke="{color}" stroke-width="{weight}" '
            f'stroke-linejoin="{join}" stroke-linecap="{cap}"/></svg>')
    return _svg_icon(data)


def set_glyph(widget, kind, color="#e3d7f4", active=False, size=0):
    """Keep live buttons and icon labels in sync with the selected symbol style."""
    widget._material_glyph = (kind, color, active, size)
    glyph = icon(kind, color) if kind else QIcon()
    if size:
        widget.setPixmap(glyph.pixmap(size, size))
        return
    if active:
        glyph = QIcon(glyph)
        glyph.addPixmap(icon(kind, "#35155e").pixmap(48, 48), QIcon.Normal, QIcon.On)
    if hasattr(widget, "_search_action"):
        widget._search_action.setIcon(glyph)
    else:
        widget.setIcon(glyph)


def add_search_icon(edit):
    from PySide6.QtWidgets import QLineEdit
    edit._search_action = edit.addAction(icon("find"), QLineEdit.LeadingPosition)
    set_glyph(edit, "find", "#cac0d7")


@lru_cache(maxsize=1)
def brand_icon():
    for filename in ("logo.png", "logo.ico"):
        path = Path(__file__).with_name(filename)
        if path.is_file():
            custom = QIcon(str(path))
            if not custom.pixmap(42, 42).isNull():
                return custom
    return _svg_icon("""
        <svg xmlns="http://www.w3.org/2000/svg" width="1024" height="1024" viewBox="0 0 1024 1024">
          <defs>
            <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0" stop-color="#35155e"/>
              <stop offset="1" stop-color="#21083f"/>
            </linearGradient>
            <linearGradient id="paper" x1="0" y1="0" x2="0.9" y2="1">
              <stop offset="0" stop-color="#e0caff"/>
              <stop offset="1" stop-color="#b98af4"/>
            </linearGradient>
            <linearGradient id="fold" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0" stop-color="#f0e5ff"/>
              <stop offset="1" stop-color="#cdaafa"/>
            </linearGradient>
          </defs>
          <rect x="40" y="40" width="944" height="944" rx="190" fill="url(#bg)"/>
          <path d="M330 300 Q330 265 365 255 L630 190 Q658 183 680 204 L785 309 Q806 330 806 358 L806 520 Q806 554 773 563 L600 610 L600 478 L330 542 Z" fill="url(#paper)"/>
          <path d="M630 190 Q657 183 680 204 L785 309 Q806 330 806 358 L694 358 Q630 358 630 294 Z" fill="url(#fold)"/>
          <path d="M330 542 L566 486 L566 618 L566 704 Q566 737 534 746 L300 810 Q260 821 260 780 L260 562 Q260 535 286 526 Z" fill="url(#paper)"/>
          <path d="M330 542 L600 478 L600 610 L566 618 L566 486 L330 550 Z" fill="#2b0d50"/>
        </svg>
    """, size=256)


def _svg_icon(data, size=96):
    image = QPixmap(size, size)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    QSvgRenderer(QByteArray(data.encode())).render(painter)
    painter.end()
    return QIcon(image)
