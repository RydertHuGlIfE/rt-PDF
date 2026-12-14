"""Local PDF tools. Preview the input and name the output before starting a job."""
import json
import sys
from pathlib import Path

from PySide6.QtCore import QProcess, Qt, Signal, QSize, QSettings, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QImage, QImageReader, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractSpinBox, QApplication, QBoxLayout, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QListWidgetItem, QProgressBar, QPushButton, QScrollArea, QSizePolicy,
    QSpinBox, QStackedWidget, QVBoxLayout, QWidget,
)

from newui import ReorderList
from pdf_ops import add_lecture_sheet, expand_ranges_to_indices, parse_page_ranges, revision_entries, stamp_page
from split_dialog import ChoiceBar, SplitOptions
from ui_icons import icon


TOOLS = {
    "merge": ("Merge PDFs", "Combine files in the order you choose."),
    "split": ("Split & extract", "Save sections together or as separate PDFs."),
    "compress": ("Compress PDF", "Reduce file size or set an upload limit."),
    "export": ("Export & study", "Images, text, revision notes and lecture handouts."),
    "convert": ("Images to PDF", "Turn photos and scans into one document."),
    "stamp": ("Page numbers & watermark", "Number pages or add a text watermark."),
    "security": ("PDF password", "Set a password or unlock a PDF you own."),
}

STYLE = """
    QScrollArea, QWidget#ToolPage { background: #111318; border: 0; }
    QLabel { color: #d9dfeb; font-size: 13px; }
    QLabel#Heading { color: #f4f6fa; font-size: 24px; font-weight: 700; }
    QLabel#Muted { color: #9da9ba; }
    QLabel#Excerpt { color: #dce8fb; padding: 5px 8px; border-left: 2px solid #e9bd57; }
    QLabel#Section { color: #e9edf5; font-size: 15px; font-weight: 600; }
    QFrame#Panel { background: #191c23; border: 1px solid #303541; border-radius: 9px; }
    QStackedWidget#Inputs { background: transparent; }
    QFrame#Source { background: #141820; border: 1px dashed #43536a; border-radius: 9px; }
    QFrame#Divider { background: #303947; }
    QWidget#ChoiceBar { background: #10141c; border: 1px solid #303949; border-radius: 8px; }
    QPushButton#Choice { color: #b5bfd0; background: transparent; border-color: transparent; padding: 6px 4px; }
    QPushButton#Choice:hover { color: white; background: #202939; }
    QPushButton#Choice:checked { color: #f2f7ff; background: #254574; border-color: #4174b9; }
    QPushButton#Choice:focus { border-color: #a7ceff; }
    QLabel#Extension { color: #b3c5e2; background: #222b39; border-left: 1px solid #363e4e;
        border-top-right-radius: 5px; border-bottom-right-radius: 5px; }
    QPushButton, QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QListWidget {
        color: #e6ebf4; background: #242a35; padding: 7px 9px;
        font-size: 13px; border: 1px solid #363e4e; border-radius: 6px;
    }
    QLineEdit, QListWidget { background: #11151c; }
    QComboBox QAbstractItemView { background: #242a35; color: white; selection-background-color: #31578a; }
    QListWidget::item { padding: 6px; }
    QListWidget::item:selected { background: #284369; color: white; }
    QPushButton:hover, QPushButton:focus, QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border-color: #6d9fff; }
    QPushButton:disabled { color: #7c8695; }
    QPushButton#Link { background: transparent; color: #aecfff; padding: 5px; border: 0; }
    QPushButton#Link:hover, QPushButton#Link:focus { background: #242e3d; }
    QPushButton#Primary { background: #2866d5; border-color: #3876e4; color: white; font-weight: 600; }
    QPushButton#Primary:hover { background: #3476e8; }
    QPushButton#Primary:disabled { background: #262e3b; border-color: #323b4b; color: #8d9ab0; }
    QProgressBar { border: none; background: #222b39; }
    QProgressBar::chunk { background: #69a8fc; }
    QScrollBar:vertical { width: 7px; background: transparent; }
    QScrollBar::handle:vertical { background: #414853; border-radius: 3px; min-height: 28px; }
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
"""


def label(text, style="Muted"):
    widget = QLabel(text)
    widget.setObjectName(style)
    widget.setTextFormat(Qt.PlainText)
    widget.setWordWrap(True)
    return widget


def button(title, action, symbol=None, style=""):
    btn = QPushButton(title)
    btn.setObjectName(style)
    btn.setCursor(Qt.PointingHandCursor)
    if symbol:
        btn.setIcon(icon(symbol))
    btn.clicked.connect(action)
    return btn


def pdf_preview(page, width, height):
    import pymupdf

    scale = min(width / page.rect.width, height / page.rect.height)
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale * 2, scale * 2), alpha=False)
    image = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888)
    result = QPixmap.fromImage(image)
    result.setDevicePixelRatio(2)
    return result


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


class OutputName(QLineEdit):
    """Keep the generated extension visible and out of the editable name."""
    def __init__(self):
        super().__init__()
        self.setAccessibleName("Output file name")
        self.setPlaceholderText("File name")
        self.extension = QLabel(self)
        self.extension.setObjectName("Extension")
        self.extension.setAlignment(Qt.AlignCenter)
        self.extension.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setTextMargins(0, 0, 48, 0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.extension.setGeometry(self.width() - 49, 1, 48, self.height() - 2)


class ToolPage(QStackedWidget):
    backRequested = Signal()
    openResult = Signal(str)
    pdfsCreated = Signal(list)

    def __init__(self, tool, parent=None):
        super().__init__(parent)
        self.tool = tool
        self.files = []
        self.pages = 0
        self.preview_page = 0
        self.preview_key = None
        self.result = None
        self.split_options = None
        self.process = None
        self.picker = None
        self.destination = None
        self.settings = QSettings("rt-PDF", "rt-PDF")
        self.setAcceptDrops(True)
        self.setStyleSheet(STYLE)
        self.scroll = scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.addWidget(scroll)
        page = QWidget()
        page.setObjectName("ToolPage")
        scroll.setWidget(page)
        outer = QHBoxLayout(page)
        outer.setContentsMargins(24, 12, 24, 14)
        content = QWidget()
        content.setMaximumWidth(940)
        outer.addWidget(content)
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(8)
        self.header = QBoxLayout(QBoxLayout.TopToBottom)
        column.addLayout(self.header)
        self.back_button = button(" Back to PDF tools", self.backRequested.emit, "back", "Link")
        self.back_button.setToolTip("Back to PDF tools (Esc)")
        self.back_button.setAccessibleName("Back to PDF tools")
        QShortcut("Esc", self.back_button).activated.connect(self.back_button.click)
        self.header.addWidget(self.back_button, 0, Qt.AlignLeft)
        title, description = TOOLS[tool]
        heading = QHBoxLayout()
        self.mark = QLabel()
        self.mark.setPixmap(icon(tool, "#8abaff").pixmap(29, 29))
        heading.addWidget(self.mark)
        heading.addWidget(label(title, "Heading"), 1)
        self.header.addLayout(heading)
        self.description = label(description)
        column.addWidget(self.description)
        column.addSpacing(4)

        self.form = QWidget()
        column.addWidget(self.form)
        self.columns = QBoxLayout(QBoxLayout.LeftToRight, self.form)
        self.columns.setContentsMargins(0, 0, 0, 0)
        self.columns.setSpacing(16)
        self._build_source()
        self._build_settings()
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setFixedHeight(3)
        self.progress.hide()
        column.addWidget(self.progress)
        self.status = label("")
        column.addWidget(self.status)
        result_row = QHBoxLayout()
        self.open_btn = button("Open PDF", lambda: self.openResult.emit(self.result), "document")
        self.show_folder = button("Show folder", self._reveal, "folder")
        result_row.addWidget(self.open_btn)
        result_row.addWidget(self.show_folder)
        result_row.addStretch()
        column.addLayout(result_row)
        column.addStretch()
        self._refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, "columns"):
            return
        short = self.height() < 640
        self.header.setDirection(QBoxLayout.LeftToRight if short else QBoxLayout.TopToBottom)
        self.header.setStretch(1, int(short))
        self.mark.setVisible(not short)
        self.description.setVisible(not short)
        self.back_button.setText("" if short else " Back to PDF tools")
        compact = self.width() < 740
        self.columns.setDirection(QBoxLayout.TopToBottom if compact else QBoxLayout.LeftToRight)
        if hasattr(self, "cover"):
            self.cover.setMinimumHeight(84 if compact else 236)
            self._size_source()
            if self.files:
                self._queue_preview()

    def _size_source(self):
        # A stack normally reserves space for its tallest child, even when hidden.
        compact = self.width() < 740 and self.files and not self.multiple
        self.source.setMaximumHeight(194 if compact else 16777215)

    @property
    def multiple(self):
        return self.tool in ("merge", "convert")

    def _build_source(self):
        panel = QFrame()
        panel.setObjectName("Source")
        self.columns.addWidget(panel, 5)
        left = QVBoxLayout(panel)
        left.setContentsMargins(18, 18, 18, 18)
        left.setSpacing(12)
        self.source = QStackedWidget()
        self.source.setObjectName("Inputs")
        left.addWidget(self.source)
        empty = QWidget()
        self.source.addWidget(empty)
        prompt = QVBoxLayout(empty)
        prompt.setSpacing(12)
        prompt.addStretch()
        kind = "images" if self.tool == "convert" else "PDFs" if self.multiple else "a PDF"
        self.choose = button("Choose " + kind, self.choose_input, "open", "Primary")
        self.choose.setMinimumSize(155, 40)
        prompt.addWidget(self.choose, 0, Qt.AlignCenter)
        prompt.addWidget(label(f"or drop {kind} here"), 0, Qt.AlignCenter)
        if self.tool != "convert":
            recent = self.settings.value("recentFiles", [], type=list)
            paths = [p for p in recent if Path(p).is_file()][:3]
            if paths:
                prompt.addSpacing(10)
                prompt.addWidget(label("Recent PDFs"), 0, Qt.AlignCenter)
                for path in paths:
                    select = button("", lambda checked=False, p=path: self._add([p]), "document", "Link")
                    select.setText(select.fontMetrics().elidedText(Path(path).name, Qt.ElideMiddle, 210).replace("&", "&&"))
                    select.setToolTip(path)
                    prompt.addWidget(select, 0, Qt.AlignCenter)
        prompt.addStretch()

        selected = QWidget()
        self.source.addWidget(selected)
        area = QVBoxLayout(selected)
        area.setContentsMargins(0, 0, 0, 0)
        area.setSpacing(12)
        self.input_label = label("") if self.multiple else FilenameLabel()
        self.input_label.setObjectName("Section")
        area.addWidget(self.input_label)
        self.details = label("")
        area.addWidget(self.details)
        self.preview_timer = QTimer(self)
        self.preview_timer.setSingleShot(True)
        self.preview_timer.timeout.connect(self._preview)
        if self.multiple:
            self.order = ReorderList()
            self.order.setIconSize(QSize(38, 48))
            self.order.setMinimumHeight(206)
            self.order.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.order.setTextElideMode(Qt.ElideMiddle)
            self.order.model().rowsMoved.connect(self._refresh)
            area.addWidget(self.order, 1)
            delete = QShortcut("Delete", self.order)
            delete.setContext(Qt.WidgetShortcut)
            delete.activated.connect(self._remove)
            buttons = QHBoxLayout()
            buttons.addWidget(button("Add more", self.choose_input, "new"))
            buttons.addStretch()
            buttons.addWidget(button("Remove", self._remove, "close"))
            area.addLayout(buttons)
        else:
            self.cover = QLabel()
            self.cover.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
            self.cover.setAlignment(Qt.AlignCenter)
            self.cover.setMinimumHeight(236)
            area.addWidget(self.cover, 1)
            nav = QHBoxLayout()
            nav.setSpacing(6)
            self.prev_page = button("", lambda: self._step(-1), "back", "Link")
            self.next_page = button("", lambda: self._step(1), "forward", "Link")
            self.prev_page.setAccessibleName("Previous preview page")
            self.next_page.setAccessibleName("Next preview page")
            self.page_number = QLabel()
            nav.addWidget(self.prev_page)
            nav.addWidget(self.page_number)
            nav.addWidget(self.next_page)
            nav.addStretch()
            nav.addWidget(button("Change PDF", self.choose_input, "open"))
            area.addLayout(nav)

    def _build_settings(self):
        panel = QFrame()
        panel.setObjectName("Panel")
        self.columns.addWidget(panel, 6, Qt.AlignTop)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)
        self.fields = QFormLayout()
        self.fields.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.fields.setVerticalSpacing(9)
        self.fields.setHorizontalSpacing(14)
        self._build_fields()
        if self.fields.rowCount():
            heading = {"split": "Split method", "export": "Format"}.get(self.tool, "Options")
            layout.addWidget(label(heading, "Section"))
        layout.addLayout(self.fields)
        if self.fields.rowCount():
            layout.addSpacing(2)
            divider = QFrame()
            divider.setFixedHeight(1)
            divider.setObjectName("Divider")
            layout.addWidget(divider)
        output = QHBoxLayout()
        output.addWidget(label("Output", "Section"))
        self.summary = label("")
        self.summary.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        output.addWidget(self.summary, 1)
        layout.addLayout(output)
        choices = [("ZIP archive", "zip"), ("Separate files", "folder")]
        if self.tool == "split":
            choices.append(("One PDF", "single"))
        self.delivery = ChoiceBar(choices)
        self.delivery.changed.connect(self._refresh)
        layout.addWidget(self.delivery)
        self.filename = OutputName()
        self.filename.textEdited.connect(self._clear_result)
        self.extension = self.filename.extension
        layout.addWidget(self.filename)
        location = QHBoxLayout()
        self.folder = button("", self._choose_folder, "folder", "Link")
        self.folder.setStyleSheet("text-align: left; padding-left: 0;")
        self.folder.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        location.addWidget(self.folder, 1)
        self.change_folder = button("Change…", self._choose_folder, style="Link")
        self.change_folder.setAccessibleName("Change output folder")
        location.addWidget(self.change_folder)
        layout.addLayout(location)
        footer = QHBoxLayout()
        if self.tool == "export":
            self.copy_button = button("Copy text", self._copy_text)
            footer.addWidget(self.copy_button)
        self.run_button = button("Save", self.choose_output, style="Primary")
        self.run_button.setMinimumHeight(38)
        footer.addWidget(self.run_button, 1)
        layout.addLayout(footer)

    def _combo(self, title, choices):
        combo = QComboBox()
        for name, value in choices:
            combo.addItem(name, value)
        combo.currentIndexChanged.connect(self._refresh)
        self.fields.addRow(title, combo)
        return combo

    def _build_fields(self):
        if self.tool == "compress":
            self.mode = self._combo("Compression", [("Balanced", "medium"), ("Strong", "strong"),
                                                     ("Lossless", "lossless"), ("Target size", "target")])
            self.target = QDoubleSpinBox()
            self.target.setButtonSymbols(QAbstractSpinBox.PlusMinus)
            self.target.setDecimals(3)
            self.target.setRange(0.001, 1048576)
            self.target.setValue(2)
            self.target.setSuffix(" MiB")
            self.target.valueChanged.connect(self._refresh)
            self.fields.addRow("Maximum size", self.target)
        elif self.tool == "export":
            self.mode = QComboBox()
            self.mode.setAccessibleName("Export format")
            for title, value, symbol in (
                ("PNG images", "png", "images"), ("JPEG images", "jpg", "images"),
                ("Plain text", "txt", "text"), ("Revision notes", "notes", "spread"),
                ("Lecture sheets", "lecture", "handout"), ("A4 handout", "handout", "pages"),
            ):
                self.mode.addItem(icon(symbol), title, value)
            self.mode.currentIndexChanged.connect(self._range_changed)
            self.fields.addRow(self.mode)
            self.dpi = self._combo("Resolution", [(f"{n} DPI", n) for n in (150, 300, 96)])
            self.per_sheet = self._combo("Pages per sheet", [("2 · portrait", 2), ("4 · landscape", 4)])
            self.slides = ChoiceBar([("2 per sheet", 2), ("3 per sheet", 3)])
            self.slides.setCurrentIndex(1)
            self.slides.changed.connect(self._range_changed)
            self.fields.addRow(self.slides)
            self.lecture_indices = []
        elif self.tool == "security":
            self.mode = self._combo("Action", [("Set password", True), ("Remove password", False)])
            self.password = QLineEdit()
            self.password.setEchoMode(QLineEdit.Password)
            self.password.textChanged.connect(self._refresh)
            self.fields.addRow("Password", self.password)
        elif self.tool == "stamp":
            self.mode = self._combo("Page numbers", [("Bottom center", "center"), ("Bottom right", "right"),
                                                       ("Top right", "top"), ("Off", "none")])
            self.start = QSpinBox()
            self.start.setButtonSymbols(QAbstractSpinBox.PlusMinus)
            self.start.setRange(1, 999999)
            self.start.valueChanged.connect(self._refresh)
            self.fields.addRow("Start at", self.start)
            self.watermark = QLineEdit()
            self.watermark.setPlaceholderText("Optional text, e.g. DRAFT")
            self.watermark.setMaxLength(100)
            self.watermark.textChanged.connect(self._refresh)
            self.fields.addRow("Watermark", self.watermark)
        elif self.tool == "split":
            self.split_hint = label("Choose a PDF to preview split points.")
            self.fields.addRow(self.split_hint)
        if self.tool in ("export", "stamp"):
            self.ranges = QLineEdit()
            self.ranges.setPlaceholderText("All pages  ·  e.g. 1, 3–5")
            self.ranges.textChanged.connect(self._range_changed)
            self.fields.addRow("Pages", self.ranges)
        if self.tool == "export":
            self.study_hint = label("")
            self.fields.addRow(self.study_hint)
            self.excerpt = label("", "Excerpt")
            self.fields.addRow(self.excerpt)

    def _pick(self, dialog, callback):
        dialog.setWindowFlags(Qt.Widget)
        self.picker = dialog
        self.addWidget(dialog)
        self.setCurrentWidget(dialog)

        def finish(accepted):
            paths = []
            if accepted:
                paths = dialog.selectedFiles() if isinstance(dialog, QFileDialog) else dialog.result_paths
            self.setCurrentIndex(0)
            self.removeWidget(dialog)
            dialog.deleteLater()
            self.picker = None
            if paths:
                callback(paths)
        dialog.finished.connect(finish)

    def choose_input(self):
        if self.tool == "convert":
            folder = str(self.destination or Path.home())
            dialog = QFileDialog(self, "Choose images", folder)
            dialog.setOption(QFileDialog.DontUseNativeDialog)
            dialog.setFileMode(QFileDialog.ExistingFiles)
            dialog.setNameFilter("Images (*.png *.jpg *.jpeg *.bmp *.webp *.PNG *.JPG *.JPEG *.BMP *.WEBP)")
        else:
            from pdf_picker import PdfPicker
            dialog = PdfPicker(self, "Add PDFs" if self.multiple else "Choose a PDF", multiple=self.multiple)
        self._pick(dialog, self._add)
        if self.tool != "convert":
            dialog.search.setFocus()

    def _choose_folder(self):
        dialog = QFileDialog(self, "Choose output folder", str(self.destination or Path.home()))
        dialog.setOption(QFileDialog.DontUseNativeDialog)
        dialog.setFileMode(QFileDialog.Directory)
        dialog.setOption(QFileDialog.ShowDirsOnly)
        self._pick(dialog, self._set_folder)

    def _set_folder(self, paths):
        self.destination = Path(paths[0])
        self._refresh()

    def dragEnterEvent(self, event):
        if self.currentIndex() == 0 and not self.process and event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        if self.currentIndex() == 0 and not self.process:
            self._add([url.toLocalFile() for url in event.mimeData().urls()])
            event.acceptProposedAction()

    def _add(self, paths):
        try:
            self.set_files(paths)
        except (ValueError, RuntimeError, OSError) as error:
            self._set_status(str(error))
            self._scroll_to_result()

    def _remove(self):
        row = self.order.currentRow()
        if row < 0:
            return
        self.order.takeItem(row)
        self._refresh()

    def set_files(self, files):
        import pymupdf

        if not files or (not self.multiple and len(files) != 1):
            raise ValueError("Choose one PDF at a time.")
        inputs = []
        for path in map(Path, files):
            if not path.is_file():
                raise ValueError("Choose local files.")
            if self.tool == "convert":
                image = QImageReader(str(path))
                if path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".bmp", ".webp"} or not image.canRead():
                    raise ValueError(f"Unsupported image — {path.name}")
                count = 1
            else:
                if path.suffix.lower() != ".pdf":
                    raise ValueError("Choose PDF files.")
                with pymupdf.open(path) as doc:
                    if not doc.is_pdf or not len(doc):
                        raise ValueError(f"Invalid PDF — {path.name}")
                    if doc.needs_pass and self.tool != "security":
                        raise ValueError(f"Unlock {path.name} using PDF password first.")
                    count = len(doc)
                    locked = doc.needs_pass
                    if self.tool == "split":
                        try:
                            outline = doc.get_toc()
                        except (RuntimeError, ValueError):
                            outline = []  # Malformed bookmarks should not block manual extraction.
                if self.tool == "split" and count < 2:
                    raise ValueError("Choose a PDF with at least two pages.")
            inputs.append((str(path.absolute()), count))

        first = Path(inputs[0][0])
        if not self.multiple or not self.files:
            self.destination = first.parent
            self.filename.setText("")
        if self.tool != "convert":
            self.settings.setValue("lastPdfFolder", str(first.parent))
        if self.multiple:
            first_row = self.order.count()
            for path, count in inputs:
                item = QListWidgetItem(icon("images" if self.tool == "convert" else "document"), Path(path).name)
                item.setData(Qt.UserRole, path)
                item.setData(Qt.UserRole + 1, count)
                item.setToolTip(path)
                self.order.addItem(item)
            self.order.setCurrentRow(first_row)
        else:
            self.files = [str(first)]
            self.pages = inputs[0][1]
            self.preview_key = None
            self.preview_page = 0
            self.input_label.setText(first.name)
            self.input_label.setToolTip(str(first))
            size = first.stat().st_size
            size_text = f"{size / 1024**2:.1f} MiB" if size >= 1024**2 else f"{size / 1024:.1f} KiB"
            self.details.setText(f"{self.pages} page{'s' if self.pages != 1 else ''}   ·   {size_text}")
            if self.tool == "split":
                if self.split_options:
                    self.fields.removeRow(self.split_options)
                self.fields.setRowVisible(self.split_hint, False)
                self.split_options = SplitOptions(self.pages, self.delivery, outline)
                self.split_options.changed.connect(self._split_changed)
                self.split_options.split_bar.preview.connect(self._show_page)
                self.fields.insertRow(0, self.split_options)
            elif self.tool == "security":
                self.password.clear()
                self.mode.setCurrentIndex(1 if locked else 0)
            self.cover.clear()
            if hasattr(self, "ranges"):
                self._range_changed()
                return
        self._refresh()

    def _range_changed(self):
        try:
            if self.operation == "lecture":
                self.lecture_indices = expand_ranges_to_indices(self.ranges.text(), self.pages) or range(self.pages)
                self.preview_page = 0
            else:
                ranges = parse_page_ranges(self.ranges.text(), self.pages)
                self.preview_page = min(ranges)[0] - 1 if ranges and self.operation != "handout" else 0
        except ValueError:
            self.preview_page = 0  # _refresh shows a validation message.
            if self.operation == "lecture":
                self.lecture_indices = range(self.pages)
        self._refresh()

    def _split_changed(self):
        options = self.split_options
        parts = options.parts
        if parts:
            self.preview_page = parts[0][0] - 1 if options.radio_ranges.isChecked() else parts[0][1] - 1
        self._refresh()

    def _step(self, delta):
        self._show_page(self.preview_page + delta)

    def _show_page(self, index):
        self.preview_page = max(0, min(self.preview_count - 1, index))
        self._queue_preview()

    @property
    def preview_count(self):
        if self.operation == "lecture":
            n = self.slides.currentData()
            return (len(self.lecture_indices) + n - 1) // n
        return self.pages

    def _queue_preview(self):
        if self.multiple:
            self.preview_timer.start(16)
            return
        self.prev_page.setEnabled(self.preview_page > 0)
        self.next_page.setEnabled(self.preview_page + 1 < self.preview_count)
        prefix = "Sheet " if self.operation == "lecture" else ""
        self.page_number.setText(f"{prefix}{self.preview_page + 1} / {self.preview_count}")
        if self.split_options:
            self.split_options.split_bar.set_current(self.preview_page)
        key = (self.files[0], self.preview_page, self.width() < 740, self.operation)
        if self.operation == "lecture":
            key += (self.slides.currentData(), self.ranges.text())
        if self.tool == "stamp":
            key += (self.mode.currentIndex(), self.start.value(), self.ranges.text(), self.watermark.text())
        if key != self.preview_key:
            self.preview_key = key
            if self.operation == "notes":
                self.excerpt.clear()
                self.fields.setRowVisible(self.excerpt, False)
            self.preview_timer.start(75)

    def _preview(self):
        # Render one file at a time so a long merge list stays interactive.
        import pymupdf

        if not self.files:
            return
        item = None
        index = 0
        if self.multiple:
            for index in range(self.order.count()):
                item = self.order.item(index)
                if not item.data(Qt.UserRole + 2):
                    item.setData(Qt.UserRole + 2, True)
                    self.preview_timer.start(16)
                    break
            else:
                return
        try:
            path = self.files[index]
            if self.tool == "convert":
                reader = QImageReader(path)
                reader.setAutoTransform(True)
                reader.setScaledSize(reader.size().scaled(76, 96, Qt.KeepAspectRatio))
                pix = QPixmap.fromImage(reader.read())
            else:
                with pymupdf.open(path) as doc:
                    if doc.needs_pass:
                        self.cover.setPixmap(icon("security").pixmap(48, 48))
                        return
                    if self.operation == "lecture":
                        self._preview_lecture(doc)
                        return
                    sheet = doc[self.preview_page]
                    if self.operation == "notes":
                        entries = revision_entries(sheet)
                        page = self.preview_page + 1
                        if entries:
                            text = entries[0][0] or entries[0][1]
                            snippet = text[:110].rstrip() + ("…" if len(text) > 110 else "")
                            self.excerpt.setText(f"Page {page}   ·   {snippet}")
                        else:
                            self.excerpt.setText(f"No saved text marks on page {page}.")
                        self.fields.setRowVisible(self.excerpt, True)
                    elif self.tool == "stamp":
                        opts = self._options()
                        indices = expand_ranges_to_indices(opts["range_str"], len(doc))
                        if not indices or self.preview_page in indices:
                            offset = indices.index(self.preview_page) if indices else self.preview_page
                            stamp_page(sheet, opts["start"] + offset, opts["position"], opts["watermark"])
                    if item:
                        pix = pdf_preview(sheet, 38, 48)
                    else:
                        pix = pdf_preview(sheet, max(100, self.cover.width() - 4), 84 if self.width() < 740 else 236)
            if item:
                item.setIcon(QIcon(pix))
            else:
                self.cover.setPixmap(pix)
        except (OSError, RuntimeError, ValueError, IndexError):
            if not self.multiple:
                self.cover.setText("Preview unavailable")

    def _preview_lecture(self, doc):
        import pymupdf

        n = self.slides.currentData()
        start = self.preview_page * n
        indices = self.lecture_indices[start:start + n]
        # Only flatten annotations on this sheet's two or three pages.
        with pymupdf.open() as excerpt, pymupdf.open() as preview:
            for index in indices:
                excerpt.insert_pdf(doc, from_page=index, to_page=index, links=False)
            excerpt.bake()
            sheet = add_lecture_sheet(preview, excerpt, range(len(indices)), n, original=indices)
            self.cover.setPixmap(pdf_preview(sheet, 272, 84 if self.width() < 740 else 236))

    @property
    def operation(self):
        if self.tool != "export":
            return self.tool
        value = self.mode.currentData()
        return {"txt": "text", "jpg": "images", "png": "images"}.get(value, value)

    @property
    def folder_output(self):
        return self.batch and self.delivery.currentData() == "folder"

    def _options(self):
        op = self.operation
        if op == "compress":
            if self.mode.currentData() == "target":
                return {"target_size_mb": self.target.value()}
            return {"level": self.mode.currentData()}
        if op == "split":
            return self.split_options.parameters()
        if op == "security":
            if not self.password.text():
                raise ValueError("Enter a password.")
            return {"protect": self.mode.currentData(), "password": self.password.text()}
        if op == "handout":
            return {"per_sheet": self.per_sheet.currentData()}
        if op in ("images", "text", "notes", "lecture", "stamp"):
            options = {"range_str": self.ranges.text().strip().replace("–", "-")}
            if op == "images":
                options.update(fmt=self.mode.currentData(), dpi=self.dpi.currentData())
            elif op == "lecture":
                options.update(per_sheet=self.slides.currentData())
            elif op == "stamp":
                options.update(position=self.mode.currentData(), start=self.start.value(),
                               watermark=self.watermark.text().strip())
                if not options["watermark"] and options["position"] == "none":
                    raise ValueError("Add a watermark or enable page numbers.")
            return options
        return {}

    def _output_count(self):
        if self.tool == "split":
            return self.split_options.output_count()
        if self.operation == "images":
            return len(expand_ranges_to_indices(self.ranges.text(), self.pages)) or self.pages
        if self.operation in ("text", "notes", "stamp", "lecture"):
            parse_page_ranges(self.ranges.text(), self.pages)
        return 1

    def _set_status(self, text):
        self.status.setText(text)
        self.status.setVisible(bool(text))

    def _clear_result(self):
        self._set_status("")
        self.open_btn.hide()
        self.show_folder.hide()

    def _refresh_fields(self, op):
        if self.tool == "export":
            self.fields.setRowVisible(self.dpi, op == "images")
            self.fields.setRowVisible(self.per_sheet, op == "handout")
            self.fields.setRowVisible(self.slides, op == "lecture")
            self.fields.setRowVisible(self.ranges, op != "handout")
            self.copy_button.setVisible(op in ("text", "notes"))
            self.copy_button.setText("Copy notes" if op == "notes" else "Copy text")
            hints = {
                "notes": "Collect saved text highlights, underlines and sticky notes by page. Save your PDF edits first.",
                "lecture": "Print slides beside ruled space for notes. Each slide keeps its original page number.",
                "handout": "Fit the entire PDF onto fewer A4 sheets.",
                "text": "Copy or save selectable text with page numbers.",
            }
            self.study_hint.setText(hints.get(op, ""))
            self.fields.setRowVisible(self.study_hint, op in hints)
            self.fields.setRowVisible(self.excerpt, op == "notes" and bool(self.excerpt.text()))
        if op == "compress":
            self.fields.setRowVisible(self.target, self.mode.currentData() == "target")
        if op == "stamp":
            self.fields.setRowVisible(self.start, self.mode.currentData() != "none")

    def _refresh(self):
        op = self.operation
        self._clear_result()
        if self.multiple:
            items = [self.order.item(i) for i in range(self.order.count())]
            self.files = [item.data(Qt.UserRole) for item in items]
            self.pages = sum(item.data(Qt.UserRole + 1) for item in items)
            self.input_label.setText(f"{len(items)} file{'s' if len(items) != 1 else ''} · "
                                     f"{self.pages} page{'s' if self.pages != 1 else ''}")
            self.details.setText("Drag to reorder. Drop more files here to add them.")
        self.source.setCurrentIndex(int(bool(self.files)))
        self._size_source()
        self._refresh_fields(op)
        error = ""
        count = 1
        if self.files:
            try:
                count = self._output_count()
                self._options()
                if op == "merge" and len(self.files) < 2:
                    error = "Add another PDF to merge."
            except ValueError as exc:
                error = str(exc)
            self._queue_preview()
        self._refresh_output(op, count, error)

    def _refresh_output(self, op, count, error):
        self.batch = count > 1
        multiple_ranges = False
        if self.split_options:
            ranges = self.split_options.radio_ranges.isChecked()
            multiple_ranges = ranges and len(self.split_options.parts) > 1
            self.split_options.combine.setVisible(multiple_ranges)
            if not ranges and self.split_options.combine.isChecked():
                self.delivery.buttons["zip"].setChecked(True)
        self.delivery.setVisible(self.batch or multiple_ranges)
        ext = "pdf"
        if op == "images":
            ext = self.mode.currentData()
        elif op == "text":
            ext = "txt"
        elif op == "notes":
            ext = "md"
        if self.batch and not self.folder_output:
            ext = "zip"
        self.extension.setText("." + ext)
        self.filename.setVisible(not self.folder_output)
        self.extension.setVisible(not self.folder_output)
        self.folder.setEnabled(bool(self.files))
        self.change_folder.setVisible(bool(self.files))
        self.filename.setEnabled(bool(self.files))
        if self.files:
            suffix = {"merge": "merged", "compress": "compressed", "convert": "photos",
                      "stamp": "marked", "split": "parts" if self.batch else "extract"}.get(op, op)
            if op == "security":
                suffix = "protected" if self.mode.currentData() else "unlocked"
            if op == "split" and self.split_options.radio_ranges.isChecked() and not error and not self.batch:
                parts = self.split_options.parts
                if len(parts) == 1:
                    first, last = parts[0]
                    suffix = f"p{first}" if first == last else f"pp{first}-{last}"
            if not self.filename.isModified():
                self.filename.setText(f"{Path(self.files[0]).stem}_{suffix}")
            folder = str(self.destination)
            self.folder.setToolTip(folder)
            self.folder.setAccessibleName(f"Change output folder, currently {folder}")
            self.folder.setText(" " + self.folder.fontMetrics().elidedText(folder, Qt.ElideMiddle, 235).replace("&", "&&"))
        else:
            self.filename.clear()
            self.folder.setText("Same folder as input")
        self.summary.setText(error or self._output_summary(op, count))
        self.summary.setStyleSheet("color: #ffb09d;" if error else "")
        self.run_button.setEnabled(bool(self.files) and not error)
        if self.tool == "export":
            self.copy_button.setEnabled(self.run_button.isEnabled())
        action = {"pdf": "Save PDF", "txt": "Save text", "md": "Save notes", "zip": "Save ZIP"}.get(ext, "Save image")
        self.run_button.setText(f"Save {count} files" if self.folder_output else action)

    def _output_summary(self, op, count):
        if not self.files:
            message = "Add files to see the output." if self.multiple else "Choose a PDF to see the output."
        elif self.batch:
            noun = "PDFs" if op == "split" else "images"
            message = f"{count} separate {noun}" if self.folder_output else f"{count} {noun} in one ZIP"
        else:
            message = {"text": "One text file", "images": "One image", "notes": "Markdown notes"}.get(op, "One PDF")
            if self.multiple:
                message += f"  ·  {self.pages} page{'s' if self.pages != 1 else ''}"
            elif op in ("handout", "lecture"):
                per_sheet = self.per_sheet.currentData()
                sheets = self.preview_count if op == "lecture" else (self.pages + per_sheet - 1) // per_sheet
                message += f"  ·  {sheets} A4 sheet{'s' if sheets != 1 else ''}"
            elif op == "split":
                ranges = self.split_options.parts
                pages = sum(b - a + 1 for a, b in ranges)
                message += f"  ·  {pages} page{'s' if pages != 1 else ''}"
        return message

    def choose_output(self):
        try:
            options = self._options()
            if self.folder_output:
                self._start(str(self.destination), options)
                return
            stem = self.filename.text().strip()
            extension = self.extension.text()
            if stem.lower().endswith(extension):
                stem = stem[:-len(extension)]
            if not stem.strip() or Path(stem).name != stem or stem in (".", ".."):
                raise ValueError("Enter a filename without a folder path.")
            path = self.destination / (stem + extension)
            if any(path.resolve() == Path(f).resolve() or (path.exists() and path.samefile(f)) for f in self.files):
                raise ValueError("Choose a different name to keep the source file intact.")
            self._confirm_output(str(path), options)
        except (ValueError, OSError) as error:
            self._set_status(str(error))

    def _copy_text(self):
        try:
            self._output_count()
            self._start("", self._options(), clipboard=True)
        except ValueError as error:
            self._set_status(str(error))

    def _reveal(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self.result).parent)))

    def _confirm_output(self, destination, options):
        if self.folder_output or not Path(destination).exists():
            self._start(destination, options)
            return
        confirm = QWidget()
        layout = QVBoxLayout(confirm)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        prompt = QLabel(f"Replace the existing file?\n{destination}")
        prompt.setTextFormat(Qt.TextFormat.PlainText)
        prompt.setWordWrap(True)
        layout.addWidget(prompt)
        row = QHBoxLayout()
        cancel = QPushButton("Back")
        QShortcut("Esc", cancel).activated.connect(cancel.click)
        replace = QPushButton("Replace file")
        row.addWidget(cancel)
        row.addWidget(replace)
        layout.addLayout(row)

        def finish(approved):
            self.setCurrentIndex(0)
            self.removeWidget(confirm)
            confirm.deleteLater()
            if approved:
                self._start(destination, options, replace_existing=True)
        cancel.clicked.connect(lambda: finish(False))
        replace.clicked.connect(lambda: finish(True))
        self.addWidget(confirm)
        self.setCurrentWidget(confirm)
        cancel.setFocus()

    def _start(self, destination, options, replace_existing=False, *, clipboard=False):
        delivery = self.delivery.currentData() if self.batch else "single"
        if clipboard:
            delivery = "clipboard"
        job = dict(tool=self.operation, files=self.files, destination=destination, options=options,
                   replace_existing=replace_existing, delivery=delivery)
        self._clear_result()
        self._set_status("Working…")
        self.progress.show()
        self.form.setEnabled(False)
        # Saving continues if the user closes this tab.
        process = QProcess(QApplication.instance())
        self.process = process
        process.finished.connect(self._finished)
        process.finished.connect(process.deleteLater)
        process.errorOccurred.connect(self._process_error)
        process.start(sys.executable, [str(Path(__file__).with_name("tool_jobs.py"))])
        process.write(json.dumps(job).encode())
        process.closeWriteChannel()

    def _scroll_to_result(self):
        self.scroll.ensureWidgetVisible(self.show_folder if self.result and self.show_folder.isVisible()
                                       else self.status)

    def _process_error(self, error):
        if error == QProcess.FailedToStart:
            self.progress.hide()
            self._set_status(self.process.errorString())
            self.form.setEnabled(True)
            self.process.deleteLater()
            self.process = None

    def _finished(self, exit_code, exit_status):
        self.progress.hide()
        self.form.setEnabled(True)
        QTimer.singleShot(0, self, self._scroll_to_result)
        try:
            reply = json.loads(bytes(self.process.readAllStandardOutput()))
        except ValueError:
            reply = {"error": "The PDF operation stopped before it finished."}
        self.process = None
        if "error" in reply:
            self._set_status(reply["error"])
            return
        self._set_status(reply["message"])
        if "text" in reply:
            QApplication.clipboard().setText(reply["text"])
        if not reply["paths"]:
            return
        self.result = reply["paths"][0]
        self.show_folder.show()
        if self.result.lower().endswith(".pdf") and not (self.tool == "security" and self.mode.currentData()):
            if len(reply["paths"]) == 1:
                self.pdfsCreated.emit([self.result])
            self.open_btn.setText("Open first PDF" if len(reply["paths"]) > 1 else "Open PDF")
            self.open_btn.show()
