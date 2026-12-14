"""PDF browser shared by Open and Split view."""
import os
from pathlib import Path

from PySide6.QtCore import (
    QDir, QFileInfo, QModelIndex, QSettings, QSize, QSortFilterProxyModel,
    QStandardPaths, QStorageInfo, Qt, QTimer,
)
from PySide6.QtGui import (
    QColor, QFont, QPainter, QPixmap, QShortcut, QStandardItem, QStandardItemModel,
)
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import (
    QDialog, QFileSystemModel, QFrame, QHBoxLayout, QLabel, QLineEdit, QListView,
    QListWidget, QListWidgetItem, QPushButton, QStyle, QStyledItemDelegate, QVBoxLayout,
)

from homepage import FilenameLabel, _fmt_size
from ui_icons import icon


class PdfFilter(QSortFilterProxyModel):
    """Filter only the open folder, preserving its ancestors in the tree."""
    folder = None
    query = ""

    def filterAcceptsRow(self, row, parent):
        model = self.sourceModel()
        if self.folder and model.filePath(parent) != self.folder:
            return True
        return self.query in model.index(row, 0, parent).data().casefold()

    def info(self, index):
        if self.folder:
            return self.sourceModel().fileInfo(self.mapToSource(index))
        return QFileInfo(index.data(Qt.UserRole))


class FileRow(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return QSize(1, 52)

    def paint(self, painter, option, index):
        model = index.model()
        info = model.info(index)
        painter.save()
        r = option.rect.adjusted(4, 2, -4, -2)
        if option.state & (QStyle.State_Selected | QStyle.State_MouseOver):
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setBrush(QColor("#223c62" if option.state & QStyle.State_Selected else "#242933"))
            painter.setPen(Qt.NoPen)
            painter.drawRoundedRect(r, 8, 8)
        folder = info.isDir()
        symbol = icon("folder", "#85b7ff") if folder else icon("text", "#ff8c8c")
        symbol.paint(painter, r.x() + 10, r.center().y() - 10, 21, 21)
        r.adjust(42, 0, -10, 0)
        font = QFont(option.font)
        font.setPixelSize(13)
        font.setWeight(QFont.Medium)
        painter.setFont(font)
        painter.setPen(QColor("#eff3fa"))
        name = painter.fontMetrics().elidedText(info.fileName(), Qt.ElideMiddle, r.width())
        painter.drawText(r.adjusted(0, 0, 0, -16), Qt.AlignVCenter, name)
        font.setPixelSize(11)
        font.setWeight(QFont.Normal)
        painter.setFont(font)
        painter.setPen(QColor("#a3afc1"))
        detail = info.lastModified().toString("dd MMM yyyy") if model.folder else info.absolutePath()
        if not folder:
            detail = f"{_fmt_size(info.size())}   ·   {detail}"
        detail = painter.fontMetrics().elidedText(detail, Qt.ElideMiddle, r.width())
        painter.drawText(r.adjusted(0, 17, 0, 0), Qt.AlignVCenter, detail)
        painter.restore()


class PdfPicker(QDialog):
    def __init__(self, parent=None, title="Open PDF", *, multiple=False):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(920, 560)
        self.setMinimumSize(620, 390)
        self.settings = QSettings("rt-PDF", "rt-PDF")
        self.result_path = ""
        self.result_paths = []
        self.multiple = multiple
        self.history = []
        self.position = -1
        self.setStyleSheet("""
            QDialog, QListView { background: #15181f; }
            QLabel, QLineEdit, QPushButton, QListView { color: #e8ecf4; font-size: 13px; }
            QLabel#Title { font-size: 19px; font-weight: 600; }
            QLabel#Muted { color: #a0adbf; font-size: 12px; }
            QFrame#Preview, QListWidget { background: #1c2029; border-radius: 10px; }
            QListView { border: none; outline: 0; }
            QListWidget { padding: 6px; }
            QListWidget::item { padding: 10px 6px; border-radius: 7px; }
            QListWidget::item:hover, QPushButton:hover { background: #303745; }
            QListWidget::item:selected, QPushButton:checked { background: #274574; color: white; }
            QLineEdit, QPushButton { border: 1px solid transparent; border-radius: 7px; }
            QLineEdit { padding: 7px 9px; background: #101319; border-color: #343c49; }
            QLineEdit:focus, QPushButton:focus { border-color: #508ff8; }
            QPushButton { background: #252b36; padding: 7px 14px; font-weight: 500; }
            QPushButton#Nav { padding: 0; background: transparent; }
            QPushButton#Nav:disabled { background: #16191e; }
            QPushButton#Nav:hover, QPushButton#Nav:checked { background: #2e405b; }
            QPushButton#Primary { background: #3279ed; color: white; font-weight: 600; }
            QPushButton#Primary:hover { background: #2466d5; }
            QPushButton#Primary:disabled { color: #92a1b7; background: #2b3442; }
            QScrollBar:vertical { background: transparent; width: 8px; }
            QScrollBar::handle:vertical { background: #414956; border-radius: 4px; min-height: 28px; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
        """)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(14)
        top = QHBoxLayout()
        root.addLayout(top)
        heading = QLabel(title)
        heading.setObjectName("Title")
        top.addWidget(heading, 1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search this folder")
        self.search.addAction(icon("find"), QLineEdit.LeadingPosition)
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(245)
        top.addWidget(self.search)

        body = QHBoxLayout()
        root.addLayout(body, 1)
        body.setSpacing(12)
        self.places = QListWidget()
        self.places.setFixedWidth(164)
        self.places.setIconSize(QSize(18, 18))
        self.places.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body.addWidget(self.places)
        self._places()

        center = QVBoxLayout()
        body.addLayout(center, 1)
        nav = QHBoxLayout()
        center.addLayout(nav)
        nav.setSpacing(3)

        def button(label, fn, row, symbol=None):
            btn = QPushButton()
            btn.setAutoDefault(False)
            btn.setCursor(Qt.PointingHandCursor)
            if symbol:
                btn.setObjectName("Nav")
                btn.setFixedSize(30, 32)
                btn.setIcon(icon(symbol))
                btn.setAccessibleName(label)
                btn.setToolTip(label)
            else:
                btn.setText(label)
            btn.clicked.connect(fn)
            row.addWidget(btn)
            return btn

        self.back = button("Back (Alt+Left)", lambda: self._move(-1), nav, "back")
        self.forward = button("Forward (Alt+Right)", lambda: self._move(1), nav, "forward")
        self.up = button("Parent folder (Alt+Up)", self._up, nav, "up")
        self.location = QLineEdit()
        self.location.setPlaceholderText("Recent PDFs")
        self.location.setToolTip("Enter a folder or PDF path (Ctrl+L)")
        self.location.returnPressed.connect(self._enter_path)
        nav.addWidget(self.location, 1)
        self.hidden = button("Show hidden files (Ctrl+H)", self._hidden, nav, "hidden")
        self.hidden.setCheckable(True)

        self.fs = QFileSystemModel(self)
        self.fs.setOption(QFileSystemModel.DontUseCustomDirectoryIcons)
        self.fs.setNameFilters(["*.[pP][dD][fF]"])
        self.fs.setNameFilterDisables(False)
        self.fs.setFilter(QDir.AllDirs | QDir.Files | QDir.NoDotAndDotDot)
        self.fs.sort(0)
        self.recent = QStandardItemModel(self)
        for path in self.settings.value("recentFiles", [], type=list):
            if Path(path).is_file() and path.lower().endswith(".pdf"):
                item = QStandardItem(Path(path).name)
                item.setData(path, Qt.UserRole)
                item.setToolTip(path)
                self.recent.appendRow(item)
        self.model = PdfFilter(self)
        self.files = QListView()
        self.files.setModel(self.model)
        if multiple:
            self.files.setSelectionMode(QListView.ExtendedSelection)
        self.files.setItemDelegate(FileRow(self.files))
        self.files.setUniformItemSizes(True)
        self.files.setEditTriggers(QListView.NoEditTriggers)
        self.files.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.files.setMouseTracking(True)
        center.addWidget(self.files, 1)
        self.empty = QLabel(self.files.viewport())
        self.empty.setObjectName("Muted")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setAttribute(Qt.WA_TransparentForMouseEvents)

        self.preview = QFrame()
        self.preview.setObjectName("Preview")
        self.preview.setFixedWidth(224)
        body.addWidget(self.preview)
        preview = QVBoxLayout(self.preview)
        preview.setContentsMargins(14, 18, 14, 18)
        preview.addStretch()
        self.thumbnail = QLabel()
        self.thumbnail.setAlignment(Qt.AlignCenter)
        preview.addWidget(self.thumbnail)
        preview.addSpacing(10)
        self.caption = FilenameLabel()
        self.details = QLabel()
        self.details.setObjectName("Muted")
        for label in (self.caption, self.details):
            label.setAlignment(Qt.AlignCenter)
            preview.addWidget(label)
        preview.addStretch()
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._render)

        bottom = QHBoxLayout()
        root.addLayout(bottom)
        self.status = FilenameLabel()
        self.status.setObjectName("Muted")
        bottom.addWidget(self.status, 1)
        button("Cancel", self.reject, bottom)
        self.open_button = button("Open PDF", self._activate, bottom)
        self.open_button.setObjectName("Primary")
        self.open_button.setMinimumWidth(115)
        self.files.activated.connect(self._activate)
        if multiple:
            self.files.selectionModel().selectionChanged.connect(self._selected)
        self.files.selectionModel().currentChanged.connect(self._selected)
        self.search.textChanged.connect(self._filter)
        self.search.returnPressed.connect(self._activate)
        down = QShortcut("Down", self.search)
        down.setContext(Qt.WidgetShortcut)
        down.activated.connect(self.files.setFocus)
        self.places.itemClicked.connect(self._place)
        self.places.itemActivated.connect(self._place)
        # Directory enumeration also inserts ancestors. Select only after the root is set.
        self.sync_timer = QTimer(self)
        self.sync_timer.setSingleShot(True)
        self.sync_timer.timeout.connect(self._sync)
        for signal in (self.model.rowsInserted, self.model.rowsRemoved, self.model.layoutChanged,
                       self.fs.directoryLoaded):
            signal.connect(lambda *_: self.sync_timer.start(0))
        for key, fn in (("Alt+Left", self.back.click), ("Alt+Right", self.forward.click),
                        ("Alt+Up", self.up.click), ("Ctrl+H", self.hidden.click),
                        ("Ctrl+L", lambda: self._focus(self.location)),
                        ("Ctrl+F", lambda: self._focus(self.search))):
            QShortcut(key, self).activated.connect(fn)

        last = self.settings.value("lastPdfFolder", "", type=str)
        downloads = QStandardPaths.writableLocation(QStandardPaths.DownloadLocation)
        if not last or not Path(last).is_dir():
            last = None if self.recent.rowCount() else (
                downloads if downloads and Path(downloads).is_dir() else str(Path.home()))
        self.navigate(last)
        self.search.setFocus()

    @staticmethod
    def _focus(field):
        field.setFocus()
        field.selectAll()

    def _places(self):
        def add(symbol, name, path):
            item = QListWidgetItem(icon(symbol), name, self.places)
            item.setData(Qt.UserRole, path)
            item.setToolTip(path or name)

        add("recent", "Recent", None)
        for symbol, name, location in (
            ("home", "Home", QStandardPaths.HomeLocation),
            ("downloads", "Downloads", QStandardPaths.DownloadLocation),
            ("document", "Documents", QStandardPaths.DocumentsLocation),
            ("desktop", "Desktop", QStandardPaths.DesktopLocation),
        ):
            path = QStandardPaths.writableLocation(location)
            if path and Path(path).is_dir():
                add(symbol, name, path)
        add("drive", "File system", "/")
        mounts = set()
        for volume in QStorageInfo.mountedVolumes():
            root = Path(volume.rootPath())
            if (volume.isReady() and str(root).startswith(("/mnt/", "/media/", "/run/media/"))
                    and mounts.isdisjoint(root.parents)):
                mounts.add(root)
                add("drive", root.name, str(root))

    def _place(self, item):
        self.navigate(item.data(Qt.UserRole))

    def _move(self, delta):
        self.navigate(self.history[self.position + delta], self.position + delta)

    def _up(self):
        self.navigate(str(Path(self.model.folder).parent))

    def _hidden(self, checked):
        flags = self.fs.filter()
        self.fs.setFilter(flags | QDir.Hidden if checked else flags & ~QDir.Hidden)

    def _enter_path(self):
        path = Path(os.path.expanduser(self.location.text()))
        if not path.is_absolute():
            path = Path(self.model.folder or Path.home()) / path
        if path.is_file():
            self._choose(path)
        else:
            self.navigate(os.path.abspath(path))

    def navigate(self, folder, position=None):
        if folder and (not Path(folder).is_dir() or not os.access(folder, os.R_OK | os.X_OK)):
            self.status.setText("Folder unavailable")
            return
        if position is not None:
            self.position = position
        elif self.position < 0 or folder != self.model.folder:
            self.position += 1
            self.history[self.position:] = [folder]
        self.back.setEnabled(self.position > 0)
        self.forward.setEnabled(self.position + 1 < len(self.history))
        self.up.setEnabled(bool(folder and folder != "/"))
        self.hidden.setEnabled(bool(folder))
        self.location.setText(folder or "")
        self.location.end(False)
        self.search.setPlaceholderText("Search this folder" if folder else "Search recent PDFs")
        self.search.clear()
        self.files.clearSelection()
        self.files.setCurrentIndex(QModelIndex())
        self.model.folder = folder
        self.model.setSourceModel(self.fs if folder else self.recent)
        root = self.fs.setRootPath(folder) if folder else QModelIndex()
        self.files.setRootIndex(self.model.mapFromSource(root))
        self.files.scrollToTop()
        self.places.setCurrentRow(next((i for i in range(self.places.count())
            if self.places.item(i).data(Qt.UserRole) == folder), -1))
        self._sync()
        self._selected()

    def _filter(self, text):
        self.model.query = text.strip().casefold()
        self.model.invalidate()
        self.files.setRootIndex(self.model.mapFromSource(self.fs.index(self.model.folder))
                                if self.model.folder else QModelIndex())
        self.files.setCurrentIndex(QModelIndex())
        self._sync()
        self._selected()

    def _sync(self, *_):
        root = self.files.rootIndex()
        count = self.model.rowCount(root)
        self.empty.setGeometry(self.files.viewport().rect())
        self.empty.setText("No matching files" if self.model.query else
                           "No PDFs or folders here" if self.model.folder else "No recent PDFs")
        self.empty.setVisible(count == 0)
        current = self.files.currentIndex()
        if current.isValid() and current.parent() != root:
            self.files.setCurrentIndex(QModelIndex())
        if count and not self.files.currentIndex().isValid():
            first = self.model.index(0, 0, root)
            if self.model.folder and self.recent.rowCount() and not self.model.query:
                last = self.recent.item(0).data(Qt.UserRole)
                if str(Path(last).parent) == self.model.folder:
                    index = self.model.mapFromSource(self.fs.index(last))
                    if index.isValid() and index.parent() == root:
                        first = index
            self.files.setCurrentIndex(first)

    def _selected(self, *_):
        self.timer.stop()
        index = self.files.currentIndex()
        self.open_button.setEnabled(index.isValid())
        self.open_button.setText("Open PDF")
        self.thumbnail.setPixmap(icon("document", "#798ba8").pixmap(52, 52))
        self.caption.setText("Select a PDF")
        self.details.clear()
        self.status.setText("")
        if not index.isValid():
            return
        info = self.model.info(index)
        self.status.setText(info.fileName())
        self.caption.setText(info.fileName())
        if info.isDir():
            self.open_button.setText("Open folder")
            self.thumbnail.setPixmap(icon("folder", "#85b7ff").pixmap(62, 62))
            self.details.setText("Folder")
        else:
            if self.preview.isVisibleTo(self):
                self.timer.start(90)
            if self.multiple:
                count = len(self.files.selectedIndexes())
                self.open_button.setText(f"Add {count} PDFs" if count > 1 else "Add PDF")
                self.status.setText("Ctrl or Shift to select multiple PDFs")

    def _render(self):
        index = self.files.currentIndex()
        if not index.isValid():
            return
        info = self.model.info(index)
        doc = QPdfDocument()
        error = doc.load(info.absoluteFilePath())
        if error == QPdfDocument.Error.IncorrectPassword:
            self.details.setText("Password protected")
            return
        if error != QPdfDocument.Error.None_ or not doc.pageCount():
            self.details.setText("Preview unavailable")
            return
        size = doc.pagePointSize(0)
        size.scale(190, 252, Qt.KeepAspectRatio)
        image = doc.render(0, size.toSize() * 2)
        paper = QPixmap(image.size())
        paper.fill(Qt.white)
        with QPainter(paper) as painter:
            painter.drawImage(0, 0, image)
        paper.setDevicePixelRatio(2)
        self.thumbnail.setPixmap(paper)
        pages = doc.pageCount()
        self.details.setText(f"{pages} page{'s' if pages != 1 else ''}   ·   {_fmt_size(info.size())}")

    def _activate(self, *_):
        index = self.files.currentIndex()
        if index.isValid() and index.parent() == self.files.rootIndex():
            if self.multiple and not self.model.info(index).isDir():
                selected = sorted(self.files.selectedIndexes(), key=lambda item: item.row())
                paths = [self.model.info(item).absoluteFilePath() for item in selected
                         if self.model.info(item).isFile()]
                if paths:
                    self.result_paths = paths
                    self.result_path = paths[0]
                    self.accept()
                    return
            self._choose(Path(self.model.info(index).absoluteFilePath()))

    def _choose(self, path):
        if path.is_dir():
            self.navigate(str(path))
            self.files.setFocus()
        elif path.suffix.lower() == ".pdf" and path.is_file():
            self.result_path = str(path)
            self.result_paths = [str(path)]
            self.accept()
        else:
            self.status.setText("Choose an existing PDF file")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        visible = self.width() >= 795
        if visible == self.preview.isHidden():
            self.preview.setVisible(visible)
            self._selected()
        self.empty.setGeometry(self.files.viewport().rect())

    @classmethod
    def choose(cls, parent, title="Open PDF"):
        picker = cls(parent, title)
        try:
            return picker.result_path if picker.exec() else ""
        finally:
            picker.deleteLater()
