"""Application startup, main window and tab management."""
from collections import deque
import os
import sys

from PySide6.QtCore import QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem,
    QMainWindow, QMessageBox, QSpinBox, QStyle, QStyledItemDelegate, QTabBar, QToolButton,
    QVBoxLayout, QWidget,
)

from rt_pdf.editing.annotations import ToolType
from rt_pdf.editing.recovery import Draft, restore
from rt_pdf.reader.page import ViewerPage
from rt_pdf.tools import TOOLS
from rt_pdf.tools.organizer import Organizer
from rt_pdf.tools.panel import ToolPage
from rt_pdf.ui.appearance import style, theme
from rt_pdf.ui.file_picker import PdfPicker
from rt_pdf.ui.home import HomePage
from rt_pdf.ui.icons import brand_icon, icon, set_glyph
from rt_pdf.ui.material import MUTED, ON_PRIMARY, WINDOW, ShapeButton, WindowOpacityLayer, setup
from rt_pdf.ui.widgets import FilenameLabel
from rt_pdf.ui.workspace import Workspace, last_page, remember_page


class VerticalTabDelegate(QStyledItemDelegate):
    """Draw the symbol with the row, independent of the optional title and close button."""

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        rect = option.rect
        x = (rect.width() - 20) // 2 if rect.width() < 60 else 10
        color = ON_PRIMARY if option.state & QStyle.State_Selected else MUTED
        icon(index.data(Qt.UserRole), color).paint(
            painter, rect.x() + x, rect.y() + (rect.height() - 20) // 2, 20, 20
        )


class PDFReader(QMainWindow):
    def __init__(self, *, start_home=True):
        super().__init__()

        self.closed_tabs = deque(maxlen=20)
        self.recent_views = []
        self._focus_pages = ()
        self._focus_hint = None
        self.setWindowTitle("rt-PDF")
        self.resize(1200, 780)
        self.setAcceptDrops(True)

        self.setStyleSheet(WINDOW)
        self.statusBar().hide()
        self.statusBar().messageChanged.connect(self._update_status)

        central = QWidget(self)
        self.setCentralWidget(central)
        # Check the live Qt backend, since a Wayland session can also use XWayland.
        self._opacity_layer = None
        if QApplication.platformName() not in {"xcb", "windows", "cocoa"}:
            # Qt needs an alpha-capable surface before the first show.
            self.setAttribute(Qt.WA_TranslucentBackground)
            central.setAutoFillBackground(True)
            self._opacity_layer = WindowOpacityLayer(self)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.tab_strip = QWidget()
        strip = QHBoxLayout(self.tab_strip)
        strip.setContentsMargins(10, 6, 12, 6)
        strip.setSpacing(5)
        self.tabbar = QTabBar()
        self.tabbar.setUsesScrollButtons(True)
        self.tabbar.setExpanding(False)
        self.tabbar.setElideMode(Qt.TextElideMode.ElideRight)
        self.tabbar.setIconSize(QSize(18, 18))
        self.tabbar.setDrawBase(False)
        style(self.tabbar, """
            QTabBar::scroller { width: 60px; }
            QTabBar QToolButton { background: #302a3c; border: 0; border-radius: 10px; }
            QTabBar QToolButton:hover { background: #493968; }
            QTabBar::tab { color: #d4c9e2; background: #231e2c; padding: 5px 3px 5px 12px;
                           margin: 0 5px 0 0; border-radius: 12px; min-width: 108px;
                           max-width: 248px; font-size: 14px; font-weight: 500; }
            QTabBar::tab:hover:!selected { color: #f6efff; background: #362e44; }
            QTabBar::tab:selected { color: #35155e; background: #cfb4ff; }
        """)
        self.vertical_action = ShapeButton(symbol="tabs", height=38, padding=9)
        self.vertical_action.setAccessibleName("Vertical tabs")
        self.vertical_action.setToolTip("Toggle vertical tabs")
        self.vertical_action.setCheckable(True)
        strip.addWidget(self.vertical_action)
        self.expand_tabs_button = ShapeButton("Expand", symbol="right", height=38, size=13)
        self.expand_tabs_button.clicked.connect(lambda: self._expand_vertical_tabs(not self._tabs_expanded))
        self.expand_tabs_button.hide()
        strip.addWidget(self.expand_tabs_button)
        strip.addWidget(self.tabbar)
        add = ShapeButton(symbol="new", height=38, padding=9)
        add.setAccessibleName("New tab")
        add.setToolTip("New tab (Ctrl+T)")
        add.clicked.connect(self.new_tab)
        strip.addWidget(add)
        strip.addStretch()
        self.audio_dialog = None
        self.btn_audio = ShapeButton(symbol="audio", height=38, padding=9)
        self.btn_audio.setAccessibleName("Embedded audio")
        self.btn_audio.setToolTip("Embedded audio (Ctrl+Shift+A)")
        self.btn_audio.clicked.connect(lambda: self.show_audio(self.pages.currentWidget()))
        strip.addWidget(self.btn_audio)
        self.btn_sign = ShapeButton("Sign", symbol="signature", height=38, padding=12)
        self.btn_sign.setAccessibleName("Digitally sign PDF")
        self.btn_sign.setToolTip("Digitally sign a copy (Ctrl+Shift+D)")
        self.btn_sign.clicked.connect(lambda: self.sign_document(self.pages.currentWidget()))
        strip.addWidget(self.btn_sign)
        self.btn_print = ShapeButton(symbol="print", height=38, padding=9)
        self.btn_print.setAccessibleName("Print")
        self.btn_print.setToolTip("Print the active PDF (Ctrl+P)")
        self.btn_print.clicked.connect(lambda: self.print_document(self.pages.currentWidget()))
        strip.addWidget(self.btn_print)
        self.btn_focus = ShapeButton(symbol="focus", height=38, padding=9)
        self.btn_focus.setAccessibleName("Focus mode")
        self.btn_focus.setToolTip("Focus mode (F11)")
        self.btn_focus.clicked.connect(self.toggle_focus_mode)
        strip.addWidget(self.btn_focus)
        self.btn_split = ShapeButton("Split view", symbol="compare", height=38)
        self.btn_split.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_split.setToolTip("Compare with the last viewed PDF or open a second file")
        self.btn_split.setCheckable(True)
        self.btn_split.clicked.connect(self.toggle_split)
        strip.addWidget(self.btn_split)
        self.settings_panel = None
        self.btn_settings = ShapeButton(symbol="settings", height=38, padding=10)
        self.btn_settings.setIconSize(QSize(22, 22))
        self.btn_settings.setCheckable(True)
        self.btn_settings.setFocusPolicy(Qt.TabFocus)
        self.btn_settings.setAccessibleName("Settings")
        self.btn_settings.setToolTip("Settings (Ctrl+,)")
        self.btn_settings.clicked.connect(self.toggle_settings)
        self._bind_action("Settings", "Ctrl+,", self.btn_settings.click)
        strip.addWidget(self.btn_settings)
        root.addWidget(self.tab_strip)
        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.vertical_tabs = QListWidget()
        self.vertical_tabs.setItemDelegate(VerticalTabDelegate(self.vertical_tabs))
        self.vertical_tabs.setAccessibleName("Vertical tabs")
        self._expand_vertical_tabs(False)
        self.vertical_tabs.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        style(self.vertical_tabs, """
            QListWidget { background: #1d1923; border: 0; padding: 6px; outline: 0; }
            QListWidget::item { border-radius: 14px; margin: 2px 0; }
            QListWidget::item:hover { background: #362e44; }
            QListWidget::item:selected { background: #cfb4ff; }
        """)
        self.vertical_tabs.currentRowChanged.connect(self.tabbar.setCurrentIndex)
        body.addWidget(self.vertical_tabs)
        self.tab_divider = QWidget()
        self.tab_divider.setFixedWidth(1)
        style(self.tab_divider, "background: #302a39;")
        body.addWidget(self.tab_divider)
        self.pages = Workspace()
        self.pages.currentChanged.connect(self._close_audio)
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

        self._bind_action("Focus mode", "F11", self.toggle_focus_mode).setAutoRepeat(False)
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
            ("Print", QKeySequence.StandardKey.Print, self.print_document),
            ("Digitally sign PDF", "Ctrl+Shift+D", self.sign_document),
            ("Embedded audio", "Ctrl+Shift+A", self.show_audio),
            ("Present", "F5", lambda page: page.present()),
            ("Organize pages", "Ctrl+Shift+O", self.organize),
            ("Pages", "F4", self._toggle_sidebar),
            ("Study", "F6", lambda page: self._toggle_sidebar(page, study=True)),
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

        self._update_appearance({"window"})
        theme.changed.connect(self._update_appearance)

    def set_window_transparency(self, percent):
        if self._opacity_layer is not None:
            self._opacity_layer.set_transparency(percent)
        else:
            self.setWindowOpacity(1.0 - percent / 100)

    def _update_appearance(self, changed):
        if "window" in changed:
            self.set_window_transparency(theme["window"])
        if changed & {"accent", "custom", "surfaces"}:
            QApplication.setWindowIcon(brand_icon())
        if changed & {"icons", "accent", "surfaces", "custom"}:
            self.vertical_tabs.viewport().update()
            for i in range(self.tabbar.count()):
                self._style_tab(i, i == self.tabbar.currentIndex())

    def toggle_settings(self):
        self._leave_focus_mode()
        if self.settings_panel is None:
            from rt_pdf.ui.preferences import SettingsPanel
            self.settings_panel = SettingsPanel(self)
        if self.settings_panel.isVisible():
            self.settings_panel.dismiss()
        else:
            self.settings_panel.open()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._opacity_layer is not None and not self._opacity_layer.isHidden():
            self._opacity_layer.setGeometry(self.rect())
        panel = getattr(self, "settings_panel", None)
        if panel is not None and panel.isVisible():
            panel.reposition()
        if self._focus_hint is not None and self._focus_hint.isVisible():
            self._position_focus_hint()

    def _position_focus_hint(self):
        hint = self._focus_hint
        hint.move((self.width() - hint.width()) // 2, self.height() - hint.height() - 24)

    def _update_status(self, message):
        self.statusBar().setVisible(bool(message) and not self._focus_pages)

    def toggle_focus_mode(self):
        if self._focus_pages:
            self._leave_focus_mode()
            return
        page = self.pages.currentWidget()
        if not isinstance(page, ViewerPage):
            return
        if self.settings_panel and self.settings_panel.isVisible():
            self.settings_panel.dismiss()
        self._window_before_focus = self.windowState()
        self._focus_pages = self.pages.pair or (page,)
        self.tab_strip.hide()
        self.vertical_tabs.hide()
        self.tab_divider.hide()
        self.statusBar().hide()
        for pane in self._focus_pages:
            pane.set_focus_mode(True)
        self.showFullScreen()
        page.viewer.setFocus()
        if self._focus_hint is None:
            self._focus_hint = ShapeButton("Exit focus   Esc", symbol="focus", height=38,
                                           parent=self.centralWidget())
            self._focus_hint.setFocusPolicy(Qt.NoFocus)
            self._focus_hint.clicked.connect(self._leave_focus_mode)
            self._hint_timer = QTimer(self, singleShot=True)
            self._hint_timer.timeout.connect(self._focus_hint.hide)
        self._focus_hint.adjustSize()
        self._position_focus_hint()
        self._focus_hint.show()
        self._focus_hint.raise_()
        self._hint_timer.start(1800)

    def _leave_focus_mode(self):
        if not self._focus_pages:
            return
        pages, self._focus_pages = self._focus_pages, ()
        self._hint_timer.stop()
        self._focus_hint.hide()
        self.setWindowState(self._window_before_focus)
        self.tab_strip.show()
        vertical = self.vertical_action.isChecked()
        self.vertical_tabs.setVisible(vertical)
        self.tab_divider.setVisible(vertical)
        self._update_status(self.statusBar().currentMessage())
        for pane in pages:
            pane.set_focus_mode(False)
        self.pages.currentWidget().viewer.setFocus()

    def _toggle_sidebar(self, page, study=False):
        if self._focus_pages:
            self._leave_focus_mode()
            button = page.sidebar.study_button if study else page.sidebar.pages_button
            button.setChecked(True)
            page.btn_sidebar.setChecked(True)
        elif study:
            page.toggle_study()
        else:
            page.btn_sidebar.click()

    def _bind_action(self, name, sequence, slot):
        action = QAction(name, self)
        action.setShortcut(QKeySequence(sequence))
        action.triggered.connect(slot)
        self.addAction(action)
        return action

    def _expand_vertical_tabs(self, expanded):
        self._tabs_expanded = expanded
        self.vertical_tabs.setFixedWidth(236 if expanded else 60)
        set_glyph(self.expand_tabs_button, "left" if expanded else "right")
        self.expand_tabs_button.setToolTip("Hide tab names" if expanded else "Show tab names and close buttons")
        self.expand_tabs_button.setText("Collapse" if expanded else "Expand")
        self.expand_tabs_button.setAccessibleName("Collapse vertical tabs" if expanded else "Expand vertical tabs")
        for index in range(self.vertical_tabs.count()):
            row = self.vertical_tabs.itemWidget(self.vertical_tabs.item(index))
            row.title_label.setVisible(expanded)
            row.close_button.setVisible(expanded)

    def _set_vertical_tabs(self, enabled):
        QSettings("rt-PDF", "rt-PDF").setValue("verticalTabs", enabled)
        self.tabbar.setVisible(not enabled)
        self.vertical_tabs.setVisible(enabled)
        self.tab_divider.setVisible(enabled)
        self.expand_tabs_button.setVisible(enabled)
        if not enabled:
            self._expand_vertical_tabs(False)
        if enabled:
            self.vertical_tabs.setCurrentRow(self.tabbar.currentIndex())

    def _close_button(self, widget, parent):
        button = QToolButton(parent)
        button.setIconSize(QSize(18, 18))
        button.setFixedSize(26, 26)
        button.setCursor(Qt.PointingHandCursor)
        # When a page is hidden, Qt can otherwise move focus to another tab's
        # close button. Keyboard users close the active tab with Ctrl+W.
        button.setFocusPolicy(Qt.NoFocus)
        button.setAccessibleName("Close tab")
        button.clicked.connect(lambda: self.close_tab(self.pages.indexOf(widget)))
        return button

    def _style_tab(self, index, selected):
        item = self.vertical_tabs.item(index)
        row = self.vertical_tabs.itemWidget(item)
        color = ON_PRIMARY if selected else MUTED
        self.tabbar.setTabIcon(index, icon(item.data(Qt.UserRole), color))
        style(row.title_label, f"color: {color}; font-size: 14px; font-weight: 500;")
        overlay = "0, 0, 0" if selected else "255, 255, 255"
        for button in (row.close_button, row.horizontal_close):
            button.setToolTip("Close tab (Ctrl+W)" if selected else "Close tab")
            set_glyph(button, "close", color)
            style(button, f"""
                QToolButton {{ background: transparent; border: 0; border-radius: 13px; }}
                QToolButton:hover {{ background: rgba({overlay}, 36); }}
                QToolButton:pressed {{ background: rgba({overlay}, 60); }}
            """)

    def _update_vertical_title(self, index):
        item = self.vertical_tabs.item(index)
        row = self.vertical_tabs.itemWidget(item)
        title = self.tabbar.tabText(index)
        item.setData(Qt.AccessibleTextRole, title)
        row.title_label.setText(title)
        row.title_label.setToolTip(self.tabbar.tabToolTip(index))
        row.setToolTip(self.tabbar.tabToolTip(index))

    @staticmethod
    def _tab_symbol(widget):
        if isinstance(widget, ToolPage):
            return widget.tool
        return "document" if isinstance(widget, ViewerPage) else "home"

    def _insert(self, widget, title, idx=None):
        if idx is None:
            idx = self.tabbar.count()
        self.pages.insertWidget(idx, widget)
        symbol = self._tab_symbol(widget)
        self.tabbar.insertTab(idx, icon(symbol), title)
        self.tabbar.setTabToolTip(idx, title)
        # Qt anchors a tab button at the outer edge, ignoring the tab's CSS
        # padding and margin. Reserve space for the inset and inter-tab gap.
        slot = QWidget()
        close = self._close_button(widget, slot)
        slot.setFixedSize(close.width() + 10, close.height())
        self.tabbar.setTabButton(idx, QTabBar.ButtonPosition.RightSide, slot)
        item = QListWidgetItem()
        item.setData(Qt.UserRole, symbol)
        item.setSizeHint(QSize(0, 48))
        self.vertical_tabs.insertItem(idx, item)
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(38, 0, 8, 0)
        layout.setSpacing(6)
        row.title_label = FilenameLabel()
        row.title_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout.addWidget(row.title_label, 1)
        row.horizontal_close = close
        row.close_button = self._close_button(widget, row)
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
        if self._focus_pages and self.pages.widget(index) not in self._focus_pages:
            self._leave_focus_mode()
        if self.settings_panel and self.settings_panel.isVisible():
            self.settings_panel.dismiss()
        previous = self.pages.currentWidget()
        if previous and previous is not self.pages.widget(index):
            self._style_tab(self.pages.indexOf(previous), False)
        self.pages.setCurrentIndex(index)
        if self.vertical_tabs.item(index):
            self.vertical_tabs.setCurrentRow(index)
            self._style_tab(index, True)
        widget = self.pages.currentWidget()
        self.setWindowTitle(f"{self.tabbar.tabText(index)} · rt-PDF")
        self.btn_audio.setVisible(isinstance(widget, ViewerPage) and bool(widget.viewer.ann_manager.recordings))
        self.btn_sign.setVisible(isinstance(widget, ViewerPage))
        self.btn_print.setVisible(isinstance(widget, ViewerPage))
        self.btn_focus.setVisible(isinstance(widget, ViewerPage))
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
            if remember:
                remember_page(widget.viewer.current_pdf_path, widget.viewer.current_page)
            if widget in self._focus_pages:
                self._leave_focus_mode()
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
        page.viewer.audioRequested.connect(lambda index: self.show_audio(page, index))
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
        index = last_page(path, page.viewer.doc.pageCount())
        if index:
            page.viewer.scroll_to_page(index, animate=False)
        self._document_title(page, False)
        self._remember_files([path])
        return page

    def _document_title(self, page, dirty):
        idx = self.pages.indexOf(page)
        if idx < 0:
            return
        page.setProperty("dirty", dirty)
        name = os.path.basename(page.viewer.current_pdf_path)
        title = f"• {name}" if dirty else name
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

    def _close_audio(self):
        if self.audio_dialog:
            self.audio_dialog.close()

    def show_audio(self, page, index=None):
        if not page.viewer.ann_manager.recordings:
            self.statusBar().showMessage("No supported embedded audio in this PDF", 3000)
            return
        if self.audio_dialog is None:
            from rt_pdf.reader.audio import AudioDialog
            self.audio_dialog = AudioDialog(page.viewer)
            self.audio_dialog.finished.connect(lambda: setattr(self, "audio_dialog", None))
        dialog = self.audio_dialog
        dialog.show()
        dialog.raise_()
        if index is not None:
            dialog.track.setCurrentIndex(index)
            dialog.toggle()

    def sign_document(self, page):
        page.viewer.stop_scrolling()
        page.viewer.inline_editor.commit()
        try:
            from rt_pdf.editing.signing import SignDialog
            dialog = SignDialog(page.viewer, page.draft.source)
        except Exception as error:
            QMessageBox.warning(self, "Sign PDF", f"Could not prepare this PDF for signing.\n\n{error}")
            return
        if dialog.exec():
            result = self.open_document(str(dialog.output))
            if result and dialog.preview.isEnabled():
                result.viewer.scroll_to_page(dialog.page, animate=False)
        dialog.deleteLater()

    def print_document(self, page):
        try:
            from rt_pdf.printing.dialog import print_pdf
            message = print_pdf(page.viewer, self)
        except Exception as error:
            QMessageBox.warning(self, "Print PDF", f"Could not print this PDF.\n\n{error}")
            return
        if message:
            self.statusBar().showMessage(message, 3500)

    def save_document(self, page, save_as=False):
        path = page.viewer.current_pdf_path
        page.viewer.inline_editor.commit()
        signed = page.viewer.ann_manager.has_signatures
        if signed and not save_as:
            if not page.property("dirty"):
                self.statusBar().showMessage("Signed PDF unchanged", 2500)
                return
            save_as = True
        if signed and page.property("dirty"):
            if QMessageBox.warning(
                self, "Signed PDF", "Saving edits will invalidate signatures in the edited copy. "
                "The original will be preserved. Save a separate copy?",
                QMessageBox.Save | QMessageBox.Cancel, QMessageBox.Cancel
            ) != QMessageBox.Save:
                return
        if save_as:
            default = os.path.splitext(path)[0] + "_copy.pdf" if signed else path
            path, _ = QFileDialog.getSaveFileName(self, "Save PDF as", default, "PDF files (*.pdf)")
            if not path:
                return
            if not path.lower().endswith(".pdf"):
                path += ".pdf"
        original = page.viewer.current_pdf_path
        if page.viewer.save_document(path):
            if path != original:
                remember_page(original, page.viewer.current_page)
            page.sidebar.load_document(page.viewer.doc)
            self._document_title(page, False)
            self._remember_files([path])
            self.statusBar().showMessage("Saved " + os.path.basename(path), 2500)
        else:
            QMessageBox.warning(self, "Save PDF", "Could not save this document.")

    def keyPressEvent(self, event):
        if self._focus_pages:
            if event.key() == Qt.Key_Escape:
                self._leave_focus_mode()
                event.accept()
                return
            return super().keyPressEvent(event)
        if self.settings_panel and self.settings_panel.isVisible():
            return super().keyPressEvent(event)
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
        if event.isAccepted() and theme["resume"]:
            # When a PDF is open twice, the most recently focused tab wins.
            for page in reversed(self.recent_views):
                remember_page(page.viewer.current_pdf_path, page.viewer.current_page)
            QSettings("rt-PDF", "rt-PDF").sync()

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
    # Keep Save As and color selection consistent with the embedded Qt dialogs.
    QApplication.setAttribute(Qt.AA_DontUseNativeDialogs)
    app = QApplication(sys.argv)
    app.setApplicationName("rt-PDF")
    app.setDesktopFileName("rt-pdf")
    setup(app)
    app.setWindowIcon(brand_icon())

    cli_path = sys.argv[1] if len(sys.argv) > 1 and os.path.isfile(sys.argv[1]) else None
    window = PDFReader(start_home=not cli_path)
    window.show()
    restore(window)

    if cli_path and not any(p.viewer.current_pdf_path == os.path.abspath(cli_path) for p in window.recent_views):
        window.open_pdf_in_current_tab(os.path.abspath(cli_path))
    if not window.pages.count():
        window.new_tab()

    sys.exit(app.exec())
