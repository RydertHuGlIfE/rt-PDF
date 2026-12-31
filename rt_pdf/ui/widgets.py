"""Shared file labels, list controls and numeric steppers."""
from PySide6.QtCore import QModelIndex, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QHBoxLayout, QLabel, QListWidget, QSizePolicy,
)

from rt_pdf.ui.material import ShapeButton


def format_size(num_bytes: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if num_bytes < 1024.0:
            return f"{num_bytes:.1f} {unit}" if unit != "B" else f"{int(num_bytes)} B"
        num_bytes /= 1024.0
    return f"{num_bytes:.1f} TB"


class FilenameLabel(QLabel):
    """Keep both the beginning and the extension visible in narrow layouts."""

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def setText(self, text):
        self._filename = text
        self.setToolTip(text)
        self._elide()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()

    def _elide(self):
        super().setText(self.fontMetrics().elidedText(
            self._filename, Qt.TextElideMode.ElideMiddle, self.contentsRect().width()
        ))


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


def stepper(spin, name):
    row = QHBoxLayout()
    row.setSpacing(4)
    spin.setAccessibleName(name)
    spin.setButtonSymbols(QAbstractSpinBox.NoButtons)
    spin.setAlignment(Qt.AlignCenter)
    for text, change, description in [("−", spin.stepDown, "Decrease"), ("+", spin.stepUp, "Increase")]:
        btn = ShapeButton(text, height=38, padding=0, size=19)
        btn.setAccessibleName(f"{description} {name.lower()}")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setAutoRepeat(True)
        btn.setFixedWidth(38)
        btn.clicked.connect(change)
        row.addWidget(btn)
    row.insertWidget(1, spin, 1)
    return row
