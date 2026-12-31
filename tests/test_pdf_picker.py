import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
from PySide6.QtCore import Qt, QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from rt_pdf.ui.file_picker import PdfPicker


class PickerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, tmp.name)
        self.settings = QSettings("rt-PDF", "rt-PDF")
        self.folder = self.root / "Lectures"
        self.folder.mkdir()
        self.path = self.root / "Notes and examples.PdF"
        with pymupdf.open() as doc:
            doc.new_page().insert_text((30, 40), "First page")
            doc.new_page()
            doc.save(self.path)
        (self.root / "notes.txt").write_text("not a PDF")
        (self.root / ".hidden.pdf").write_bytes(self.path.read_bytes())
        self.settings.setValue("lastPdfFolder", str(self.root))
        self.settings.setValue("recentFiles", [str(self.path)])
        self.picker = PdfPicker()
        self.picker.show()
        self.addCleanup(self.picker.deleteLater)
        self.addCleanup(self.picker.close)
        QTest.qWait(180)

    def names(self):
        picker = self.picker
        root = picker.files.rootIndex()
        return [picker.model.index(i, 0, root).data() for i in range(picker.model.rowCount(root))]

    def test_preview_filter_and_open(self):
        d = self.picker
        self.assertIn(self.path.name, self.names())
        self.assertNotIn("notes.txt", self.names())
        self.assertNotIn(".hidden.pdf", self.names())
        self.assertIn("2 pages", d.details.text())
        d.search.setText("unmatched")
        self.assertFalse(d.open_button.isEnabled())
        d.search.setText("EXAMPLES")
        self.assertEqual(self.names(), [self.path.name])
        QTest.keyClick(d.search, Qt.Key_Return)
        self.assertEqual(d.result_path, str(self.path))

    def test_directory_history_recent_and_keyboard(self):
        d = self.picker
        d.search.setText("lectures")
        d.open_button.click()
        QTest.qWait(80)
        self.assertEqual(d.model.folder, str(self.folder))
        self.assertFalse(d.open_button.isEnabled())
        d.back.click()
        self.assertEqual(d.model.folder, str(self.root))
        d.forward.click()
        d.up.click()
        self.assertEqual(d.model.folder, str(self.root))
        d.hidden.click()
        QTest.qWait(100)
        self.assertIn(".hidden.pdf", self.names())
        QTest.mouseClick(d.places.viewport(), Qt.LeftButton,
                         pos=d.places.visualItemRect(d.places.item(0)).center())
        self.assertEqual(self.names(), [self.path.name])
        QTest.keyClick(d, Qt.Key_L, Qt.ControlModifier)
        self.assertTrue(d.location.hasFocus())
        d.location.setText(str(self.path))
        QTest.keyClick(d.location, Qt.Key_Return)
        self.assertEqual(d.result_path, str(self.path))

    def test_cancel_invalid_path_and_resize(self):
        d = self.picker
        d.resize(660, 440)
        self.app.processEvents()
        self.assertTrue(d.preview.isHidden())
        d.location.setText(str(self.root / "missing"))
        QTest.keyClick(d.location, Qt.Key_Return)
        self.assertEqual(d.model.folder, str(self.root))
        self.assertTrue(d.isVisible())
        QTest.keyClick(d, Qt.Key_Escape)
        self.assertFalse(d.isVisible())
        self.assertFalse(d.result_path)
