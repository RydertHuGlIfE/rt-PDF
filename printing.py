"""Print the active document, including its unsaved edits, through Qt."""
from math import sqrt
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QPageLayout, QPainter
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWidgets import QProgressDialog

from appearance import style
from material import FORM


def _page_indices(printer, count, current):
    # Qt's ranges are one-based and inclusive. Leave driver-side page filtering
    # (e.g. odd sheets) to the printer.
    selection = printer.printRange()
    if selection == QPrinter.CurrentPage:
        pages = [current]
    elif selection == QPrinter.PageRange:
        ranges = printer.pageRanges()
        pages = [i for i in range(count) if ranges.contains(i + 1)]
    elif selection == QPrinter.AllPages:
        pages = list(range(count))
    else:
        raise ValueError("Choose all pages, the current page or a page range.")
    if not pages or not 0 <= pages[0] < count:
        raise ValueError("The selected pages are outside the document.")
    if printer.pageOrder() == QPrinter.LastPageFirst:
        pages.reverse()
    return pages


def _draw_page(painter, printer, page):
    # QPrinter's origin is the top left of its printable area. Render at most
    # one 300 dpi sheet, capped even on plotters and 1200 dpi print drivers.
    width, height = printer.width(), printer.height()
    rect = page.rect
    fit = min(width / rect.width, height / rect.height)
    w, h = rect.width * fit, rect.height * fit
    target = QRectF((width - w) / 2, (height - h) / 2, w, h)
    scale = min(fit, fit * 300 / printer.resolution(), sqrt(9_000_000 / rect.get_area()))
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False, annots=True)
    image = QImage(pix.samples_mv, pix.width, pix.height, pix.stride, QImage.Format_RGB888)
    if image.isNull():
        raise RuntimeError(f"Could not render page {page.number + 1}.")
    # Avoid JPEG artifacts around letters, without bloating photo-heavy jobs.
    painter.setRenderHint(QPainter.LosslessImageRendering, not page.get_images())
    painter.drawImage(target, image)


def _print_pages(printer, doc, pages, parent):
    # Drivers that handle copies must receive each page only once.
    copies = 1 if printer.supportsMultipleCopies() else printer.copyCount()
    total = len(pages) * copies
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
            index = pages[i % len(pages) if printer.collateCopies() else i // copies]
            progress.setLabelText(f"Printing page {index + 1}  ·  {i + 1} of {total}")
            progress.setValue(i)
            if progress.wasCanceled():
                return False
            if i and not printer.newPage():
                raise RuntimeError(f"Could not start printing page {index + 1}.")
            _draw_page(painter, printer, doc[index])
        if not painter.end() or printer.printerState() == QPrinter.Error:
            raise RuntimeError("The printer could not finish the job.")
        return True
    finally:
        if painter.isActive():
            printer.abort()
            painter.end()
        progress.close()
        progress.deleteLater()


def _choose_printer(parent, source, count, size):
    printer = QPrinter(QPrinter.HighResolution)
    printer.setDocName(source.name)
    if printer.outputFormat() == QPrinter.PdfFormat:
        printer.setOutputFileName(str(source.with_name(source.stem + "_print.pdf")))
    printer.setPageOrientation(QPageLayout.Landscape if size.width() > size.height() else QPageLayout.Portrait)
    printer.setFromTo(1, count)
    dialog = QPrintDialog(printer, parent)
    style(dialog, """
        QPrintDialog { background: palette(base); }
        QGroupBox { border: none; margin-top: 18px; padding: 6px 0; }
        QGroupBox::title { subcontrol-origin: margin; color: palette(link); font-weight: 600; }
        QTabWidget::pane { border: none; }
        QTabBar::tab { background: palette(button); border-radius: 16px; padding: 8px 18px; margin-right: 4px; }
        QTabBar::tab:selected { background: palette(highlight); }
        QLineEdit { padding: 6px 10px; border: none; border-radius: 12px; background: palette(button); }
        QComboBox, QSpinBox { min-height: 28px; }
        QRadioButton, QCheckBox { min-height: 32px; }
        QSpinBox QLineEdit { padding: 0; background: transparent; }
        QLineEdit:disabled, QRadioButton:disabled, QSpinBox:disabled { color: palette(placeholder-text); }
        QPushButton, QToolButton { color: palette(window-text); background: palette(button); border: none;
            border-radius: 16px; font-weight: 500; padding: 8px 16px; }
        QPushButton:default { color: palette(link-visited); background: palette(link); }
        QPushButton:hover, QToolButton:hover { background: palette(highlight); color: palette(window-text); }
    """)
    dialog.setWindowTitle(f"Print {source.name}")
    dialog.setMinMax(1, count)
    dialog.setOption(QPrintDialog.PrintCurrentPage)
    try:
        return printer if dialog.exec() else None
    finally:
        dialog.deleteLater()


def print_pdf(viewer, parent):
    viewer.stop_scrolling()
    source = Path(viewer.current_pdf_path)
    current = viewer.current_page
    count = viewer.doc.pageCount()
    printer = _choose_printer(parent, source, count, viewer.doc.pagePointSize(current))
    if printer is None:
        return None

    pages = _page_indices(printer, count, current)
    output = Path(printer.outputFileName()) if printer.outputFileName() else None
    if output and output.exists() and output.samefile(source):
        raise ValueError("Choose a different output file to keep the open PDF intact.")

    viewer.inline_editor.commit()
    with pymupdf.open(source) as doc:
        if len(doc) != count:
            raise ValueError("The PDF changed on disk. Reopen it before printing.")
        viewer.ann_manager.apply_to_document(doc, viewer.text_manager)
        if output:
            # Publish only a complete PDF. A cancelled job keeps any old file.
            with TemporaryDirectory(dir=output.parent) as folder:
                staged = Path(folder) / "print.pdf"
                printer.setOutputFileName(str(staged))
                if not _print_pages(printer, doc, pages, parent):
                    return "Printing cancelled"
                staged.replace(output)
            return f"Printed to {output}"
        if _print_pages(printer, doc, pages, parent):
            return f"Sent {source.name} to {printer.printerName()}"
        return "Printing cancelled"
