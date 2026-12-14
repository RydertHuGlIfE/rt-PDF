import math

from PySide6.QtCore import Qt, QEvent, QPoint, QPointF, QRectF, QSize, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QRegion
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QColorDialog, QFrame, QGridLayout, QGraphicsDropShadowEffect,
    QHBoxLayout, QLabel, QPushButton, QSlider, QSpinBox, QVBoxLayout
)

from annotation import ToolType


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

    if kind == "hand":
        p.drawLine(QPointF(10, 3.5), QPointF(10, 16.5))
        p.drawLine(QPointF(3.5, 10), QPointF(16.5, 10))
        for dx, dy in [(10, 3.5), (10, 16.5), (3.5, 10), (16.5, 10)]:
            p.drawEllipse(QPointF(dx, dy), 1.2, 1.2)
    elif kind == "text_edit":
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
            (ToolType.HIGHLIGHTER, "highlighter", "Highlighter (H)"),
            (ToolType.ERASER, "eraser", "Eraser (E)"),
            (ToolType.RECTANGLE, "rect", "Rectangle (R)"),
        )

        for t, icon_name, tip in tools:
            btn = QPushButton(self)
            btn.setObjectName("RailBtn")
            btn.setCheckable(True)
            btn.setFixedSize(size, size)
            btn.setIcon(draw_vector_icon(icon_name))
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


class RadialToolbar(MarkupPalette):
    dragged = Signal(QPoint)

    def __init__(self, parent):
        super().__init__(parent)
        self.setFixedSize(150, 150)
        self.setMask(QRegion(self.rect(), QRegion.RegionType.Ellipse))
        self.setStyleSheet("""
            RadialToolbar { background: #1c1e24; border: 1px solid #484c57; border-radius: 75px; }
            QPushButton { background: #292d35; color: white; border: 0; border-radius: 17px; }
            QPushButton:hover { background: #414855; }
            QPushButton:checked { background: #275dc7; }
        """)
        self.build_buttons(34)
        for i, button in enumerate(self.buttons.values()):
            angle = 2 * math.pi * i / len(self.buttons) - math.pi / 2
            button.move(round(58 + 51 * math.cos(angle)), round(58 + 51 * math.sin(angle)))
        self.btn_props = QPushButton("•••", self)
        self.btn_props.setFixedSize(34, 34)
        self.btn_props.move(58, 58)
        self.btn_props.setToolTip("Click for stroke settings · drag to move")
        self.btn_props.setAccessibleName("Stroke settings and palette drag handle")
        self.btn_props.setCursor(Qt.CursorShape.OpenHandCursor)
        self.btn_props.clicked.connect(lambda: self.popoverRequested.emit(self.btn_props))
        self._press = None
        self._dragging = False
        self.btn_props.installEventFilter(self)
        self.installEventFilter(self)

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            self._press = event.globalPosition().toPoint()
            self._origin = self.pos()
            self._dragging = False
        elif kind == QEvent.Type.MouseMove and self._press is not None:
            delta = event.globalPosition().toPoint() - self._press
            if self._dragging or delta.manhattanLength() >= QApplication.startDragDistance():
                self._dragging = True
                self.btn_props.setDown(False)
                self.dragged.emit(self._origin + delta)
                return True
        elif kind == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            self._press = None
            if self._dragging:
                self._dragging = False
                return True
        return super().eventFilter(watched, event)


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