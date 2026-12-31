"""Exercise a disposable Windows installation using its bundled python.exe."""
import ctypes
from ctypes import wintypes
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import time

import pymupdf
from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QApplication

from rt_pdf.app import PDFReader
from rt_pdf.editing.recovery import directory
from rt_pdf.editing.signing import SignDialog
from rt_pdf.editing.text_editor import TextEditOp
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
        assert directory().parent == Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation))
        assert directory().is_absolute()
        window = PDFReader()
        window.show()
        page = window.open_document(str(path))
        app.processEvents()
        viewer = page.viewer
        assert viewer.doc.pageCount() == 1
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
