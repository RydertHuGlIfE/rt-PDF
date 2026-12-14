import math

from PySide6.QtCore import Qt, QEvent, QPoint, QPointF, QRectF, QSize, Signal, QSettings, QModelIndex, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QRegion
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QColorDialog, QFrame, QGridLayout, QGraphicsDropShadowEffect,
    QDialog, QListWidget, QListWidgetItem, QHBoxLayout, QLabel, QPushButton, QSlider, QSpinBox, QVBoxLayout
)

from annotation import ToolType
from ui_icons import icon


def darken_page(painter, rect):
    """Invert paper and ink, then soften the contrast for dark reading."""
    painter.save()
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_Difference)
    painter.fillRect(rect, Qt.GlobalColor.white)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
    painter.fillRect(rect, QColor(140, 153, 176, 42))
    painter.restore()


def draw_vector_icon(kind: str, color: str = "#e5e5ea", size: int = 20) -> QIcon:
    """Crisp programmatic HiDPI vector icons without external asset dependencies."""
    if kind == "hand":
        return icon("pointer", color)
    dpr = 2
    pm = QPixmap(size * dpr, size * dpr)
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)

    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    pen = QPen(
        QColor(color), 1.7, Qt.PenStyle.SolidLine,
        Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin,
    )
    p.setPen(pen)

    if kind == "text_edit":
        p.drawLine(QPointF(5.5, 5.5), QPointF(14.5, 5.5))
        p.drawLine(QPointF(10, 5.5), QPointF(10, 15))
        p.drawLine(QPointF(7.5, 15), QPointF(12.5, 15))
        p.drawRoundedRect(QRectF(2.5, 2.5, 15, 15), 2, 2)
    elif kind == "text_add":
        p.drawLine(QPointF(3.5, 6), QPointF(11.5, 6))
        p.drawLine(QPointF(7.5, 6), QPointF(7.5, 15.5))
        p.drawLine(QPointF(14.5, 11), QPointF(14.5, 17))
        p.drawLine(QPointF(11.5, 14), QPointF(17.5, 14))
    elif kind == "pen":
        path = QPainterPath()
        path.moveTo(4, 16)
        path.lineTo(5.8, 11.2)
        path.lineTo(14.2, 2.8)
        path.lineTo(17.2, 5.8)
        path.lineTo(8.8, 14.2)
        path.closeSubpath()
        p.drawPath(path)
    elif kind == "highlighter":
        p.drawRect(QRectF(4, 14.5, 12, 2.8))
        p.drawLine(QPointF(7, 14.5), QPointF(13, 4))
        p.drawLine(QPointF(13, 4), QPointF(16.2, 6))
        p.drawLine(QPointF(16.2, 6), QPointF(10.2, 14.5))
    elif kind == "eraser":
        # Angled pink/rubber-style eraser block with sleeve divider & ground line
        sleeve = QPainterPath()
        sleeve.moveTo(7.4, 8.7)
        sleeve.lineTo(11.2, 4.3)
        sleeve.lineTo(17.0, 9.3)
        sleeve.lineTo(13.2, 13.7)
        sleeve.closeSubpath()
        c_fill = QColor(color)
        c_fill.setAlpha(65)
        p.fillPath(sleeve, c_fill)

        body = QPainterPath()
        body.moveTo(3.5, 13.2)
        body.lineTo(11.2, 4.3)
        body.lineTo(17.0, 9.3)
        body.lineTo(9.9, 17.3)
        body.lineTo(5.3, 17.3)
        body.lineTo(3.3, 15.4)
        body.closeSubpath()
        p.drawPath(body)
        p.drawLine(QPointF(7.4, 8.7), QPointF(13.2, 13.7))
        p.drawLine(QPointF(10.6, 17.3), QPointF(17.5, 17.3))
    elif kind == "rect":
        p.drawRoundedRect(QRectF(3.5, 4.5, 13, 11), 1.5, 1.5)
    elif kind == "undo":
        p.drawArc(QRectF(5, 6, 11, 10), 0, 180 * 16)
        p.drawLine(QPointF(5, 11), QPointF(2.5, 8.5))
        p.drawLine(QPointF(5, 11), QPointF(7.5, 8.5))
    elif kind == "redo":
        p.drawArc(QRectF(4, 6, 11, 10), 0, 180 * 16)
        p.drawLine(QPointF(15, 11), QPointF(12.5, 8.5))
        p.drawLine(QPointF(15, 11), QPointF(17.5, 8.5))

    p.end()
    return QIcon(pm)


class MarkupPalette(QFrame):
    toolSelected = Signal(object)
    popoverRequested = Signal(object)

    def build_buttons(self, size):
        self.group = QButtonGroup(self)
        self.buttons = {}
        tools = (
            (ToolType.HAND, "hand", "Select text or pan blank space (Esc) · Middle-drag to pan"),
            (ToolType.TEXT_EDIT, "text_edit", "Edit PDF Text (T)"),
            (ToolType.TEXT_ADD, "text_add", "Add Text"),
            (ToolType.PEN, "pen", "Pen (P)"),
            (ToolType.HIGHLIGHTER, "highlighter", "Highlighter (H) · Drag on text to snap · Shift for freehand"),
            (ToolType.ERASER, "eraser", "Eraser (E)"),
            (ToolType.RECTANGLE, "rect", "Rectangle (R)"),
        )

        for t, icon_name, tip in tools:
            btn = QPushButton(self)
            btn.setObjectName("RailBtn")
            btn.setCheckable(True)
            btn.setFixedSize(size, size)
            color = {ToolType.PEN: "#ff9d93", ToolType.HIGHLIGHTER: "#ffdb6e",
                     ToolType.ERASER: "#efb8df"}.get(t, "#e6edf8")
            btn.setIcon(draw_vector_icon(icon_name, color))
            btn.setAccessibleName("Select and pan" if t == ToolType.HAND else tip.split(" (")[0])
            btn.setIconSize(QSize(20, 20))
            btn.setToolTip(tip)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _, tool=t: self._on_btn_clicked(tool))
            self.group.addButton(btn)
            self.buttons[t] = btn

        self.set_tool_checked(ToolType.HAND)

    def _on_btn_clicked(self, tool):
        if tool == self._last_tool and tool in (ToolType.PEN, ToolType.HIGHLIGHTER, ToolType.RECTANGLE):
            self.popoverRequested.emit(self.buttons[tool])
        self.toolSelected.emit(tool)

    def set_tool_checked(self, tool):
        self.buttons[tool].setChecked(True)
        self._last_tool = tool
        self.update()


class RadialToolbar(MarkupPalette):
    dragged = Signal(QPoint)
    customizeRequested = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setFixedSize(168, 168)
        self.setMask(QRegion(self.rect(), QRegion.Ellipse))
        self.setStyleSheet("QPushButton { background: transparent; border: none; }")
        self.build_buttons(34)
        self.btn_props = QPushButton(icon("sliders", "#eaf2ff"), "", self)
        self.btn_props.setIconSize(QSize(22, 22))
        self.btn_props.setFixedSize(52, 52)
        self.btn_props.setMask(QRegion(self.btn_props.rect(), QRegion.Ellipse))
        self.btn_props.move(58, 58)
        self.btn_props.setToolTip("Settings (A) · Drag to move · Right-click to customize")
        self.btn_props.setAccessibleName("Stroke settings and palette drag handle")
        self.btn_props.setCursor(Qt.OpenHandCursor)
        self.btn_props.clicked.connect(lambda: self.popoverRequested.emit(self.btn_props))
        self.btn_props.setContextMenuPolicy(Qt.CustomContextMenu)
        self.btn_props.customContextMenuRequested.connect(lambda: self.customizeRequested.emit())
        self._press = None
        self._dragging = False
        self.sectors = {}
        self.btn_props.installEventFilter(self)
        self.installEventFilter(self)
        for button in self.buttons.values():
            button.installEventFilter(self)
        self.load_tools()

    def load_tools(self):
        saved = QSettings("rt-PDF", "rt-PDF").value("radialTools", [], type=list)
        known = {tool.value: tool for tool in self.buttons}
        tools = list(dict.fromkeys(known[key] for key in saved if key in known))
        self.arrange(tools if len(tools) >= 3 else list(self.buttons))

    def arrange(self, tools):
        self.sectors.clear()
        step = 360 / len(tools)
        for tool, btn in self.buttons.items():
            btn.setVisible(tool in tools)
        for i, tool in enumerate(tools):
            # Give each button the same hit area as its painted sector.
            start = 90 - step * (i + 0.5)
            sector = QPainterPath()
            outer = QRectF(5, 5, 158, 158)
            inner = QRectF(54, 54, 60, 60)
            sector.arcMoveTo(outer, start)
            sector.arcTo(outer, start, step)
            sector.arcTo(inner, start + step, -step)
            sector.closeSubpath()
            self.sectors[tool] = sector
            btn = self.buttons[tool]
            bounds = sector.boundingRect().toAlignedRect()
            btn.setFixedSize(bounds.size())
            btn.move(bounds.topLeft())
            btn.setMask(QRegion(sector.toFillPolygon().toPolygon()).translated(-bounds.topLeft()))
            # The center of the bounding rectangle is offset on diagonal sectors.
            angle = math.radians(i * step)
            center = QPoint(round(84 + 55 * math.sin(angle)), round(84 - 55 * math.cos(angle)))
            icon_center = center - bounds.topLeft()
            btn.setIconSize(QSize(21, 21))
            btn.setStyleSheet(f"padding-left: {max(0, 2 * icon_center.x() - bounds.width())}px;"
                              f"padding-right: {max(0, bounds.width() - 2 * icon_center.x())}px;"
                              f"padding-top: {max(0, 2 * icon_center.y() - bounds.height())}px;"
                              f"padding-bottom: {max(0, bounds.height() - 2 * icon_center.y())}px;")
        self.update()

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor("#536076"), 1))
            p.setBrush(QColor("#10141c"))
            p.drawEllipse(QRectF(1, 1, 166, 166))
            for tool, sector in self.sectors.items():
                button = self.buttons[tool]
                active = button.isChecked()
                tone = QColor("#2b65cd" if active else "#222936")
                if button.underMouse() or button.hasFocus():
                    tone = tone.lighter(133)
                p.setBrush(tone)
                p.setPen(QPen(QColor("#11161e"), 2))
                p.drawPath(sector)
                if active:
                    p.setPen(QPen(QColor("#93caff"), 3.0, Qt.SolidLine, Qt.RoundCap))
                    step = 360 / len(self.sectors)
                    angle = 90 - list(self.sectors).index(tool) * step
                    p.drawArc(QRectF(5, 5, 158, 158), round((angle - step * .34) * 16), round(step * .68 * 16))
            p.setBrush(QColor("#39485c" if self.btn_props.underMouse() else "#283343"))
            p.setPen(QPen(QColor("#465773"), 1))
            p.drawEllipse(QRectF(59, 59, 50, 50))

    def customize(self):
        editor = WheelEditor(self)
        if editor.exec():
            tools = editor.selected()
            QSettings("rt-PDF", "rt-PDF").setValue("radialTools", [tool.value for tool in tools])
            for wheel in self.window().findChildren(RadialToolbar):
                wheel.arrange(tools)
        editor.deleteLater()

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind in (QEvent.Enter, QEvent.Leave, QEvent.FocusIn, QEvent.FocusOut):
            self.update()
        if watched not in (self.btn_props, self):
            return super().eventFilter(watched, event)
        if kind == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            self._press = event.globalPosition().toPoint()
            self._origin = self.pos()
            self._dragging = False
        elif kind == QEvent.MouseMove and self._press is not None:
            delta = event.globalPosition().toPoint() - self._press
            if self._dragging or delta.manhattanLength() >= QApplication.startDragDistance():
                self._dragging = True
                self.btn_props.setDown(False)
                self.dragged.emit(self._origin + delta)
                return True
        elif kind == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
            self._press = None
            if self._dragging:
                self._dragging = False
                return True
        return super().eventFilter(watched, event)


class ReorderList(QListWidget):
    """Reorder items in a single list, with a live preview at the drop position."""

    def __init__(self):
        super().__init__()
        self._press = None
        self._dragging = False
        self._scroll = QTimer(self)
        self._scroll.setInterval(30)
        self._scroll.timeout.connect(self._scroll_drag)
        self.setVerticalScrollMode(QListWidget.ScrollPerPixel)

    def move_to(self, dest):
        source = self.currentRow()
        if 0 <= dest < self.count() and source >= 0 and dest != source:
            parent = QModelIndex()
            self.model().moveRow(parent, source, parent, dest + int(dest > source))
            self.setCurrentRow(dest)

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        pos = event.position().toPoint()
        if event.button() == Qt.LeftButton and self.itemAt(pos):
            self._press = pos
            self._original = self.currentRow()

    def mouseMoveEvent(self, event):
        if self._press is None or not event.buttons() & Qt.LeftButton:
            return super().mouseMoveEvent(event)
        self._pos = event.position().toPoint()
        if not self._dragging:
            if (self._pos - self._press).manhattanLength() < QApplication.startDragDistance():
                return
            self._dragging = True
            self.viewport().setCursor(Qt.ClosedHandCursor)
        self.move_to(self.indexAt(self._pos).row())
        if self._pos.y() < 22 or self._pos.y() > self.viewport().height() - 22:
            self._scroll.start()
        else:
            self._scroll.stop()

    def _scroll_drag(self):
        bar = self.verticalScrollBar()
        bar.setValue(bar.value() + (-14 if self._pos.y() < 22 else 14))
        self.move_to(self.indexAt(self._pos).row())

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._press = None
            self._scroll.stop()
            if self._dragging:
                self._dragging = False
                self.viewport().unsetCursor()
                if not self.viewport().rect().contains(event.position().toPoint()):
                    self.move_to(self._original)
                self.setState(QListWidget.State.NoState)
                return
        super().mouseReleaseEvent(event)


class WheelEditor(QDialog):
    def __init__(self, wheel):
        super().__init__(wheel)
        self.setWindowTitle("Customize radial toolbar")
        self.setStyleSheet("""
            QDialog { background: #15181f; }
            QLabel { color: #bdc8d9; }
            QListWidget { background: #1c222c; color: #e9eff9; border: 1px solid #303744;
                          border-radius: 7px; outline: none; padding: 4px; }
            QListWidget::item { padding: 6px; border-radius: 4px; }
            QListWidget::item:selected { background: #314162; }
            QPushButton#Action { background: #2a3240; color: white; border-radius: 6px;
                                 border: 0; padding: 8px 14px; }
            QPushButton#Action:hover { background: #364456; }
            QPushButton#Action:default { background: #296bdd; }
            QPushButton#Action:disabled { color: #8491a7; background: #282e39; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 18)
        layout.setSpacing(16)
        layout.addWidget(QLabel("Drag tools into clockwise order. Keep at least three checked."))
        row = QHBoxLayout()
        row.setSpacing(24)
        layout.addLayout(row)
        self.tools = ReorderList()
        self.tools.setMinimumSize(210, 286)
        row.addWidget(self.tools)
        self.preview = RadialToolbar(self)
        self.preview.setAttribute(Qt.WA_TransparentForMouseEvents)
        for btn in self.preview.findChildren(QPushButton):
            btn.setFocusPolicy(Qt.NoFocus)
        row.addWidget(self.preview)
        footer = QHBoxLayout()
        layout.addLayout(footer)
        reset = QPushButton("Reset")
        cancel = QPushButton("Cancel")
        self.apply = QPushButton("Apply")
        for btn in (reset, cancel, self.apply):
            btn.setObjectName("Action")
            btn.setCursor(Qt.PointingHandCursor)
            footer.addWidget(btn)
            if btn is reset:
                footer.addStretch()
        self.apply.setDefault(True)
        reset.clicked.connect(lambda: self.populate(list(wheel.buttons)))
        cancel.clicked.connect(self.reject)
        self.apply.clicked.connect(self.accept)
        self.populate(list(wheel.sectors))
        self.tools.itemChanged.connect(self.refresh)
        self.tools.model().rowsMoved.connect(self.refresh)

    def populate(self, enabled):
        self.tools.clear()
        for tool in enabled + [t for t in self.preview.buttons if t not in enabled]:
            btn = self.preview.buttons[tool]
            item = QListWidgetItem(btn.icon(), btn.accessibleName())
            item.setData(Qt.UserRole, tool.value)
            item.setCheckState(Qt.Checked if tool in enabled else Qt.Unchecked)
            self.tools.addItem(item)
        self.refresh()

    def selected(self):
        items = (self.tools.item(i) for i in range(self.tools.count()))
        return [ToolType(item.data(Qt.UserRole)) for item in items if item.checkState() == Qt.Checked]

    def refresh(self):
        tools = self.selected()
        self.apply.setEnabled(len(tools) >= 3)
        if self.apply.isEnabled():
            self.preview.arrange(tools)
            self.preview.set_tool_checked(tools[0])



class DrawboardToolRail(MarkupPalette):
    """Slim 54px vertical Drawboard-style tool rail docked on the right."""
    presetSelected = Signal(object, QColor, float, float)
    undoRequested = Signal()
    redoRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(54)
        self.setStyleSheet("""
            DrawboardToolRail {
                background-color: #151519;
                border-left: 1px solid #2a2a30;
            }
            QPushButton#RailBtn {
                background: transparent;
                border: 1px solid transparent;
                border-radius: 10px;
            }
            QPushButton#RailBtn:hover {
                background-color: #23232a;
                border: 1px solid #32323b;
            }
            QPushButton#RailBtn:checked {
                background-color: #2563eb;
                border: 1px solid #3b82f6;
            }
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 12, 8, 12)
        layout.setSpacing(6)

        self.build_buttons(38)
        for button in self.buttons.values():
            layout.addWidget(button)

        sep = QFrame(self)
        sep.setFrameShape(QFrame.Shape.HLine)
        sep.setStyleSheet("color: #2a2a30; margin: 4px 2px;")
        layout.addWidget(sep)

        presets = [
            ("#ef4444", 2.5, 1.0, ToolType.PEN, "Red Fine Pen"),
            ("#3b82f6", 3.5, 1.0, ToolType.PEN, "Blue Pen"),
            ("#eab308", 14.0, 0.5, ToolType.HIGHLIGHTER, "Yellow Highlighter"),
        ]
        for hex_c, width, op, tool, tip in presets:
            dot = QPushButton(self)
            dot.setFixedSize(24, 24)
            dot.setToolTip(tip)
            dot.setCursor(Qt.CursorShape.PointingHandCursor)
            dot.setStyleSheet(f"""
                QPushButton {{
                    background-color: {hex_c};
                    border: 2px solid #2e2e36;
                    border-radius: 12px;
                }}
                QPushButton:hover {{ border: 2px solid #ffffff; }}
            """)
            dot.clicked.connect(
                lambda _, tl=tool, c=QColor(hex_c), w=width, o=op: self._apply_preset(tl, c, w, o)
            )
            layout.addWidget(dot, 0, Qt.AlignmentFlag.AlignHCenter)

        self.btn_props = QPushButton("•••", self)
        self.btn_props.setObjectName("RailBtn")
        self.btn_props.setFixedSize(38, 30)
        self.btn_props.setToolTip("Stroke Width, Opacity & Colors (A)")
        self.btn_props.setStyleSheet("QPushButton#RailBtn { color: #a1a1aa; font-weight: 800; }")
        self.btn_props.clicked.connect(lambda: self.popoverRequested.emit(self.btn_props))
        layout.addWidget(self.btn_props)

        layout.addStretch()

        for kind, sig, tip in [
            ("undo", self.undoRequested, "Undo (Ctrl+Z)"),
            ("redo", self.redoRequested, "Redo (Ctrl+Y)"),
        ]:
            b = QPushButton(self)
            b.setObjectName("RailBtn")
            b.setFixedSize(38, 34)
            b.setIcon(draw_vector_icon(kind))
            b.setIconSize(QSize(18, 18))
            b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(sig.emit)
            layout.addWidget(b)

    def _apply_preset(self, tool: ToolType, color: QColor, width: float, opacity: float):
        self.buttons[tool].setChecked(True)
        self._last_tool = tool
        self.presetSelected.emit(tool, color, width, opacity)

class ToolPopover(QFrame):
    """Floating Drawboard-style properties card with 4x2 color grid."""
    colorChanged = Signal(QColor)
    widthChanged = Signal(float)
    opacityChanged = Signal(float)

    PALETTE = [
        "#ef4444", "#f97316", "#eab308", "#22c55e",
        "#06b6d4", "#3b82f6", "#a855f7", "#111827",
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(220)
        self.current_color = QColor("#ef4444")

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(28)
        shadow.setColor(QColor(0, 0, 0, 145))
        shadow.setOffset(0, 8)
        self.setGraphicsEffect(shadow)

        self.setStyleSheet("""
            ToolPopover {
                background-color: #1c1c22;
                border: 1px solid #32323b;
                border-radius: 14px;
            }
            QLabel { color: #a1a1aa; font-size: 11px; font-weight: 700; background: transparent; }
            QSlider::groove:horizontal { background: #2d2d35; height: 4px; border-radius: 2px; }
            QSlider::handle:horizontal {
                background: #ffffff; width: 14px; height: 14px;
                margin: -5px 0; border-radius: 7px; border: 2px solid #3b82f6;
            }
        """)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Thickness"))
        self.lbl_w = QLabel("3 pt")
        self.lbl_w.setStyleSheet("color: #f3f4f6;")
        row1.addStretch()
        row1.addWidget(self.lbl_w)
        lay.addLayout(row1)

        self.slider_w = QSlider(Qt.Orientation.Horizontal)
        self.slider_w.setRange(1, 24)
        self.slider_w.setValue(3)
        self.slider_w.valueChanged.connect(self._on_w)
        lay.addWidget(self.slider_w)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Opacity"))
        self.lbl_op = QLabel("100%")
        self.lbl_op.setStyleSheet("color: #f3f4f6;")
        row2.addStretch()
        row2.addWidget(self.lbl_op)
        lay.addLayout(row2)

        self.slider_op = QSlider(Qt.Orientation.Horizontal)
        self.slider_op.setRange(10, 100)
        self.slider_op.setValue(100)
        self.slider_op.valueChanged.connect(self._on_op)
        lay.addWidget(self.slider_op)

        lay.addWidget(QLabel("Color"))
        grid = QGridLayout()
        grid.setSpacing(8)
        self.swatches = []
        for idx, hex_c in enumerate(self.PALETTE):
            b = QPushButton()
            b.setFixedSize(28, 28)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _, c=QColor(hex_c): self.set_color(c))
            grid.addWidget(b, idx // 4, idx % 4)
            self.swatches.append((b, hex_c))
        lay.addLayout(grid)

        custom = QPushButton("Custom Color...")
        custom.setCursor(Qt.CursorShape.PointingHandCursor)
        custom.setStyleSheet("""
            QPushButton {
                background-color: #26262e; color: #e4e4e7; border: 1px solid #383842;
                border-radius: 8px; padding: 6px; font-size: 12px; font-weight: 600;
            }
            QPushButton:hover { border-color: #3b82f6; }
        """)
        custom.clicked.connect(self._pick_custom)
        lay.addWidget(custom)
        self.customize = QPushButton(icon("radial"), " Customize wheel…")
        self.customize.setCursor(Qt.PointingHandCursor)
        self.customize.setStyleSheet(custom.styleSheet())
        lay.addWidget(self.customize)

        self._refresh_swatches()
        self.adjustSize()
        self.hide()

    def _on_w(self, v):
        self.lbl_w.setText(f"{v} pt")
        self.widthChanged.emit(float(v))

    def _on_op(self, v):
        self.lbl_op.setText(f"{v}%")
        self.opacityChanged.emit(v / 100.0)

    def set_color(self, c: QColor):
        self.current_color = c
        self._refresh_swatches()
        self.colorChanged.emit(c)

    def sync_values(self, color: QColor, width: float, opacity: float):
        self.current_color = color
        self.slider_w.blockSignals(True)
        self.slider_w.setValue(max(1, min(24, round(width))))
        self.lbl_w.setText(f"{round(width)} pt")
        self.slider_w.blockSignals(False)

        self.slider_op.blockSignals(True)
        self.slider_op.setValue(max(10, min(100, round(opacity * 100))))
        self.lbl_op.setText(f"{round(opacity * 100)}%")
        self.slider_op.blockSignals(False)
        self._refresh_swatches()

    def _refresh_swatches(self):
        for b, hex_c in self.swatches:
            active = hex_c == self.current_color.name()
            b.setStyleSheet(f"""
                QPushButton {{
                    background-color: {hex_c};
                    border: 2px solid {"#ffffff" if active else "#2e2e36"};
                    border-radius: 14px;
                }}
                QPushButton:hover {{ border-color: #60a5fa; }}
            """)

    def _pick_custom(self):
        c = QColorDialog.getColor(self.current_color, self, "Select Color")
        if c.isValid():
            self.set_color(c)


class FloatingBottomHud(QFrame):
    """Compact Drawboard-style floating pill at the bottom-center of the PDF canvas."""
    prevPageRequested = Signal()
    nextPageRequested = Signal()
    jumpPageRequested = Signal(int)
    zoomInRequested = Signal()
    zoomOutRequested = Signal()
    fitWidthRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(40)
        self.total_pages = 0
        self.current_page = 0

        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(22)
        shadow.setColor(QColor(0, 0, 0, 140))
        shadow.setOffset(0, 6)
        self.setGraphicsEffect(shadow)

        self.setStyleSheet("""
            FloatingBottomHud {
                background-color: rgba(24, 24, 29, 238);
                border: 1px solid #32323b;
                border-radius: 20px;
            }
            QPushButton {
                background: transparent; color: #d4d4d8; border: none;
                border-radius: 12px; padding: 4px 9px; font-size: 12px; font-weight: 700;
            }
            QPushButton:hover { background-color: #2b2b34; color: #ffffff; }
            QPushButton:disabled { color: #52525b; }
            QLabel { color: #a1a1aa; font-size: 12px; font-weight: 600; background: transparent; }
            QSpinBox {
                background: #23232a; color: #ffffff; border: 1px solid #383842;
                border-radius: 7px; padding: 2px 4px; font-size: 12px; font-weight: 600;
            }
        """)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 0, 12, 0)
        lay.setSpacing(4)

        self.columns = 1
        self.btn_prev = QPushButton("‹")
        self.btn_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_prev.clicked.connect(self.prevPageRequested.emit)
        lay.addWidget(self.btn_prev)

        self.spin_page = QSpinBox()
        self.spin_page.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.spin_page.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.spin_page.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.spin_page.setFixedWidth(40)
        self.spin_page.editingFinished.connect(
            lambda: self.jumpPageRequested.emit(self.spin_page.value())
        )
        lay.addWidget(self.spin_page)

        self.lbl_total = QLabel("/ 0")
        lay.addWidget(self.lbl_total)

        self.btn_next = QPushButton("›")
        self.btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_next.clicked.connect(self.nextPageRequested.emit)
        lay.addWidget(self.btn_next)

        div = QLabel("|")
        div.setStyleSheet("color: #3f3f46; padding: 0 4px;")
        lay.addWidget(div)

        btn_zout = QPushButton("−")
        btn_zout.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_zout.clicked.connect(self.zoomOutRequested.emit)
        lay.addWidget(btn_zout)

        self.lbl_zoom = QLabel("100%")
        self.lbl_zoom.setStyleSheet("color: #f3f4f6; min-width: 42px;")
        self.lbl_zoom.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.lbl_zoom)

        btn_zin = QPushButton("+")
        btn_zin.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_zin.clicked.connect(self.zoomInRequested.emit)
        lay.addWidget(btn_zin)

        btn_fit = QPushButton("Fit")
        btn_fit.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_fit.clicked.connect(self.fitWidthRequested.emit)
        lay.addWidget(btn_fit)

        self.adjustSize()

    def set_document(self, count: int):
        self.total_pages = count
        self.spin_page.setRange(1, max(1, count))
        self.lbl_total.setText(f"/ {count}")
        self.set_page(0 if count > 0 else -1)

    def set_page(self, idx: int):
        self.current_page = idx
        self.spin_page.blockSignals(True)
        self.spin_page.setValue(max(1, idx + 1))
        self.spin_page.blockSignals(False)
        first = idx - idx % self.columns
        self.btn_prev.setEnabled(first > 0)
        self.btn_next.setEnabled(idx >= 0 and first + self.columns < self.total_pages)
        unit = "spread" if self.columns == 2 else "page"
        self.btn_prev.setToolTip("Previous " + unit)
        self.btn_next.setToolTip("Next " + unit)
        self.adjustSize()

    def set_zoom(self, z: float):
        self.lbl_zoom.setText(f"{round(z * 100)}%")