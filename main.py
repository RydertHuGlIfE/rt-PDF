from collections import deque
import sys
import os

from PySide6.QtCore import Qt, Signal, QEvent, QSettings, QPoint, QSize
from PySide6.QtGui import QAction, QKeySequence, QPalette, QColor, QIcon
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QFileDialog, QMessageBox,
    QSplitter, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QLineEdit, QSpinBox, QTabBar,
    QToolButton, QListWidget, QListWidgetItem, QStyle
)

from ui_icons import brand_icon, icon
from pdf_picker import PdfPicker
from homepage import HomePage, FilenameLabel
from toolkit import ToolPage, TOOLS
from smooth_pdf import SmoothPdfViewer
from presentation import Presentation
from workspace import Workspace
from organizer import Organizer
from recovery import Draft, restore
from annotation import ToolType
from sidebar import ThumbnailSidebar
from newui import DrawboardToolRail, ToolPopover, RadialToolbar


BG = "#0f0f12"
SURFACE = "#16161a"
ACCENT = "#3b82f6"
ACCENT_HOVER = "#2563eb"
TEXT_PRIMARY = "#e5e5ea"
TEXT_SECONDARY = "#94a3b8"
BORDER = "#2a2a30"


class ViewerPage(QWidget):
    openRequested = Signal()
    saveRequested = Signal()
    saveAsRequested = Signal()
    dirtyChanged = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)

        # ---------- Top App Bar ----------
        self.header = QWidget()
        self.header.setObjectName("Header")
        self.header.setFixedHeight(48)
        self.header.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.header.setStyleSheet(f"""
            QWidget#Header {{
                background-color: {SURFACE};
                border-bottom: 1px solid {BORDER};
            }}
            QWidget#Header[activePane="true"] {{
                border-bottom: 2px solid #528ef1;
            }}
            QLabel#HeaderTitle {{
                color: {TEXT_PRIMARY};
                font-size: 14px;
                font-weight: 700;
                background: transparent;
            }}
            QPushButton#HeaderBtn {{
                background-color: transparent;
                color: {TEXT_SECONDARY};
                font-size: 12.5px;
                font-weight: 600;
                padding: 5px 12px;
                border-radius: 8px;
                border: 1px solid transparent;
            }}
            QPushButton#HeaderBtn:hover {{
                background-color: #23232a;
                color: {TEXT_PRIMARY};
                border: 1px solid {BORDER};
            }}
            QPushButton#HeaderBtn:checked {{
                background-color: #23232a;
                color: #ffffff;
                border: 1px solid #3f3f46;
            }}
            QPushButton#SaveBtn {{
                background-color: {ACCENT};
                color: #ffffff;
                font-size: 12.5px;
                font-weight: 700;
                padding: 5px 14px;
                border-radius: 8px;
                border: none;
            }}
            QPushButton#SaveBtn:hover {{
                background-color: {ACCENT_HOVER};
            }}
        """)

        h_layout = QHBoxLayout(self.header)
        h_layout.setContentsMargins(12, 0, 14, 0)
        h_layout.setSpacing(6)

        self.btn_sidebar = QPushButton(icon("sidebar"), "", self)
        self.btn_sidebar.setObjectName("HeaderBtn")
        self.btn_sidebar.setFixedSize(38, 34)
        self.btn_sidebar.setStyleSheet("padding: 0;")
        self.btn_sidebar.setAccessibleName("Pages and Study sidebar")
        self.btn_sidebar.setToolTip("Toggle sidebar (F4) · Study (F6)")
        self.btn_sidebar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_sidebar.setCheckable(True)
        self.btn_sidebar.setChecked(True)
        h_layout.addWidget(self.btn_sidebar)

        self.doc_title = FilenameLabel("Untitled", self)
        self.doc_title.setObjectName("HeaderTitle")
        h_layout.addWidget(self.doc_title, 1)

        def divider():
            line = QWidget()
            line.setFixedSize(1, 20)
            line.setStyleSheet(f"background: {BORDER};")
            h_layout.addWidget(line)

        self.view_buttons = []
        self._header_mode = None

        def view_button(symbol, label, tip, toggle=True):
            button = QToolButton()
            button.setIcon(icon(symbol))
            button.setIconSize(QSize(18, 18))
            button.setText(label)
            button.setAccessibleName(tip)
            button.setToolTip(tip)
            button.setFixedHeight(34)
            button.setMinimumWidth(34)
            button.setCheckable(toggle)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setStyleSheet("""
                QToolButton { color: #c6cdda; border: 1px solid transparent;
                    background: transparent; border-radius: 8px; padding: 0 6px; font-size: 12px; }
                QToolButton:hover { background: #292d35; color: white; }
                QToolButton:checked { background: #223c67; border-color: #3967ac; color: white; }
                QToolButton:pressed, QToolButton:checked:hover { background: #30538c; }
            """)
            h_layout.addWidget(button)
            self.view_buttons.append(button)
            return button

        self.btn_find = view_button("find", "Find", "Find in PDF (Ctrl+F)", toggle=False)
        self.btn_dark = view_button("dark", "Dark pages", "Invert page colors for reading")
        self.btn_spread = view_button("spread", "Two pages", "View two pages side by side")
        self.btn_present = view_button("present", "Present", "Fullscreen presentation (F5)", toggle=False)
        divider()
        self.btn_radial = view_button("radial", "Radial", "Radial toolbar")
        self.btn_smooth = view_button("smooth", "Smooth", "Smooth scrolling")
        divider()

        self.btn_open = QPushButton("Open", self)
        self.btn_open.setObjectName("HeaderBtn")
        self.btn_open.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open.clicked.connect(self.openRequested.emit)
        h_layout.addWidget(self.btn_open)

        self.btn_save_as = QPushButton("Save As", self)
        self.btn_save_as.setObjectName("HeaderBtn")
        self.btn_save_as.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_save_as.clicked.connect(self.saveAsRequested.emit)
        h_layout.addWidget(self.btn_save_as)

        self.btn_header_save = QPushButton("Save", self)
        self.btn_header_save.setObjectName("SaveBtn")
        self.btn_header_save.setToolTip("Save PDF text edits & annotations (Ctrl+S)")
        self.btn_header_save.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_header_save.clicked.connect(self.saveRequested.emit)
        h_layout.addWidget(self.btn_header_save)

        # ---------- Viewer Workspace ----------
        self.viewer = SmoothPdfViewer(self)
        self.sidebar = ThumbnailSidebar(self.viewer, self)

        self.viewer_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.viewer_splitter.addWidget(self.sidebar)
        self.viewer_splitter.addWidget(self.viewer)
        self.viewer_splitter.setCollapsible(0, False)
        self.viewer_splitter.setCollapsible(1, False)
        self.viewer_splitter.setSizes([165, 980])
        self.viewer_splitter.setStyleSheet(f"""
            QSplitter::handle {{ background-color: {BORDER}; width: 1px; }}
            QSplitter::handle:hover {{ background-color: {ACCENT}; }}
        """)

        self.viewer_page = QWidget()
        viewer_layout = QVBoxLayout(self.viewer_page)
        viewer_layout.setContentsMargins(0, 0, 0, 0)
        viewer_layout.setSpacing(0)
        viewer_layout.addWidget(self.header, 0)
        self.find_bar = self.viewer.find_bar
        viewer_layout.addWidget(self.find_bar)
        self.btn_find.clicked.connect(self.find_bar.open)

        self.workspace = workspace = QWidget(self.viewer_page)
        ws_layout = QHBoxLayout(workspace)
        ws_layout.setContentsMargins(0, 0, 0, 0)
        ws_layout.setSpacing(0)

        self.tool_rail = DrawboardToolRail(workspace)
        ws_layout.addWidget(self.viewer_splitter, 1)
        ws_layout.addWidget(self.tool_rail, 0)
        viewer_layout.addWidget(workspace, 1)

        # Floating Tool Properties Popover
        self.radial = RadialToolbar(workspace)
        self.tool_popover = ToolPopover(workspace)
        self._anchor = None
        self._wheel_position = None
        self.radial.customizeRequested.connect(self._customize_wheel)
        self.tool_popover.customize.clicked.connect(self._customize_wheel)
        self.radial.dragged.connect(self._move_wheel)
        self.radial.toolSelected.connect(self._on_tool_selected)
        self.radial.popoverRequested.connect(self._toggle_popover)
        self.settings = QSettings("rt-PDF", "rt-PDF")
        self.btn_radial.setChecked(self.settings.value("radialToolbar", False, type=bool))
        self._set_radial(self.btn_radial.isChecked())
        self.btn_radial.toggled.connect(self._set_radial)
        workspace.installEventFilter(self)
        self.tool_rail.installEventFilter(self)
        self.tool_popover.colorChanged.connect(self.viewer.set_color)
        self.tool_popover.widthChanged.connect(self.viewer.set_stroke_width)
        self.tool_popover.opacityChanged.connect(self.viewer.set_opacity)

        self.tool_rail.toolSelected.connect(self._on_tool_selected)
        self.tool_rail.popoverRequested.connect(self._toggle_popover)
        self.tool_rail.presetSelected.connect(self._on_preset_selected)
        self.tool_rail.undoRequested.connect(self.viewer.undo)
        self.tool_rail.redoRequested.connect(self.viewer.redo)

        # Internal wiring
        self.btn_dark.toggled.connect(self.viewer.set_dark_pages)
        self.btn_dark.toggled.connect(self.sidebar.set_dark_pages)
        self.btn_spread.toggled.connect(self.viewer.set_two_page)
        self.btn_present.clicked.connect(self.present)
        self.btn_sidebar.toggled.connect(self._set_sidebar)
        self.sidebar.modeChanged.connect(self._place_sidebar)
        self.btn_smooth.toggled.connect(self._set_smooth)
        self.sidebar.pageSelected.connect(self.viewer.scroll_to_page)
        self.btn_smooth.setChecked(self.settings.value("smoothScrolling", True, type=bool))
        self._set_smooth(self.btn_smooth.isChecked())
        self.viewer.pageChanged.connect(self.sidebar.set_current_page)
        self.viewer.dirtyChanged.connect(self.dirtyChanged.emit)

        # Page layout
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(self.viewer_page)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.adjust_header(self.width())

    def adjust_header(self, width):
        compact = width < 730
        narrow = width < 560
        mode = (compact, narrow, width >= 830, width >= 1150)
        if self._header_mode == mode:
            return
        self._header_mode = mode
        self.header.layout().setSpacing(1 if narrow else 6)
        margin = 4 if narrow else 12
        self.header.layout().setContentsMargins(margin, 0, margin, 0)
        self.btn_sidebar.setFixedWidth(30 if narrow else 38)
        for button, label, symbol in ((self.btn_open, "Open", "open"), (self.btn_save_as, "Save As", "save_as")):
            button.setAccessibleName(label)
            button.setToolTip(label)
            button.setText("" if compact else label)
            button.setIcon(icon(symbol) if compact else QIcon())
            button.setStyleSheet("padding: 5px;" if compact else "")
        for button in self.view_buttons:
            button.setMinimumWidth(30 if narrow else 34)
            button.setMaximumWidth(30 if narrow else 180)
            show_label = width >= 1150 or (width >= 830 and button is self.btn_present)
            button.setToolButtonStyle(
                Qt.ToolButtonStyle.ToolButtonTextBesideIcon if show_label
                else Qt.ToolButtonStyle.ToolButtonIconOnly
            )

    def present(self):
        if not self.viewer.doc.pageCount():
            return
        self.tool_popover.hide()
        self.viewer.inline_editor.commit()
        slides = Presentation(self.viewer)
        self.viewer.stop_scrolling()
        slides.showFullScreen()
        slides.setFocus()

    def _set_sidebar(self, visible):
        self.viewer.inline_editor.commit()
        self.sidebar.setVisible(visible)
        self._place_sidebar()
        if visible and self.sidebar.parentWidget() is self.viewer_splitter and not self.viewer_splitter.sizes()[0]:
            width = self.sidebar.width()
            self.viewer_splitter.setSizes([width, max(1, self.viewer_splitter.width() - width)])

    def _place_sidebar(self):
        # A narrow pane can't hold both a legible PDF and a column of notes.
        # Float the same widget over the page without changing the document zoom.
        floating = self.sidebar.study_button.isChecked() and self.workspace.width() < 700
        if floating:
            if self.sidebar.parentWidget() is not self.workspace:
                self.sidebar.setParent(self.workspace)
                self.sidebar.setVisible(self.btn_sidebar.isChecked())
            self.sidebar.setGeometry(0, 0, self.sidebar.width(), self.workspace.height())
            self.sidebar.raise_()
        elif self.sidebar.parentWidget() is self.workspace:
            self.viewer_splitter.insertWidget(0, self.sidebar)
            self.viewer_splitter.setCollapsible(0, False)
            self.sidebar.setVisible(self.btn_sidebar.isChecked())

    def toggle_study(self):
        if self.sidebar.isVisible() and self.sidebar.study_button.isChecked():
            self.btn_sidebar.setChecked(False)
            self.viewer.setFocus()
        else:
            self.sidebar.study_button.setChecked(True)
            self.btn_sidebar.setChecked(True)

    def _move_wheel(self, point):
        self._wheel_position = point
        self._position_tools()

    def _set_smooth(self, enabled):
        self.settings.setValue("smoothScrolling", enabled)
        self.viewer.smooth_scroll = enabled
        if not enabled:
            self.viewer.stop_scrolling()

    def _customize_wheel(self):
        self.tool_popover.hide()
        self._anchor = None
        self.radial.customize()
        self.viewer.setFocus()

    def _set_radial(self, enabled):
        self.tool_popover.customize.setVisible(enabled)
        self.settings.setValue("radialToolbar", enabled)
        self.tool_popover.hide()
        self._anchor = None
        self.tool_rail.setVisible(not enabled)
        self.radial.setVisible(enabled)
        self._position_tools()

    def eventFilter(self, watched, event):
        if watched is self.workspace and event.type() == QEvent.Type.Resize:
            self._place_sidebar()
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Move, QEvent.Type.Show):
            self._position_tools()
        return super().eventFilter(watched, event)

    def _position_tools(self):
        area = self.workspace
        if self.btn_radial.isChecked():
            right = max(0, area.width() - self.radial.width())
            bottom = max(0, area.height() - self.radial.height())
            point = self._wheel_position
            if point is None:
                point = QPoint(max(0, right - 18), bottom // 2)
            self.radial.move(max(0, min(right, point.x())), max(0, min(bottom, point.y())))
            self.radial.raise_()
        if self._anchor is None:
            return
        palette = self.radial if self.btn_radial.isChecked() else self.tool_rail
        center = self._anchor.mapTo(area, self._anchor.rect().center())
        panel = self.tool_popover
        x = palette.x() - panel.width() - 8
        if x < 0 and self.btn_radial.isChecked():
            x = palette.geometry().right() + 8
        y = center.y() - panel.height() // 2
        panel.move(
            max(0, min(x, area.width() - panel.width())),
            max(0, min(y, area.height() - panel.height())),
        )
        panel.raise_()

    def _on_tool_selected(self, tool, preset=None):
        if self.viewer.current_tool != tool:
            self.tool_popover.hide()
            self._anchor = None
        self.tool_rail.set_tool_checked(tool)
        self.radial.set_tool_checked(tool)
        self.viewer.set_tool(tool, preset)

    def _toggle_popover(self, anchor=None):
        if self.tool_popover.isVisible():
            self.tool_popover.hide()
            self._anchor = None
            return
        palette = self.radial if self.btn_radial.isChecked() else self.tool_rail
        self._anchor = anchor or palette.buttons[self.viewer.current_tool]
        if self._anchor.isHidden():
            self._anchor = palette.btn_props
        self.tool_popover.sync_values(
            self.viewer.current_color,
            self.viewer.current_width,
            self.viewer.current_opacity,
        )
        self.tool_popover.adjustSize()
        self._position_tools()
        self.tool_popover.show()

    def _on_preset_selected(self, tool, color, width, opacity):
        self._on_tool_selected(tool, (color, width, opacity))
        self.tool_popover.sync_values(color, width, opacity)


class PDFReader(QMainWindow):
    def __init__(self, *, start_home=True):
        super().__init__()

        self.closed_tabs = deque(maxlen=20)
        self.recent_views = []
        self.setWindowTitle("rt-PDF")
        self.resize(1200, 780)
        self.setAcceptDrops(True)

        self.setStyleSheet(f"""
            QMainWindow, QStackedWidget {{
                background-color: {BG};
                color: {TEXT_PRIMARY};
            }}
            QMessageBox {{
                background-color: {SURFACE};
            }}
            QMessageBox QLabel {{
                color: {TEXT_PRIMARY};
                font-size: 13px;
            }}
            QMessageBox QPushButton {{
                background-color: {ACCENT};
                color: #ffffff;
                font-size: 12px;
                font-weight: 600;
                padding: 6px 18px;
                border-radius: 6px;
                border: none;
            }}
            QMessageBox QPushButton:hover {{
                background-color: {ACCENT_HOVER};
            }}
            QDialog {{
                background-color: {SURFACE};
                color: {TEXT_PRIMARY};
            }}
        """)

        central = QWidget(self)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        strip = QHBoxLayout()
        strip.setContentsMargins(8, 5, 8, 5)
        strip.setSpacing(5)
        self.tabbar = QTabBar()
        self.tabbar.setTabsClosable(True)
        self.tabbar.setUsesScrollButtons(True)
        self.tabbar.setExpanding(False)
        self.tabbar.setElideMode(Qt.TextElideMode.ElideRight)
        self.tabbar.setDrawBase(False)
        self.tabbar.setStyleSheet("""
            QTabBar::tab { color: #a6aab4; background: #181a20; padding: 8px 12px;
                           margin-right: 3px; border-radius: 11px; max-width: 210px; }
            QTabBar::tab:hover:!selected { background: #252832; }
            QTabBar::tab:selected { color: white; background: #30343e; }
        """)
        self.vertical_action = QPushButton(icon("tabs"), "")
        self.vertical_action.setAccessibleName("Vertical tabs")
        self.vertical_action.setToolTip("Toggle vertical tabs")
        self.vertical_action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.vertical_action.setFixedSize(30, 30)
        self.vertical_action.setCheckable(True)
        self.vertical_action.setStyleSheet("""
            QPushButton { background: transparent; border: 1px solid transparent; border-radius: 8px; }
            QPushButton:hover { background: #292d35; }
            QPushButton:checked { background: #223c67; border-color: #3967ac; }
        """)
        strip.addWidget(self.vertical_action)
        strip.addWidget(self.tabbar)
        add = QPushButton(icon("new"), "")
        add.setStyleSheet(
            "QPushButton { background: #242c3a; border: 1px solid #35435a; border-radius: 8px; } "
            "QPushButton:hover { background: #354760; }"
        )
        add.setCursor(Qt.CursorShape.PointingHandCursor)
        add.setAccessibleName("New tab")
        add.setToolTip("New tab (Ctrl+T)")
        add.setFixedSize(30, 30)
        add.clicked.connect(self.new_tab)
        strip.addWidget(add)
        strip.addStretch()
        self.btn_split = QPushButton(icon("compare"), "Split view")
        self.btn_split.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_split.setToolTip("Compare with the last viewed PDF or open a second file")
        self.btn_split.setCheckable(True)
        self.btn_split.setStyleSheet("""
            QPushButton { background: #242c3a; color: #dee8fa; border: 1px solid #35435a;
                          border-radius: 8px; padding: 6px 10px; font-size: 12px; }
            QPushButton:hover { background: #354760; }
            QPushButton:checked { background: #223c67; border-color: #3967ac; }
        """)
        self.btn_split.clicked.connect(self.toggle_split)
        strip.addWidget(self.btn_split)
        root.addLayout(strip)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.vertical_tabs = QListWidget()
        self.vertical_tabs.setAccessibleName("Vertical tabs")
        self._tabs_expanded = False
        self.vertical_tabs.setFixedWidth(46)
        self.vertical_tabs.installEventFilter(self)
        self.vertical_tabs.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.vertical_tabs.setStyleSheet("""
            QListWidget { background: #17191f; border: 0; padding: 5px; outline: 0; }
            QListWidget::item { border-radius: 10px; }
            QListWidget::item:hover { background: #252832; }
            QListWidget::item:selected { background: #30343e; }
        """)
        self.vertical_tabs.currentRowChanged.connect(self.tabbar.setCurrentIndex)
        body.addWidget(self.vertical_tabs)
        self.tab_divider = QWidget()
        self.tab_divider.setFixedWidth(1)
        self.tab_divider.setStyleSheet("background: #3c414d;")
        body.addWidget(self.tab_divider)
        self.pages = Workspace()
        self.pages.paneFocused.connect(self.tabbar.setCurrentIndex)
        self.pages.splitChanged.connect(self._split_changed)
        body.addWidget(self.pages, 1)
        root.addLayout(body, 1)
        self.vertical_action.toggled.connect(self._set_vertical_tabs)
        vertical = QSettings("rt-PDF", "rt-PDF").value("verticalTabs", False, type=bool)
        self.vertical_action.setChecked(vertical)
        self._set_vertical_tabs(vertical)
        self.tabbar.currentChanged.connect(self.switch_tab)
        self.tabbar.tabCloseRequested.connect(self.close_tab)
        if start_home:
            self.new_tab()

        self._bind_action("New tab", "Ctrl+T", self.new_tab)
        self._bind_action("Reopen closed tab", "Ctrl+Shift+T", self.reopen_tab)
        self._bind_action("Close tab", "Ctrl+W", lambda: self.close_tab(self.tabbar.currentIndex()))
        self._bind_action("Open PDF", "Ctrl+O", self.open_pdf_in_current_tab)
        for i in range(9):
            self._bind_action(
                f"Tab {i + 1}",
                f"Alt+{i + 1}",
                lambda checked=False, idx=i: self.tabbar.setCurrentIndex(idx),
            )
        for name, seq, slot in (
            ("Find", "Ctrl+F", lambda page: page.find_bar.open()),
            ("Present", "F5", lambda page: page.present()),
            ("Organize pages", "Ctrl+Shift+O", self.organize),
            ("Pages", "F4", lambda page: page.btn_sidebar.click()),
            ("Study", "F6", lambda page: page.toggle_study()),
            ("Bookmark page", "Ctrl+D", lambda page: page.sidebar.toggle_bookmark()),
            ("Save", "Ctrl+S", lambda page: self.save_document(page)),
            ("Save as", "Ctrl+Shift+S", lambda page: self.save_document(page, save_as=True)),
            ("Zoom in", QKeySequence.StandardKey.ZoomIn, lambda page: page.viewer.zoomin()),
            ("Zoom out", QKeySequence.StandardKey.ZoomOut, lambda page: page.viewer.zoomout()),
            ("Fit width", "Ctrl+0", lambda page: page.viewer.fit_width()),
            ("Undo", QKeySequence.StandardKey.Undo, lambda page: page.viewer.undo()),
            ("Redo", QKeySequence.StandardKey.Redo, lambda page: page.viewer.redo()),
        ):
            action = self._bind_action(name, seq, lambda checked=False, fn=slot: fn(self.pages.currentWidget()))
            action.setEnabled(False)
            self.pages.currentChanged.connect(
                lambda _, act=action: act.setEnabled(isinstance(self.pages.currentWidget(), ViewerPage))
            )

    def _bind_action(self, name, sequence, slot):
        action = QAction(name, self)
        action.setShortcut(QKeySequence(sequence))
        action.triggered.connect(slot)
        self.addAction(action)
        return action

    def eventFilter(self, watched, event):
        if watched is self.vertical_tabs:
            if event.type() == QEvent.Type.Enter:
                self._expand_vertical_tabs(True)
            elif event.type() == QEvent.Type.Leave:
                self._expand_vertical_tabs(False)
        return super().eventFilter(watched, event)

    def _expand_vertical_tabs(self, expanded):
        self._tabs_expanded = expanded
        self.vertical_tabs.setFixedWidth(210 if expanded else 46)
        for index in range(self.vertical_tabs.count()):
            row = self.vertical_tabs.itemWidget(self.vertical_tabs.item(index))
            row.title_label.setVisible(expanded)
            row.close_button.setVisible(expanded)

    def _set_vertical_tabs(self, enabled):
        QSettings("rt-PDF", "rt-PDF").setValue("verticalTabs", enabled)
        self.tabbar.setVisible(not enabled)
        self.vertical_tabs.setVisible(enabled)
        self.tab_divider.setVisible(enabled)
        if not enabled:
            self._expand_vertical_tabs(False)
        if enabled:
            self.vertical_tabs.setCurrentRow(self.tabbar.currentIndex())

    def _close_button(self, widget):
        button = QToolButton()
        button.setIcon(icon("close"))
        button.setIconSize(QSize(14, 14))
        button.setFixedSize(22, 22)
        button.setAccessibleName("Close tab")
        button.setToolTip("Close tab")
        button.setStyleSheet("""
            QToolButton { background: transparent; border: 0; border-radius: 11px; }
            QToolButton:hover { background: #505665; }
            QToolButton:pressed { background: #626a7c; }
        """)
        button.clicked.connect(lambda: self.close_tab(self.pages.indexOf(widget)))
        return button

    def _update_vertical_title(self, index):
        item = self.vertical_tabs.item(index)
        row = self.vertical_tabs.itemWidget(item)
        title = self.tabbar.tabText(index)
        label = row.title_label
        label.setText(label.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, 131))
        row.setToolTip(self.tabbar.tabToolTip(index))

    def _insert(self, widget, title, idx=None):
        if idx is None:
            idx = self.tabbar.count()
        self.pages.insertWidget(idx, widget)
        tab_icon = icon(
            widget.tool if isinstance(widget, ToolPage)
            else "document" if isinstance(widget, ViewerPage)
            else "home"
        )
        self.tabbar.insertTab(idx, tab_icon, title)
        self.tabbar.setTabToolTip(idx, title)
        preferred = self.tabbar.style().styleHint(QStyle.StyleHint.SH_TabBar_CloseButtonPosition)
        if preferred == QTabBar.ButtonPosition.LeftSide.value:
            self.tabbar.setTabButton(idx, QTabBar.ButtonPosition.LeftSide, None)
        self.tabbar.setTabButton(idx, QTabBar.ButtonPosition.RightSide, self._close_button(widget))
        item = QListWidgetItem()
        item.setSizeHint(QSize(0, 38))
        self.vertical_tabs.insertItem(idx, item)
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(9, 0, 5, 0)
        mark = QLabel()
        mark.setPixmap(self.tabbar.tabIcon(idx).pixmap(16, 16))
        row.title_label = QLabel()
        row.title_label.setStyleSheet("color: #e5e5ea;")
        for label in (mark, row.title_label):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout.addWidget(mark)
        layout.addWidget(row.title_label, 1)
        row.close_button = self._close_button(widget)
        layout.addWidget(row.close_button)
        row.title_label.setVisible(self._tabs_expanded)
        row.close_button.setVisible(self._tabs_expanded)
        self.vertical_tabs.setItemWidget(item, row)
        self._update_vertical_title(idx)
        self.tabbar.setCurrentIndex(idx)
        self.switch_tab(idx)

    def new_tab(self):
        home = HomePage()
        home.openRequested.connect(self.open_pdf_in_current_tab)
        home.pdfSelected.connect(self.open_pdf_in_current_tab)
        home.toolRequested.connect(self._select_tool)
        self._insert(home, "Home")
        return home

    def _back_to_tools(self, origin):
        homes = [self.pages.widget(i) for i in range(self.pages.count())
                 if isinstance(self.pages.widget(i), HomePage)]
        if homes:
            home = origin if origin in homes else homes[-1]
            self.tabbar.setCurrentIndex(self.pages.indexOf(home))
        else:
            home = self.new_tab()
        home.btn_tools_tab.click()
        home.btn_tools_tab.setFocus()

    def _select_tool(self, tool):
        # Return to the form left open with Back, including any running job.
        for index in range(self.pages.count()):
            page = self.pages.widget(index)
            if isinstance(page, ToolPage) and page.tool == tool:
                page.tools_home = self.pages.currentWidget()
                self.tabbar.setCurrentIndex(index)
                return
        self.open_tool(tool)

    def open_tool(self, tool):
        if tool == "organize":
            path = PdfPicker.choose(self, "Organize pages")
            if not path:
                return
            page = next((view for view in self.recent_views
                         if view.viewer.current_pdf_path == os.path.abspath(path)), None)
            if page:
                self.tabbar.setCurrentIndex(self.pages.indexOf(page))
            else:
                page = self.open_document(path)
            if page:
                self.organize(page)
            return
        page = ToolPage(tool)
        page.tools_home = self.pages.currentWidget()
        page.backRequested.connect(lambda: self._back_to_tools(page.tools_home))
        page.openResult.connect(self.open_document)
        page.pdfsCreated.connect(self._remember_files)
        self._insert(page, TOOLS[tool][0])

    def _mark_active_pane(self):
        for page in self.recent_views:
            active = page in self.pages.pair and page is self.pages.currentWidget()
            if bool(page.header.property("activePane")) != active:
                page.header.setProperty("activePane", active)
                page.header.style().unpolish(page.header)
                page.header.style().polish(page.header)
                page.header.update()

    def _split_changed(self, active):
        self._mark_active_pane()
        self.btn_split.setChecked(active)
        self.btn_split.setText("Exit split" if active else "Split view")

    def toggle_split(self):
        if self.pages.pair:
            self.pages.unsplit()
            return
        current = self.pages.currentWidget()
        if not isinstance(current, ViewerPage):
            self.btn_split.setChecked(False)
            return
        other = next((page for page in self.recent_views if page is not current), None)
        if other is None:
            path = PdfPicker.choose(self, "Compare with PDF")
            if not path or not self.open_document(path):
                self.btn_split.setChecked(False)
                return
            other = current
        self.pages.split(other)

    def switch_tab(self, index):
        if index < 0 or index >= self.pages.count():
            return
        self.pages.setCurrentIndex(index)
        if self.vertical_tabs.item(index):
            self.vertical_tabs.setCurrentRow(index)
        widget = self.pages.currentWidget()
        self.setWindowTitle(f"{self.tabbar.tabText(index)} · rt-PDF")
        self.btn_split.setVisible(isinstance(widget, ViewerPage))
        if isinstance(widget, ViewerPage):
            if widget in self.recent_views:
                self.recent_views.remove(widget)
            self.recent_views.insert(0, widget)
            self._mark_active_pane()
            focus = QApplication.focusWidget()
            if not focus or not widget.isAncestorOf(focus):
                widget.viewer.setFocus()
        elif isinstance(widget, HomePage):
            widget.refresh_recent_files()

    def reopen_tab(self):
        if not self.closed_tabs:
            self.statusBar().showMessage("No closed tabs to reopen", 2000)
            return
        kind, value = self.closed_tabs.pop()
        if kind == "home":
            self.new_tab()
        elif kind == "tool":
            self.open_tool(value)
        else:
            path, index, zoom, dark, spread, sidebar = value
            if not os.path.isfile(path):
                self.statusBar().showMessage("File no longer available — " + path, 4000)
                return
            page = self.open_document(path)
            if page:
                page.btn_dark.setChecked(dark)
                page.btn_spread.setChecked(spread)
                page.btn_sidebar.setChecked(sidebar)
                if zoom is not None:
                    page.viewer.set_zoom(zoom)
                page.viewer.scroll_to_page(min(index, page.viewer.doc.pageCount() - 1), animate=False)

    def close_tab(self, index, *, remember=True):
        if index < 0 or index >= self.pages.count():
            return
        widget = self.pages.widget(index)
        if isinstance(widget, ViewerPage):
            widget.viewer.inline_editor.commit()
            if widget.property("dirty"):
                reply = QMessageBox.question(
                    self,
                    "Unsaved changes",
                    "Close this PDF and discard your edits?",
                    QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                    QMessageBox.StandardButton.Cancel,
                )
                if reply != QMessageBox.StandardButton.Discard:
                    return
            if hasattr(widget, "draft") and not widget.draft.discard():
                return
            self.recent_views.remove(widget)
        if remember:
            if isinstance(widget, ViewerPage):
                v = widget.viewer
                sidebar = widget.sidebar_before_split if widget in self.pages.pair else widget.btn_sidebar.isChecked()
                self.closed_tabs.append(("pdf", (
                    v.current_pdf_path, v.current_page, None if v.fit_mode else v.zoom,
                    v.dark_pages, v.columns == 2, sidebar,
                )))
            elif isinstance(widget, ToolPage):
                self.closed_tabs.append(("tool", widget.tool))
            else:
                self.closed_tabs.append(("home", None))
        self.vertical_tabs.blockSignals(True)
        self.vertical_tabs.takeItem(index)
        self.pages.removeWidget(widget)
        self.tabbar.removeTab(index)
        self.vertical_tabs.blockSignals(False)
        widget.deleteLater()
        if self.tabbar.count() == 0:
            self.new_tab()
        else:
            self.switch_tab(self.tabbar.currentIndex())

    def _remember_files(self, paths):
        settings = QSettings("rt-PDF", "rt-PDF")
        previous = settings.value("recentFiles", [], type=list)
        settings.setValue("recentFiles", list(dict.fromkeys([*paths, *previous]))[:15])
        if isinstance(self.pages.currentWidget(), HomePage):
            self.pages.currentWidget().refresh_recent_files()

    def open_pdf_in_current_tab(self, path=None):
        if not path:
            path = PdfPicker.choose(self)
        if path:
            self.open_document(path)

    def open_document(self, path):
        old = self.pages.currentWidget()
        page = ViewerPage()
        path = os.path.abspath(path)
        if not page.viewer.load(path):
            page.deleteLater()
            QMessageBox.warning(self, "Open PDF", "Could not open this document.")
            return
        QSettings("rt-PDF", "rt-PDF").setValue("lastPdfFolder", os.path.dirname(path))
        page.draft = Draft(page.viewer)
        page.sidebar.load_document(page.viewer.doc)
        page.sidebar.btn_organize.clicked.connect(lambda: self.organize(page))
        page.openRequested.connect(self.open_pdf_in_current_tab)
        page.saveRequested.connect(lambda: self.save_document(page))
        page.saveAsRequested.connect(lambda: self.save_document(page, save_as=True))
        page.dirtyChanged.connect(lambda dirty: self._document_title(page, dirty))
        idx = self.pages.indexOf(old) if isinstance(old, HomePage) else None
        self._insert(page, os.path.basename(path), idx)
        if isinstance(old, HomePage):
            self.close_tab(self.pages.indexOf(old), remember=False)
        self._document_title(page, False)
        self._remember_files([path])
        return page

    def _document_title(self, page, dirty):
        idx = self.pages.indexOf(page)
        if idx < 0:
            return
        page.setProperty("dirty", dirty)
        name = os.path.basename(page.viewer.current_pdf_path)
        title = f"{name} •" if dirty else name
        page.doc_title.setText(name)
        self.tabbar.setTabText(idx, title)
        self.tabbar.setTabToolTip(idx, page.viewer.current_pdf_path)
        self._update_vertical_title(idx)
        if idx == self.tabbar.currentIndex():
            self.setWindowTitle(f"{title} · rt-PDF")

    def organize(self, page):
        page.viewer.inline_editor.commit()
        page.viewer.stop_scrolling()
        dialog = Organizer(page.viewer)
        if dialog.exec():
            self.open_document(dialog.output)
        dialog.deleteLater()

    def save_document(self, page, save_as=False):
        path = page.viewer.current_pdf_path
        if save_as:
            path, _ = QFileDialog.getSaveFileName(self, "Save PDF as", path, "PDF files (*.pdf)")
            if not path:
                return
            if not path.lower().endswith(".pdf"):
                path += ".pdf"
        page.viewer.inline_editor.commit()
        if page.viewer.save_document(path):
            page.sidebar.load_document(page.viewer.doc)
            self._document_title(page, False)
            self._remember_files([path])
            self.statusBar().showMessage("Saved " + os.path.basename(path), 2500)
        else:
            QMessageBox.warning(self, "Save PDF", "Could not save this document.")

    def keyPressEvent(self, event):
        page = self.pages.currentWidget()
        if (
            isinstance(page, ViewerPage)
            and not page.viewer.inline_editor.isVisible()
            and not isinstance(QApplication.focusWidget(), (QLineEdit, QSpinBox))
            and event.modifiers() == Qt.KeyboardModifier.NoModifier
        ):
            mapping = {
                Qt.Key.Key_Escape: ToolType.HAND,
                Qt.Key.Key_T: ToolType.TEXT_EDIT,
                Qt.Key.Key_P: ToolType.PEN,
                Qt.Key.Key_H: ToolType.HIGHLIGHTER,
                Qt.Key.Key_E: ToolType.ERASER,
                Qt.Key.Key_R: ToolType.RECTANGLE,
            }
            if event.key() in mapping:
                page._on_tool_selected(mapping[event.key()])
                event.accept()
                return
            if event.key() == Qt.Key.Key_A:
                page._toggle_popover()
                event.accept()
                return
        super().keyPressEvent(event)

    def closeEvent(self, event):
        failures = [page for page in self.recent_views
                    if hasattr(page, "draft") and not page.draft.flush()]
        if failures and QMessageBox.question(
            self, "Recovery unavailable",
            "Some edits could not be backed up. Quit and risk losing those edits?",
            QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Cancel
        ) != QMessageBox.Discard:
            event.ignore()
            return
        super().closeEvent(event)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.toLocalFile().lower().endswith(".pdf"):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event):
        for url in event.mimeData().urls():
            path = url.toLocalFile()
            if path.lower().endswith(".pdf") and os.path.isfile(path):
                self.open_pdf_in_current_tab(path)
                event.acceptProposedAction()
                return


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("rt-PDF")
    app.setDesktopFileName("rt-pdf")
    app.setWindowIcon(brand_icon())
    font = app.font()
    font.setFamily("sans-serif")
    app.setFont(font)
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(BG))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.Base, QColor(SURFACE))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor("#1e1e22"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#27272a"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.Text, QColor(TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.Button, QColor("#222226"))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.BrightText, QColor("#ffffff"))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    app.setPalette(palette)

    cli_path = sys.argv[1] if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]) else None
    window = PDFReader(start_home=not cli_path)
    window.show()
    restore(window)

    if cli_path and not any(p.viewer.current_pdf_path == os.path.abspath(cli_path) for p in window.recent_views):
        window.open_pdf_in_current_tab(os.path.abspath(cli_path))
    if not window.pages.count():
        window.new_tab()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
