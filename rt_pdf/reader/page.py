"""One reader tab with its page view, sidebar and editing controls."""
from PySide6.QtCore import QEvent, QPoint, QSettings, QSize, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QSplitter, QVBoxLayout, QWidget

from rt_pdf.editing.annotations import ToolType
from rt_pdf.reader.controls import DrawboardToolRail, RadialToolbar, ToolPopover
from rt_pdf.reader.presentation import Presentation
from rt_pdf.reader.sidebar import ThumbnailSidebar
from rt_pdf.reader.viewer import SmoothPdfViewer
from rt_pdf.ui.appearance import style, theme
from rt_pdf.ui.icons import set_glyph
from rt_pdf.ui.material import HIGH, LOW, OUTLINE, PRIMARY, TEXT, ShapeButton
from rt_pdf.ui.widgets import FilenameLabel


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
        self.header.setFixedHeight(58)
        # A labelled toolbar must be allowed to shrink into its icon-only layout.
        self.header.setMinimumWidth(352)
        self.header.setAttribute(Qt.WA_StyledBackground)
        style(self.header, f"""
            QWidget#Header {{ background: {LOW}; }}
            QWidget#Header[activePane="true"] {{ border-bottom: 2px solid {PRIMARY}; }}
            QLabel#HeaderTitle {{ color: {TEXT}; font-size: 15px; font-weight: 500; padding: 0 6px; }}
            QPushButton#HeaderBtn {{ background: transparent; color: {PRIMARY}; font-size: 14px;
                font-weight: 500; padding: 0 12px; border: none; border-radius: 18px; }}
            QPushButton#HeaderBtn:hover, QPushButton#HeaderBtn:focus {{ background: {HIGH}; }}
            QPushButton#HeaderBtn:pressed {{ background: #4a3966; border-radius: 10px; }}
        """)

        h_layout = QHBoxLayout(self.header)
        h_layout.setContentsMargins(12, 0, 14, 0)
        h_layout.setSpacing(6)

        self.btn_sidebar = ShapeButton(symbol="sidebar", height=40, padding=10)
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
            h_layout.addSpacing(8)

        self.view_buttons = []
        self._header_mode = None

        def view_button(symbol, label, tip, toggle=True):
            edge = {"find": "first", "present": "last", "radial": "first", "smooth": "last"}
            button = ShapeButton(symbol=symbol, edge=edge.get(symbol, "middle"), padding=10)
            button.full_label = label
            button.setAccessibleName(tip)
            button.setToolTip(tip)
            button.setCheckable(toggle)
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

        self.btn_header_save = ShapeButton("Save", filled=True, height=40, padding=20)
        self.btn_header_save.setAccessibleName("Save")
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
        style(self.viewer_splitter, f"""
            QSplitter::handle {{ background-color: {OUTLINE}; width: 1px; }}
            QSplitter::handle:hover {{ background-color: {PRIMARY}; }}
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
        theme.changed.connect(self.refresh_layout)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.adjust_header(self.width())

    def refresh_layout(self, changed):
        if "labels" in changed:
            self._header_mode = None
            self.adjust_header(self.width())
        if "presets" in changed:
            for button in self.tool_rail.presets:
                button.setVisible(theme["presets"])
        if "controls" in changed:
            self.viewer._position_hud()
        if changed & {"canvas", "accent", "surfaces", "custom"}:
            self.viewer.viewport().update()
            self.sidebar.list_widget.viewport().update()
            self.radial.update()

    def adjust_header(self, width):
        compact, narrow = width < 770, width < 580
        mode = (compact, narrow, width >= 880, width >= 1210)
        if self._header_mode == mode:
            return
        self._header_mode = mode
        self.header.layout().setSpacing(0 if narrow else 2)
        margin = 4 if narrow else 12
        self.header.layout().setContentsMargins(margin, 0, margin, 0)
        self.btn_sidebar.setFixedSize(QSize(30, 34) if narrow else QSize(40, 40))
        self.btn_sidebar.padding = 5 if narrow else 10
        for button, label, symbol in ((self.btn_open, "Open", "open"), (self.btn_save_as, "Save As", "save_as")):
            button.setAccessibleName(label)
            button.setToolTip(label)
            button.setText("" if compact else label)
            set_glyph(button, symbol if compact else None)
            style(button, "padding: 0;" if compact else "")
            button.setFixedHeight(36)
            button.setFixedWidth((30 if narrow else 38) if compact else button.sizeHint().width())
        self.btn_header_save.setFixedHeight(34 if narrow else 40)
        self.btn_header_save.padding = 10 if narrow else 20
        self.btn_header_save.updateGeometry()
        for button in self.view_buttons:
            button.setFixedHeight(34 if narrow else 40)
            button.padding = 5 if narrow else 10
            show_label = theme["labels"] and (width >= 1210 or (width >= 880 and button is self.btn_present))
            button.setText(button.full_label if show_label else "")
            button.updateGeometry()

    def set_focus_mode(self, enabled):
        viewer = self.viewer
        if enabled:
            self._tool_before_focus = viewer.current_tool
            self.tool_popover.hide()
            self._anchor = None
            if self.find_bar.isVisible():
                self.find_bar.dismiss()
            self._on_tool_selected(ToolType.HAND)
        else:
            # Restoring the highlighter must not mark a selection made while reading.
            viewer.clear_selection()
            self._on_tool_selected(self._tool_before_focus)
        viewer.set_focus_mode(enabled)
        self.header.setVisible(not enabled)
        self.sidebar.setVisible(not enabled and self.btn_sidebar.isChecked())
        self.tool_rail.setVisible(not enabled and not self.btn_radial.isChecked())
        self.radial.setVisible(not enabled and self.btn_radial.isChecked())
        if not enabled:
            self._place_sidebar()
            self._position_tools()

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
        if self.viewer.focus_mode:
            return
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
