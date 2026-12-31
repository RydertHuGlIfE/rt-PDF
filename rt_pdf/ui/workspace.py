"""Document reading positions and tab content with an optional second pane."""
from hashlib import sha256
from pathlib import Path

from PySide6.QtCore import Qt, Signal, QSettings, QTimer
from PySide6.QtWidgets import QApplication, QSplitter

from rt_pdf.ui.appearance import theme


def _position_key(path):
    # Use the resolved path so symlinks share a position and namesakes do not.
    resolved = str(Path(path).resolve()).encode("utf-8", "surrogateescape")
    return "lastPage/" + sha256(resolved).hexdigest()


def remember_page(path, index):
    if not theme["resume"]:
        return
    settings = QSettings("rt-PDF", "rt-PDF")
    key = _position_key(path)
    if index > 0:
        settings.setValue(key, index)
    else:
        settings.remove(key)


def last_page(path, count):
    if not theme["resume"]:
        return 0
    settings = QSettings("rt-PDF", "rt-PDF")
    try:
        index = settings.value(_position_key(path), 0, type=int)
    except (TypeError, ValueError, OverflowError):
        return 0
    return max(0, min(index, count - 1))


class Workspace(QSplitter):
    currentChanged = Signal(int)
    paneFocused = Signal(int)
    splitChanged = Signal(bool)

    def __init__(self):
        super().__init__(Qt.Orientation.Horizontal)
        self.setChildrenCollapsible(False)
        self.setHandleWidth(6)
        self.setStyleSheet("""
            Workspace::handle { background: palette(mid); }
            Workspace::handle:hover { background: palette(link); }
        """)
        self.current = None
        self.pair = ()
        QApplication.instance().focusChanged.connect(self._focus_changed)

    def currentWidget(self):
        return self.current

    def insertWidget(self, index, widget):
        widget.hide()
        super().insertWidget(index, widget)

    def removeWidget(self, widget):
        if widget in self.pair:
            self.unsplit()
        if self.current is widget:
            self.current = None
        widget.hide()
        widget.setParent(None)

    def setCurrentIndex(self, index):
        widget = self.widget(index)
        if widget is None or self.current is widget:
            return
        if self.pair and widget not in self.pair:
            self.unsplit()
        if self.current and not self.pair:
            self.current.hide()
        self.current = widget
        widget.show()
        self.currentChanged.emit(index)

    def split(self, other):
        self.pair = (self.current, other)
        half = max(1, self.width() // 2)
        for page in self.pair:
            page.viewer.inline_editor.commit()
            page.sidebar_before_split = page.btn_sidebar.isChecked()
            page.btn_sidebar.setChecked(False)
            page.show()
            page.adjust_header(half)
        self.splitChanged.emit(True)
        # Wait for the compact header size hints before distributing the space.
        QTimer.singleShot(0, self._equalize)

    def _equalize(self):
        if self.pair:
            half = max(1, self.width() // 2)
            self.setSizes([half if self.widget(i) in self.pair else 0 for i in range(self.count())])

    def unsplit(self):
        pair, self.pair = self.pair, ()
        for page in pair:
            page.viewer.inline_editor.commit()
            page.setVisible(page is self.current)
            page.btn_sidebar.setChecked(page.sidebar_before_split)
        self.splitChanged.emit(False)

    def _focus_changed(self, old, new):
        if not new or new.window() is not self.window():
            return
        for page in self.pair:
            if page is not self.current and page.isAncestorOf(new):
                self.paneFocused.emit(self.indexOf(page))
                break
