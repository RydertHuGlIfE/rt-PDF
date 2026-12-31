"""Print the active document, including its unsaved edits, through Qt."""
from copy import copy
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf
from PySide6.QtCore import QMarginsF, QRectF, QSize, QSizeF, Qt, QTimer
from PySide6.QtGui import QPageLayout, QPageSize, QPainter, QPixmap
from PySide6.QtPrintSupport import QPrinter, QPrinterInfo
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout,
    QGridLayout, QHBoxLayout, QLabel, QLineEdit, QProgressDialog, QSpinBox,
    QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from rt_pdf.printing.layout import PrintPlan, capture_view
from rt_pdf.tools.operations import expand_ranges_to_indices
from rt_pdf.ui.appearance import style
from rt_pdf.ui.material import ComboField, FORM, ShapeButton
from rt_pdf.ui.widgets import stepper


def _combo(*items):
    box = ComboField()
    box.setSizeAdjustPolicy(ComboField.AdjustToMinimumContentsLengthWithIcon)
    box.setMaxVisibleItems(10)
    for name, value in items:
        box.addItem(name, value)
    return box


def _label(text):
    label = QLabel(text)
    label.setObjectName("Muted")
    label.setTextFormat(Qt.PlainText)
    return label


def _form(parent):
    layout = QFormLayout(parent)
    layout.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(10)
    return layout


class PrintDialog(QDialog):
    """Keep layout controls usable independently of the printer's driver UI."""

    def __init__(self, parent, viewer, doc):
        super().__init__(parent)
        self.source = Path(viewer.current_pdf_path)
        self.doc = doc
        self.current = viewer.current_page
        self.view = capture_view(viewer, doc)
        self.sheet = 0
        self.plan = None
        self.printer = None
        self.setWindowTitle(f"Print {self.source.name}")
        style(self, FORM + """
            QLabel#Paper { background: #151219; border-radius: 18px; }
            QStackedWidget { background: transparent; }
            QComboBox { padding-right: 34px; combobox-popup: 0; }
            QCheckBox { spacing: 8px; min-height: 28px; }
            QSpinBox QLineEdit, QDoubleSpinBox QLineEdit { padding: 0; background: transparent; }
        """)
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(14)
        header = QHBoxLayout()
        title = QLabel("Print")
        title.setObjectName("Title")
        header.addWidget(title)
        header.addStretch()
        name = _label(self.fontMetrics().elidedText(self.source.name, Qt.ElideMiddle, 460))
        name.setToolTip(self.source.name)
        header.addWidget(name)
        root.addLayout(header)
        body = QHBoxLayout()
        body.setSpacing(22)
        root.addLayout(body, 1)
        body.addLayout(self._preview_column(), 1)
        controls = QVBoxLayout()
        controls.setSpacing(12)
        body.addLayout(controls)
        self.destination = _combo(("Print to File (PDF)", ""))
        for name in QPrinterInfo.availablePrinterNames():
            self.destination.addItem(name, name)
        self.destination.setCurrentIndex(max(0, self.destination.findData(QPrinterInfo.defaultPrinterName())))
        destinations = _form(None)
        destinations.addRow("Destination", self.destination)
        controls.addLayout(destinations)

        self.tabs = QButtonGroup(self)
        self.panel = QStackedWidget()
        self.panel.setMinimumWidth(360)
        buttons = QHBoxLayout()
        buttons.setSpacing(3)
        for i, (name, symbol) in enumerate((("General", "print"), ("Advanced", "sliders"))):
            button = ShapeButton(name, symbol=symbol, edge="last" if i else "first", height=36)
            button.setCheckable(True)
            buttons.addWidget(button, 1)
            self.tabs.addButton(button, i)
            self.panel.addWidget(QWidget())
        self.tabs.button(0).setChecked(True)
        self.tabs.idClicked.connect(self.panel.setCurrentIndex)
        controls.addLayout(buttons)
        controls.addWidget(self.panel)
        self._general(self.panel.widget(0))
        self._advanced(self.panel.widget(1))
        actions = QHBoxLayout()
        root.addLayout(actions)
        self.status = _label("")
        self.status.setWordWrap(True)
        actions.addWidget(self.status, 1)
        cancel = ShapeButton("Cancel")
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        self.submit = ShapeButton("Print", symbol="print", filled=True)
        self.submit.setDefault(True)
        self.submit.clicked.connect(self._submit)
        actions.addWidget(self.submit)
        self.timer = QTimer(self, singleShot=True, interval=70)
        self.timer.timeout.connect(self._render_preview)
        self.destination.currentIndexChanged.connect(self._change_printer)
        self._change_printer()
        self.resize(750, 564)
        for box in (self.paper, self.orientation, self.color, self.per_sheet, self.order, self.flow,
                    self.margins, self.duplex):
            box.currentIndexChanged.connect(self._update)
        self.units.currentIndexChanged.connect(self._convert_size)
        for field in self.sides + [self.copies, self.paper_width, self.paper_height]:
            field.valueChanged.connect(self._update)
        self.ranges.idClicked.connect(self._change_range)
        self.selected.textChanged.connect(self._update)

    def _preview_column(self):
        column = QVBoxLayout()
        self.preview = QLabel()
        self.preview.setObjectName("Paper")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumSize(292, 350)
        self.preview.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        column.addWidget(self.preview, 1)
        navigation = QHBoxLayout()
        self.previous = ShapeButton(symbol="back", height=34, padding=9)
        self.next = ShapeButton(symbol="forward", height=34, padding=9)
        self.previous.setAccessibleName("Previous sheet")
        self.next.setAccessibleName("Next sheet")
        self.previous.clicked.connect(lambda: self._navigate(-1))
        self.next.clicked.connect(lambda: self._navigate(1))
        self.position = _label("")
        self.position.setAlignment(Qt.AlignCenter)
        self.position.setMinimumHeight(34)
        navigation.addWidget(self.previous)
        navigation.addWidget(self.position, 1)
        navigation.addWidget(self.next)
        column.addLayout(navigation)
        return column

    def _general(self, panel):
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(9)
        layout.addWidget(QLabel("Print range"))
        self.ranges = QButtonGroup(self)
        choices = QGridLayout()
        choices.setSpacing(4)
        for i, name in enumerate(("All pages", "Current page", "Current view", "Selected pages")):
            button = ShapeButton(name, height=36, size=13, edge="last" if i % 2 else "first")
            button.setCheckable(True)
            self.ranges.addButton(button, i)
            choices.addWidget(button, i // 2, i % 2)
        self.ranges.button(0).setChecked(True)
        layout.addLayout(choices)
        self.selected = QLineEdit()
        self.selected.setPlaceholderText("Page numbers or ranges, e.g. 1, 3-5, 8")
        self.selected.setAccessibleName("Selected pages")
        self.selected.hide()
        layout.addWidget(self.selected)
        self.hint = _label("")
        layout.addWidget(self.hint)
        form = _form(None)
        self.paper = _combo()
        form.addRow("Paper size", self.paper)
        self.orientation = _combo(("Portrait", QPageLayout.Portrait), ("Landscape", QPageLayout.Landscape))
        size = self.doc[self.current].rect
        self.orientation.setCurrentIndex(int(size.width > size.height))
        form.addRow("Orientation", self.orientation)
        self.general = form
        self.dimensions = QWidget()
        dims = QHBoxLayout(self.dimensions)
        dims.setContentsMargins(0, 0, 0, 0)
        dims.setSpacing(5)
        self.paper_width = QDoubleSpinBox()
        self.paper_height = QDoubleSpinBox()
        for field, name, value in ((self.paper_width, "Width", 210), (self.paper_height, "Height", 297)):
            if field == self.paper_height:
                dims.addWidget(QLabel("×"))
            field.setAccessibleName(name)
            field.setButtonSymbols(QDoubleSpinBox.NoButtons)
            field.setRange(1, 5080)
            field.setValue(value)
            dims.addWidget(field, 1)
        self.units = _combo(("mm", 1.), ("in", 25.4), ("pt", 25.4 / 72))
        self.units.setAccessibleName("Paper units")
        self.units.setFixedWidth(78)
        self.mm_per_unit = 1.
        dims.addWidget(self.units)
        form.addRow("Width × height", self.dimensions)
        copies = QHBoxLayout()
        self.copies = QSpinBox()
        self.copies.setRange(1, 999)
        copies.addLayout(stepper(self.copies, "Copies"), 1)
        self.collate = QCheckBox("Collate")
        self.collate.setChecked(True)
        copies.addWidget(self.collate)
        form.addRow("Copies", copies)
        layout.addLayout(form)
        layout.addStretch()

    def _advanced(self, panel):
        form = _form(panel)
        self.advanced = form
        self.color = _combo()
        form.addRow("Color", self.color)
        self.duplex = _combo()
        form.addRow("Sides", self.duplex)
        self.per_sheet = _combo(*[(str(n), n) for n in (1, 2, 4, 6, 9, 16)])
        form.addRow("Pages per sheet", self.per_sheet)
        self.order = _combo(("First to last", False), ("Last to first", True))
        form.addRow("Page order", self.order)
        self.flow = _combo(("Across, then down", False), ("Down, then across", True))
        form.addRow("Fill order", self.flow)
        self.margins = _combo(("Default", -1), ("Minimum", 0), ("10 mm", 10),
                              ("20 mm", 20), ("Custom", None))
        form.addRow("Margins", self.margins)
        self.custom = QWidget()
        grid = QGridLayout(self.custom)
        grid.setContentsMargins(0, 0, 0, 0)
        self.sides = []
        for i, name in enumerate(("Left", "Top", "Right", "Bottom")):
            field = QDoubleSpinBox()
            field.setRange(0, 999)
            field.setDecimals(1)
            field.setButtonSymbols(QDoubleSpinBox.NoButtons)
            field.setSuffix(" mm")
            field.setValue(10)
            field.setAccessibleName(name + " margin")
            grid.addWidget(_label(name), i // 2, 2 * (i % 2))
            grid.addWidget(field, i // 2, 2 * (i % 2) + 1)
            self.sides.append(field)
        form.addRow(self.custom)

    def _change_printer(self):
        name = self.destination.currentData()
        info = QPrinterInfo.printerInfo(name) if name else QPrinterInfo()
        if name and info.isNull():
            self.printer = None
            self._invalid("Printer unavailable. Choose another destination.")
            return
        self.printer = QPrinter(info, QPrinter.HighResolution) if name else QPrinter(QPrinter.HighResolution)
        if not name:
            self.printer.setOutputFormat(QPrinter.PdfFormat)
        self.printer.setDocName(self.source.name)
        self.submit.setText("Print" if name else "Save PDF…")
        self.submit.updateGeometry()
        self.defaults = self.printer.pageLayout()
        sizes = info.supportedPageSizes() if name else []
        if not sizes:
            sizes = [QPageSize(s) for s in (QPageSize.A4, QPageSize.Letter, QPageSize.Legal,
                                            QPageSize.A3, QPageSize.A5, QPageSize.Tabloid, QPageSize.B5)]
        if not name:
            known = {size.key() for size in sizes}
            for item in QPageSize.PageSizeId:
                if item != QPageSize.Custom and QPageSize(item).key() not in known:
                    sizes.append(QPageSize(item))
        default = self.defaults.pageSize()
        index = next((i for i, size in enumerate(sizes) if size.isEquivalentTo(default)), None)
        if index is None:
            sizes.insert(0, default)
            index = 0
        for box in (self.paper, self.color, self.duplex):
            box.blockSignals(True)
            box.clear()
        for size in sizes:
            self.paper.addItem(size.name(), size)
        if not name or info.supportsCustomPageSizes():
            self.paper.addItem("Custom size…", None)
        self.paper.setCurrentIndex(index)
        colors = info.supportedColorModes() if name else []
        for label, mode in (("Color", QPrinter.Color), ("Grayscale", QPrinter.GrayScale)):
            if not colors or mode in colors:
                self.color.addItem(label, mode)
        if name:
            self.color.setCurrentIndex(max(0, self.color.findData(info.defaultColorMode())))
        self.duplex.addItem("One-sided", QPrinter.DuplexNone)
        modes = info.supportedDuplexModes() if name else []
        for label, mode in (("Flip on long edge", QPrinter.DuplexLongSide),
                            ("Flip on short edge", QPrinter.DuplexShortSide),
                            ("Automatic", QPrinter.DuplexAuto)):
            if mode in modes:
                self.duplex.addItem(label, mode)
        self.duplex.setCurrentIndex(max(0, self.duplex.findData(self.printer.duplex())))
        self.advanced.setRowVisible(self.duplex, self.duplex.count() > 1)
        for box in (self.paper, self.color, self.duplex):
            box.blockSignals(False)
        self._update()

    def _change_range(self, mode):
        self.selected.setVisible(mode == 3)
        if mode == 3:
            self.selected.setFocus()
        self._update()

    def _plan(self):
        mode = self.ranges.checkedId()
        count = len(self.doc)
        if mode == 0:
            self.hint.setText(f"{count} page{'s' if count != 1 else ''} in this PDF")
            pages = range(count)
        elif mode == 1:
            self.hint.setText(f"Page {self.current + 1} of {count}")
            pages = [self.current]
        elif mode == 2:
            self.hint.setText("Only the visible PDF content in this pane.")
            if not self.view.parts:
                raise ValueError("No page is visible. Scroll to a page and try again.")
            pages = [self.current]
        else:
            self.hint.setText(f"Choose pages from 1 to {count}." if count > 1 else "This PDF has one page.")
            pages = expand_ranges_to_indices(self.selected.text(), count)
            if not pages:
                raise ValueError("Enter page numbers or ranges, e.g. 1, 3-5.")
        if self.order.currentData():
            pages = pages[::-1]
        return PrintPlan(pages, self.view if mode == 2 else None, self.per_sheet.currentData(),
                         self.flow.currentData(), self.color.currentData() == QPrinter.GrayScale)

    def _convert_size(self):
        unit = self.units.currentData()
        for field in (self.paper_width, self.paper_height):
            mm = field.value() * self.mm_per_unit
            field.blockSignals(True)
            field.setRange(1 / unit, 5080 / unit)
            field.setValue(mm / unit)
            field.blockSignals(False)
        self.mm_per_unit = unit
        self._update()

    def _apply_layout(self):
        layout = QPageLayout(self.defaults)
        size = self.paper.currentData()
        orientation = self.orientation.currentData()
        if size is None:
            w, h = (field.value() * self.mm_per_unit for field in (self.paper_width, self.paper_height))
            size = QPageSize(QSizeF(min(w, h), max(w, h)), QPageSize.Millimeter,
                             "Custom", QPageSize.ExactMatch)
            orientation = QPageLayout.Landscape if w > h else QPageLayout.Portrait
        layout.setOrientation(orientation)
        layout.setUnits(QPageLayout.Millimeter)
        layout.setPageSize(size, layout.minimumMargins())
        margin = self.margins.currentData()
        if margin != -1:
            if margin is None:
                margins = QMarginsF(*(s.value() for s in self.sides))
            elif margin == 0:
                margins = layout.minimumMargins()
            else:
                margins = QMarginsF(margin, margin, margin, margin)
            if not layout.setMargins(margins):
                raise ValueError("These margins do not fit the selected paper or printer.")
        if layout.paintRect(QPageLayout.Point).isEmpty() or not self.printer.setPageLayout(layout):
            raise ValueError("Choose a paper size and margins supported by this printer.")

    def _invalid(self, message):
        self.timer.stop()
        self.plan = None
        self.preview.clear()
        self.position.setText("No preview")
        self.previous.hide()
        self.next.hide()
        self.status.setText(message)
        self.submit.setEnabled(False)

    def _update(self):
        if self.printer is None:
            return
        custom = self.paper.currentData() is None
        self.general.setRowVisible(self.orientation, not custom)
        self.general.setRowVisible(self.dimensions, custom)
        self.advanced.setRowVisible(self.flow, self.per_sheet.currentData() >= 4)
        self.advanced.setRowVisible(self.custom, self.margins.currentData() is None)
        self.collate.setVisible(self.copies.value() > 1)
        try:
            self.plan = self._plan()
            self._apply_layout()
        except ValueError as error:
            self._invalid(str(error))
            return
        total = self.plan.sheets * self.copies.value()
        unit = "side" if self.duplex.currentData() != QPrinter.DuplexNone else "sheet"
        size = self.printer.pageLayout().fullRect(QPageLayout.Millimeter)
        self.status.setText(f"{total} {unit}{'s' if total != 1 else ''}  ·  "
                            f"{size.width():g} × {size.height():g} mm")
        self.submit.setEnabled(True)
        self.sheet = 0
        self._navigate(0)

    def _navigate(self, delta):
        self.sheet += delta
        self.previous.setVisible(self.plan.sheets > 1)
        self.next.setVisible(self.plan.sheets > 1)
        self.previous.setEnabled(self.sheet > 0)
        self.next.setEnabled(self.sheet + 1 < self.plan.sheets)
        self.position.setText(f"Sheet {self.sheet + 1} of {self.plan.sheets}")
        self.timer.start()

    def _render_preview(self):
        try:
            size = self.preview.size() - QSize(28, 28)
            image = self.plan.preview(self.doc, self.sheet, self.printer.pageLayout(), size)
            self.preview.setPixmap(QPixmap.fromImage(image))
        except Exception as error:
            self._invalid(f"Could not preview this sheet. {error}")

    def _submit(self):
        if self.plan is None:
            return
        printer = self.printer
        name = self.destination.currentData()
        if not name:
            default = self.source.with_name(self.source.stem + "_print.pdf")
            path, _ = QFileDialog.getSaveFileName(self, "Print to File", str(default), "PDF files (*.pdf)")
            if not path:
                return
            output = Path(path if path.lower().endswith(".pdf") else path + ".pdf")
            if str(output) != path and output.exists():
                self.status.setText("File already exists. Choose a different filename.")
                return
            printer.setOutputFileName(str(output))
        elif (not printer.isValid() or printer.printerName() != name or
              printer.outputFormat() != QPrinter.NativeFormat):
            self._invalid("Printer unavailable. Choose another destination.")
            return
        printer.setCopyCount(self.copies.value())
        printer.setCollateCopies(self.collate.isChecked())
        printer.setColorMode(self.color.currentData())
        if name:
            printer.setDuplex(self.duplex.currentData())
        self.accept()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.plan:
            self.timer.start()

    def done(self, result):
        self.timer.stop()
        super().done(result)


def _print_pages(printer, doc, plan, parent):
    # Drivers that handle copies must receive each page only once.
    copies = 1 if printer.supportsMultipleCopies() else printer.copyCount()
    total = plan.sheets * copies
    progress = QProgressDialog("Preparing pages…", "Cancel", 0, total, parent)
    style(progress, FORM)
    progress.setWindowTitle("Print PDF")
    progress.setWindowModality(Qt.WindowModal)
    progress.setMinimumDuration(400)
    progress.setAutoReset(False)
    painter = QPainter()
    try:
        if not painter.begin(printer):
            raise RuntimeError("Could not start the printer. Check the selected destination.")
        for i in range(total):
            index = i % plan.sheets if printer.collateCopies() else i // copies
            progress.setLabelText(f"Printing sheet {index + 1}  ·  {i + 1} of {total}")
            progress.setValue(i)
            if progress.wasCanceled():
                return False
            if i and not printer.newPage():
                raise RuntimeError(f"Could not start printing sheet {index + 1}.")
            area = QRectF(0, 0, printer.width(), printer.height())
            plan.draw_sheet(painter, doc, index, area, printer.resolution())
        if not painter.end() or printer.printerState() == QPrinter.Error:
            raise RuntimeError("The printer could not finish the job.")
        return True
    finally:
        if painter.isActive():
            printer.abort()
            painter.end()
        progress.close()
        progress.deleteLater()


def print_pdf(viewer, parent):
    viewer.stop_scrolling()
    source = Path(viewer.current_pdf_path)
    with pymupdf.open(source) as doc:
        if len(doc) != viewer.doc.pageCount():
            raise ValueError("The PDF changed on disk. Reopen it before printing.")
        # Include active typing in the preview without committing it on Cancel.
        manager = viewer.text_manager
        if viewer.inline_editor.op:
            manager = copy(manager)
            manager.edits = {page: edits.copy() for page, edits in manager.edits.items()}
            manager.undo_stack, manager.redo_stack = [], []
            manager.commit_edit(viewer.inline_editor.snapshot())
        viewer.ann_manager.apply_to_document(doc, manager)
        dialog = PrintDialog(parent, viewer, doc)
        try:
            if not dialog.exec():
                return None
            printer, plan = dialog.printer, dialog.plan
        finally:
            dialog.timer.stop()
            dialog.deleteLater()
        output = Path(printer.outputFileName()) if printer.outputFileName() else None
        if output and output.exists() and output.samefile(source):
            raise ValueError("Choose a different output file to keep the open PDF intact.")
        viewer.inline_editor.commit()
        if output:
            # Publish only a complete PDF. A cancelled job keeps any old file.
            with TemporaryDirectory(dir=output.parent) as folder:
                staged = Path(folder) / "print.pdf"
                printer.setOutputFileName(str(staged))
                if not _print_pages(printer, doc, plan, parent):
                    return "Printing cancelled"
                staged.replace(output)
            return f"Printed to {output}"
        if _print_pages(printer, doc, plan, parent):
            return f"Sent {source.name} to {printer.printerName()}"
        return "Printing cancelled"
