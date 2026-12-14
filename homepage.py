import os
from functools import lru_cache

from PySide6.QtCore import Qt, QSettings, Signal, QSize
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QStackedWidget,
    QFrame, QButtonGroup, QLineEdit,
    QScrollArea, QSizePolicy
)
from pypdf import PdfReader

from ui_icons import icon
from toolkit import TOOLS

BG = "#0f0f12"
SURFACE = "#16161b"
CARD = "#1d1d23"
BORDER = "#2a2a32"
ACCENT = "#3b82f6"
ACCENT_HOVER = "#2563eb"
TEXT_PRIMARY = "#f3f4f6"
TEXT_SECONDARY = "#a1a1aa"
TEXT_MUTED = "#989eac"


def _fmt_size(num_bytes: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if num_bytes < 1024.0:
            return f"{num_bytes:.1f} {unit}" if unit != "B" else f"{int(num_bytes)} B"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f} TB"


@lru_cache(maxsize=64)
def _page_count(path, last_modified_ns):
    try:
        with open(path, "rb") as stream:
            return len(PdfReader(stream).pages)
    except Exception:
        return None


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
    """Rich card row inside Recent PDFs showing file metadata and quick actions."""
    openClicked = Signal(str)
    removeClicked = Signal(str)

    def __init__(self, path: str, parent=None):
        super().__init__(parent)
        self.path = path
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"""
            RecentFileRow {{
                background-color: {CARD};
                border: 1px solid {BORDER};
                border-radius: 12px;
            }}
            RecentFileRow:hover {{
                background-color: #25252d;
                border: 1px solid #3f3f4a;
            }}
        """)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(12)

        badge = QLabel("PDF", self)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setFixedSize(38, 38)
        badge.setStyleSheet("""
            background-color: rgba(239, 68, 68, 35);
            color: #f87171;
            border: 1px solid rgba(239, 68, 68, 90);
            border-radius: 9px;
            font-size: 11px;
            font-weight: 800;
        """)
        lay.addWidget(badge)

        info_col = QVBoxLayout()
        info_col.setSpacing(4)
        name_lbl = FilenameLabel(os.path.basename(path), self)
        name_lbl.setStyleSheet(f"color: {TEXT_PRIMARY}; font-size: 14px; font-weight: 600; background: transparent;")

        stat = os.stat(path)
        meta_parts = [_fmt_size(stat.st_size)]
        count = _page_count(path, stat.st_mtime_ns)
        if count is not None:
            meta_parts.insert(0, f"{count} page" if count == 1 else f"{count} pages")
        meta_parts.append(os.path.dirname(path))

        meta_lbl = FilenameLabel("  •  ".join(meta_parts), self)
        meta_lbl.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px; background: transparent;")
        info_col.addWidget(name_lbl)
        info_col.addWidget(meta_lbl)
        lay.addLayout(info_col, 1)

        btn_open = QPushButton("Open", self)
        btn_open.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_open.setStyleSheet(f"""
            QPushButton {{
                background-color: #272730; color: {TEXT_PRIMARY};
                border: 1px solid {BORDER}; border-radius: 8px;
                padding: 5px 14px; font-size: 12px; font-weight: 600;
            }}
            QPushButton:hover {{ background-color: {ACCENT}; border-color: {ACCENT}; color: #ffffff; }}
        """)
        btn_open.clicked.connect(lambda: self.openClicked.emit(self.path))
        lay.addWidget(btn_open)

        btn_rm = QPushButton("×", self)
        btn_rm.setFixedSize(26, 26)
        btn_rm.setToolTip("Remove from recent")
        btn_rm.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_rm.setStyleSheet(f"""
            QPushButton {{
                background: transparent; color: {TEXT_MUTED};
                border: none; border-radius: 6px; font-size: 15px;
            }}
            QPushButton:hover {{ background-color: #32323b; color: #f87171; }}
        """)
        btn_rm.clicked.connect(lambda: self.removeClicked.emit(self.path))
        lay.addWidget(btn_rm)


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
        self.setAutoFillBackground(True)
        self.setStyleSheet(f"HomePage {{ background-color: {BG}; }}")
        self.settings = QSettings("rt-PDF", "rt-PDF")


        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(36, 28, 36, 28)
        main_layout.setSpacing(20)

        # ---------- Hero Header ----------
        hero = QFrame(self)
        hero.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        hero.setStyleSheet(f"""
            QFrame {{
                background-color: #19212e;
                border: 1px solid #2d3b50;
                border-radius: 12px;
            }}
        """)
        hero_lay = QHBoxLayout(hero)
        hero_lay.setContentsMargins(24, 20, 24, 20)
        hero_lay.setSpacing(16)

        title_col = QVBoxLayout()
        title_col.setSpacing(4)
        title = QLabel("PDF workspace", hero)
        title.setStyleSheet(f"font-size: 24px; font-weight: 600; color: {TEXT_PRIMARY}; background: transparent; border: none;")
        subtitle = QLabel("Drop a PDF here to open it.", hero)
        subtitle.setStyleSheet(f"font-size: 12.5px; color: {TEXT_SECONDARY}; background: transparent; border: none;")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        hero_lay.addLayout(title_col, 1)

        open_btn = QPushButton(icon("open", "#ffffff"), "Open PDF", hero)
        open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_btn.setFixedHeight(40)
        open_btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {ACCENT}; color: #ffffff;
                font-size: 13px; font-weight: 700;
                padding: 0 22px; border-radius: 10px; border: none;
            }}
            QPushButton:hover {{ background-color: {ACCENT_HOVER}; }}
        """)
        open_btn.clicked.connect(self.openRequested.emit)
        hero_lay.addWidget(open_btn)
        main_layout.addWidget(hero)

        # ---------- Nav Tabs + Search ----------
        nav_row = QHBoxLayout()
        nav_row.setSpacing(8)

        tab_style = f"""
            QPushButton {{
                background-color: {SURFACE};
                color: {TEXT_SECONDARY};
                font-size: 12.5px;
                font-weight: 600;
                padding: 7px 18px;
                border: 1px solid {BORDER};
                border-radius: 10px;
            }}
            QPushButton:hover {{ background-color: #242429; color: {TEXT_PRIMARY}; }}
            QPushButton:checked {{ background-color: {ACCENT}; color: #ffffff; border-color: {ACCENT}; }}
        """

        self.btn_recent_tab = QPushButton(icon("recent"), "Recent files", self)
        self.btn_recent_tab.setCheckable(True)
        self.btn_recent_tab.setChecked(True)
        self.btn_recent_tab.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_recent_tab.setStyleSheet(tab_style)

        self.btn_tools_tab = QPushButton(icon("tools"), "PDF tools", self)
        self.btn_tools_tab.setCheckable(True)
        self.btn_tools_tab.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_tools_tab.setStyleSheet(tab_style)

        self.tab_group = QButtonGroup(self)
        self.tab_group.setExclusive(True)
        self.tab_group.addButton(self.btn_recent_tab)
        self.tab_group.addButton(self.btn_tools_tab)

        self.btn_recent_tab.clicked.connect(lambda: self.sections.setCurrentIndex(0))
        self.btn_tools_tab.clicked.connect(lambda: self.sections.setCurrentIndex(1))

        nav_row.addWidget(self.btn_recent_tab)
        nav_row.addWidget(self.btn_tools_tab)
        nav_row.addStretch()

        self.search_edit = QLineEdit(self)
        self.search_edit.setPlaceholderText("Filter recent PDFs...")
        self.search_edit.setMaximumWidth(230)
        self.search_edit.setMinimumWidth(120)
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setStyleSheet(f"""
            QLineEdit {{
                background-color: {SURFACE}; color: {TEXT_PRIMARY};
                border: 1px solid {BORDER}; border-radius: 10px;
                padding: 6px 12px; font-size: 12.5px;
            }}
            QLineEdit:focus {{ border-color: {ACCENT}; }}
        """)
        self.search_edit.textChanged.connect(self.refresh_recent_files)
        nav_row.addWidget(self.search_edit, 2)

        self.btn_clear_recent = QPushButton("Clear list", self)
        self.btn_clear_recent.setToolTip("Remove all recent entries. Files stay on disk.")
        self.btn_clear_recent.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_clear_recent.setStyleSheet(f"""
            QPushButton {{
                background-color: transparent; color: {TEXT_MUTED};
                border: 1px solid transparent; border-radius: 8px;
                padding: 6px 10px; font-size: 12px; font-weight: 600;
            }}
            QPushButton:hover {{ color: #f87171; border-color: #3f2226; background: #1f1416; }}
        """)
        self.btn_clear_recent.clicked.connect(self.clear_recent_files)
        nav_row.addWidget(self.btn_clear_recent)

        main_layout.addLayout(nav_row)

        # ---------- Stacked Content ----------
        self.sections = QStackedWidget(self)

        # ---- Section 0: Recent Files ----
        recent_page = QWidget()
        recent_layout = QVBoxLayout(recent_page)
        recent_layout.setContentsMargins(0, 4, 0, 0)

        self.file_list = QListWidget(recent_page)
        self.file_list.setStyleSheet(f"""
            QListWidget {{
                background-color: {SURFACE};
                border: 1px solid {BORDER};
                border-radius: 14px;
                outline: none;
                padding: 10px;
            }}
            QScrollBar:vertical {{ width: 8px; background: transparent; }}
            QScrollBar::handle:vertical {{ background: #414853; border-radius: 4px; min-height: 28px; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
            QListWidget::item {{
                background: transparent;
                border: none;
                margin-bottom: 8px;
            }}
        """)
        self.file_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.file_list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.file_list.itemClicked.connect(self.open_selected_pdf)
        recent_layout.addWidget(self.file_list)
        self.sections.addWidget(recent_page)

        # ---- Section 1: PDF Toolkit ----
        tools_scroll = QScrollArea(self)
        tools_scroll.setWidgetResizable(True)
        tools_scroll.setFrameShape(QFrame.Shape.NoFrame)
        tools_scroll.setStyleSheet("QScrollArea { background: transparent; }")

        tools_container = QWidget()
        tools_container.setStyleSheet("QWidget { background: transparent; }")
        tools_grid = QGridLayout(tools_container)
        tools_grid.setContentsMargins(0, 4, 4, 8)
        tools_grid.setSpacing(14)

        for idx, (key, (title, description)) in enumerate(TOOLS.items()):
            card = QPushButton(tools_container)
            card.setAccessibleName(title)
            card.setToolTip(description)
            card.setMinimumHeight(82)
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
            mark.setStyleSheet("background: #253145; border-radius: 9px;")
            mark.setPixmap(icon(key).pixmap(24, 24))
            mark.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            row.addWidget(mark)
            layout = QVBoxLayout()
            row.addLayout(layout, 1)
            layout.setSpacing(3)
            for line, color in ((title, TEXT_PRIMARY), (description, TEXT_SECONDARY)):
                label = QLabel(line)
                label.setWordWrap(True)
                label.setStyleSheet(f"background: transparent; color: {color};")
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

        main_layout.addWidget(self.sections, 1)
        self.refresh_recent_files()
        if not self.recent_files:
            self.btn_tools_tab.click()

    def refresh_recent_files(self):
        self.recent_files = self.settings.value("recentFiles", [], type=list)
        self.file_list.clear()
        self.recent_files = [p for p in self.recent_files if os.path.isfile(p)]
        self.settings.setValue("recentFiles", self.recent_files)

        query = self.search_edit.text().strip().lower() if hasattr(self, "search_edit") else ""
        shown = [p for p in self.recent_files if not query or query in os.path.basename(p).lower()]

        if not shown:
            msg = (
                "No matching PDFs found." if query
                else "Open or drag & drop a PDF to start reading, editing text, and annotating."
            )
            empty = EmptyState("No recent PDFs", msg, self)
            item = QListWidgetItem()
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            item.setSizeHint(empty.sizeHint())
            self.file_list.addItem(item)
            self.file_list.setItemWidget(item, empty)
            return

        for path in shown:
            row = RecentFileRow(path, self.file_list)
            row.openClicked.connect(self.pdfSelected.emit)
            row.removeClicked.connect(self.remove_recent_file)
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, path)
            item.setSizeHint(QSize(0, row.sizeHint().height() + 8))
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
        if path:
            self.pdfSelected.emit(path)
