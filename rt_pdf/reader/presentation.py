"""Fullscreen, single-page presentation of the current document."""

from PySide6.QtCore import Qt, QRect, QSize, QTimer
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QPushButton

from rt_pdf.ui.appearance import style


class Presentation(QDialog):
    def __init__(self, viewer):
        super().__init__(viewer, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.viewer = viewer
        self.page = viewer.current_page
        self.count = viewer.doc.pageCount()
        self._image_key = None
        self._wheel_pause = QTimer(self)
        self._wheel_pause.setSingleShot(True)
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._hide_controls)

        self.controls = QFrame(self)
        self.controls.setObjectName("Slides")
        style(self.controls, """
            QFrame#Slides { background: #282133; border: 1px solid #594c6c; border-radius: 24px; }
            QLabel, QPushButton { color: #efe6fb; font-size: 14px; padding: 9px 14px; }
            QPushButton { background: #463757; border: none; border-radius: 17px; }
            QPushButton:hover { background: #654985; }
            QPushButton#Exit { background: #cfb4ff; color: #35155e; font-weight: 600; }
            QPushButton#Exit:hover { background: #e2cbff; }
            QPushButton:pressed { border-radius: 10px; }
            QPushButton:disabled { color: #a99db7; background: #352e40; }
        """)
        layout = QHBoxLayout(self.controls)
        layout.setContentsMargins(8, 8, 8, 8)

        def button(label, action):
            btn = QPushButton(label)
            btn.setAutoDefault(False)
            btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(action)
            layout.addWidget(btn)
            return btn

        self.previous = button("‹  Previous", lambda: self._go(self.page - 1))
        self.counter = QLabel()
        layout.addWidget(self.counter)
        self.next = button("Next  ›", lambda: self._go(self.page + 1))
        button("Exit  Esc", self.reject).setObjectName("Exit")
        self._go(self.page)
        self._show_controls()

    def _go(self, index):
        if 0 <= index < self.count:
            self.page = index
            self.previous.setEnabled(index > 0)
            self.next.setEnabled(index + 1 < self.count)
            self.counter.setText(f"{index + 1} / {self.count}")
            self.controls.adjustSize()
            self._position_controls()
            self.update()

    def _position_controls(self):
        self.controls.move((self.width() - self.controls.width()) // 2,
                           self.height() - self.controls.height() - 24)

    def _show_controls(self):
        self.unsetCursor()
        self.controls.show()
        self._hide_timer.start(2200)

    def _hide_controls(self):
        if self.controls.underMouse():
            self._hide_timer.start(500)
            return
        self.controls.hide()
        self.setCursor(Qt.CursorShape.BlankCursor)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_controls()

    def paintEvent(self, event):
        size = self.viewer.doc.pagePointSize(self.page)
        size.scale(self.width(), self.height(), Qt.AspectRatioMode.KeepAspectRatio)
        rect = QRect(0, 0, round(size.width()), round(size.height()))
        rect.moveCenter(self.rect().center())
        dpr = self.devicePixelRatioF()
        pixels = QSize(round(rect.width() * dpr), round(rect.height() * dpr))
        key = (self.page, pixels, dpr)
        if key != self._image_key:
            self._image = self.viewer.render_page(self.page, pixels)
            self._image.setDevicePixelRatio(dpr)
            self._image_key = key
        with QPainter(self) as painter:
            painter.fillRect(self.rect(), Qt.GlobalColor.black)
            self.viewer.draw_page(painter, self.page, rect, self._image, presenting=True)

    def mouseMoveEvent(self, event):
        self._show_controls()

    def mousePressEvent(self, event):
        if self.controls.isVisible() and self.controls.geometry().contains(event.position().toPoint()):
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._go(self.page + 1)
        elif event.button() == Qt.MouseButton.RightButton:
            self._go(self.page - 1)

    def wheelEvent(self, event):
        delta = event.angleDelta().y() or event.pixelDelta().y()
        if delta and not self._wheel_pause.isActive():
            self._go(self.page - 1 if delta > 0 else self.page + 1)
            self._wheel_pause.start(250)

    def keyPressEvent(self, event):
        key = event.key()
        if key in (Qt.Key.Key_Right, Qt.Key.Key_Down, Qt.Key.Key_PageDown, Qt.Key.Key_Space):
            self._go(self.page + 1)
        elif key in (Qt.Key.Key_Left, Qt.Key.Key_Up, Qt.Key.Key_PageUp, Qt.Key.Key_Backspace):
            self._go(self.page - 1)
        elif key == Qt.Key.Key_Home:
            self._go(0)
        elif key == Qt.Key.Key_End:
            self._go(self.count - 1)
        elif key in (Qt.Key.Key_Escape, Qt.Key.Key_F5):
            self.reject()
        else:
            super().keyPressEvent(event)

    def done(self, result):
        if self.page != self.viewer.current_page:
            self.viewer.scroll_to_page(self.page, animate=False)
        super().done(result)
        self.viewer.window().activateWindow()
        self.viewer.setFocus()
