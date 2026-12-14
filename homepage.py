import os
from functools import lru_cache

from PySide6.QtCore import Qt, QSettings, Signal, QSize, QTimer
from PySide6.QtGui import QFont, QPainter, QPixmap
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QStackedWidget,
    QFrame, QButtonGroup, QLineEdit,
    QScrollArea, QSizePolicy
)

from ui_icons import brand_icon, icon
from toolkit import TOOLS

BG = "#111318"
SURFACE = "#191c22"
CARD = "#191c22"
BORDER = "#2b3039"
ACCENT = "#3b82f6"
TEXT_PRIMARY = "#f3f4f6"
TEXT_SECONDARY = "#a1a1aa"
TEXT_MUTED = "#989eac"


def _fmt_size(num_bytes: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if num_bytes < 1024.0:
            return f"{num_bytes:.1f} {unit}" if unit != "B" else f"{int(num_bytes)} B"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f} TB"


@lru_cache(maxsize=48)
def _preview(path, last_modified_ns):
    doc = QPdfDocument(None)
    if doc.load(path) != QPdfDocument.Error.None_ or not doc.pageCount():
        return None, None
    size = doc.pagePointSize(0).toSize().scaled(84, 94, Qt.KeepAspectRatio)
    cover = QPixmap(size)
    cover.fill(Qt.white)
    with QPainter(cover) as painter:
        painter.drawImage(0, 0, doc.render(0, size))
    cover.setDevicePixelRatio(2)
    return cover, doc.pageCount()


class FilenameLabel(QLabel):
    """Keep both the beginning and the extension visible in narrow layouts."""

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def setText(self, text):
        self.setToolTip(text)
        self._elide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def _elide(self):
        super().setText(self.fontMetrics().elidedText(
            self.toolTip(), Qt.TextElideMode.ElideMiddle, self.contentsRect().width()
        ))


class RecentFileRow(QFrame):
    removeClicked = Signal(str)

    def __init__(self, path, stat, parent=None):
        super().__init__(parent)
        self.path = path
        self.modified = stat.st_mtime_ns
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet("""
            RecentFileRow { border: 0; border-bottom: 1px solid #22262e; }
            QLabel { background: transparent; color: #a0a9b9; font-size: 12px; }
            QPushButton { background: transparent; border: 0; border-radius: 5px; }
            QPushButton:hover, QPushButton:focus { background: #353c49; }
        """)
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 9, 5, 9)
        row.setSpacing(16)
        self.cover = QLabel()
        self.cover.setFixedSize(42, 48)
        self.cover.setAlignment(Qt.AlignCenter)
        self.cover.setPixmap(icon("document", "#8694ad").pixmap(24, 24))
        row.addWidget(self.cover)

        title = QVBoxLayout()
        title.setSpacing(4)
        title.setAlignment(Qt.AlignVCenter)
        name = FilenameLabel(os.path.basename(path))
        name.setStyleSheet("color: #f2f5fa; font-size: 14px; font-weight: 600;")
        title.addWidget(name)
        folder = os.path.dirname(path)
        home = os.path.expanduser("~")
        if folder == home or folder.startswith(home + os.sep):
            folder = "~" + folder[len(home):]
        title.addWidget(FilenameLabel(folder))
        row.addLayout(title, 1)
        self.pages = QLabel()
        self.size_label = QLabel(_fmt_size(stat.st_size))
        for label in (self.pages, self.size_label):
            label.setFixedWidth(74)
            label.setAlignment(Qt.AlignVCenter | Qt.AlignRight)
            row.addWidget(label)
        remove = QPushButton(icon("close", "#8893a7"), "")
        remove.setFixedSize(28, 28)
        remove.setToolTip("Remove from recent files")
        remove.setAccessibleName("Remove " + os.path.basename(path) + " from recent files")
        remove.clicked.connect(lambda: self.removeClicked.emit(self.path))
        row.addWidget(remove)

    def resizeEvent(self, event):
        self.pages.setVisible(self.width() > 450)
        self.size_label.setVisible(self.width() > 560)
        super().resizeEvent(event)

    def load_preview(self):
        cover, count = _preview(self.path, self.modified)
        if cover:
            self.cover.setPixmap(cover)
            self.pages.setText("1 page" if count == 1 else f"{count} pages")


class EmptyState(QFrame):
    def __init__(self, title, subtitle, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet("QFrame { background-color: transparent; }")
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(8)

        t = QLabel(title, self)
        t.setStyleSheet(f"font-size: 14px; font-weight: 700; color: {TEXT_PRIMARY}; background: transparent;")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)

        s = QLabel(subtitle, self)
        s.setStyleSheet(f"font-size: 12.5px; color: {TEXT_MUTED}; background: transparent;")
        s.setAlignment(Qt.AlignmentFlag.AlignCenter)
        s.setWordWrap(True)

        layout.addWidget(t)
        layout.addWidget(s)


class HomePage(QWidget):
    openRequested = Signal()
    pdfSelected = Signal(str)
    toolRequested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.settings = QSettings("rt-PDF", "rt-PDF")
        self.setStyleSheet(f"""
            HomePage, QStackedWidget {{ background: {BG}; }}
            QPushButton {{ background: transparent; border: none; color: #a1aabb; font-size: 13px; }}
            QPushButton:hover, QPushButton:focus {{ color: white; }}
            QPushButton#Open {{ background: #2866d5; border: 1px solid #407ce6;
                border-radius: 7px; color: white; font-size: 14px; font-weight: 600; padding: 0 18px; }}
            QPushButton#Open:hover, QPushButton#Open:focus {{ background: #3275e8; }}
            QPushButton#Section {{ font-weight: 600; padding: 0 2px; border-bottom: 2px solid transparent; }}
            QPushButton#Section:checked {{ color: #eef4ff; border-bottom-color: #70aaff; }}
            QPushButton#Section:focus {{ color: #90bdff; }}
            QLineEdit {{ background: {SURFACE}; color: {TEXT_PRIMARY}; padding: 4px 6px;
                         border: 1px solid {BORDER}; border-radius: 6px; font-size: 13px; }}
            QLineEdit:focus {{ border-color: {ACCENT}; }}
        """)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(36, 32, 36, 12)
        body = QWidget()
        body.setMaximumWidth(1000)
        outer.addWidget(body)
        main_layout = QVBoxLayout(body)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        header = QHBoxLayout()
        header.setSpacing(11)
        logo = QLabel()
        logo.setPixmap(brand_icon().pixmap(42, 42))
        header.addWidget(logo)
        title = QLabel("rt-PDF")
        title.setStyleSheet("font-size: 27px; font-weight: 700; color: #f3f6fb;")
        header.addWidget(title)
        header.addStretch()
        hint = QLabel("Drop a PDF here or")
        hint.setStyleSheet("font-size: 13px; color: #9da6b6;")
        header.addWidget(hint)
        self.drop_hint = hint
        open_btn = QPushButton(icon("open", "#ffffff"), " Open PDF")
        open_btn.setObjectName("Open")
        open_btn.setFixedHeight(38)
        open_btn.setIconSize(QSize(18, 18))
        open_btn.setToolTip("Open a PDF (Ctrl+O)")
        open_btn.setCursor(Qt.PointingHandCursor)
        open_btn.clicked.connect(self.openRequested.emit)
        header.addWidget(open_btn)
        main_layout.addLayout(header)
        main_layout.addSpacing(22)

        nav = QHBoxLayout()
        nav.setSpacing(18)
        self.tab_group = QButtonGroup(self)
        self.btn_recent_tab = QPushButton("Recent files")
        self.btn_tools_tab = QPushButton("PDF tools")
        for index, btn in enumerate((self.btn_recent_tab, self.btn_tools_tab)):
            btn.setObjectName("Section")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFixedHeight(48)
            self.tab_group.addButton(btn, index)
            nav.addWidget(btn)
        self.btn_recent_tab.setChecked(True)
        nav.addStretch()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search recent files")
        self.search_edit.setMaximumWidth(230)
        self.search_edit.setMinimumWidth(110)
        self.search_edit.setFixedHeight(31)
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.addAction(icon("find", "#97a3b6"), QLineEdit.LeadingPosition)
        self.search_edit.textChanged.connect(self.refresh_recent_files)
        nav.addWidget(self.search_edit, 2)
        self.btn_clear_recent = QPushButton("Clear list")
        self.btn_clear_recent.setFixedHeight(32)
        self.btn_clear_recent.setToolTip("Remove all recent entries. Files stay on disk.")
        self.btn_clear_recent.setCursor(Qt.PointingHandCursor)
        self.btn_clear_recent.clicked.connect(self.clear_recent_files)
        nav.addWidget(self.btn_clear_recent)
        self.btn_organize = QPushButton(icon("pages"), " Organize pages…")
        self.btn_organize.setFixedHeight(32)
        self.btn_organize.setCursor(Qt.PointingHandCursor)
        self.btn_organize.setToolTip("Choose a PDF to reorder, rotate or remove pages")
        self.btn_organize.clicked.connect(lambda: self.toolRequested.emit("organize"))
        self.btn_organize.hide()
        nav.addWidget(self.btn_organize)
        main_layout.addLayout(nav)
        rule = QFrame()
        rule.setFixedHeight(1)
        rule.setStyleSheet(f"background: {BORDER};")
        main_layout.addWidget(rule)
        self.sections = QStackedWidget()
        self.tab_group.idClicked.connect(self.sections.setCurrentIndex)

        self.file_list = QListWidget()
        self.file_list.setStyleSheet("""
            QListWidget { background: transparent; border: 0; outline: none; }
            QListWidget::item:hover { background: #1b2029; }
            QListWidget::item:selected { background: #202c40; }
            QScrollBar:vertical { width: 7px; background: transparent; }
            QScrollBar::handle:vertical { background: #414853; border-radius: 3px; min-height: 28px; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
        """)
        self.file_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.file_list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.file_list.itemClicked.connect(self.open_selected_pdf)
        self.file_list.itemActivated.connect(self.open_selected_pdf)
        self.sections.addWidget(self.file_list)
        self.preview_timer = QTimer(self)
        self.preview_timer.timeout.connect(self._next_preview)

        # ---- Section 1: PDF Toolkit ----
        tools_scroll = QScrollArea(self)
        tools_scroll.setWidgetResizable(True)
        tools_scroll.setFrameShape(QFrame.Shape.NoFrame)
        tools_scroll.setStyleSheet("QScrollArea { background: transparent; }")

        tools_container = QWidget()
        tools_container.setStyleSheet("QWidget { background: transparent; }")
        tools_grid = QGridLayout(tools_container)
        tools_grid.setContentsMargins(0, 16, 6, 8)
        tools_grid.setSpacing(10)

        for idx, (key, (title, description)) in enumerate(TOOLS.items()):
            card = QPushButton(tools_container)
            card.setAccessibleName(title)
            card.setToolTip(description)
            card.setMinimumHeight(74)
            card.setCursor(Qt.CursorShape.PointingHandCursor)
            card.setStyleSheet(f"""
                QPushButton {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 9px; }}
                QPushButton:hover, QPushButton:focus {{ border-color: {ACCENT}; }}
            """)
            row = QHBoxLayout(card)
            row.setContentsMargins(16, 10, 16, 10)
            row.setSpacing(14)
            mark = QLabel()
            mark.setFixedSize(38, 38)
            mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
            mark.setStyleSheet("background: transparent;")
            mark.setPixmap(icon(key, "#80b3ff").pixmap(26, 26))
            mark.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            row.addWidget(mark)
            layout = QVBoxLayout()
            row.addLayout(layout, 1)
            layout.setSpacing(3)
            layout.setAlignment(Qt.AlignVCenter)
            for line, color in ((title, TEXT_PRIMARY), (description, TEXT_SECONDARY)):
                label = QLabel(line)
                label.setWordWrap(True)
                px = 14 if line == title else 12
                label.setStyleSheet(f"background: transparent; color: {color}; font-size: {px}px;")
                label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                font = label.font()
                font.setWeight(QFont.Weight.DemiBold if line == title else QFont.Weight.Normal)
                label.setFont(font)
                layout.addWidget(label)
            card.clicked.connect(lambda checked=False, tool=key: self.toolRequested.emit(tool))
            tools_grid.addWidget(card, idx // 2, idx % 2)
        tools_grid.setRowStretch((len(TOOLS) + 1) // 2, 1)
        tools_scroll.setWidget(tools_container)
        self.sections.addWidget(tools_scroll)
        self.sections.currentChanged.connect(lambda index: self.search_edit.setVisible(index == 0))
        self.sections.currentChanged.connect(lambda index: self.btn_clear_recent.setVisible(index == 0))
        self.sections.currentChanged.connect(lambda index: self.btn_organize.setVisible(index == 1))

        main_layout.addWidget(self.sections, 1)
        self.refresh_recent_files()
        if not self.recent_files:
            self.btn_tools_tab.click()

    def resizeEvent(self, event):
        self.drop_hint.setVisible(self.width() > 570)
        super().resizeEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self.preview_timer.start(16)

    def hideEvent(self, event):
        self.preview_timer.stop()
        super().hideEvent(event)

    def _next_preview(self):
        if self.preview_index >= self.file_list.count():
            self.preview_timer.stop()
            return
        item = self.file_list.item(self.preview_index)
        self.preview_index += 1
        row = self.file_list.itemWidget(item)
        if isinstance(row, RecentFileRow):
            row.load_preview()

    def refresh_recent_files(self):
        self.preview_index = 0
        if self.isVisible():
            self.preview_timer.start(16)
        self.recent_files = self.settings.value("recentFiles", [], type=list)
        self.file_list.clear()
        self.recent_files = [p for p in self.recent_files if os.path.isfile(p)]
        self.btn_clear_recent.setEnabled(bool(self.recent_files))
        self.settings.setValue("recentFiles", self.recent_files)

        query = self.search_edit.text().strip().lower()
        shown = [p for p in self.recent_files if not query or query in os.path.basename(p).lower()]

        if not shown:
            msg = (
                "No matching PDFs found." if query
                else "Open or drag & drop a PDF to start reading, editing text, and annotating."
            )
            empty = EmptyState("No recent PDFs", msg, self)
            item = QListWidgetItem()
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            item.setSizeHint(QSize(0, 160))
            self.file_list.addItem(item)
            self.file_list.setItemWidget(item, empty)
            return

        for path in shown:
            try:
                stat = os.stat(path)
            except OSError:
                continue
            row = RecentFileRow(path, stat, self.file_list)
            row.removeClicked.connect(self.remove_recent_file)
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, path)
            item.setSizeHint(QSize(0, 70))
            item.setData(Qt.AccessibleTextRole, os.path.basename(path))
            self.file_list.addItem(item)
            self.file_list.setItemWidget(item, row)

    def remove_recent_file(self, path: str):
        self.recent_files = [p for p in self.settings.value("recentFiles", [], type=list) if p != path]
        self.settings.setValue("recentFiles", self.recent_files)
        self.refresh_recent_files()

    def clear_recent_files(self):
        self.recent_files = []
        self.settings.setValue("recentFiles", [])
        self.refresh_recent_files()

    def open_selected_pdf(self, item):
        path = item.data(Qt.ItemDataRole.UserRole)
        if path and self.isVisible():
            self.pdfSelected.emit(path)
