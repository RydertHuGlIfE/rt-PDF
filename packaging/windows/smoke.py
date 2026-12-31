"""Exercise a disposable Windows installation using its bundled python.exe."""
import ctypes
from ctypes import wintypes
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time

import pymupdf
from PySide6.QtCore import QPoint, QPointF, QStandardPaths, Qt
from PySide6.QtGui import QFontInfo, QWheelEvent
from PySide6.QtWidgets import QApplication

from rt_pdf.app import PDFReader
from rt_pdf.editing.recovery import directory
from rt_pdf.editing.signing import SignDialog
from rt_pdf.editing.text_editor import TextEditManager, TextEditOp, build_edit_font
from rt_pdf.paths import ROOT
from rt_pdf.printing.dialog import PrintDialog
from rt_pdf.tools.panel import ToolPage
from rt_pdf.ui.material import setup


def test_launcher(path):
    """Wait for a real document window and close it normally."""
    user32 = ctypes.windll.user32
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    user32.GetWindowTextW.argtypes = (wintypes.HWND, wintypes.LPWSTR, ctypes.c_int)
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user32.IsWindowVisible.argtypes = (wintypes.HWND,)
    titles = {}

    @callback
    def inspect(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == process.pid and user32.IsWindowVisible(hwnd):
            title = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, title, len(title))
            titles[hwnd] = title.value
        return True

    process = subprocess.Popen([ROOT / "rt-PDF.exe", path], cwd=path.parent)
    try:
        for _ in range(150):
            time.sleep(0.2)
            user32.EnumWindows(inspect, 0)
            for hwnd, title in titles.items():
                if path.name in title:
                    user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
                    assert process.wait(timeout=10) == 0
                    return
            if process.poll() is not None:
                break
        raise RuntimeError(f"Reader did not open the PDF. Visible titles: {list(titles.values())}")
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)


def test_sample_fonts(temp):
    original = Path(__file__).resolve().parents[2] / "examples" / "rt-PDF-audio.pdf"
    manager = TextEditManager()
    manager.load_from_pdf(str(original))
    spans = manager.spans(0)
    for text, bold in (("Hear the difference", True), ("Page attachment", False)):
        span = next(s for s in spans if s.text.startswith(text))
        op = TextEditOp(span.span_id, 0, span.bbox, span.bbox, span.origin, span.text,
                        text + "s", span.font_name, span.font_size, span.flags,
                        span.color, embedded_face=span.embedded_face)
        preview = QFontInfo(build_edit_font(op, 30))
        assert preview.family() == "DejaVu Sans" and preview.bold() == bold, preview.family()
        manager.edits.setdefault(0, {})[span.span_id] = op
    output = Path(temp) / "edited audio.pdf"
    with pymupdf.open(original) as doc:
        manager.apply_to_pdf_doc(doc)
        doc.save(output)
    manager.close()
    with pymupdf.open(output) as doc:
        saved = {s["text"]: s["font"] for b in doc[0].get_text("dict")["blocks"]
                 for line in b.get("lines", []) for s in line["spans"]}
        assert saved["Hear the differences"] in ("DejaVuSans-Bold", "DejaVu Sans Bold"), saved
        assert saved["Page attachments"] in ("DejaVuSans", "DejaVu Sans Book"), saved


def main():
    from PySide6 import QtMultimedia

    assert QtMultimedia.QMediaPlayer and PrintDialog and SignDialog
    with TemporaryDirectory(prefix="rt-PDF test ") as temp:
        path = Path(temp) / "Résumé 1.pdf"
        with pymupdf.open() as doc:
            doc.new_page().insert_text((40, 60), "Original")
            doc.save(path)
        test_launcher(path)
        app = QApplication([])
        app.setApplicationName("rt-PDF")
        setup(app)
        test_sample_fonts(temp)
        assert directory().parent == Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation))
        assert directory().is_absolute()
        window = PDFReader()
        window.show()
        page = window.open_document(str(path))
        app.processEvents()
        viewer = page.viewer
        assert viewer.doc.pageCount() == 1
        viewer.smooth_scroll = False
        viewer.set_zoom(2.0)
        viewer.verticalScrollBar().setValue(0)
        pos = QPointF(100, 100)
        viewer.wheelEvent(QWheelEvent(pos, pos, QPoint(0, -18), QPoint(), Qt.NoButton,
                                      Qt.NoModifier, Qt.ScrollPhase.ScrollUpdate, False))
        assert viewer.verticalScrollBar().value() == 18
        span = viewer.text_manager.spans(0)[0]
        viewer._on_text_committed(TextEditOp(
            span.span_id, 0, span.bbox, span.bbox, span.origin, span.text, "Edited",
            span.font_name, span.font_size, span.flags, span.color))
        assert page.draft.flush() and page.draft.path.exists()
        # Another Windows app may hold the original open without delete sharing.
        with path.open("rb") as locked:
            original = locked.read()
            assert not viewer.save_document(str(path))
            assert path.read_bytes() == original
            assert viewer.doc.pageCount() == 1 and viewer.text_manager.spans(0)
            assert viewer.text_manager.undo_stack and page.draft.path.exists()
        assert viewer.save_document(str(path))
        assert not page.draft.path.exists()
        with pymupdf.open(path) as doc:
            assert "Edited" in doc[0].get_text()
        tool = ToolPage("convert")
        tool.set_files([str(ROOT / "logo.png")])
        output = Path(temp) / "converted.pdf"
        tool._start(str(output), {})
        assert tool.process.waitForFinished(30000)
        assert output.is_file(), tool.status.text()
        window.close()
        viewer.doc.close()
        viewer._pdf_file.close()
        viewer.text_manager.close()
    print("Windows launcher, locked-file retry, PDF editing, recovery and conversion passed.")


if __name__ == "__main__":
    main()
