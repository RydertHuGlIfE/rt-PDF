"""In-window forms for the offline PDF toolkit."""
import json
import sys
from pathlib import Path

from PySide6.QtCore import QProcess, Qt, Signal
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QFrame,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QPushButton, QScrollArea,
    QStackedWidget, QVBoxLayout, QWidget,
)
from pypdf import PdfReader

from ui_icons import icon
from split_dialog import SplitOptions

TOOLS = {
    "merge": ("Merge PDFs", "Combine documents in reading order."),
    "split": ("Split PDF", "Divide a document by cut points or page ranges."),
    "compress": ("Compress PDF", "Shrink a scan or fit a submission limit."),
    "pages": ("Extract or delete pages", "Keep a chapter or remove unwanted pages."),
    "rotate": ("Rotate pages", "Turn selected pages by a quarter or half turn."),
    "handout": ("Lecture handout", "Print two or four slides on each A4 sheet."),
    "text": ("Export study text", "Save selectable text as a plain-text file."),
    "images": ("PDF to images", "Export pages as PNG or JPEG images."),
    "convert": ("Images to PDF", "Collect photos or scans into one document."),
    "security": ("Protect or unlock PDF", "Set or remove a document password."),
}


class ToolPage(QStackedWidget):
    backRequested = Signal()
    openResult = Signal(str)
    pdfsCreated = Signal(list)

    def __init__(self, tool, parent=None):
        super().__init__(parent)
        self.tool = tool
        self.files = []
        self.result = None
        self.split_options = None
        self.process = None
        self.picker = None
        self.setStyleSheet("""
            QScrollArea, QWidget#ToolPage { background: #121418; border: 0; }
            QLabel { color: #dee1e8; }
            QLabel#Heading { font-size: 23px; font-weight: 700; }
            QWidget#Form { background: #1c1e24; border: 1px solid #343740; border-radius: 10px; }
            QPushButton, QLineEdit, QComboBox, QDoubleSpinBox, QListWidget {
                color: #e6e8ee; background: #272a32; padding: 6px 10px;
                border: 1px solid #41454f; border-radius: 6px;
            }
            QPushButton:hover, QPushButton:focus { border-color: #6d9fff; }
            QPushButton:disabled { color: #888c96; }
            QPushButton#Back { background: transparent; border: 0; color: #bed0ee; padding: 6px 4px; }
            QPushButton#Back:hover, QPushButton#Back:focus { background: #242c38; color: white; }
            QPushButton#Primary { background: #275dc7; color: white; }
            QPushButton#Primary:disabled { background: #282b33; color: #9399a5; }
        """)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.addWidget(scroll)
        page = QWidget()
        page.setObjectName("ToolPage")
        scroll.setWidget(page)
        outer = QVBoxLayout(page)
        outer.setContentsMargins(24, 14, 24, 24)
        content = QWidget()
        outer.addWidget(content, 0, Qt.AlignmentFlag.AlignHCenter)
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(10)
        self.back_button = QPushButton(icon("back"), " Back to PDF tools")
        self.back_button.setObjectName("Back")
        self.back_button.setToolTip("Back to PDF tools (Esc)")
        self.back_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.back_button.clicked.connect(self.backRequested.emit)
        # The hidden form must yield Esc to the picker or overwrite prompt.
        QShortcut("Esc", self.back_button).activated.connect(self.back_button.click)
        column.addWidget(self.back_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.form = QFrame()
        self.form.setObjectName("Form")
        self.form.setMaximumWidth(720)
        column.addWidget(self.form)
        self.form.setMinimumWidth(420)
        outer.addStretch()
        layout = QVBoxLayout(self.form)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(14)
        title, description = TOOLS[tool]
        heading = QLabel(title)
        heading.setObjectName("Heading")
        title_row = QHBoxLayout()
        mark = QLabel()
        mark.setPixmap(icon(tool).pixmap(24, 24))
        title_row.addWidget(mark)
        title_row.addWidget(heading, 1)
        layout.addLayout(title_row)
        layout.addWidget(QLabel(description))

        row = QHBoxLayout()
        self.input_label = QLabel("No file selected")
        self.input_label.setWordWrap(True)
        row.addWidget(self.input_label, 1)
        browse = QPushButton("Choose files…" if self.multiple else "Choose file…")
        browse.clicked.connect(self.choose_input)
        row.addWidget(browse)
        layout.addLayout(row)
        if self.multiple:
            self.order = QListWidget()
            self.order.setDragDropMode(QListWidget.DragDropMode.InternalMove)
            self.order.setToolTip("Drag files into the desired page order.")
            self.order.setMaximumHeight(150)
            layout.addWidget(self.order)
        self.fields = QFormLayout()
        self.fields.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        layout.addLayout(self.fields)
        self._build_fields()
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        footer = QHBoxLayout()
        self.open_btn = QPushButton("Open result")
        self.open_btn.clicked.connect(lambda: self.openResult.emit(self.result))
        self.open_btn.hide()
        footer.addWidget(self.open_btn)
        footer.addStretch()
        self.run_button = QPushButton("Choose output folder…" if self.folder_output else "Save as…")
        self.run_button.setObjectName("Primary")
        self.run_button.setEnabled(False)
        self.run_button.clicked.connect(self.choose_output)
        footer.addWidget(self.run_button)
        layout.addLayout(footer)

    @property
    def multiple(self):
        return self.tool in {"convert", "merge"}

    @property
    def folder_output(self):
        return self.tool in {"images", "split"}

    def _combo(self, label, items):
        box = QComboBox()
        for title, value in items:
            box.addItem(title, value)
        self.fields.addRow(label, box)
        return box

    def _build_fields(self):
        t = self.tool
        if t == "compress":
            self.mode = self._combo("Compression", [("Balanced", "medium"), ("Strong", "strong"),
                                                      ("Lossless", "lossless"), ("Target size", "target")])
            self.target = QDoubleSpinBox()
            self.target.setDecimals(3)
            self.target.setRange(0.001, 1048576)
            self.target.setValue(2)
            self.target.setSuffix(" MiB")
            self.fields.addRow("Maximum size", self.target)
            self.fields.setRowVisible(self.target, False)
            self.mode.currentIndexChanged.connect(
                lambda: self.fields.setRowVisible(self.target, self.mode.currentData() == "target"))
        elif t == "pages":
            self.mode = self._combo("Action", [("Extract pages", "extract"), ("Delete pages", "delete")])
        elif t == "rotate":
            self.mode = self._combo("Rotation", [("90° clockwise", 90), ("180°", 180), ("90° counterclockwise", 270)])
        elif t == "handout":
            self.mode = self._combo("Pages per sheet", [("2 · portrait", 2), ("4 · landscape", 4)])
        elif t == "images":
            self.mode = self._combo("Format", [("PNG", "png"), ("JPEG", "jpg")])
            self.dpi = self._combo("Resolution", [(f"{n} DPI", n) for n in (150, 300, 96)])
        elif t == "security":
            self.mode = self._combo("Action", [("Protect with AES-256", True), ("Remove password", False)])
            self.password = QLineEdit()
            self.password.setEchoMode(QLineEdit.EchoMode.Password)
            self.fields.addRow("Password", self.password)
        if t in {"pages", "rotate", "text", "images"}:
            self.ranges = QLineEdit()
            self.ranges.setPlaceholderText("e.g. 1–3, 5" if t == "pages" else "All pages")
            self.fields.addRow("Page range", self.ranges)

    def _pick(self, dialog, callback):
        # Qt's filesystem browser is a regular child of this tab, even on Wayland.
        dialog.setWindowFlags(Qt.WindowType.Widget)
        self.picker = dialog
        self.addWidget(dialog)
        self.setCurrentWidget(dialog)

        def finish(accepted):
            paths = dialog.selectedFiles() if accepted else []
            self.setCurrentIndex(0)
            self.removeWidget(dialog)
            dialog.deleteLater()
            self.picker = None
            if paths:
                try:
                    callback(paths)
                except (ValueError, OSError) as error:
                    self.status.setText(str(error))
        dialog.finished.connect(finish)

    def choose_input(self):
        dialog = QFileDialog(self, "Choose input", str(Path.home()))
        dialog.setOption(QFileDialog.Option.DontUseNativeDialog)
        dialog.setFileMode(QFileDialog.FileMode.ExistingFiles if self.multiple else QFileDialog.FileMode.ExistingFile)
        dialog.setNameFilter("Images (*.png *.jpg *.jpeg *.bmp *.webp)" if self.tool == "convert" else "PDF files (*.pdf)")
        self._pick(dialog, self.set_files)

    def set_files(self, files):
        if self.tool == "merge" and len(files) < 2:
            raise ValueError("Choose at least two PDFs to merge.")
        if self.tool == "split":
            try:
                total = len(PdfReader(files[0]).pages)
            except Exception as error:
                raise ValueError(f"Could not read this PDF. {error}") from error
            if total < 2:
                raise ValueError("Choose a document with at least two pages.")
            if self.split_options:
                self.fields.removeRow(self.split_options)
            self.split_options = SplitOptions(files[0], total)
            self.fields.addRow(self.split_options)
        self.files = files
        self.input_label.setTextFormat(Qt.TextFormat.PlainText)
        self.input_label.setText(f"{len(files)} files · drag to reorder" if self.multiple else Path(files[0]).name)
        if self.multiple:
            self.order.clear()
            for file in files:
                self.order.addItem(Path(file).name)
                item = self.order.item(self.order.count() - 1)
                item.setData(Qt.ItemDataRole.UserRole, file)
                item.setToolTip(file)
        self.run_button.setEnabled(True)
        self.open_btn.hide()
        self.status.clear()

    def _options(self):
        t = self.tool
        options = {}
        if t in {"pages", "text", "images", "rotate"}:
            options["range_str"] = self.ranges.text().strip().replace("–", "-")
        if t == "pages":
            if not options["range_str"]:
                raise ValueError("Enter the pages to extract or delete.")
            options["mode"] = self.mode.currentData()
        elif t == "images":
            options.update(fmt=self.mode.currentData(), dpi=self.dpi.currentData())
        elif t == "rotate":
            options["angle"] = self.mode.currentData()
        elif t == "handout":
            options["per_sheet"] = self.mode.currentData()
        elif t == "split":
            options = self.split_options.parameters()
        elif t == "security":
            options.update(protect=self.mode.currentData(), password=self.password.text())
        elif t == "compress":
            if self.mode.currentData() == "target":
                options["target_size_mb"] = self.target.value()
            else:
                options["level"] = self.mode.currentData()
        return options

    def choose_output(self):
        try:
            options = self._options()
        except ValueError as error:
            self.status.setText(str(error))
            return
        first = Path(self.files[0])
        dialog = QFileDialog(self, "Choose destination", str(first.parent))
        dialog.setOption(QFileDialog.Option.DontUseNativeDialog)
        if self.folder_output:
            dialog.setFileMode(QFileDialog.FileMode.Directory)
            dialog.setOption(QFileDialog.Option.ShowDirsOnly)
        else:
            ext = "txt" if self.tool == "text" else "pdf"
            dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
            dialog.setOption(QFileDialog.Option.DontConfirmOverwrite)
            dialog.setDefaultSuffix(ext)
            dialog.setNameFilter(f"{ext.upper()} files (*.{ext})")
            dialog.selectFile(f"{first.stem}_{self.tool}.{ext}")
        self._pick(dialog, lambda paths: self._confirm_output(paths[0], options))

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

    def _start(self, destination, options, replace_existing=False):
        files = self.files
        if self.multiple:
            files = [self.order.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.order.count())]
        job = dict(tool=self.tool, files=files, destination=destination, options=options,
                   replace_existing=replace_existing)
        self.open_btn.hide()
        self.status.setText("Working…")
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

    def _process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.status.setText(self.process.errorString())
            self.form.setEnabled(True)
            self.process.deleteLater()
            self.process = None

    def _finished(self, exit_code, exit_status):
        self.form.setEnabled(True)
        try:
            reply = json.loads(bytes(self.process.readAllStandardOutput()))
        except ValueError:
            reply = {"error": "The PDF operation stopped before it finished."}
        self.process = None
        if "error" in reply:
            self.status.setText(reply["error"])
            return
        self.status.setText(reply["message"])
        if self.tool not in {"images", "text"} and not (self.tool == "security" and self.mode.currentData()):
            self.result = reply["paths"][0]
            self.pdfsCreated.emit(reply["paths"])
            self.open_btn.setText("Open first PDF" if len(reply["paths"]) > 1 else "Open result")
            self.open_btn.show()
