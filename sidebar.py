from PySide6.QtCore import Qt, QSize, QRect, QTimer, Signal
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QPen, QFont
from PySide6.QtWidgets import (
    QWidget, QPushButton, QVBoxLayout, QHBoxLayout, QLabel,
    QListWidget, QListWidgetItem, QListView, QFrame,
    QStyle, QStyledItemDelegate, QButtonGroup
)

from newui import darken_page
from ui_icons import icon


BG = "#0f0f12"
SURFACE = "#18181b"
CARD = "#1f1f23"
BORDER = "#2a2a2f"
ACCENT = "#3b82f6"
TEXT_PRIMARY = "#f3f4f6"
TEXT_SECONDARY = "#a1a1aa"
TEXT_MUTED = "#71717a"


class ThumbDelegate(QStyledItemDelegate):
    """Paints each thumbnail centered, with a subtle highlight frame."""
    dark_pages = False
    CARD_W, CARD_H, PAD = 110, 145, 4

    def paint(self, painter, option, index):
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        card = QRect(0, 0, self.CARD_W, self.CARD_H)
        card.moveCenter(option.rect.center())
        frame = card.adjusted(-self.PAD, -self.PAD, self.PAD, self.PAD)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if option.state & QStyle.StateFlag.State_Selected:
            painter.setBrush(QColor(59, 130, 246, 40))
            painter.setPen(QPen(QColor("#60a5fa"), 2))
            painter.drawRoundedRect(frame, 8, 8)
        elif option.state & QStyle.StateFlag.State_MouseOver:
            painter.setBrush(QColor(255, 255, 255, 10))
            painter.setPen(QPen(QColor("#3b82f6"), 1.5))
            painter.drawRoundedRect(frame, 8, 8)
        if isinstance(icon, QIcon):
            icon.paint(painter, card)
            page_rect = index.data(Qt.ItemDataRole.UserRole + 1)
            if self.dark_pages and page_rect is not None:
                target = page_rect.translated(card.topLeft())
                darken_page(painter, target)
                painter.setPen(QPen(QColor("#454a54"), 1))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(target.adjusted(0, 0, -1, -1))

        # Page number beneath the thumbnail
        page_idx = index.data(Qt.ItemDataRole.UserRole)
        if page_idx is not None:
            font = QFont(option.font)
            font.setPointSize(8)
            font.setWeight(QFont.Weight.Medium)
            painter.setFont(font)
            painter.setPen(QColor("#94a3b8"))
            label = str(page_idx + 1)
            tw = painter.fontMetrics().horizontalAdvance(label)
            painter.drawText(
                card.center().x() - tw // 2,
                card.bottom() + 17,
                label,
            )
        painter.restore()

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), self.CARD_H + 2 * self.PAD + 28)


class ThumbnailSidebar(QWidget):
    pageSelected = Signal(int)
    modeChanged = Signal()

    def __init__(self, viewer, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.viewer = viewer
        self.study = None
        self.setFixedWidth(160)

        self._doc = None
        self._thumbnail_timer = QTimer(self)
        self._thumbnail_timer.setSingleShot(True)
        self._thumbnail_timer.timeout.connect(self._render_next_thumbnail)
        self._rendered = {}

        self.setStyleSheet(f"""
            ThumbnailSidebar {{
                background-color: {SURFACE};
                border-right: 1px solid {BORDER};
            }}
            QListWidget {{
                background-color: transparent;
                border: none;
                outline: none;
                padding: 6px;
            }}
            QPushButton#Section {{
                color: #aab4c4; font-size: 12px; padding: 7px 1px;
                background: transparent; border: none; border-bottom: 2px solid transparent;
            }}
            QPushButton#Section:checked {{ color: #f1f5fa; border-bottom-color: #75a8ff; }}
            QPushButton#Section:hover, QPushButton#Section:focus {{ color: #8cbaff; }}
            QScrollBar:vertical {{
                background: transparent;
                width: 6px;
                margin: 0;
            }}
            QScrollBar::handle:vertical {{
                background: #3d3d44;
                border-radius: 3px;
                min-height: 30px;
            }}
            QScrollBar::handle:vertical:hover {{
                background: #52525b;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 10, 8, 10)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.setSpacing(4)
        self.tabs = QButtonGroup(self)
        self.pages_button = QPushButton("Pages")
        self.study_button = QPushButton("Study")
        self.study_button.setToolTip("Highlights, notes and bookmarks (F6)")
        for btn in (self.pages_button, self.study_button):
            btn.setObjectName("Section")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setCheckable(True)
            self.tabs.addButton(btn)
            header.addWidget(btn, 1)
        self.pages_button.setChecked(True)
        self.study_button.toggled.connect(self._set_study)
        layout.addLayout(header)

        self.list_widget = QListWidget(self)
        self.list_widget.setViewMode(QListView.ViewMode.ListMode)
        self.list_widget.setUniformItemSizes(True)
        self.list_widget.setIconSize(QSize(110, 145))
        self.list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_widget.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list_widget.setItemDelegate(ThumbDelegate(self.list_widget))
        self.list_widget.setMouseTracking(True)
        self.list_widget.itemClicked.connect(self._on_item_clicked)
        self.list_widget.verticalScrollBar().valueChanged.connect(self._queue_thumbnails)
        layout.addWidget(self.list_widget)
        self.btn_organize = QPushButton(icon("pages"), " Organize")
        self.btn_organize.setCursor(Qt.PointingHandCursor)
        self.btn_organize.setToolTip("Organize pages (Ctrl+Shift+O)")
        self.btn_organize.setStyleSheet("""
            QPushButton { background: #282e39; color: #eef3ff; border: 1px solid #343e50;
                          border-radius: 6px; padding: 7px; }
            QPushButton:hover { background: #364456; }
        """)
        layout.addWidget(self.btn_organize)

    def _set_study(self, enabled):
        self.viewer.inline_editor.commit()
        self._thumbnail_timer.stop()
        if enabled and self.study is None:
            from study import StudyPanel
            self.study = StudyPanel(self.viewer, self)
            self.layout().addWidget(self.study, 1)
        self.list_widget.setVisible(not enabled)
        self.btn_organize.setVisible(not enabled)
        self.setFixedWidth(282 if enabled else 160)
        self.study.setVisible(enabled)
        self.modeChanged.emit()
        if not enabled:
            self.set_current_page(self.viewer.current_page)
            self._queue_thumbnails()

    def toggle_bookmark(self):
        from study import toggle_bookmark
        saved = toggle_bookmark(self.viewer)
        if self.study:
            self.study.refresh()
        if saved is not None:
            message = "Bookmarked" if saved else "Removed bookmark from"
            self.window().statusBar().showMessage(f"{message} page {self.viewer.current_page + 1}", 2000)

    def _queue_thumbnails(self):
        if self.list_widget.isVisible():
            self._thumbnail_timer.start(24)

    def set_dark_pages(self, enabled):
        self.list_widget.itemDelegate().dark_pages = enabled
        self.list_widget.viewport().update()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._thumbnail_timer.stop()

    def showEvent(self, event):
        super().showEvent(event)
        self._queue_thumbnails()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._queue_thumbnails()

    def load_document(self, doc):
        self.list_widget.clear()
        self._doc = doc
        self._thumbnail_timer.stop()
        self._rendered.clear()
        if not doc or doc.pageCount() <= 0:
            self.pages_button.setText("Pages")
            return
        total_pages = doc.pageCount()
        self.pages_button.setText(f"Pages ({total_pages})")
        blank_pix = QPixmap(110, 145)
        blank_pix.fill(QColor("#232328"))
        self.placeholder = self._make_icon(blank_pix)
        for i in range(total_pages):
            item = QListWidgetItem()
            item.setToolTip(f"Page {i + 1}")
            item.setData(Qt.ItemDataRole.UserRole, i)
            item.setIcon(self.placeholder)
            self.list_widget.addItem(item)
        self.set_current_page(0)
        self._queue_thumbnails()

    def _render_next_thumbnail(self):
        if not self._doc or not self.list_widget.isVisible():
            return
        view = self.list_widget
        height = view.sizeHintForRow(0)
        if height <= 0:
            return
        first = view.verticalScrollBar().value() // height
        stop = min(view.count(), first + view.viewport().height() // height + 3)
        page_idx = next((i for i in range(first, stop) if i not in self._rendered), None)
        if page_idx is None:
            return
        self._rendered[page_idx] = True
        if len(self._rendered) > 48:
            old = next((i for i in self._rendered if not first <= i < stop), None)
            if old is not None:
                del self._rendered[old]
                view.item(old).setIcon(self.placeholder)
                view.item(old).setData(Qt.UserRole + 1, None)
        page_sz = self._doc.pagePointSize(page_idx)
        box_w, box_h = 110, 145
        scale = min(box_w / max(page_sz.width(), 1.0), box_h / max(page_sz.height(), 1.0))
        tw = max(1, int(page_sz.width() * scale))
        th = max(1, int(page_sz.height() * scale))
        img = self._doc.render(page_idx, QSize(tw, th))
        if not img.isNull():
            page = QPixmap(tw, th)
            page.fill(QColor("white"))
            p = QPainter(page)
            p.drawImage(0, 0, img)
            p.end()
            canvas = QPixmap(box_w, box_h)
            canvas.fill(Qt.GlobalColor.transparent)
            p = QPainter(canvas)
            rect = QRect((box_w - tw) // 2, (box_h - th) // 2, tw, th)
            p.drawPixmap(rect.topLeft(), page)
            p.end()
            item = self.list_widget.item(page_idx)
            if item:
                item.setData(Qt.ItemDataRole.UserRole + 1, rect)
                item.setIcon(self._make_icon(canvas))
        self._thumbnail_timer.start(8)

    @staticmethod
    def _make_icon(pix: QPixmap) -> QIcon:
        icon = QIcon()
        for mode in (QIcon.Mode.Normal, QIcon.Mode.Active, QIcon.Mode.Selected):
            icon.addPixmap(pix, mode)
        return icon

    def _on_item_clicked(self, item: QListWidgetItem):
        page_idx = item.data(Qt.ItemDataRole.UserRole)
        if page_idx is not None:
            self.pageSelected.emit(page_idx)

    def set_current_page(self, page_idx: int):
        if 0 <= page_idx < self.list_widget.count():
            item = self.list_widget.item(page_idx)
            if item and not item.isSelected():
                self.list_widget.blockSignals(True)
                self.list_widget.setCurrentRow(page_idx)
                self.list_widget.scrollToItem(
                    item, QListWidget.ScrollHint.EnsureVisible
                )
                self.list_widget.blockSignals(False)
