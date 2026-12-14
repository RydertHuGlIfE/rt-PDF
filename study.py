"""An optional study view inside the document's existing left sidebar."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from time import monotonic

from PySide6.QtCore import Qt, QSize, QRect, QRectF, QSettings, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QMenu, QPlainTextEdit, QPushButton, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget,
)

from annotation import AnnotationStroke, ToolType
from ui_icons import icon


def bookmark_key(viewer):
    path = str(Path(viewer.current_pdf_path).resolve())
    return "pageBookmarks/" + sha256(path.encode("utf-8", "surrogateescape")).hexdigest()


def bookmarked_pages(viewer):
    if not viewer.current_pdf_path:
        return set()
    saved = QSettings("rt-PDF", "rt-PDF").value(bookmark_key(viewer), [], type=list)
    return {int(n) for n in saved if str(n).isdecimal() and int(n) < viewer.doc.pageCount()}


def toggle_bookmark(viewer):
    if not viewer.current_pdf_path:
        return
    pages = bookmarked_pages(viewer)
    index = viewer.current_page
    pages.symmetric_difference_update({index})
    settings = QSettings("rt-PDF", "rt-PDF")
    settings.setValue(bookmark_key(viewer), sorted(pages))
    return index in pages


@dataclass
class Entry:
    page: int
    kind: str
    title: str
    bounds: QRectF | None = None
    stroke: AnnotationStroke | None = None

    @property
    def color(self):
        if self.kind == "Highlight":
            return self.stroke.color.name()

    @property
    def note(self):
        return self.stroke.text if self.stroke else ""


def entries(viewer):
    manager = viewer.ann_manager
    for page, title, target in manager.outline:
        yield Entry(page, "Outline", title, target)
    for page in bookmarked_pages(viewer):
        yield Entry(page, "Bookmark", f"Page {page + 1}")
    for page, strokes in manager.pages_annotations.items():
        for stroke in strokes:
            if stroke.tool == ToolType.NOTE:
                yield Entry(page, "Note", "", stroke.rect, stroke)
            elif stroke.tool == ToolType.HIGHLIGHTER:
                if stroke.boxes:
                    title = "Reading highlight…"
                    bounds = stroke.boxes[0]
                else:
                    title = "Freehand highlight"
                    bounds = QRectF(stroke.points[0], stroke.points[0])
                yield Entry(page, "Highlight", title, bounds, stroke)


def button(text, action, symbol=None):
    b = QPushButton(text)
    b.setCursor(Qt.PointingHandCursor)
    if symbol:
        b.setIcon(icon(symbol))
    b.clicked.connect(action)
    return b


class NoteDialog(QDialog):
    def __init__(self, parent, page, stroke):
        super().__init__(parent)
        existing = stroke.text if stroke else ""
        self.setWindowTitle(f"{'Edit' if existing else 'Add'} note · Page {page + 1}")
        self.resize(390, 225)
        self.setStyleSheet("""
            QDialog { background: #191d25; }
            QPlainTextEdit { background: #10131a; color: #f2f4f8; border: 1px solid #466799;
                             border-radius: 6px; padding: 7px; font-size: 14px; }
            QLabel { color: #b0bdd1; }
            QPushButton { background: #282f3a; color: #eef2fa; border: none;
                          border-radius: 5px; padding: 8px 12px; }
            QPushButton:hover { background: #344661; }
            QPushButton#Primary { background: #2866d5; }
            QPushButton:disabled { color: #9ca5b4; background: #272c35; }
        """)
        layout = QVBoxLayout(self)
        self.editor = QPlainTextEdit(existing)
        self.editor.setPlaceholderText("Write a note…")
        self.editor.setTabChangesFocus(True)
        layout.addWidget(self.editor)
        layout.addWidget(QLabel("This note will be included when you save the PDF."))
        actions = QHBoxLayout()
        layout.addLayout(actions)
        if existing or (stroke and stroke.tool == ToolType.NOTE):
            remove = button("Remove note", self._remove)
            remove.setStyleSheet("color: #ff9f9f;")
            actions.addWidget(remove)
        actions.addStretch()
        actions.addWidget(button("Cancel", self.reject))
        apply = button("Apply", self.accept)
        apply.setObjectName("Primary")
        apply.setDefault(True)
        apply.setEnabled(bool(existing))
        actions.addWidget(apply)
        self.editor.textChanged.connect(lambda: apply.setEnabled(bool(self.editor.toPlainText().strip())))
        QShortcut("Ctrl+Return", self).activated.connect(apply.click)

    def _remove(self):
        self.editor.clear()
        self.accept()


class StudyDelegate(QStyledItemDelegate):
    """Paint only rows in view. Large outlines need no per-item widgets."""
    def __init__(self, parent):
        super().__init__(parent)
        self.font = QFont(parent.font())
        self.font.setPixelSize(13)
        self.small = QFont(self.font)
        self.small.setPixelSize(12)
        self.metrics = QFontMetrics(self.font)
        self.wrap = Qt.TextWordWrap

    def _lines(self, entry, width):
        y = 29
        for text, color in ((entry.title, "#e9eef7"), (entry.note, "#b8cced")):
            if not text:
                continue
            rect = QRect(10, y, max(40, width - 20), 10000)
            wrap = self.wrap
            if self.metrics.boundingRect(rect, wrap, text).width() > rect.width():
                wrap = Qt.TextWrapAnywhere
            height = self.metrics.boundingRect(rect, wrap, text).height()
            rect.setHeight(height)
            yield rect, text, color, wrap
            y += height + 5

    def sizeHint(self, option, index):
        width = self.parent().viewport().width()
        bottom = max((rect.bottom() for rect, *_ in self._lines(index.data(Qt.UserRole), width)), default=26)
        return QSize(width, bottom + 12)

    def paint(self, painter, option, index):
        entry = index.data(Qt.UserRole)
        painter.save()
        painter.translate(option.rect.topLeft())
        width, height = option.rect.width(), option.rect.height()
        if option.state & (QStyle.State_Selected | QStyle.State_MouseOver):
            painter.fillRect(0, 0, width, height, QColor("#213858" if option.state & QStyle.State_Selected else "#242a35"))
        painter.setFont(self.small)
        if entry.color:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(entry.color))
            painter.setRenderHint(painter.RenderHint.Antialiasing)
            painter.drawEllipse(11, 12, 10, 10)
        else:
            glyph = {"Bookmark": "bookmark", "Outline": "spread", "Note": "note"}[entry.kind]
            icon(glyph, "#89b5ff").paint(painter, QRect(9, 9, 15, 15))
        painter.setPen(QColor("#a7b8d0"))
        caption = entry.kind if entry.kind == "Bookmark" else f"{entry.kind}   ·   Page {entry.page + 1}"
        painter.drawText(30, 21, caption)
        painter.setFont(self.font)
        for rect, text, color, wrap in self._lines(entry, width):
            painter.setPen(QColor(color))
            painter.drawText(rect, wrap, text)
        painter.fillRect(8, height - 1, width - 16, 1, QColor("#303540"))
        painter.restore()


class StudyPanel(QWidget):
    def __init__(self, viewer, parent):
        super().__init__(parent)
        self.viewer = viewer
        self.color = None
        self.setStyleSheet("""
            QPushButton { color: #dbe7fa; background: #262e3b; border: 1px solid #354055;
                          border-radius: 6px; padding: 6px; font-size: 12px; }
            QPushButton:hover, QPushButton:focus { border-color: #689ef6; }
            QPushButton:checked { background: #234677; color: white; }
            QPushButton#Filter { background: transparent; border: none; color: #a6b0c1; padding: 5px 3px;
                                border-bottom: 2px solid transparent; border-radius: 0; }
            QPushButton#Filter:checked { color: white; border-bottom-color: #78aaff; }
            QPushButton#Filter:hover, QPushButton#Filter:focus { color: #aaccff; }
            QLineEdit { background: #101318; color: #f3f6ff; padding: 6px; border: 1px solid #383f4d;
                        border-radius: 6px; font-size: 13px; }
            QLineEdit:focus { border-color: #689ef6; }
            QLabel { font-size: 13px; color: #a8b3c4; padding: 8px; }
            QListWidget { background: transparent; padding: 0; border: none; }
            QMenu { background: #212732; color: #e9efff; }
            QMenu::item { padding: 6px 18px; }
            QMenu::item:selected { background: #2b4a76; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        search = QHBoxLayout()
        layout.addLayout(search)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search study items")
        self.search.addAction(icon("find"), QLineEdit.LeadingPosition)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        search.addWidget(self.search)
        self.colors = button("", self.choose_color, "sliders")
        self.colors.setToolTip("Filter highlights by color")
        self.colors.setAccessibleName("Filter highlights by color")
        search.addWidget(self.colors)
        filters = QHBoxLayout()
        filters.setSpacing(0)
        layout.addLayout(filters)
        self.filters = QButtonGroup(self)
        for i, name in enumerate(("All", "Highlights", "Notes", "Bookmarks")):
            choice = button(name, self.filter)
            choice.setObjectName("Filter")
            choice.setCheckable(True)
            choice.setChecked(i == 0)
            self.filters.addButton(choice, i)
            filters.addWidget(choice)
        self.list = QListWidget()
        self.list.setAccessibleName("Study items")
        self.list.setItemDelegate(StudyDelegate(self.list))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.setResizeMode(QListWidget.Adjust)
        self.list.setMouseTracking(True)
        self.list.setCursor(Qt.PointingHandCursor)
        self.list.itemClicked.connect(self.jump)
        self.list.itemActivated.connect(self.jump)
        self.list.currentItemChanged.connect(self._selection_changed)
        layout.addWidget(self.list, 1)
        self.empty = QLabel()
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setWordWrap(True)
        layout.addWidget(self.empty, 1)
        self.edit_btn = button("Add note to highlight", self.edit_selected, "note")
        layout.addWidget(self.edit_btn)
        self.edit_btn.hide()
        footer = QHBoxLayout()
        layout.addLayout(footer)
        self.bookmark = button("", parent.toggle_bookmark, "bookmark")
        self.bookmark.setCheckable(True)
        self.bookmark.setToolTip("Toggle local bookmark for this page (Ctrl+D)")
        footer.addWidget(self.bookmark, 1)
        footer.addWidget(button("Page note", lambda: self.add_note(), "new"), 1)
        self.items = []
        self.palette_colors = []
        self._quotes = {}
        self._read_timer = QTimer(self)
        self._read_timer.setSingleShot(True)
        self._read_timer.timeout.connect(self._read_quotes)
        viewer.textLayerChanged.connect(self._clear_quotes)
        viewer.pageChanged.connect(self.update_bookmark)
        viewer.documentLoaded.connect(self._reset)
        viewer.dirtyChanged.connect(self.schedule)
        self.refresh_timer = QTimer(self)
        self.refresh_timer.setSingleShot(True)
        self.refresh_timer.timeout.connect(self.refresh)

    def _reset(self):
        self.color = None
        self.schedule()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def hideEvent(self, event):
        self._read_timer.stop()
        super().hideEvent(event)

    def _clear_quotes(self):
        self._read_timer.stop()
        self._quotes.clear()

    def schedule(self):
        if self.isVisible():
            self.refresh_timer.start(40)

    def update_bookmark(self):
        if self.isVisible():
            page = self.viewer.current_page
            self.bookmark.setChecked(page in bookmarked_pages(self.viewer))
            self.bookmark.setText(f"Page {page + 1}")

    def refresh(self):
        self.refresh_timer.stop()
        if not self.isVisible():
            return
        self.update_bookmark()
        self.items = sorted(entries(self.viewer), key=lambda e: (e.page, e.bounds.top() if e.bounds else -1))
        self.palette_colors = sorted({e.color for e in self.items if e.color})
        if self.color not in self.palette_colors:
            self.color = None
        # Reading every marked page at once can block the UI for several seconds.
        # Keep only passages still in the PDF. Editing a note reuses its quote.
        self._read_timer.stop()
        cached, self._quotes = self._quotes, {}
        self._pending = []
        for entry in reversed(self.items):
            if entry.stroke and entry.stroke.boxes:
                key = (entry.page, tuple(box.getRect() for box in entry.stroke.boxes))
                if key in cached:
                    self._quotes[key] = entry.title = cached[key]
                else:
                    self._pending.append((key, entry))
        self._next_refresh = 0
        self._read_quotes()

    def _read_quotes(self):
        deadline = monotonic() + .008
        while self._pending:
            key, entry = self._pending.pop()
            text = self.viewer.page_text(entry.page).marked_text(entry.stroke.boxes)
            self._quotes[key] = entry.title = text or "Highlighted area"
            if self._pending and monotonic() >= deadline:
                self._read_timer.start(1)
                break
        # Avoid rebuilding the full list after every page.
        if not self._pending or monotonic() >= self._next_refresh:
            self.filter()
            self._next_refresh = monotonic() + .25

    def choose_color(self):
        menu = QMenu(self)
        reset = menu.addAction("All colors")
        actions = {}
        for color in self.palette_colors:
            action = menu.addAction(icon("swatch", color), color.upper())
            actions[action] = color
        selected = menu.exec(self.colors.mapToGlobal(self.colors.rect().bottomLeft()))
        if selected:
            self.color = None if selected == reset else actions[selected]
            self.filter()
        menu.deleteLater()

    def filter(self):
        index = self.filters.checkedId()
        if index in (2, 3):
            self.color = None
        self.colors.setVisible(bool(self.palette_colors) and index in (0, 1))
        self.colors.setIcon(icon("swatch", self.color) if self.color else icon("sliders"))
        term = self.search.text().casefold().strip()
        selected = self.list.currentItem()
        previous = selected.data(Qt.UserRole) if selected else None
        scroll = self.list.verticalScrollBar().value()
        self.list.clear()
        for entry in self.items:
            if index == 1 and not entry.color:
                continue
            if index == 2 and not entry.note:
                continue
            if index == 3 and entry.kind not in ("Bookmark", "Outline"):
                continue
            if self.color and self.color != entry.color:
                continue
            body = f"Page {entry.page + 1} {entry.title} {entry.note}"
            if term not in body.casefold():
                continue
            row = QListWidgetItem()
            row.setData(Qt.UserRole, entry)
            row.setData(Qt.AccessibleTextRole, f"{entry.kind} {body}")
            self.list.addItem(row)
            if previous == entry:
                self.list.setCurrentItem(row)
        self.list.verticalScrollBar().setValue(scroll)
        self.list.setVisible(bool(self.list.count()))
        self.empty.setVisible(not self.list.count())
        if term or self.color:
            self.empty.setText("Reading highlights…" if self._pending else "No matching items")
        else:
            self.empty.setText(("Highlight text with H, bookmark a page or add a note to start reviewing.",
                                "Use H to highlight a passage.", "Choose Page note to write a note.",
                                "Press Ctrl+D to bookmark this page.")[index])
        self._selection_changed()

    def jump(self, item):
        entry = item.data(Qt.UserRole)
        self.viewer.inline_editor.commit()
        if entry.bounds is None:
            self.viewer.scroll_to_page(entry.page, animate=False)
        else:
            self.viewer.reveal(entry.page, entry.bounds)

    def _selection_changed(self):
        current = self.list.currentItem()
        entry = current.data(Qt.UserRole) if current else None
        self.edit_btn.setVisible(bool(entry and entry.stroke))
        if entry:
            self.edit_btn.setText("Edit note" if entry.note or entry.kind == "Note" else "Add note to highlight")

    def edit_selected(self):
        current = self.list.currentItem()
        if current:
            entry = current.data(Qt.UserRole)
            self.add_note(entry.stroke)

    def add_note(self, stroke=None):
        self.viewer.inline_editor.commit()
        page = stroke.page_index if stroke else self.viewer.current_page
        if stroke is not None and stroke not in self.viewer.ann_manager.pages_annotations.get(page, ()):
            # An undo or erase may still be waiting for the list refresh timer.
            self.refresh()
            return
        editor = NoteDialog(self, page, stroke)
        if editor.exec():
            self.viewer.edit_note(page, editor.editor.toPlainText(), stroke)
            self.refresh()
        editor.deleteLater()

