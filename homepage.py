import os
from functools import lru_cache

from appearance import style, theme
from PySide6.QtCore import QByteArray, QRectF, Qt, QSettings, Signal, QSize, QTimer
from PySide6.QtGui import QFont, QPainter, QPixmap
from PySide6.QtPdf import QPdfDocument
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QStackedWidget,
    QFrame, QButtonGroup, QLineEdit,
    QScrollArea, QSizePolicy
)

from ui_icons import add_search_icon, brand_icon, icon, set_glyph
from toolkit import FilenameLabel, TOOLS

from material import SURFACE, CONTAINER, HIGH, PRIMARY, TEXT, MUTED, PEACH, PINK, ShapeButton


# Decorative vector artwork is embedded so installed builds need no external files.
_PAPERS = b"""
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 144">
  <path fill="#523d76" d="M12 144 Q20 94 62 100 Q44 60 89 62 Q82 14 134 29
    Q166 -6 189 39 Q240 22 233 77 Q281 62 282 109 Q317 106 320 144Z"/>
  <g fill="#ffd2ad">
    <path d="M222 13l7 10 12-6 1 13 13 1-6 12 11 7-11 7 6 12-13 1-1 13-12-6-7 10-7-10-12 6-1-13-13-1 6-12-11-7 11-7-6-12 13-1 1-13 12 6Z"/>
    <path d="M48 33Q50 52 66 53Q50 56 48 73Q45 55 30 53Q46 51 48 33Z"/>
  </g>
  <g transform="rotate(-19 140 119)">
    <rect x="77" y="38" width="101" height="144" rx="12" fill="#a48aef"/>
    <rect x="90" y="53" width="30" height="8" rx="4" fill="#4c3588"/>
    <path d="M90 72h47M90 81h47" fill="none" stroke="#624b9d" stroke-width="4" stroke-linecap="round"/>
  </g>
  <g transform="rotate(10 173 104)">
    <path d="M112 160V43Q112 30 125 30H197L229 62V160Z" fill="#f1e4ff"/>
    <path d="M197 30V52Q197 62 208 62H229Z" fill="#c8aafa"/>
    <rect x="130" y="51" width="44" height="10" rx="5" fill="#6346a0"/>
    <path d="M132 76h74M132 88h59M132 100h72" fill="none" stroke="#a98fce" stroke-width="5" stroke-linecap="round"/>
    <path d="M128 125q7-13 15 0t15 0t15 0t15 0" fill="none" stroke="#7e5aaf" stroke-width="5" stroke-linecap="round"/>
  </g>
  <g transform="rotate(38 228 109)">
    <rect x="217" y="42" width="22" height="100" rx="6" fill="#ff9fab"/>
    <path d="M217 132h22v10l-11 21-11-21Z" fill="#ffd8ab"/>
    <path d="M222 152h12l-6 11Z" fill="#3e2259"/>
    <path d="M217 59h22v7h-22Z" fill="#763459"/>
    <rect x="222" y="71" width="5" height="55" rx="2" fill="#ffdbca"/>
  </g>
  <path d="M284 71q2 13 14 14-12 2-14 14-2-12-14-14 12-1 14-14Z" fill="#e8d4ff"/>
  <circle cx="71" cy="23" r="4" fill="#ffafc8"/>
  <path d="M18 108q7-14 14 0t14 0t14 0t14 0" stroke="#ffafc8" stroke-linecap="round" stroke-width="5" fill="none"/>
</svg>"""


class HeaderArt(QWidget):
    """Fit the illustration in the space left between the title and the button."""

    def __init__(self):
        super().__init__()
        self.svg = QSvgRenderer(self)
        self.recolor()
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def recolor(self):
        self.svg.load(QByteArray(theme.sheet(_PAPERS.decode()).encode()))
        self.update()

    def paintEvent(self, event):
        size = self.svg.defaultSize().scaled(self.size(), Qt.KeepAspectRatio)
        if size.width() >= 140:
            left = (self.width() - size.width()) / 2
            area = QRectF(left, self.height() - size.height(), size.width(), size.height())
            with QPainter(self) as painter:
                self.svg.render(painter, area)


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


class RecentFileList(QListWidget):
    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Qt can leave index widgets at their previous width after a shrink.
        self.updateEditorGeometries()


class RecentFileRow(QFrame):
    removeClicked = Signal(str)

    def __init__(self, path, stat, parent=None):
        super().__init__(parent)
        self.path = path
        self.modified = stat.st_mtime_ns
        self.setCursor(Qt.PointingHandCursor)
        style(self, """
            RecentFileRow { background: transparent; border: none; }
            QLabel { background: transparent; color: #c7bbd5; font-size: 13px; }
            QPushButton { background: #383143; border: none; border-radius: 16px; }
            QPushButton:hover, QPushButton:focus { background: #623e59; }
        """)
        row = QHBoxLayout(self)
        compact = theme["compact"]
        row.setContentsMargins(16, 6 if compact else 10, 16, 10 if compact else 14)
        row.setSpacing(16)
        self.cover = QLabel()
        side = 44 if compact else 56
        self.cover.setFixedSize(side, side)
        style(self.cover, "background: #3a3249; border-radius: 14px;")
        self.cover.setAlignment(Qt.AlignCenter)
        self.cover.setPixmap(icon("document", "#ceb8ed").pixmap(24, 24))
        row.addWidget(self.cover)
        self.cover.setVisible(theme["covers"])

        title = QVBoxLayout()
        title.setSpacing(4)
        title.setAlignment(Qt.AlignVCenter)
        name = FilenameLabel(os.path.basename(path))
        style(name, "color: #f4ecfc; font-size: 15px; font-weight: 500;")
        title.addWidget(name)
        folder = os.path.dirname(path)
        home = os.path.expanduser("~")
        if folder == home or folder.startswith(home + os.sep):
            folder = "~" + folder[len(home):]
        if theme["folders"]:
            title.addWidget(FilenameLabel(folder))
        row.addLayout(title, 1)
        self.pages = QLabel()
        self.size_label = QLabel(_fmt_size(stat.st_size))
        for label in (self.pages, self.size_label):
            label.setFixedWidth(74)
            label.setAlignment(Qt.AlignVCenter | Qt.AlignRight)
            row.addWidget(label)
        remove = QPushButton()
        set_glyph(remove, "close", MUTED)
        remove.setFixedSize(32, 32)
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
        style(self, "QFrame { background-color: transparent; }")
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(8)

        t = QLabel(title, self)
        style(t, f"font-size: 14px; font-weight: 700; color: {TEXT}; background: transparent;")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)

        s = QLabel(subtitle, self)
        style(s, f"font-size: 12.5px; color: {MUTED}; background: transparent;")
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
        style(self, f"""
            HomePage, QStackedWidget {{ background: {SURFACE}; }}
            QFrame#Hero {{ background: #392b52; border: none; border-radius: 32px; }}
            QPushButton#Clear {{ background: transparent; color: {PRIMARY}; border: none;
                border-radius: 18px; padding: 0 12px; font-size: 14px; font-weight: 500; }}
            QPushButton#Clear:hover, QPushButton#Clear:focus {{ background: {HIGH}; }}
            QPushButton#Clear:disabled {{ color: #94889f; }}
            QLineEdit {{ background: {HIGH}; color: {TEXT}; padding: 0 12px;
                         border: 1px solid transparent; border-radius: 22px; font-size: 14px; }}
            QLineEdit:focus {{ border-color: {PRIMARY}; }}
        """)
        outer = QHBoxLayout(self)
        outer.setContentsMargins(24, 16, 24, 12)
        body = QWidget()
        body.setMaximumWidth(1024)
        outer.addWidget(body)
        main_layout = QVBoxLayout(body)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        hero = QFrame()
        hero.setObjectName("Hero")
        hero.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        header = QHBoxLayout(hero)
        header.setContentsMargins(28, 0, 28, 0)
        header.setSpacing(12)
        self.hero = hero
        self.logo = QLabel()
        self.logo.setPixmap(brand_icon().pixmap(54, 54))
        header.addWidget(self.logo)
        identity = QVBoxLayout()
        identity.setSpacing(2)
        identity.setAlignment(Qt.AlignVCenter)
        title = QLabel("rt-PDF")
        style(title, "font-size: 38px; font-weight: 600; color: #f6edff;")
        identity.addWidget(title)
        self.drop_hint = QLabel("Drop a PDF here to open it")
        style(self.drop_hint, "font-size: 14px; color: #daceeb;")
        identity.addWidget(self.drop_hint)
        header.addLayout(identity)
        self.art = HeaderArt()
        header.addWidget(self.art, 1)
        self.art.setVisible(theme["art"])
        open_btn = ShapeButton("Open PDF", symbol="open", filled=True, height=56, size=16, padding=24)
        open_btn.setObjectName("Open")
        open_btn.setIconSize(QSize(24, 24))
        open_btn.setToolTip("Open a PDF (Ctrl+O)")
        open_btn.setCursor(Qt.PointingHandCursor)
        open_btn.clicked.connect(self.openRequested.emit)
        header.addWidget(open_btn)
        main_layout.addWidget(hero)
        main_layout.addSpacing(20)

        nav = QHBoxLayout()
        nav.setSpacing(2)
        self.tab_group = QButtonGroup(self)
        self.btn_recent_tab = ShapeButton("Recent files", symbol="recent", edge="first", height=46, padding=18)
        self.btn_tools_tab = ShapeButton("PDF tools", symbol="tools", edge="last", height=46, padding=18)
        for index, btn in enumerate((self.btn_recent_tab, self.btn_tools_tab)):
            btn.setObjectName("Section")
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            self.tab_group.addButton(btn, index)
            nav.addWidget(btn)
        self.btn_recent_tab.setChecked(True)
        nav.addSpacing(8)
        nav.addStretch()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Search recent files")
        self.search_edit.setMaximumWidth(284)
        self.search_edit.setMinimumWidth(110)
        self.search_edit.setFixedHeight(44)
        self.search_edit.setClearButtonEnabled(True)
        add_search_icon(self.search_edit)
        self.search_edit.textChanged.connect(self.refresh_recent_files)
        nav.addWidget(self.search_edit, 2)
        self.btn_clear_recent = QPushButton("Clear list")
        self.btn_clear_recent.setObjectName("Clear")
        self.btn_clear_recent.setFixedHeight(38)
        self.btn_clear_recent.setToolTip("Remove all recent entries. Files stay on disk.")
        self.btn_clear_recent.setCursor(Qt.PointingHandCursor)
        self.btn_clear_recent.clicked.connect(self.clear_recent_files)
        nav.addWidget(self.btn_clear_recent)
        main_layout.addLayout(nav)
        main_layout.addSpacing(14)
        self.sections = QStackedWidget()
        self.tab_group.idClicked.connect(self.sections.setCurrentIndex)

        self.file_list = RecentFileList()
        style(self.file_list, """
            QListWidget { background: transparent; border: 0; outline: none; }
            QListWidget::item { background: #26212f; border-radius: 20px; margin-bottom: 4px; }
            QListWidget::item:hover { background: #352e43; }
            QListWidget::item:selected { background: #493968; }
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
        style(tools_scroll, "QScrollArea { background: transparent; }")

        tools_container = QWidget()
        style(tools_container, "QWidget { background: transparent; }")
        tools_grid = QGridLayout(tools_container)
        tools_grid.setContentsMargins(0, 0, 0, 8)
        self.tools_grid = tools_grid
        self.cards = []
        self.columns = 2
        tools_grid.setSpacing(8)

        tools = {"organize": ("Organize pages", "Reorder, rotate, extract or delete pages."), **TOOLS}
        for idx, (key, (title, description)) in enumerate(tools.items()):
            card = QPushButton(tools_container)
            if key == "organize":
                self.btn_organize = card
            card.setAccessibleName(title)
            card.setToolTip(description)
            card.setMinimumHeight(92)
            self.cards.append(card)
            card.setCursor(Qt.CursorShape.PointingHandCursor)
            style(card, f"""
                QPushButton {{ background: {CONTAINER}; border: 1px solid transparent; border-radius: 22px; }}
                QPushButton:hover, QPushButton:focus {{ background: #392f4b; border-color: #8465ae; }}
                QPushButton:pressed {{ background: #473760; border-radius: 14px; }}
            """)
            row = QHBoxLayout(card)
            row.setContentsMargins(16, 10, 16, 10)
            row.setSpacing(14)
            mark = QLabel()
            mark.setFixedSize(48, 48)
            mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
            tones = ((PRIMARY, "#392160", 16), (PEACH, "#553322", 24),
                     (PINK, "#582741", 24), ("#b6d9fa", "#213958", 15))
            fill, ink, radius = tones[idx % 4]
            style(mark, f"background: {fill}; border-radius: {radius}px;")
            set_glyph(mark, key, ink, size=24)
            mark.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            row.addWidget(mark)
            layout = QVBoxLayout()
            row.addLayout(layout, 1)
            layout.setSpacing(3)
            layout.setAlignment(Qt.AlignVCenter)
            for line, color in ((title, TEXT), (description, MUTED)):
                label = QLabel(line)
                label.setWordWrap(True)
                px = 16 if line == title else 13
                style(label, f"background: transparent; color: {color}; font-size: {px}px;")
                label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                font = label.font()
                font.setWeight(QFont.Weight.DemiBold if line == title else QFont.Weight.Normal)
                label.setFont(font)
                layout.addWidget(label)
            card.clicked.connect(lambda checked=False, tool=key: self.toolRequested.emit(tool))
            tools_grid.addWidget(card, idx // 2, idx % 2)
        tools_grid.setRowStretch((len(tools) + 1) // 2, 1)
        tools_scroll.setWidget(tools_container)
        self.sections.addWidget(tools_scroll)
        self.sections.currentChanged.connect(lambda index: self.search_edit.setVisible(index == 0))
        self.sections.currentChanged.connect(lambda index: self.btn_clear_recent.setVisible(index == 0))

        main_layout.addWidget(self.sections, 1)
        self.refresh_recent_files()
        self._landing_section()
        theme.changed.connect(self._appearance_changed)

    def _landing_section(self):
        tools = theme["home"] == "Tools" or (theme["home"] == "Auto" and not self.recent_files)
        (self.btn_tools_tab if tools else self.btn_recent_tab).click()

    def _appearance_changed(self, changed):
        if changed & {"accent", "custom", "surfaces"}:
            self.art.recolor()
            self.logo.setPixmap(brand_icon().pixmap(54, 54))
        if "art" in changed:
            self.art.setVisible(theme["art"])
            self.hero.setFixedHeight(self._header_height())
        if changed & {"compact", "covers", "folders"}:
            self.refresh_recent_files()
        if "home" in changed:
            self._landing_section()

    def _header_height(self):
        if not theme["art"]:
            return 94
        return 112 if self.height() < 600 else 144

    def resizeEvent(self, event):
        self.hero.setFixedHeight(self._header_height())
        self.logo.setVisible(self.width() >= 570)
        self.drop_hint.setVisible(self.width() >= 478)
        compact = self.width() < 620
        self.btn_recent_tab.setText("Recent" if compact else "Recent files")
        self.btn_tools_tab.setText("Tools" if compact else "PDF tools")
        self.btn_clear_recent.setText("Clear" if compact else "Clear list")
        self.search_edit.setPlaceholderText("Find" if compact else "Search recent files")
        cols = 1 if self.width() < 676 else 2
        if cols != self.columns:
            self.tools_grid.setRowStretch(len(self.cards) // self.columns, 0)
            self.columns = cols
            for i, card in enumerate(self.cards):
                self.tools_grid.addWidget(card, i // cols, i % cols)
            self.tools_grid.setRowStretch(len(self.cards) // cols, 1)
        super().resizeEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self.preview_timer.start(16)

    def hideEvent(self, event):
        self.preview_timer.stop()
        super().hideEvent(event)

    def _next_preview(self):
        if not theme["covers"] or self.preview_index >= self.file_list.count():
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
            item.setSizeHint(QSize(0, 60 if theme["compact"] else 80))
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
