"""Visual page ordering, rotation and removal, exported as a separate PDF."""
from pathlib import Path

import pymupdf
from PySide6.QtCore import Qt, QSize, QRect, QTimer
from PySide6.QtGui import QIcon, QPixmap, QPainter, QTransform, QShortcut
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QMessageBox, QPushButton, QStyledItemDelegate, QVBoxLayout,
)

from annotation import save_pdf_copy
from newui import ReorderList
from ui_icons import icon


class PagePreview(QStyledItemDelegate):
    """Only queue renders for pages Qt actually displays."""

    def __init__(self, organizer):
        super().__init__(organizer.grid)
        self.organizer = organizer

    def paint(self, painter, option, index):
        owner = self.organizer
        page, _ = index.data(Qt.UserRole)
        if page not in owner.thumbnails:
            owner.pending.setdefault(page, None)
            if not owner.timer.isActive():
                owner.timer.start(10)
        super().paint(painter, option, index)


class Organizer(QDialog):
    def __init__(self, viewer):
        super().__init__(viewer)
        self.viewer = viewer
        self.output = None
        self.setWindowTitle("Organize pages")
        self.resize(850, 600)
        self.setStyleSheet("""
            QDialog { background: #15181f; }
            QLabel { color: #c4cede; }
            QPushButton { background: #282e39; color: #eef3ff; padding: 8px 12px;
                          border: 0; border-radius: 6px; }
            QPushButton:hover { background: #364456; }
            QPushButton:disabled { color: #798293; }
            QPushButton#Save { background: #296bdd; }
            QListWidget { background: #0f1217; border: 1px solid #303744; border-radius: 8px;
                          padding: 6px; color: #bfc9d9; outline: 0; }
            QListWidget::item { border-radius: 6px; padding: 8px; }
            QListWidget::item:selected { background: #274675; color: white; }
        """)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(12)
        row = QHBoxLayout()
        root.addLayout(row)
        self.grid = ReorderList()
        grid = self.grid
        grid.setViewMode(QListWidget.IconMode)
        grid.setResizeMode(QListWidget.Adjust)
        grid.setMovement(QListWidget.Static)
        grid.setIconSize(QSize(126, 154))
        grid.setGridSize(QSize(150, 200))
        grid.setWordWrap(False)
        root.addWidget(grid, 1)

        def button(layout, name, action, symbol=None):
            btn = QPushButton(name)
            btn.setAutoDefault(False)
            btn.setCursor(Qt.PointingHandCursor)
            if symbol:
                btn.setIcon(icon(symbol))
            btn.clicked.connect(action)
            layout.addWidget(btn)
            return btn

        self.count = QLabel()
        row.addWidget(self.count)
        row.addStretch()
        self.earlier = button(row, "Earlier", lambda: grid.move_to(grid.currentRow() - 1), "back")
        self.later = button(row, "Later", lambda: grid.move_to(grid.currentRow() + 1), "forward")
        button(row, "Rotate", self.rotate, "rotate")
        self.remove = button(row, "Remove", self.delete_page, "close")
        button(row, "Reset", self.reset)
        QShortcut("Delete", self).activated.connect(self.delete_page)
        bottom = QHBoxLayout()
        root.addLayout(bottom)
        hint = QLabel("Drag to reorder. Numbers refer to the original pages.")
        hint.setWordWrap(True)
        bottom.addWidget(hint, 1)
        button(bottom, "Cancel", self.reject)
        button(bottom, "Save a copy…", self.choose_output).setObjectName("Save")
        self.thumbnails = {}
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._render_next)
        grid.setItemDelegate(PagePreview(self))
        grid.currentRowChanged.connect(self._update)
        grid.model().rowsMoved.connect(self._update)
        self.reset()

    def reset(self):
        self.pending = {}
        self.items = []
        self.grid.clear()
        for index in range(self.viewer.doc.pageCount()):
            item = QListWidgetItem(f"Page {index + 1}")
            item.setData(Qt.UserRole, (index, 0))
            item.setIcon(QIcon(self.thumbnails[index]) if index in self.thumbnails else icon("document"))
            self.items.append(item)
            self.grid.addItem(item)
        self.grid.setCurrentRow(max(0, self.viewer.current_page))
        self.grid.scrollToItem(self.grid.currentItem())
        self._update()

    def showEvent(self, event):
        super().showEvent(event)
        self.grid.scrollToItem(self.grid.currentItem())

    def _update(self):
        n = self.grid.count()
        i = self.grid.currentRow()
        self.count.setText(f"{n} page" if n == 1 else f"{n} pages")
        self.earlier.setEnabled(i > 0)
        self.later.setEnabled(0 <= i < n - 1)
        self.remove.setEnabled(n > 1)

    def _render_next(self):
        visible = self.grid.viewport().rect()
        while self.pending:
            index = next(iter(self.pending))
            self.pending.pop(index)
            item = self.items[index]
            if item and visible.intersects(self.grid.visualItemRect(item)):
                break
        else:
            self.timer.stop()
            return
        if len(self.thumbnails) >= 64:
            for old in self.thumbnails:
                previous = self.items[old]
                if not previous or not visible.intersects(self.grid.visualItemRect(previous)):
                    if previous:
                        previous.setIcon(icon("document"))
                    del self.thumbnails[old]
                    break
        size = self.viewer.doc.pagePointSize(index).toSize().scaled(252, 308, Qt.KeepAspectRatio)
        pix = QPixmap(size)
        image = self.viewer.doc.render(index, size)
        with QPainter(pix) as painter:
            self.viewer.draw_page(painter, index, QRect(0, 0, size.width(), size.height()),
                                  image, presenting=True)
        pix.setDevicePixelRatio(2)
        self.thumbnails[index] = pix
        self._update_icon(item)

    def _update_icon(self, item):
        index, angle = item.data(Qt.UserRole)
        if index in self.thumbnails:
            pix = self.thumbnails[index].transformed(QTransform().rotate(angle))
            item.setIcon(QIcon(pix))

    def rotate(self):
        item = self.grid.currentItem()
        index, angle = item.data(Qt.UserRole)
        item.setData(Qt.UserRole, (index, (angle + 90) % 360))
        self._update_icon(item)

    def delete_page(self):
        if self.grid.count() <= 1:
            return
        item = self.grid.takeItem(self.grid.currentRow())
        self.items[item.data(Qt.UserRole)[0]] = None
        self._update()

    def export(self, path):
        source = Path(self.viewer.current_pdf_path)
        if path.resolve() == source.resolve() or (path.exists() and path.samefile(source)):
            raise ValueError("Choose a different filename to keep the original PDF.")
        pages = [self.grid.item(i).data(Qt.UserRole) for i in range(self.grid.count())]
        with pymupdf.open(source) as doc:
            self.viewer.ann_manager.apply_to_document(doc, self.viewer.text_manager)
            for index, angle in pages:
                if angle:
                    page = doc[index]
                    page.set_rotation((page.rotation + angle) % 360)
            doc.select([index for index, _ in pages])
            save_pdf_copy(doc, path, garbage=3, deflate=True)

    def choose_output(self):
        src = Path(self.viewer.current_pdf_path)
        path, _ = QFileDialog.getSaveFileName(self, "Save organized copy",
                                              str(src.with_name(src.stem + "_organized.pdf")), "PDF (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
            if Path(path).exists() and QMessageBox.question(
                self, "Replace PDF?", f"Replace {path}?", QMessageBox.Yes | QMessageBox.No, QMessageBox.No
            ) != QMessageBox.Yes:
                return
        try:
            self.export(Path(path))
        except (ValueError, RuntimeError, OSError) as error:
            QMessageBox.warning(self, "Organize pages", str(error))
            return
        self.output = path
        self.accept()
