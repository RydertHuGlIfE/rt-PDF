"""End-to-end reader tests with real Qt events and disposable PDFs."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
from PySide6.QtCore import Qt, QPoint, QPointF, QRectF, QSettings, QMimeData, QUrl, QTimer
from PySide6.QtGui import (QColor, QImage, QPainter, QWheelEvent, QDropEvent, QDragEnterEvent,
                           QNativeGestureEvent, QPointingDevice)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

from PIL import Image

from rt_pdf.app import PDFReader
from rt_pdf.editing.annotations import AnnotationStroke, ToolType
from rt_pdf.editing.text_editor import _clean_font_family, _pick_installed_qt_family, resolve_font
from rt_pdf.editing.recovery import directory, restore
from rt_pdf.reader.presentation import Presentation
from rt_pdf.tools import TOOLS
from rt_pdf.tools.organizer import Organizer
from rt_pdf.ui.appearance import theme
from rt_pdf.ui.widgets import FilenameLabel


class ReaderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, tmp.name)
        self.path = self.root / "notes.pdf"
        self.other = self.root / "second.pdf"
        for path, name in ((self.path, "Alpha"), (self.other, "Delta")):
            with pymupdf.open() as doc:
                for i in range(5):
                    page = doc.new_page(width=500, height=700 if i != 2 else 340)
                    page.draw_rect((10, 20, 475, 85), fill=(.9, .95, 1))
                    page.insert_text((40, 60), f"{name} notes {i+1}", fontsize=18.5)
                    page.insert_text((40, 100), "Beta and gamma", fontsize=16)
                    page.insert_text((40, 120), "Unchanged neighbor", fontsize=16)
                    if i == 4:
                        page.set_rotation(90)
                doc.save(path)
        self.w = PDFReader()
        self.w.show()
        self.addCleanup(self.w.deleteLater)
        self.addCleanup(self.w.close)
        self.page = self.w.open_document(str(self.path))
        self.v = self.page.viewer
        self.page.btn_smooth.setChecked(False)
        self.wait()

    def wait(self):
        QTest.qWait(25)

    def key(self, key, mods=Qt.NoModifier):
        self.assertIsNotNone(self.app.focusWidget(), str(key))
        QTest.keyClick(self.app.focusWidget(), key, mods)
        self.wait()

    def point(self, x, y, page=0):
        r = self.v._screen_rect(page)
        s = self.v.doc.pagePointSize(page)
        return r.topLeft() + QPoint(round(x*r.width()/s.width()), round(y*r.height()/s.height()))

    def drag(self, a, b, button=Qt.LeftButton):
        view = self.v.viewport()
        QTest.mousePress(view, button, pos=a)
        QTest.mouseMove(view, b)
        QTest.mouseRelease(view, button, pos=b)
        self.wait()

    def edit(self, y=54, x=55, page=0, tool=ToolType.TEXT_EDIT):
        self.page._on_tool_selected(tool)
        QTest.mouseClick(self.v.viewport(), Qt.LeftButton, pos=self.point(x, y, page))
        editor = self.v.inline_editor
        self.assertTrue(editor.isVisible())
        return editor

    def move_text(self, delta):
        handle = self.v.inline_editor.btn_move
        start = handle.rect().center()
        target = handle.mapToGlobal(start) + delta
        QTest.mousePress(handle, Qt.LeftButton, pos=start)
        # The toolbar follows the pointer. Keep the destination fixed on screen.
        for point in (target - delta / 2, target):
            QTest.mouseMove(handle, handle.mapFromGlobal(point))
        QTest.mouseRelease(handle, Qt.LeftButton, pos=handle.mapFromGlobal(target))
        self.wait()

    def saved(self):
        out = self.root / "saved.pdf"
        self.assertTrue(self.v.save_document(str(out)))
        self.wait()
        doc = pymupdf.open(out)
        self.addCleanup(doc.close)
        return doc

    def find(self, text):
        self.key(Qt.Key_F, Qt.ControlModifier)
        bar = self.page.find_bar
        self.assertTrue(bar.input.hasFocus())
        bar.input.setText(text)
        self.wait()
        return bar

    def test_find_navigation_wrap_escape_and_rotated_page(self):
        bar = self.find("aLPha")
        self.assertEqual(bar.counter.text(), "1 / 5")
        self.key(Qt.Key_Return, Qt.ShiftModifier)
        self.assertEqual(self.v.current_page, 4)
        self.assertEqual(bar.index, 4)
        self.key(Qt.Key_Return)
        self.assertEqual(self.v.current_page, 0)
        bar.next.click()
        self.assertEqual(self.v.current_page, 1)
        bar.prev.click()
        self.assertEqual(self.v.current_page, 0)
        self.find("gamma unchanged")
        self.assertEqual(len(bar.matches), 5)
        self.find("[missing]")
        self.assertEqual(bar.counter.text(), "No matches")
        self.key(Qt.Key_Escape)
        self.assertTrue(bar.isHidden())
        self.assertFalse(bar.matches)
        self.assertFalse(self.v._undo_sources)

    def drag_item(self, widget, source, dest):
        a = widget.visualItemRect(widget.item(source)).center()
        b = widget.visualItemRect(widget.item(dest)).center()
        QTest.mousePress(widget.viewport(), Qt.LeftButton, pos=a)
        QTest.mouseMove(widget.viewport(), b)
        QTest.mouseRelease(widget.viewport(), Qt.LeftButton, pos=b)

    def test_customize_wheel_and_restore_layout(self):
        self.page.btn_radial.setChecked(True)
        wheel = self.page.radial
        wheel.btn_props.click()
        editor_result = []

        def customize():
            editor = QApplication.activeModalWidget()
            try:
                self.drag_item(editor.tools, 3, 0)
                editor_result.append(editor.tools.item(0).text() == "Pen")
                for i in range(2, 7):
                    editor.tools.item(i).setCheckState(Qt.Unchecked)
                editor_result.append(editor.apply.isEnabled())
                editor.tools.item(4).setCheckState(Qt.Checked)
                editor_result.append(list(editor.preview.sectors))
                editor.apply.click()
            finally:
                if editor.isVisible():
                    editor.reject()

        QTimer.singleShot(50, customize)
        self.page.tool_popover.customize.click()
        self.w.activateWindow()
        self.wait()
        expected = [ToolType.PEN, ToolType.HAND, ToolType.HIGHLIGHTER]
        self.assertEqual(editor_result, [True, False, expected])
        self.assertEqual(list(wheel.sectors), expected)
        self.assertTrue(wheel.buttons[ToolType.ERASER].isHidden())
        # Entire wedge is interactive, including near its outer edge.
        point = QPoint(84, 11)
        button = wheel.childAt(point)
        self.assertIs(button, wheel.buttons[ToolType.PEN])
        QTest.mouseClick(button, Qt.LeftButton, pos=button.mapFrom(wheel, point))
        self.assertEqual(self.v.current_tool, ToolType.PEN)
        self.key(Qt.Key_R)
        self.key(Qt.Key_A)
        self.assertIs(self.page._anchor, wheel.btn_props)
        other = self.w.open_document(str(self.other))
        self.assertEqual(list(other.radial.sectors), expected)
        other.btn_radial.click()
        self.assertTrue(other.tool_rail.buttons[ToolType.ERASER].isVisible())

    def test_word_paragraph_and_highlight_selection(self):
        view = self.v.viewport()
        pos = self.point(58, 94)
        QTest.mouseDClick(view, Qt.LeftButton, pos=pos)
        self.assertEqual(self.v.selected_text(), "Beta")
        QTest.mouseClick(view, Qt.LeftButton, pos=pos)
        self.assertEqual(self.v.selected_text(), "Beta and gamma\nUnchanged neighbor")
        self.key(Qt.Key_H)
        self.assertFalse(self.v.selected_text())
        marks = self.v.ann_manager.pages_annotations[0]
        self.assertEqual(len(marks[0].boxes), 2)
        self.v.undo()
        self.assertFalse(marks)
        self.v.redo()
        doc = self.saved()
        page = doc[0]
        annot = next(page.annots())
        self.assertEqual(annot.type[0], pymupdf.PDF_ANNOT_HIGHLIGHT)
        self.assertEqual(len(annot.vertices), 8)
        self.key(Qt.Key_E)
        QTest.mouseClick(view, Qt.LeftButton, pos=self.point(55, 94))
        self.assertFalse(self.v.ann_manager.pages_annotations[0])
        out = self.root / "erased.pdf"
        self.assertTrue(self.v.save_document(str(out)))
        with pymupdf.open(out) as erased:
            self.assertFalse(list(erased[0].annots()))

    def test_study_shares_sidebar_in_vertical_and_split_modes(self):
        self.w.vertical_action.setChecked(True)
        bar = self.page.sidebar
        self.assertIsNone(bar.study)
        self.key(Qt.Key_F6)
        study = bar.study
        self.assertTrue(study.isVisible())
        self.assertFalse(bar.list_widget.isVisible())
        self.assertTrue(self.w.vertical_tabs.isVisible())
        self.assertTrue(self.page.tool_rail.isVisible())
        self.key(Qt.Key_D, Qt.ControlModifier)
        self.assertEqual(study.list.count(), 1)
        self.assertFalse(self.page.property("dirty"))
        self.v.scroll_to_page(3, animate=False)
        self.wait()
        study.jump(study.list.item(0))
        self.assertEqual(self.v.current_page, 0)
        bar.pages_button.click()
        self.assertTrue(bar.list_widget.isVisible())
        self.assertEqual(bar.width(), 160)
        self.key(Qt.Key_F6)
        self.key(Qt.Key_F6)
        self.assertTrue(bar.isHidden())
        other = self.w.open_document(str(self.other))
        self.w.resize(930, 700)
        self.w.btn_split.click()
        self.wait()
        width = other.viewer.width()
        self.key(Qt.Key_F6)
        self.assertEqual(other.sidebar.study.list.count(), 0)
        self.assertEqual(width, other.viewer.width())
        self.assertIs(other.sidebar.parentWidget(), other.workspace)
        self.w.btn_split.click()
        self.wait()
        self.assertIs(other.sidebar.parentWidget(), other.viewer_splitter)
        same = self.w.open_document(str(self.path))
        same.toggle_study()
        self.assertEqual(same.sidebar.study.list.count(), 1)
        same.sidebar.study.bookmark.click()
        self.assertEqual(same.sidebar.study.list.count(), 0)

    def test_study_batches_long_documents_and_reuses_passages(self):
        path = self.root / "many highlights.pdf"
        with pymupdf.open() as doc:
            for i in range(60):
                page = doc.new_page()
                page.insert_text((40, 80), f"Concept {i + 1}")
                page.add_highlight_annot(page.search_for(f"Concept {i + 1}"))
            doc.save(path)
        reader = self.w.open_document(str(path))
        viewer = reader.viewer
        self.assertFalse(viewer.text_manager.pdf_spans)
        with patch("rt_pdf.reader.study.monotonic", side_effect=range(1000)):
            reader.toggle_study()
            study = reader.sidebar.study
            self.assertTrue(study._pending)
            self.assertTrue(study._read_timer.isActive())
            study.search.setText("Concept 60")
            reader.toggle_study()
            self.assertFalse(study._read_timer.isActive())
        reader.toggle_study()
        for _ in range(80):
            if not study._pending:
                break
            self.wait()
        self.assertEqual(study.list.count(), 1)
        self.assertEqual(study.list.item(0).data(Qt.UserRole).page, 59)
        self.assertLessEqual(len(viewer.text_manager.pdf_spans), 32)
        with patch.object(viewer, "page_text", wraps=viewer.page_text) as read:
            viewer.edit_note(0, "Remember", viewer.ann_manager.pages_annotations[0][0])
            study.refresh()
            read.assert_not_called()

    def test_study_live_highlights_comments_and_page_notes(self):
        from rt_pdf.tools.operations import revision_notes
        self.key(Qt.Key_F6)
        study = self.page.sidebar.study
        self.key(Qt.Key_H)
        self.drag(self.point(45, 94), self.point(145, 94))
        QTest.qWait(70)
        self.assertEqual(study.list.count(), 1)
        item = study.list.item(0)
        self.assertEqual(item.data(Qt.UserRole).title, "Beta and gamma")
        QTest.mouseClick(study.list.viewport(), Qt.LeftButton, pos=study.list.visualItemRect(item).center())
        self.assertTrue(study.edit_btn.isVisible())

        def enter_note():
            dialog = self.app.activeModalWidget()
            dialog.editor.setPlainText("Read chapter 2")
            dialog.accept()

        QTimer.singleShot(20, enter_note)
        study.edit_btn.click()
        self.v.undo()
        self.assertFalse(self.v.ann_manager.pages_annotations[0][0].text)
        self.v.redo()
        self.v.edit_note(2, "Review before exam")
        study.refresh()
        study.filters.button(2).click()
        self.assertEqual(study.list.count(), 2)
        study.search.setText("EXAM")
        self.assertEqual(study.list.count(), 1)
        study.jump(study.list.item(0))
        self.assertEqual(self.v.current_page, 2)
        doc = self.saved()
        self.assertIn("Read chapter 2", revision_notes(doc.name))
        self.assertIn("Review before exam", revision_notes(doc.name))
        self.assertEqual(len(list(doc[0].annots())), 1)
        self.assertEqual(self.v.ann_manager.pages_annotations[2][0].text, "Review before exam")
        self.v.edit_note(2, "", self.v.ann_manager.pages_annotations[2][0])
        self.v.edit_note(0, "", self.v.ann_manager.pages_annotations[0][0])
        clean = self.root / "updated.pdf"
        self.assertTrue(self.v.save_document(str(clean)))
        self.assertNotIn("Read chapter 2", revision_notes(clean))
        self.assertIn("Beta and gamma", revision_notes(clean))
        self.assertNotIn("Review before exam", revision_notes(clean))

    def test_study_imported_highlights_color_and_outline(self):
        path = self.root / "marked.pdf"
        with pymupdf.open(self.path) as doc:
            doc.set_toc([[1, "Last chapter", 5]])
            for idx, color in ((0, (1, 1, 0)), (4, (0, 1, 0))):
                page = doc[idx]
                mark = page.add_highlight_annot(page.search_for("gamma"))
                mark.set_info(title="Original author", content="Question")
                mark.set_colors(stroke=color)
                mark.update()
            doc.save(path)
        page = self.w.open_document(str(path))
        page.toggle_study()
        study = page.sidebar.study
        study.filters.button(3).click()
        self.assertEqual(study.list.count(), 1)
        study.jump(study.list.item(0))
        self.assertEqual(page.viewer.current_page, 4)
        study.filters.button(1).click()
        self.assertEqual(study.list.count(), 2)
        study.color = "#00ff00"
        study.filter()
        self.assertEqual(study.list.count(), 1)
        mark = study.list.item(0).data(Qt.UserRole)
        self.assertEqual((mark.title, mark.page), ("gamma", 4))
        page.viewer.edit_note(4, "Updated comment", mark.stroke)
        self.assertTrue(page.viewer.save_document(str(path)))
        with pymupdf.open(path) as doc:
            last = doc[4]
            marks = list(last.annots())
            self.assertEqual(len(marks), 1)
            self.assertEqual(marks[0].info["title"], "Original author")
            self.assertEqual(marks[0].info["content"], "Updated comment")
            self.assertEqual(doc.get_toc()[0][1], "Last chapter")

    def test_marker_multiline_and_freehand_override(self):
        self.key(Qt.Key_H)
        a, b = self.point(45, 55), self.point(115, 94)
        self.drag(a, b)
        marks = self.v.ann_manager.pages_annotations[0]
        self.assertEqual(len(marks[0].boxes), 2)
        self.assertAlmostEqual(marks[0].boxes[0].left(), 40, delta=0.5)
        view = self.v.viewport()
        QTest.mouseClick(view, Qt.LeftButton, pos=self.point(60, 94))
        self.assertEqual(len(marks[1].boxes), 1)
        self.assertAlmostEqual(marks[1].boxes[0].left(), 40, delta=0.5)
        QTest.mousePress(view, Qt.LeftButton, Qt.ShiftModifier, a)
        QTest.mouseMove(view, b)
        QTest.mouseRelease(view, Qt.LeftButton, Qt.ShiftModifier, b)
        self.assertFalse(marks[2].boxes)
        self.assertGreaterEqual(len(marks[2].points), 2)

    def test_home_organizer_uses_open_tab_with_pending_edits(self):
        self.edit().btn_delete.click()
        self.w.new_tab()
        home = self.w.pages.currentWidget()
        home.btn_tools_tab.click()
        self.assertTrue(home.btn_organize.isVisible())
        with patch("rt_pdf.app.PdfPicker.choose", return_value=str(self.path)), patch.object(self.w, "organize") as open_dialog:
            home.btn_organize.click()
            open_dialog.assert_called_once_with(self.page)
        self.assertIs(self.w.pages.currentWidget(), self.page)
        self.assertTrue(self.page.property("dirty"))

    def test_organizer_shortcut_and_open_result(self):
        self.edit().edit.setText("From inline editor")
        out = self.root / "shortened.pdf"

        def export():
            dialog = QApplication.activeModalWidget()
            dialog.delete_page()
            dialog.reset()
            dialog.grid.setCurrentRow(4)
            dialog.delete_page()
            dialog.choose_output()

        with patch("rt_pdf.tools.organizer.QFileDialog.getSaveFileName", return_value=(str(out), "")):
            QTimer.singleShot(70, export)
            self.key(Qt.Key_O, Qt.ControlModifier | Qt.ShiftModifier)
        self.assertEqual(self.w.pages.currentWidget().viewer.doc.pageCount(), 4)
        self.assertTrue(self.page.property("dirty"))
        with pymupdf.open(out) as doc:
            self.assertIn("From inline editor", doc[0].get_text())

    def test_organize_with_unsaved_edits(self):
        self.key(Qt.Key_H)
        self.drag(self.point(45, 95), self.point(115, 95))
        editor = self.edit()
        editor.edit.setText("Changed")
        editor.commit()
        dialog = Organizer(self.v)
        dialog.show()
        QTest.qWait(150)
        self.assertEqual(len(dialog.thumbnails), 5)
        self.drag_item(dialog.grid, 0, 2)
        dialog.rotate()
        dialog.grid.setCurrentRow(1)
        dialog.delete_page()
        out = self.root / "result.pdf"
        with self.assertRaises(ValueError):
            dialog.export(self.path)
        dialog.export(out)
        dialog.reset()
        self.assertEqual(dialog.grid.count(), 5)
        dialog.reject()
        dialog.deleteLater()
        with pymupdf.open(out) as doc:
            self.assertEqual(len(doc), 4)
            self.assertIn("Alpha notes 2", doc[0].get_text())
            self.assertIn("Changed", doc[1].get_text())
            self.assertEqual(doc[1].rotation, 90)
            self.assertEqual(doc[3].rotation, 90)
            self.assertEqual(len(list(doc[1].annots())), 1)
        with pymupdf.open(self.path) as doc:
            self.assertEqual(len(doc), 5)
            self.assertIn("Alpha notes 1", doc[0].get_text())

    def test_recover_abrupt_exit_with_live_text_and_highlight(self):
        # Simulate process death without closing widgets or delivering closeEvent.
        subprocess.run([sys.executable, "-c", """
import os, sys
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from tests.test_reader import ReaderTest, PDFReader, ToolType
app = QApplication([])
QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, sys.argv[1])
t = ReaderTest()
t.w = PDFReader()
t.w.show()
t.page = t.w.open_document(sys.argv[3])
t.v = t.page.viewer
t.wait()
t.edit().btn_delete.click()
t.page = t.w.open_document(sys.argv[2])
t.v = t.page.viewer
t.wait()
t.page._on_tool_selected(ToolType.HIGHLIGHTER)
t.drag(t.point(45, 95), t.point(115, 95))
t.v.edit_note(0, "Recovered comment", t.v.ann_manager.pages_annotations[0][0])
e = t.edit(180, 40, tool=ToolType.TEXT_ADD)
e.edit.setText("Added note")
e.commit()
e = t.edit()
e.edit.setText("Recovered heading")
e.btn_bold.click()
t.move_text(t.point(95, 230) - t.point(40, 60))
QTest.qWait(400)
os._exit(0)
""", str(self.root), str(self.other), str(self.path)], check=True, timeout=10)
        self.assertEqual(restore(self.w), 2)
        self.assertEqual(len(list(directory().glob("*.json"))), 2)
        drafts = {p.viewer.current_pdf_path: p for p in self.w.recent_views if p.property("dirty")}
        deleted = drafts[str(self.path)]
        self.assertNotIn("Alpha", deleted.viewer.page_text(0).text)
        with patch("rt_pdf.app.QMessageBox.question", return_value=QMessageBox.Discard):
            self.w.close_tab(self.w.pages.indexOf(deleted))
        self.assertEqual(len(list(directory().glob("*.json"))), 1)
        recovered = drafts[str(self.other)]
        v = recovered.viewer
        self.assertTrue(recovered.property("dirty"))
        self.assertIn("Recovered heading", v.page_text(0).text)
        self.assertIn("Added note", v.page_text(0).text)
        self.assertTrue(v.text_manager.undo_stack[-1][3].flags & 16)
        self.assertEqual(v.text_manager.find_span_at(0, QPointF(100, 225))[0].text, "Recovered heading")
        self.assertIsNone(v.text_manager.find_span_at(0, QPointF(55, 54)))
        self.assertTrue(v.ann_manager.pages_annotations[0][0].boxes)
        self.assertEqual(v.ann_manager.pages_annotations[0][0].text, "Recovered comment")
        self.assertEqual(restore(self.w), 0)
        v.undo()
        self.assertIn("Delta notes 1", v.page_text(0).text)
        v.redo()
        self.assertTrue(v.save_document(str(self.root / "recovered.pdf")))
        self.assertFalse(list(directory().glob("*.json")))
        with pymupdf.open(self.other) as doc:
            self.assertIn("Delta notes 1", doc[0].get_text())

    def test_interrupted_save_leaves_source_and_draft(self):
        original = self.path.read_bytes()
        self.edit().btn_delete.click()
        with patch("rt_pdf.editing.annotations.os.replace", side_effect=OSError("interrupted save")), patch("builtins.print"):
            self.assertFalse(self.v.save_document(str(self.path)))
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(set(self.root.glob("*.pdf")), {self.path, self.other})
        self.assertTrue(self.page.draft.path.exists())
        self.assertTrue(self.v.save_document(str(self.path)))
        self.assertFalse(self.page.draft.path.exists())

    def test_recovery_failure_can_cancel_quit(self):
        self.edit().btn_delete.click()
        with patch.object(self.page.draft, "flush", return_value=False):
            with patch("rt_pdf.app.QMessageBox.question", return_value=QMessageBox.Cancel):
                self.assertFalse(self.w.close())
        self.assertTrue(self.w.isVisible())
        self.assertTrue(self.page.property("dirty"))

    def test_rotated_word_and_reverse_marker(self):
        self.v.scroll_to_page(4)
        self.wait()
        a = self.point(646, 58, 4)
        QTest.mouseDClick(self.v.viewport(), Qt.LeftButton, pos=a)
        self.assertEqual(self.v.selected_text(), "Alpha")
        self.key(Qt.Key_Escape)
        self.key(Qt.Key_H)
        self.drag(self.point(646, 122, 4), a)
        box = self.v.ann_manager.pages_annotations[4][0].boxes[0]
        self.assertGreater(box.height(), box.width())
        doc = self.saved()
        self.assertEqual(len(list(doc[4].annots())), 1)
        loaded = self.v.ann_manager.pages_annotations[4][0]
        self.assertAlmostEqual(box.top(), loaded.boxes[0].top(), delta=0.2)
        self.assertAlmostEqual(box.left(), loaded.boxes[0].left(), delta=0.2)

    def test_organizer_lazily_loads_visible_pages(self):
        path = self.root / "large.pdf"
        with pymupdf.open() as doc:
            for i in range(120):
                doc.new_page().insert_text((60, 60), str(i))
            doc.save(path)
        page = self.w.open_document(str(path))
        dialog = Organizer(page.viewer)
        dialog.show()
        QTest.qWait(220)
        self.assertIn(0, dialog.thumbnails)
        self.assertNotIn(119, dialog.thumbnails)
        dialog.grid.scrollToBottom()
        QTest.qWait(330)
        self.assertIn(119, dialog.thumbnails)
        self.assertLess(len(dialog.thumbnails), 64)
        dialog.reject()
        dialog.deleteLater()

    def test_draft_cancel_undo_and_changed_source(self):
        editor = self.edit()
        editor.edit.setText("Unsaved")
        self.page.draft.flush()
        path = self.page.draft.path
        self.assertTrue(path.exists())
        editor.cancel()
        self.assertFalse(path.exists())
        self.edit().btn_delete.click()
        self.assertTrue(path.exists())
        self.v.undo()
        self.assertFalse(path.exists())
        self.v.redo()
        old = directory() / "previous.json"
        old.write_bytes(path.read_bytes())
        self.v.undo()
        self.path.touch()
        self.assertEqual(restore(self.w), 0)
        self.assertTrue(old.exists())

    def test_drag_copy_reverse_multiline_and_pan(self):
        a, b = self.point(40, 54), self.point(161, 95)
        self.drag(b, a)
        self.key(Qt.Key_C, Qt.ControlModifier)
        self.assertEqual(self.app.clipboard().text(), "Alpha notes 1\nBeta and gamma")
        self.key(Qt.Key_Escape)
        self.assertFalse(self.v.selected_text())
        self.drag(a, self.point(87, 54))
        self.assertEqual(self.v.selected_text(), "Alpha")
        self.drag(self.point(300, 200), self.point(300, 160))
        self.assertGreater(self.v.verticalScrollBar().value(), 0)
        self.assertFalse(self.v.selected_text())
        self.v.scroll_to_page(0)
        self.drag(a, self.point(40, 34), Qt.MiddleButton)
        self.assertGreater(self.v.verticalScrollBar().value(), 0)

    def test_smooth_scroll_cache_miss_and_preview_refinement(self):
        v = self.v
        self.page.btn_smooth.setChecked(True)
        # Force a draft at normal test-window sizes, even on small screens.
        v.SCROLL_PREVIEW_PIXELS = 140_000
        v.set_zoom(1.6)
        v.scroll_to_page(0, animate=False)
        QTest.qWait(180)
        v._cache.clear()
        pos = QPointF(160, 100)
        dy = round((v._screen_rect(3).y() + 30) / v.TOUCHPAD_GAIN)
        with patch.object(v, "render_page", wraps=v.render_page) as sync_render, \
                patch.object(v.doc, "pagePointSize", wraps=v.doc.pagePointSize) as page_size:
            wheel = QWheelEvent(pos, pos, QPoint(0, -dy), QPoint(), Qt.NoButton, Qt.NoModifier,
                                Qt.ScrollPhase.ScrollMomentum, False)
            self.app.sendEvent(v.viewport(), wheel)
            self.assertTrue(v.scrolling())
            v._momentum.start(2000)
            v.viewport().repaint()
            self.assertIn(3, v._visible)
            for _ in range(50):
                if 3 in v._cache:
                    break
                QTest.qWait(10)
            self.assertIn(3, v._cache)
            zoom, preview = v._cache[3]
            self.assertIsNone(zoom)
            self.assertFalse(preview.isNull())
            self.assertLess(preview.width() * preview.height(), 142_000)
            # Ending momentum should sharpen the visible page without another
            # scroll or an expensive paintEvent on the UI thread.
            v.stop_scrolling()
            for _ in range(50):
                if v._cache[3][0] == v.zoom:
                    break
                QTest.qWait(10)
            zoom, sharp = v._cache[3]
            self.assertEqual(zoom, v.zoom)
            self.assertGreater(sharp.width(), preview.width())
            sync_render.assert_not_called()
            page_size.assert_not_called()

    def test_smooth_scroll_prefetch_tracks_direction_and_ignores_old_jobs(self):
        v = self.v
        self.page.btn_smooth.setChecked(True)
        v.set_zoom(1.5)
        v.scroll_to_page(3, animate=False)
        QTest.qWait(180)
        v._cache.clear()
        v.scroll_to_page(0)
        self.assertTrue(v.scroll_timer.isActive())
        v._apply_scroll_values(0, v._pages[2].y() + 20)
        v.viewport().repaint()
        self.assertEqual(next(v._prefetch_candidates()), 1)
        v._prefetch()
        request = v._pending
        self.assertIsNotNone(request)
        v._prefetch()
        self.assertEqual(v._pending, request)
        # A finished render from the previous file must not populate the
        # new file's cache, even if the zoom and page geometry are identical.
        self.assertTrue(v.load(str(self.other)))
        self.assertFalse(v._pending)
        v._page_ready(0, None, None, None, request[0])
        self.assertFalse(v._cache)
        QTest.qWait(180)
        self.assertIn(0, v._cache)
        self.assertFalse(v._cache[0][1].isNull())
        self.assertIn("Delta", v.page_text(0).text)

    def test_thumbnail_decoding_waits_for_smooth_scroll(self):
        sidebar = self.page.sidebar
        self.page.btn_sidebar.setChecked(True)
        self.page.btn_smooth.setChecked(True)
        self.v.scroll_to_page(3)
        sidebar._rendered.clear()
        with patch.object(self.v, "render_page", wraps=self.v.render_page) as render:
            sidebar._render_next_thumbnail()
            render.assert_not_called()
            self.assertTrue(sidebar._thumbnail_timer.isActive())
            self.v.stop_scrolling()
            sidebar._render_next_thumbnail()
            render.assert_called_once()

    def test_page_cache_budget_during_reading_zoom_and_tab_close(self):
        path = self.root / "long.pdf"
        with pymupdf.open() as doc:
            for i in range(40):
                doc.new_page(width=500, height=800).insert_text((40, 60), str(i))
            doc.save(path)
        page = self.w.open_document(str(path))
        v = page.viewer
        v.set_zoom(1.0)
        QTest.qWait(180)
        # Use the actual rendered size so the limit also exercises display scaling.
        v.PAGE_CACHE_BYTES = 2 * v._cache[0][1].sizeInBytes()
        for i in (0, 1, 2, 12, 20, 29, 30, 31, 38, 4):
            v.scroll_to_page(i, animate=False)
            # Keep subpixel rounding at the previous page boundary out of view.
            v.verticalScrollBar().setValue(v.verticalScrollBar().value() + 32)
            self.wait()
            self.assertEqual(v._visible, {i})
            for _ in range(50):
                if i + 1 in v._cache:
                    break
                QTest.qWait(10)
            self.assertEqual(set(v._cache), {i, i + 1})
            self.assertLessEqual(sum(img.sizeInBytes() for _, img in v._cache.values()),
                                 v.PAGE_CACHE_BYTES)

        v.set_zoom(1.6)
        QTest.qWait(180)
        self.assertEqual(set(v._cache), v._visible)
        self.assertGreater(v._cache[v.current_page][1].sizeInBytes(), v.PAGE_CACHE_BYTES)
        self.w.close_tab(self.w.tabbar.currentIndex())
        self.wait()
        # The Python wrapper is still referenced here after Qt destroys its tab.
        self.assertFalse(v._cache)

    def test_page_cache_keeps_visible_spread_over_budget(self):
        self.v.PAGE_CACHE_BYTES = 1
        self.page.btn_spread.click()
        QTest.qWait(180)
        self.assertTrue({0, 1}.issubset(self.v._visible))
        self.assertEqual(set(self.v._cache), self.v._visible)
        self.assertTrue(all(not image.isNull() for _, image in self.v._cache.values()))

    def test_spread_selection_search_zoom_dark_presentation(self):
        p, v = self.page, self.v
        p.btn_spread.click()
        self.wait()
        self.drag(self.point(40, 54), self.point(220, 54, 1))
        self.assertIn("Alpha notes 2", v.selected_text())
        p.btn_dark.click()
        self.wait()
        self.assertLess(v.viewport().grab().toImage().pixelColor(self.point(35, 150)).lightness(), 60)
        v.scroll_to_page(1)
        self.wait()
        self.key(Qt.Key_F5)
        dialog = self.app.activeModalWidget()
        self.assertIsInstance(dialog, Presentation)
        self.assertEqual(dialog.page, 1)
        self.key(Qt.Key_End)
        self.assertEqual(dialog.page, 4)
        self.key(Qt.Key_Home)
        self.key(Qt.Key_Space)
        self.key(Qt.Key_Right)
        self.key(Qt.Key_Escape)
        self.assertEqual(v.current_page, 2)
        v.hud.btn_next.click()
        self.wait()
        self.assertEqual(v.hud.current_page, 4)
        self.assertFalse(v.hud.btn_next.isEnabled())
        v.hud.btn_prev.click()
        self.wait()
        self.assertEqual(v.current_page, 2)
        old = v.zoom
        self.key(Qt.Key_Plus, Qt.ControlModifier)
        self.assertGreater(v.zoom, old)
        self.key(Qt.Key_Minus, Qt.ControlModifier)
        self.assertAlmostEqual(v.zoom, old, places=2)
        self.key(Qt.Key_0, Qt.ControlModifier)
        self.assertTrue(v.fit_mode)

    def test_vertical_tab_icons_survive_insertion_replacement_and_overflow(self):
        self.addCleanup(theme.reset)
        self.w.vertical_action.setChecked(True)
        self.w.resize(960, 440)
        tabs = self.w.vertical_tabs

        def check_icon(symbol):
            self.app.processEvents()
            item = tabs.currentItem()
            self.assertEqual(item.data(Qt.UserRole), symbol)
            rect = tabs.visualItemRect(item)
            self.assertTrue(tabs.viewport().rect().contains(rect))
            # Sample only the symbol area, excluding the title and selection edges.
            x = rect.left() + 20 if self.w._tabs_expanded else rect.center().x()
            y = rect.center().y()
            image = tabs.viewport().grab().toImage()
            scale = image.devicePixelRatio()
            tones = [image.pixelColor(int(i * scale), int(j * scale)).lightness()
                     for i in range(x - 9, x + 10) for j in range(y - 9, y + 10)]
            self.assertGreater(max(tones) - min(tones), 60)

        check_icon("document")
        for _ in range(10):
            QTest.keyClick(self.w, Qt.Key_T, Qt.ControlModifier)
        check_icon("home")
        self.assertGreater(tabs.verticalScrollBar().maximum(), 0)
        self.w.open_document(str(self.other))
        check_icon("document")
        self.w.expand_tabs_button.click()
        self.w.open_tool("split")
        check_icon("split")
        self.w.close_tab(tabs.currentRow())
        self.w.expand_tabs_button.click()
        theme.change(icons="Bold", accent="Teal")
        check_icon("document")
        self.w.new_tab()
        check_icon("home")

    def test_focus_mode_preserves_layout_and_reading_position(self):
        self.w.vertical_action.setChecked(True)
        self.w.expand_tabs_button.click()
        self.page.btn_radial.setChecked(True)
        self.page.btn_dark.setChecked(True)
        self.key(Qt.Key_F6)
        self.v.scroll_to_page(1, animate=False)
        self.wait()
        self.v.verticalScrollBar().setValue(self.v.verticalScrollBar().value() + 100)
        self.wait()
        old_y = self.v.verticalScrollBar().value()
        self.key(Qt.Key_F11)
        self.assertTrue(self.w.isFullScreen() and self.v.isVisible())
        for widget in (self.w.tab_strip, self.w.vertical_tabs, self.page.header,
                       self.page.tool_rail, self.page.radial, self.page.sidebar,
                       self.v.hud, self.v.verticalScrollBar(), self.v.horizontalScrollBar()):
            self.assertFalse(widget.isVisible())
        self.assertEqual(self.v.current_page, 1)
        self.key(Qt.Key_Escape)
        self.assertFalse(self.w.isFullScreen())
        self.assertTrue(self.w.vertical_tabs.isVisible() and self.w._tabs_expanded)
        self.assertTrue(self.page.sidebar.study.isVisible() and self.page.radial.isVisible())
        self.assertTrue(self.v.hud.isVisible() and self.v.dark_pages)
        self.assertAlmostEqual(self.v.verticalScrollBar().value(), old_y, delta=3)
        self.w.btn_focus.click()
        self.wait()
        before = self.v.verticalScrollBar().value()
        self.key(Qt.Key_PageDown)
        self.assertGreater(self.v.verticalScrollBar().value(), before)
        self.v.scroll_to_page(3, animate=False)
        self.wait()
        self.key(Qt.Key_F11)
        self.assertEqual(self.v.current_page, 3)
        self.assertTrue(self.v.fit_mode and self.w.btn_focus.isVisible())

    def test_focus_mode_edit_search_and_selection_are_safe(self):
        editor = self.edit()
        editor.edit.setText("Updated heading")
        self.key(Qt.Key_F11)
        self.assertFalse(editor.isVisible())
        self.assertEqual(self.v._undo_sources, ["text"])
        self.assertEqual(self.v.current_tool, ToolType.HAND)
        self.key(Qt.Key_F, Qt.ControlModifier)
        self.assertTrue(self.page.find_bar.isVisible())
        self.key(Qt.Key_Escape)
        self.assertFalse(self.page.find_bar.isVisible())
        self.assertTrue(self.w.isFullScreen())
        self.key(Qt.Key_F11)
        self.assertEqual(self.v.current_tool, ToolType.TEXT_EDIT)
        self.key(Qt.Key_Z, Qt.ControlModifier)
        self.assertFalse(self.v._undo_sources)
        self.key(Qt.Key_H)
        self.key(Qt.Key_F11)
        QTest.mouseDClick(self.v.viewport(), Qt.LeftButton, pos=self.point(58, 94))
        self.assertEqual(self.v.selected_text(), "Beta")
        self.key(Qt.Key_Escape)
        self.assertFalse(self.w.isFullScreen())
        self.assertEqual(self.v.current_tool, ToolType.HIGHLIGHTER)
        self.assertFalse(self.v._undo_sources)

    def test_focus_mode_maximized_zoom_and_sidebar_shortcuts(self):
        self.w.showMaximized()
        self.wait()
        self.v.set_zoom(1.35)
        self.key(Qt.Key_F11)
        self.key(Qt.Key_D, Qt.ControlModifier)
        self.assertFalse(self.w.statusBar().isVisible())
        self.key(Qt.Key_F4)
        self.assertTrue(self.w.isMaximized() and self.page.sidebar.list_widget.isVisible())
        self.assertAlmostEqual(self.v.zoom, 1.35)
        self.key(Qt.Key_F11)
        self.key(Qt.Key_F6)
        self.assertTrue(self.w.isMaximized() and self.page.sidebar.study.isVisible())
        self.key(Qt.Key_F11)
        self.w._focus_hint.click()
        self.wait()
        self.assertTrue(self.w.isMaximized() and self.page.sidebar.study.isVisible())

    def test_focus_mode_split_tabs_and_close(self):
        other = self.w.open_document(str(self.other))
        self.w.btn_split.click()
        self.wait()
        self.key(Qt.Key_F11)
        for page in (self.page, other):
            self.assertTrue(page.viewer.isVisible())
            self.assertFalse(page.header.isVisible() or page.tool_rail.isVisible())
        QTest.mouseClick(self.v.viewport(), Qt.LeftButton, pos=QPoint(10, 10))
        self.assertIs(self.w.pages.currentWidget(), self.page)
        self.assertTrue(self.w.isFullScreen())
        self.key(Qt.Key_F11)
        self.assertTrue(self.w.pages.pair and self.page.header.isVisible() and other.header.isVisible())
        self.key(Qt.Key_F11)
        self.key(Qt.Key_T, Qt.ControlModifier)
        self.assertFalse(self.w.isFullScreen() or self.w.btn_focus.isVisible())
        self.assertTrue(self.w.tab_strip.isVisible())
        self.key(Qt.Key_1, Qt.AltModifier)
        self.key(Qt.Key_F11)
        self.key(Qt.Key_W, Qt.ControlModifier)
        self.assertFalse(self.w.isFullScreen())
        self.assertTrue(self.w.tab_strip.isVisible() and other.header.isVisible())

    def test_remember_last_page_after_restart(self):
        self.addCleanup(theme.reset)
        self.w.btn_settings.click()
        panel = self.w.settings_panel
        panel.tabs.button(2).click()
        self.assertFalse(panel.switches["resume"].isChecked())
        panel.switches["resume"].click()
        panel.dismiss()
        self.v.scroll_to_page(2, animate=False)
        with pymupdf.open() as doc:
            for i in range(65):
                doc.new_page(width=480 if i % 2 else 620, height=715 if i % 3 else 480)
            doc.save(self.other)
        page = self.w.open_document(str(self.other))
        self.wait()
        page.viewer.scroll_to_page(49, animate=False)
        self.wait()
        self.assertTrue(self.w.close())

        # Simulate opening a file directly at startup, before the first resize.
        subprocess.run([sys.executable, "-c", """
import sys
from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from rt_pdf.app import PDFReader
from rt_pdf.ui.material import setup
app = QApplication([])
QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, sys.argv[1])
setup(app)
window = PDFReader(start_home=False)
window.show()
page = window.open_document(sys.argv[2])
assert page.viewer.current_page == 49
QTest.qWait(100)
assert page.viewer.hud.spin_page.value() == 50
assert page.sidebar.list_widget.currentRow() == 49
assert window.open_document(sys.argv[3]).viewer.current_page == 2
window.close()
""", str(self.root), str(self.other), str(self.path)], check=True, timeout=10)

    def test_remember_last_page_tab_close_and_shortened_file(self):
        self.addCleanup(theme.reset)
        self.v.scroll_to_page(3, animate=False)
        self.w.close_tab(self.w.pages.indexOf(self.page))
        theme.change(resume=True)
        page = self.w.open_document(str(self.path))
        self.assertEqual(page.viewer.current_page, 0)
        page.viewer.scroll_to_page(3, animate=False)
        self.w.close_tab(self.w.pages.indexOf(page))
        self.wait()

        copy = self.root / "other" / self.path.name
        copy.parent.mkdir()
        copy.write_bytes(self.path.read_bytes())
        self.assertEqual(self.w.open_document(str(copy)).viewer.current_page, 0)
        with pymupdf.open() as doc:
            doc.new_page()
            doc.new_page()
            doc.save(self.path)
        page = self.w.open_document(str(self.path))
        self.assertEqual(page.viewer.current_page, 1)
        page.viewer.scroll_to_page(0, animate=False)
        self.w.close_tab(self.w.pages.indexOf(page))
        self.assertEqual(self.w.open_document(str(self.path)).viewer.current_page, 0)

    def test_split_focus_shortcuts_close_and_reopen(self):
        self.page.btn_dark.click()
        self.v.scroll_to_page(3)
        self.wait()
        other = self.w.open_document(str(self.other))
        self.w.btn_split.click()
        self.wait()
        self.assertTrue(self.page.isVisible() and other.isVisible())
        self.assertFalse(self.page.sidebar.isVisible())
        self.assertTrue(all(size > 0 for size in self.w.pages.sizes()))
        self.key(Qt.Key_F, Qt.ControlModifier)
        self.assertTrue(other.find_bar.input.hasFocus())
        QTest.mouseClick(self.v.viewport(), Qt.LeftButton, pos=QPoint(12, 10))
        self.assertIs(self.w.pages.currentWidget(), self.page)
        self.find("Alpha notes 4")
        self.assertEqual(other.find_bar.input.text(), "")
        self.key(Qt.Key_W, Qt.ControlModifier)
        self.assertFalse(self.w.pages.pair)
        self.assertIs(self.w.pages.currentWidget(), other)
        self.key(Qt.Key_T, Qt.ControlModifier | Qt.ShiftModifier)
        restored = self.w.pages.currentWidget()
        self.assertEqual(restored.viewer.current_pdf_path, str(self.path))
        self.assertEqual(restored.viewer.current_page, 3)
        self.assertTrue(restored.viewer.dark_pages)
        self.assertTrue(restored.sidebar.isVisible())

    def test_split_picker_cancel_and_non_document_restore(self):
        with patch("rt_pdf.app.PdfPicker.choose", return_value=""):
            self.w.btn_split.click()
            self.assertFalse(self.w.btn_split.isChecked())
        with patch("rt_pdf.app.PdfPicker.choose", return_value=str(self.other)):
            self.w.btn_split.click()
        self.assertEqual(len(self.w.pages.pair), 2)
        self.w.btn_split.click()
        self.assertTrue(self.w.pages.currentWidget().sidebar.isVisible())
        self.w.open_tool("merge")
        self.w.close_tab(self.w.tabbar.currentIndex())
        self.w.reopen_tab()
        self.assertEqual(self.w.pages.currentWidget().tool, "merge")
        self.key(Qt.Key_T, Qt.ControlModifier)
        self.assertFalse(self.w.btn_split.isVisible())
        self.key(Qt.Key_1, Qt.AltModifier)
        self.assertIs(self.w.pages.currentWidget(), self.page)

    def test_settings_preserve_active_edit_page_cache_and_ink(self):
        self.addCleanup(theme.reset)
        editor = self.edit()
        editor.edit.setText("Before switching themes")
        editor.edit.setSelection(7, 9)
        color = QColor("#a855f7")
        self.v.set_color(color)
        editor_color = editor.op.color.name()
        cached = self.v._cache[0][1]
        self.key(Qt.Key_Comma, Qt.ControlModifier)
        panel = self.w.settings_panel
        self.assertTrue(panel.isVisible())
        self.assertGreater(self.w.btn_settings.x(), self.w.btn_split.x())
        panel.swatches["Teal"].click()
        panel.sliders["floating"][0].setValue(30)
        self.assertIn("rgba(", self.v.hud.styleSheet())
        self.assertIn(theme.primary, editor.bar.styleSheet())
        panel.groups["controls"].button(2).click()
        self.assertTrue(self.v.hud.isHidden())
        panel.groups["controls"].button(1).click()
        self.assertEqual(self.v.hud.y(), 16)
        self.key(Qt.Key_Escape)
        self.assertTrue(editor.edit.hasFocus())
        self.assertEqual(editor.edit.text(), "Before switching themes")
        self.assertEqual(editor.edit.selectedText(), "switching")
        self.assertEqual(editor.op.color.name(), editor_color)
        self.assertEqual(self.v.current_color, color)
        self.assertIs(cached, self.v._cache[0][1])
        self.key(Qt.Key_B, Qt.ControlModifier)
        self.key(Qt.Key_Return)
        self.assertIn("Before switching themes", self.saved()[0].get_text())

    def test_text_cancel_noop_edit_bold_undo_redo_save(self):
        e = self.edit()
        self.assertEqual(e.edit.selectedText(), "Alpha notes 1")
        QTest.keyClicks(e.edit, "Cancelled")
        self.key(Qt.Key_Escape)
        self.assertFalse(self.v._undo_sources)
        self.edit()
        self.key(Qt.Key_Return)
        self.assertFalse(self.v._undo_sources)
        self.edit()
        for expected in (True, False, True):
            self.key(Qt.Key_B, Qt.ControlModifier)
            self.assertEqual(e.btn_bold.isChecked(), expected)
            self.assertEqual(e.edit.selectedText(), "Alpha notes 1")
        QTest.keyClicks(e.edit, "Edited caption")
        self.key(Qt.Key_Return)
        self.assertTrue(self.page.property("dirty"))
        self.key(Qt.Key_Z, Qt.ControlModifier)
        self.assertFalse(self.v._undo_sources)
        self.key(Qt.Key_Y, Qt.ControlModifier)
        self.assertEqual(self.v._undo_sources, ["text"])
        self.assertEqual(len(self.find("Edited caption").matches), 1)
        self.assertFalse(self.find("Alpha notes 1").matches)
        doc = self.saved()
        page = doc[0]
        self.assertNotIn("Alpha notes 1", page.get_text())
        span = next(sp for b in page.get_text("dict")["blocks"] for line in b["lines"]
                    for sp in line["spans"] if "Edited caption" in sp["text"])
        self.assertTrue(span["flags"] & 16)
        self.assertAlmostEqual(span["size"], 18.5)
        self.assertTrue(page.get_drawings())
        self.assertIn("Unchanged neighbor", page.get_text())

    def test_move_existing_text_reedit_undo_and_save(self):
        e = self.edit()
        e.edit.setSelection(0, 5)
        delta = self.point(110, 215) - self.point(40, 60)
        self.move_text(delta)
        self.assertEqual(e.edit.selectedText(), "Alpha")
        self.assertTrue(e.edit.hasFocus())
        self.assertAlmostEqual(e.op.origin.x(), 110, delta=1)
        self.assertAlmostEqual(e.op.origin.y(), 215, delta=1)
        self.key(Qt.Key_Return)
        self.assertEqual(self.v._undo_sources, ["text"])
        manager = self.v.text_manager
        self.assertIsNone(manager.find_span_at(0, QPointF(55, 54)))
        self.assertIsNone(self.v.page_text(0).position(QPointF(55, 54)))
        self.assertEqual(self.v.page_text(0).selection_at(QPointF(115, 210)), (0, 5))
        self.key(Qt.Key_Z, Qt.ControlModifier)
        self.assertIsNone(manager.find_span_at(0, QPointF(115, 210)))
        self.assertEqual(manager.find_span_at(0, QPointF(55, 54))[0].text, "Alpha notes 1")
        self.key(Qt.Key_Y, Qt.ControlModifier)
        self.edit(210, 115)
        original = e.op.origin
        self.move_text(QPoint(-20, 30))
        self.key(Qt.Key_Escape)
        self.assertEqual(self.edit(210, 115).op.origin, original)
        self.key(Qt.Key_Right, Qt.AltModifier)
        self.key(Qt.Key_Down, Qt.AltModifier)
        self.assertEqual(e.op.origin, original + QPointF(1, 1))
        e.btn_done.click()
        self.assertEqual(len(manager.undo_stack), 2)
        self.v.undo()
        self.assertEqual(manager.find_span_at(0, QPointF(115, 210))[0].origin, original)
        self.v.redo()
        doc = self.saved()
        hits = doc[0].search_for("Alpha notes 1")
        self.assertEqual(len(hits), 1)
        self.assertAlmostEqual(hits[0].x0, original.x() + 1, delta=0.1)
        self.assertTrue(hits[0].contains((115, 210)))
        self.assertIn("Beta and gamma", doc[0].get_text())
        self.assertTrue(doc[0].get_drawings())
        self.assertEqual(self.edit(210, 115).edit.text(), "Alpha notes 1")

    def test_move_added_text_zoom_and_page_limits(self):
        self.v.set_zoom(1.5)
        self.v.scroll_to_page(0, animate=False)
        self.wait()
        e = self.edit(150, 120, tool=ToolType.TEXT_ADD)
        e.edit.setText("Moved note")
        e.btn_bold.click()
        start = e.op.origin
        self.move_text(self.point(185, 210) - self.point(120, 150))
        self.assertAlmostEqual(e.op.origin.x() - start.x(), 65, delta=0.6)
        self.assertAlmostEqual(e.op.origin.y() - start.y(), 60, delta=0.6)
        e.btn_done.click()
        self.edit(205, 190)
        self.assertTrue(e.btn_bold.isChecked())
        self.move_text(QPoint(2500, 2500))
        self.assertAlmostEqual(e.snapshot().hit_bbox.right(), 500)
        self.assertAlmostEqual(e.snapshot().hit_bbox.bottom(), 700)
        self.move_text(QPoint(-2500, -2500))
        self.assertAlmostEqual(e.snapshot().hit_bbox.left(), 0)
        self.assertAlmostEqual(e.snapshot().hit_bbox.top(), 0)
        e.cancel()
        doc = self.saved()
        hits = doc[0].search_for("Moved note")
        self.assertEqual(len(hits), 1)
        self.assertTrue(hits[0].contains((190, 205)))
        self.assertIn("Alpha notes 1", doc[0].get_text())

    def test_move_text_on_rotated_page(self):
        self.v.scroll_to_page(4, animate=False)
        self.wait()
        e = self.edit(55, 646, 4)
        self.move_text(self.point(500, 110, 4) - self.point(640, 40, 4))
        self.key(Qt.Key_Left, Qt.AltModifier)
        self.key(Qt.Key_Up, Qt.AltModifier)
        self.assertAlmostEqual(e.op.origin.x(), 109, delta=1)
        self.assertAlmostEqual(e.op.origin.y(), 201, delta=1)
        e.btn_done.click()
        self.assertEqual(self.edit(115, 505, 4).edit.text(), "Alpha notes 5")
        e.cancel()
        doc = self.saved()
        page = doc[4]
        hits = page.search_for("Alpha notes 5")
        self.assertEqual(len(hits), 1)
        self.assertTrue((hits[0] * page.rotation_matrix).contains((505, 115)))

    def test_size_buttons_keep_selection_and_save_half_points(self):
        editor = self.edit(95)
        self.wait()
        self.assertEqual(editor.spin_size.singleStep(), 0.5)
        self.assertTrue(editor.bar.rect().contains(editor.btn_done.geometry()))
        self.assertFalse(editor.weight_row.isVisible())
        editor.edit.setSelection(8, -4)
        for button, expected in [(editor.btn_size_up, 16.5), (editor.btn_size_down, 16),
                                 (editor.btn_size_up, 16.5)]:
            QTest.mouseClick(button, Qt.LeftButton)
            self.assertEqual(editor.op.font_size, expected)
            self.assertTrue(editor.edit.hasFocus())
            self.assertEqual(editor.edit.selectedText(), " and")
            self.assertEqual(editor.edit.cursorPosition(), 4)
        QTest.mouseClick(editor.btn_bold, Qt.LeftButton)
        self.assertTrue(editor.weight_row.isVisible())
        self.assertEqual(editor.edit.selectedText(), " and")
        self.assertEqual(editor.snapshot().font_size, 16.5)
        QTest.mouseClick(editor.btn_done, Qt.LeftButton)
        self.key(Qt.Key_Z, Qt.ControlModifier)
        self.assertFalse(self.v._undo_sources)
        self.key(Qt.Key_Y, Qt.ControlModifier)
        self.assertEqual(self.edit(95).spin_size.value(), 16.5)
        self.key(Qt.Key_Return)
        doc = self.saved()
        span = next(s for b in doc[0].get_text("dict")["blocks"] for line in b["lines"]
                    for s in line["spans"] if s["text"] == "Beta and gamma")
        self.assertAlmostEqual(span["size"], 16.5)
        self.assertTrue(span["flags"] & 16)

    def test_shift_size_shortcuts_preserve_input_and_zoom(self):
        editor = self.edit()
        zoom = self.v.zoom
        for key, expected in ((Qt.Key_Plus, 19), (Qt.Key_Equal, 19.5),
                              (Qt.Key_Minus, 19), (Qt.Key_Underscore, 18.5)):
            self.key(key, Qt.ShiftModifier)
            self.assertEqual(editor.edit.selectedText(), "Alpha notes 1")
            self.assertEqual(editor.spin_size.value(), expected)
            self.assertEqual(editor.op.font_size, expected)
            self.assertEqual(self.v.zoom, zoom)
        self.key(Qt.Key_Escape)
        self.assertFalse(self.v._undo_sources)
        editor = self.edit(180, 40, tool=ToolType.TEXT_ADD)
        QTest.keyClicks(editor.edit, "A-B")
        editor.edit.setCursorPosition(1)
        self.key(Qt.Key_Plus, Qt.ShiftModifier)
        self.assertEqual(editor.op.font_size, 13.5)
        QTest.keyClicks(editor.edit, "1")
        self.assertEqual(editor.edit.text(), "A1-B")
        editor.spin_size.setFocus()
        self.key(Qt.Key_Minus, Qt.ShiftModifier)
        self.assertEqual(editor.op.font_size, 13)
        self.assertTrue(editor.edit.hasFocus())
        self.key(Qt.Key_Escape)
        self.assertFalse(self.v._undo_sources)

    def test_font_size_limits_and_direct_entry(self):
        editor = self.edit()
        editor.spin_size.setFocus()
        editor.spin_size.selectAll()
        QTest.keyClicks(editor.spin_size, "21.5")
        self.assertEqual(editor.op.font_size, 21.5)
        QTest.keyClick(editor.spin_size, Qt.Key_Up)
        self.assertEqual(editor.op.font_size, 22)
        for size, button, key in ((6, editor.btn_size_down, Qt.Key_Minus),
                                  (120, editor.btn_size_up, Qt.Key_Plus)):
            editor.spin_size.setValue(size)
            self.assertFalse(button.isEnabled())
            self.key(key, Qt.ShiftModifier)
            self.assertEqual(editor.op.font_size, size)
        self.key(Qt.Key_Escape)

    def test_formatting_without_typing_and_reediting(self):
        e = self.edit()
        e.spin_size.setValue(23.5)
        e.btn_done.click()
        self.assertTrue(self.v._undo_sources)
        self.edit()
        self.assertEqual(e.spin_size.value(), 23.5)
        e.btn_done.click()
        self.assertEqual(len(self.v._undo_sources), 1)
        self.edit(95)
        with patch("rt_pdf.editing.text_editor.QColorDialog.getColor", return_value=QColor("#009933")):
            e.btn_color.click()
        e.btn_done.click()
        self.assertEqual(len(self.v._undo_sources), 2)
        self.edit(115)
        e.btn_italic.click()
        e.btn_done.click()
        doc = self.saved()
        spans = {s["text"]: s for b in doc[0].get_text("dict")["blocks"]
                 for line in b["lines"] for s in line["spans"]}
        self.assertEqual(spans["Alpha notes 1"]["size"], 23.5)
        self.assertEqual(spans["Beta and gamma"]["color"], 0x009933)
        self.assertTrue(spans["Unchanged neighbor"]["flags"] & 2)

    def test_add_delete_edit_again_save_as_and_in_place(self):
        self.page.btn_spread.click()
        self.wait()
        e = self.edit(175, 40, 1, ToolType.TEXT_ADD)
        QTest.keyClicks(e.edit, "New material")
        self.key(Qt.Key_B, Qt.ControlModifier)
        e.slider_bold.setValue(70)
        self.assertEqual(e.op.bold_weight, 750)
        e.btn_done.click()
        self.edit(170, 45, 1)
        self.assertEqual(e.edit.text(), "New material")
        QTest.keyClicks(e.edit, "Updated")
        e.btn_done.click()
        self.edit(95, 60, 1)
        e.btn_delete.click()
        output = self.root / "updated"
        with patch("rt_pdf.app.QFileDialog.getSaveFileName", return_value=(str(output), "")):
            self.key(Qt.Key_S, Qt.ControlModifier | Qt.ShiftModifier)
        with pymupdf.open(str(output) + ".pdf") as doc:
            self.assertNotIn("Beta and gamma", doc[1].get_text())
            self.assertIn("Updated", doc[1].get_text())
            self.assertIn("Beta and gamma", doc[0].get_text())
            self.assertIn("Unchanged neighbor", doc[1].get_text())
        self.edit(170, 45, 1)
        QTest.keyClicks(e.edit, "Final version")
        self.key(Qt.Key_S, Qt.ControlModifier)
        with pymupdf.open(str(output) + ".pdf") as doc:
            self.assertIn("Final version", doc[1].get_text())
            self.assertNotIn("Updated", doc[1].get_text())

    def test_ink_rectangle_highlighter_erase_and_combined_history(self):
        self.key(Qt.Key_P)
        self.key(Qt.Key_A)
        self.assertTrue(self.page.tool_popover.isVisible())
        self.key(Qt.Key_A)
        self.drag(self.point(45, 150), self.point(140, 150))
        self.edit(95).btn_delete.click()
        self.key(Qt.Key_R)
        self.drag(self.point(45, 180), self.point(145, 205))
        preset = next(b for b in self.page.tool_rail.findChildren(QPushButton)
                      if b.toolTip() == "Yellow Highlighter")
        preset.click()
        self.assertEqual(self.v.current_tool, ToolType.HIGHLIGHTER)
        self.drag(self.point(45, 55), self.point(140, 55))
        self.key(Qt.Key_E)
        QTest.mouseClick(self.v.viewport(), Qt.LeftButton, pos=self.point(45, 150))
        self.assertEqual(len(self.v.ann_manager.pages_annotations[0]), 2)
        for _ in range(4):
            self.v.undo()
        self.assertFalse(self.v.text_manager.has_pending_edits())
        for _ in range(4):
            self.v.redo()
        self.v.undo()
        doc = self.saved()
        types = sorted(a.type[0] for a in doc[0].annots())
        self.assertEqual(types, sorted([pymupdf.PDF_ANNOT_INK, pymupdf.PDF_ANNOT_HIGHLIGHT, pymupdf.PDF_ANNOT_SQUARE]))
        self.assertEqual(len(self.v.ann_manager.pages_annotations[0]), 3)

    def print_to_file(self, output, configure=None):
        # Only replace the modal prompt. Exercise Qt's real print engine without
        # ever sending a test job to the machine's default printer.
        def accept(dialog):
            dialog.destination.setCurrentIndex(0)
            if configure:
                configure(dialog)
            with patch("rt_pdf.printing.dialog.QFileDialog.getSaveFileName", return_value=(str(output), "")):
                dialog.submit.click()
            return dialog.result()

        return patch("rt_pdf.printing.dialog.PrintDialog.exec", accept)

    def test_print_shortcut_includes_unsaved_edits_and_ink(self):
        original = self.path.read_bytes()
        self.key(Qt.Key_P)
        self.v.set_color(QColor("red"))
        self.v.set_stroke_width(6)
        self.drag(self.point(45, 150), self.point(140, 150))
        self.key(Qt.Key_H)
        self.v.set_color(QColor("yellow"))
        self.drag(self.point(45, 95), self.point(140, 95))
        self.v.set_dark_pages(True)
        editor = self.edit()
        editor.edit.setText("Changed")
        editor.op.color = QColor("blue")
        output = self.root / "printed.pdf"
        with self.print_to_file(output, lambda d: d.ranges.button(1).click()), \
                patch("rt_pdf.app.QMessageBox.warning") as warning:
            self.key(Qt.Key_P, Qt.ControlModifier)
        warning.assert_not_called()
        self.assertEqual(original, self.path.read_bytes())
        self.assertEqual(self.v._undo_sources, ["ann", "ann", "text"])
        self.assertTrue(self.v.dark_pages)
        with pymupdf.open(output) as doc:
            self.assertEqual(len(doc), 1)
            image = pymupdf.Pixmap(doc, doc[0].get_images()[0][0])
            self.assertGreater(image.width, 1500)
            self.assertLess(image.width * image.height, 9_020_000)

            def rgb(x, y):
                return image.pixel(round(x * image.width / 500), round(y * image.height / 700))

            self.assertTrue(all(c > 245 for c in rgb(200, 200)))
            self.assertGreater(rgb(90, 150)[0], 220)
            self.assertLess(rgb(90, 150)[1], 60)
            text = [rgb(x, 54) for x in range(40, 110)]
            highlight = [rgb(x, 94) for x in range(45, 135)]
            self.assertTrue(any(b > 170 and r < 90 for r, g, b in text))
            self.assertTrue(any(r > 225 and b < 210 for r, g, b in highlight))
        self.v.undo()
        self.assertFalse(self.v.text_manager.has_pending_edits())

    def test_print_current_rotated_page_fits_landscape_sheet(self):
        self.v.scroll_to_page(4, animate=False)
        self.wait()
        output = self.root / "rotated.pdf"
        with self.print_to_file(output, lambda d: d.ranges.button(1).click()), \
                patch("rt_pdf.app.QMessageBox.warning") as warning:
            self.w.btn_print.click()
        warning.assert_not_called()
        with pymupdf.open(output) as doc:
            self.assertEqual(len(doc), 1)
            page = doc[0]
            self.assertGreater(page.rect.width, page.rect.height)
            image = page.get_image_info()[0]
            bounds = pymupdf.Rect(image["bbox"])
            self.assertTrue(page.rect.contains(bounds))
            self.assertAlmostEqual(bounds.width / bounds.height, 700 / 500, places=2)
            self.assertAlmostEqual(bounds.x0, page.rect.width - bounds.x1, delta=1)
            self.assertAlmostEqual(bounds.y0, page.rect.height - bounds.y1, delta=1)

    def test_print_range_copies_and_active_pane(self):
        other = self.w.open_document(str(self.other))
        self.w.btn_split.click()
        self.wait()
        self.v.setFocus()
        self.wait()
        output = self.root / "range.pdf"
        names = []

        def configure(dialog):
            names.append(dialog.printer.docName())
            dialog.printer.setResolution(96)
            dialog.ranges.button(3).click()
            dialog.selected.setText("2-3")
            dialog.order.setCurrentIndex(1)
            dialog.copies.setValue(2)
            dialog.collate.setChecked(True)

        with self.print_to_file(output, configure), patch("rt_pdf.app.QMessageBox.warning") as warning:
            self.w.btn_print.click()
        warning.assert_not_called()
        self.assertEqual(names, [self.path.name])
        with pymupdf.open(output) as doc:
            sizes = [page.get_images()[0][2:4] for page in doc]
            self.assertEqual([w > h for w, h in sizes], [True, False, True, False])
        other.viewer.setFocus()
        self.wait()
        with self.print_to_file(output, configure), patch("rt_pdf.app.QMessageBox.warning") as warning:
            self.w.btn_print.click()
        warning.assert_not_called()
        self.assertEqual(names[-1], self.other.name)

    def test_print_advanced_and_dropdown_mouse_interaction(self):
        from rt_pdf.printing.dialog import PrintDialog

        def choose(box, row):
            QTest.mouseClick(box, Qt.LeftButton, pos=box.rect().center())
            self.wait()
            view = box.view()
            self.assertTrue(view.isVisible())
            item = box.model().index(row, 0)
            view.scrollTo(item)
            self.wait()
            pos = view.visualRect(item).center()
            QTest.mouseMove(view.viewport(), pos)
            QTest.mouseClick(view.viewport(), Qt.LeftButton, pos=pos)
            self.wait()
            self.assertEqual(box.currentIndex(), row)
            self.assertFalse(view.isVisible())

        with pymupdf.open(self.path) as doc:
            dialog = PrintDialog(self.w, self.v, doc)
            dialog.destination.setCurrentIndex(0)
            dialog.show()
            self.addCleanup(dialog.close)
            QTest.qWait(130)
            self.assertFalse(dialog.preview.pixmap().isNull())
            self.assertEqual(dialog.plan.sheets, 5)
            QTest.mouseClick(dialog.next, Qt.LeftButton)
            self.assertEqual(dialog.sheet, 1)
            QTest.mouseClick(dialog.previous, Qt.LeftButton)
            self.assertEqual(dialog.sheet, 0)
            choose(dialog.destination, 0)
            choose(dialog.paper, 1)
            choose(dialog.orientation, 1)
            QTest.mouseClick(dialog.tabs.button(1), Qt.LeftButton)
            self.assertEqual(dialog.panel.currentIndex(), 1)
            choose(dialog.color, 1)
            choose(dialog.per_sheet, 2)
            choose(dialog.order, 1)
            choose(dialog.flow, 1)
            choose(dialog.margins, 4)
            self.assertTrue(dialog.custom.isVisible())
            self.assertTrue(dialog.plan.gray and dialog.plan.down_first)
            self.assertEqual(list(dialog.plan.pages), [4, 3, 2, 1, 0])
            self.assertEqual(dialog.plan.sheets, 2)
            dialog.sides[0].setValue(999)
            self.assertFalse(dialog.submit.isEnabled())
            dialog.sides[0].setValue(20)
            self.assertTrue(dialog.submit.isEnabled())
            QTest.mouseClick(dialog.tabs.button(0), Qt.LeftButton)
            self.assertEqual(dialog.panel.currentIndex(), 0)
            QTest.mouseClick(dialog.ranges.button(3), Qt.LeftButton)
            self.assertTrue(dialog.selected.isVisible())
            for invalid in ("", "0", "1, 6", "5-2", "1,,3"):
                dialog.selected.setText(invalid)
                self.assertFalse(dialog.submit.isEnabled())
            dialog.selected.setText("1, 3–5")
            self.assertTrue(dialog.submit.isEnabled())
            dialog.reject()

    def test_print_all_pages_on_custom_paper(self):
        from rt_pdf.printing.dialog import print_pdf
        output = self.root / "custom.pdf"

        def configure(dialog):
            dialog.printer.setResolution(96)
            dialog.paper.setCurrentIndex(dialog.paper.count() - 1)
            dialog.units.setCurrentIndex(1)
            dialog.paper_width.setValue(10)
            dialog.paper_height.setValue(4.5)
            dialog.units.setCurrentIndex(2)
            self.assertAlmostEqual(dialog.paper_width.value(), 720)
            self.assertAlmostEqual(dialog.paper_height.value(), 324)

        with self.print_to_file(output, configure):
            print_pdf(self.v, self.w)
        with pymupdf.open(output) as doc:
            self.assertEqual(len(doc), 5)
            for page in doc:
                self.assertAlmostEqual(page.rect.width, 720, delta=1)
                self.assertAlmostEqual(page.rect.height, 324, delta=1)
                self.assertEqual(len(page.get_image_info()), 1)

    def test_print_selected_gapped_pages_and_multiple_pages_per_sheet(self):
        from rt_pdf.printing.dialog import print_pdf
        output = self.root / "multiple.pdf"

        def configure(dialog):
            dialog.printer.setResolution(96)
            dialog.ranges.button(3).click()
            dialog.selected.setText("1, 3-5, 3")
            dialog.per_sheet.setCurrentIndex(2)
            dialog.color.setCurrentIndex(1)
            dialog.flow.setCurrentIndex(1)
            dialog.margins.setCurrentIndex(3)
            self.assertEqual(dialog.plan.pages, [0, 2, 3, 4])

        with self.print_to_file(output, configure):
            print_pdf(self.v, self.w)
        with pymupdf.open(output) as doc:
            self.assertEqual(len(doc), 1)
            page = doc[0]
            images = page.get_image_info()
            self.assertEqual(len(images), 4)
            self.assertTrue(all(i["colorspace"] == 1 for i in images))
            boxes = [pymupdf.Rect(i["bbox"]) for i in images]
            self.assertLess(boxes[0].y0, boxes[1].y0)
            self.assertLess(boxes[1].x0, boxes[2].x0)
            self.assertTrue(all(box.x0 >= 55 and box.y0 >= 55 for box in boxes))
            self.assertEqual([box.width > box.height for box in boxes], [False, True, False, True])

    def test_print_current_view_uses_zoom_and_both_scroll_offsets(self):
        from rt_pdf.printing.dialog import print_pdf
        output = self.root / "view.pdf"
        self.v.set_zoom(3.5)
        self.v.scroll_to_page(0, animate=False)
        self.wait()
        self.v._apply_scroll_values(self.point(4, 12).x() + self.v.horizontalScrollBar().value(),
                                    self.point(4, 12).y() + self.v.verticalScrollBar().value())
        self.wait()
        page = self.v._screen_rect(0)
        visible = self.v.viewport().rect()
        self.assertTrue(page.contains(visible))
        self.v.set_dark_pages(True)
        with self.print_to_file(output, lambda d: d.ranges.button(2).click()):
            print_pdf(self.v, self.w)
        with pymupdf.open(output) as doc:
            self.assertEqual(len(doc), 1)
            image = pymupdf.Pixmap(doc, doc[0].get_images()[0][0])
            self.assertAlmostEqual(image.width / image.height, visible.width() / visible.height(), delta=.01)
            self.assertGreater(image.width, visible.width())
            # The blue header starts at (10, 20) and extends across the viewport.
            for x, y, blue in ((6, 36, False), (120, 36, True), (120, 130, False)):
                pos = self.point(x, y)
                sample = image.pixel(round(pos.x()*image.width/visible.width()),
                                     round(pos.y()*image.height/visible.height()))
                self.assertEqual(sample[0] < 245, blue)
                self.assertGreater(sample[2], 245)

    def test_print_current_view_keeps_spread_together(self):
        from rt_pdf.printing.dialog import print_pdf
        self.page.btn_spread.click()
        self.wait()
        output = self.root / "spread.pdf"
        with self.print_to_file(output, lambda d: d.ranges.button(2).click()):
            print_pdf(self.v, self.w)
        with pymupdf.open(output) as doc:
            self.assertEqual(len(doc), 1)
            images = doc[0].get_image_info()
            self.assertGreaterEqual(len(images), 2)
            left, right = [pymupdf.Rect(i["bbox"]) for i in images[:2]]
            self.assertLess(left.x1, right.x0)
            self.assertAlmostEqual(left.y0, right.y0, delta=1)

    def test_print_cancel_failure_and_source_protection(self):
        editor = self.edit()
        editor.edit.setText("Still editing")
        with patch("rt_pdf.printing.dialog.PrintDialog.exec", return_value=0):
            self.w.btn_print.click()
        self.assertTrue(editor.isVisible())
        self.assertEqual(editor.edit.text(), "Still editing")
        original = self.path.read_bytes()
        with self.print_to_file(self.path), patch("rt_pdf.app.QMessageBox.warning") as warning:
            self.w.btn_print.click()
        warning.assert_called_once()
        self.assertEqual(self.path.read_bytes(), original)
        existing = self.root / "existing.pdf"
        existing.write_bytes(b"original")
        with self.print_to_file(existing), patch("rt_pdf.app.QMessageBox.warning") as warning, \
                patch("rt_pdf.printing.layout._draw_page", side_effect=RuntimeError("render failed")):
            self.w.btn_print.click()
        warning.assert_called_once()
        self.assertEqual(existing.read_bytes(), b"original")
        with self.print_to_file(existing), patch("rt_pdf.app.QMessageBox.warning") as warning, \
                patch("rt_pdf.printing.dialog.QProgressDialog.wasCanceled", side_effect=[False, True]):
            self.w.btn_print.click()
        warning.assert_not_called()
        self.assertEqual(existing.read_bytes(), b"original")
        self.w.new_tab()
        self.wait()
        self.assertFalse(self.w.btn_print.isVisible())
        with patch("rt_pdf.printing.dialog.PrintDialog.exec") as dialog:
            self.key(Qt.Key_P, Qt.ControlModifier)
        dialog.assert_not_called()

    def test_dirty_close_cancel_discard_and_history(self):
        self.edit().btn_delete.click()
        with patch("rt_pdf.app.QMessageBox.question", return_value=QMessageBox.Cancel):
            self.w.close_tab(0)
        self.assertFalse(self.w.closed_tabs)
        with patch("rt_pdf.app.QMessageBox.question", return_value=QMessageBox.Discard):
            self.w.close_tab(0)
        self.assertEqual(len(self.w.closed_tabs), 1)
        self.w.reopen_tab()
        self.assertIn("Alpha notes 1", self.w.pages.currentWidget().viewer.page_text(0).text)

    def test_freehand_ink_ignores_audio_and_hover_brush(self):
        box = QRectF(0, 0, 100, 100)
        for tool in (ToolType.PEN, ToolType.HIGHLIGHTER):
            image = QImage(100, 100, QImage.Format_ARGB32)
            image.fill(Qt.white)
            painter = QPainter(image)
            painter.setBrush(QColor("#cfb4ff"))
            stroke = AnnotationStroke(tool, 0, [QPointF(10, 10), QPointF(90, 10),
                                                QPointF(90, 90)], width=6)
            stroke.render(painter, box, box.size())
            painter.end()
            self.assertEqual(image.pixelColor(70, 40), QColor(Qt.white))
            self.assertNotEqual(image.pixelColor(50, 10), QColor(Qt.white))

    def test_windows_wheel_lines_and_fractional_detents(self):
        v = self.v
        pos = QPointF(120, 120)
        v.smooth_scroll = False
        with patch("rt_pdf.reader.viewer.sys.platform", "win32"), \
                patch.object(QApplication, "wheelScrollLines", return_value=3):
            for delta, expected in ((-120, 60), (-30, 75), (120, 15)):
                event = QWheelEvent(pos, pos, QPoint(), QPoint(0, delta), Qt.NoButton,
                                    Qt.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
                v.wheelEvent(event)
                self.assertEqual(v.verticalScrollBar().value(), expected)

    def test_font_matching_prioritizes_the_pdf_family(self):
        from PySide6.QtGui import QFontDatabase

        fonts = ["Arial", "DejaVu Sans", "Times New Roman", "Calibri"]
        with patch.object(QFontDatabase, "families", return_value=fonts):
            for name, expected in (("ArialMT", "Arial"), ("ABCDEF+Calibri-Bold", "Calibri"),
                                   ("TimesNewRomanPS-ItalicMT", "Times New Roman"),
                                   ("DejaVuSans-BoldOblique", "DejaVu Sans")):
                self.assertEqual(_pick_installed_qt_family(_clean_font_family(name), ["Arial"]), expected)
        # The subset in the example PDF carries a misleading serif flag.
        self.assertEqual(resolve_font("DejaVu Sans Bold", 20)[1], "hebo")

    def test_wheel_zoom_scroll_thumbnail_and_drop(self):
        v = self.v
        def wheel(modifiers):
            event = QWheelEvent(QPointF(80, 80), QPointF(80, 80), QPoint(), QPoint(0, -120),
                                Qt.NoButton, modifiers, Qt.NoScrollPhase, False)
            self.app.sendEvent(v.viewport(), event)
        old = v.zoom
        wheel(Qt.ControlModifier)
        self.assertLess(v.zoom, old)
        self.page.btn_smooth.click()
        wheel(Qt.NoModifier)
        QTest.qWait(90)
        self.assertGreater(v.verticalScrollBar().value(), 0)
        self.page.btn_smooth.click()
        self.page.sidebar.list_widget.itemClicked.emit(self.page.sidebar.list_widget.item(2))
        self.wait()
        self.assertEqual(v.current_page, 2)
        self.key(Qt.Key_F4)
        self.assertTrue(self.page.sidebar.isHidden())
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(str(self.other))])
        args = (Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier)
        enter = QDragEnterEvent(QPoint(10, 10), *args)
        self.w.dragEnterEvent(enter)
        self.assertTrue(enter.isAccepted())
        self.w.dropEvent(QDropEvent(QPointF(10, 10), *args))
        self.assertEqual(self.w.pages.currentWidget().viewer.current_pdf_path, str(self.other))


    def test_rotated_text_selection_edit_and_annotation(self):
        v = self.v
        v.scroll_to_page(4)
        self.wait()
        self.drag(self.point(646, 40, 4), self.point(646, 87, 4))
        self.assertEqual(v.selected_text(), "Alpha")
        e = self.edit(55, 646, 4)
        QTest.keyClicks(e.edit, "Rotated edit")
        e.btn_done.click()
        self.assertIn("Rotated edit", v.page_text(4).text)
        self.page._on_tool_selected(ToolType.PEN)
        self.drag(self.point(580, 65, 4), self.point(580, 118, 4))
        doc = self.saved()
        self.assertIn("Rotated edit", doc[4].get_text())
        self.assertNotIn("Alpha notes 5", doc[4].get_text())
        stroke = v.ann_manager.pages_annotations[4][0]
        self.assertAlmostEqual(stroke.points[0].x(), 580, delta=1)

    def test_embedded_font_existing_comments_and_unicode(self):
        path = self.root / "embedded.pdf"
        with pymupdf.open() as doc:
            page = doc.new_page(width=500, height=700)
            face = pymupdf.Font("helv")
            page.insert_font(fontname="Embedded", fontbuffer=face.buffer)
            page.insert_text((40, 60), "Café résumé", fontname="Embedded", fontsize=18)
            page.add_freetext_annot((40, 100, 250, 125), "Existing comment")
            doc.save(path)
        self.page = self.w.open_document(str(path))
        self.v = self.page.viewer
        self.wait()
        editor = self.edit()
        self.assertIsNotNone(editor.op.embedded_face)
        editor.edit.setText("Résumé café")
        editor.btn_done.click()
        self.assertEqual(len(self.find("RÉSUMÉ").matches), 1)
        doc = self.saved()
        self.assertIn("Résumé café", doc[0].get_text())
        self.assertIn("Existing comment", doc[0].get_text())

    def test_home_filter_open_remove_and_clear(self):
        self.w._remember_files([str(self.other)])
        self.w.new_tab()
        home = self.w.pages.currentWidget()
        home.btn_recent_tab.click()
        home.search_edit.setText("SECOND")
        self.wait()
        self.assertEqual(home.file_list.count(), 1)
        row = home.file_list.itemWidget(home.file_list.item(0))
        QTest.qWait(50)
        self.assertEqual(row.pages.text(), "5 pages")
        self.assertFalse(row.cover.pixmap().isNull())
        QTest.mouseClick(row.findChild(FilenameLabel), Qt.LeftButton)
        self.wait()
        self.assertEqual(self.w.pages.currentWidget().viewer.current_pdf_path, str(self.other))
        self.w.new_tab()
        home = self.w.pages.currentWidget()
        home.remove_recent_file(str(self.path))
        self.assertEqual(home.recent_files, [str(self.other)])
        home.btn_clear_recent.click()
        self.assertEqual(home.recent_files, [])
        self.assertTrue(self.path.exists() and self.other.exists())

    def finish_tool(self, tool):
        self.assertIsNotNone(tool.process, tool.status.text())
        self.assertTrue(tool.process.waitForFinished(10000))
        self.wait()
        self.assertTrue(tool.form.isEnabled())
        self.assertIsNone(tool.process, tool.status.text())

    def test_tool_picker_multiple_files_and_preview(self):
        self.w._remember_files([str(self.path), str(self.other)])
        self.w.open_tool("merge")
        tool = self.w.pages.currentWidget()
        tool.choose_input()
        picker = tool.picker
        picker.navigate(None)
        self.wait()
        picker.files.selectAll()
        self.assertEqual(picker.open_button.text(), "Add 2 PDFs")
        picker.open_button.click()
        self.assertIsNone(tool.picker)
        self.assertEqual(tool.files, [str(self.path), str(self.other)])
        self.assertTrue(tool.run_button.isEnabled())
        self.w.open_tool("stamp")
        tool = self.w.pages.currentWidget()
        tool.set_files([str(self.path)])
        tool.ranges.setText("2-3")
        tool.watermark.setText("DRAFT")
        QTest.qWait(150)
        self.assertFalse(tool.cover.pixmap().isNull())
        self.assertEqual(tool.preview_page, 1)
        tool.next_page.click()
        self.assertEqual(tool.preview_page, 2)
        tool.filename.selectAll()
        QTest.keyClicks(tool.filename, "Numbered")
        tool.start.setValue(11)
        self.assertEqual(tool.filename.text(), "Numbered")
        tool.run_button.click()
        self.finish_tool(tool)
        with pymupdf.open(self.root / "Numbered.pdf") as doc:
            self.assertIn("12", doc[2].get_text())
            self.assertIn("DRAFT", doc[1].get_text())
            self.assertNotIn("DRAFT", doc[0].get_text())

    def test_tool_drop_append_order_remove_and_save(self):
        self.w.open_tool("merge")
        tool = self.w.pages.currentWidget()
        self.wait()
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(str(self.path))])
        args = (Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier)
        self.app.sendEvent(tool, QDragEnterEvent(QPoint(5, 5), *args))
        self.app.sendEvent(tool, QDropEvent(QPointF(5, 5), *args))
        self.assertEqual(tool.files, [str(self.path)])
        self.assertFalse(tool.run_button.isEnabled())
        tool.set_files([str(self.other), str(self.path)])
        tool.order.setCurrentRow(2)
        tool._remove()
        self.drag_item(tool.order, 1, 0)
        self.assertEqual(tool.files, [str(self.other), str(self.path)])
        tool.filename.setText(self.path.stem)
        tool.run_button.click()
        self.assertIsNone(tool.process)
        self.assertIn("source", tool.status.text())
        tool.filename.setText("Result")
        tool.run_button.click()
        self.finish_tool(tool)
        with pymupdf.open(self.root / "Result.pdf") as doc:
            self.assertIn("Delta notes", doc[0].get_text())
            self.assertIn("Alpha notes", doc[5].get_text())
        self.assertEqual(len(list(self.root.glob("*.pdf"))), 3)

    def test_export_clipboard_handout_and_image_count(self):
        self.w.open_tool("export")
        tool = self.w.pages.currentWidget()
        tool.set_files([str(self.path)])
        self.assertEqual(tool.extension.text(), ".zip")
        tool.ranges.setText("7")
        self.assertFalse(tool.run_button.isEnabled())
        tool.ranges.setText("2")
        self.assertEqual(tool.extension.text(), ".png")
        tool.mode.setCurrentIndex(tool.mode.findData("txt"))
        tool.copy_button.click()
        self.finish_tool(tool)
        self.assertIn("Alpha notes 2", self.app.clipboard().text())
        self.assertNotIn("Alpha notes 1", self.app.clipboard().text())
        self.assertEqual(set(self.root.glob("*.txt")), set())
        tool.run_button.click()
        self.finish_tool(tool)
        self.assertIn("Alpha notes 2", Path(tool.result).read_text())
        tool.mode.setCurrentIndex(tool.mode.findData("handout"))
        tool.run_button.click()
        self.finish_tool(tool)
        with pymupdf.open(tool.result) as doc:
            self.assertEqual(len(doc), 3)

    def test_export_reader_highlight_to_clipboard_and_notes_file(self):
        QTest.mouseDClick(self.v.viewport(), Qt.LeftButton, pos=self.point(58, 94))
        self.key(Qt.Key_H)
        marked = self.saved()
        self.w.open_tool("export")
        tool = self.w.pages.currentWidget()
        tool.mode.setCurrentIndex(tool.mode.findData("notes"))
        tool.set_files([marked.name])
        QTest.qWait(150)
        self.assertTrue(tool.excerpt.isVisible())
        self.assertIn("Beta", tool.excerpt.text())
        self.assertEqual(tool.extension.text(), ".md")
        tool.copy_button.click()
        self.finish_tool(tool)
        notes = self.app.clipboard().text()
        self.assertIn("## Page 1\n\n> Beta", notes)
        self.assertNotIn("gamma", notes)
        self.assertFalse(list(self.root.glob("*.md")))
        tool.run_button.click()
        self.finish_tool(tool)
        self.assertEqual(Path(tool.result).read_text(), notes)
        tool.ranges.setText("3")
        tool.copy_button.click()
        self.finish_tool(tool)
        self.assertIn("No saved", tool.status.text())
        self.assertEqual(self.app.clipboard().text(), notes)

    def test_lecture_preview_tracks_selection_and_sheet_count(self):
        self.w.open_tool("export")
        tool = self.w.pages.currentWidget()
        tool.set_files([str(self.path)])
        tool.mode.setCurrentIndex(tool.mode.findData("lecture"))
        self.assertFalse(tool.copy_button.isVisible())
        self.assertEqual(tool.page_number.text(), "Sheet 1 / 2")
        tool.slides.buttons[2].click()
        self.assertIn("3 A4 sheets", tool.summary.text())
        tool.next_page.click()
        tool.next_page.click()
        self.assertEqual(tool.page_number.text(), "Sheet 3 / 3")
        self.assertFalse(tool.next_page.isEnabled())
        QTest.qWait(150)
        self.assertFalse(tool.cover.pixmap().isNull())
        tool.ranges.setText("8")
        self.assertFalse(tool.run_button.isEnabled())
        tool.ranges.setText("2, 5")
        self.assertEqual(tool.page_number.text(), "Sheet 1 / 1")
        tool.run_button.click()
        self.finish_tool(tool)
        with pymupdf.open(tool.result) as doc:
            self.assertEqual(len(doc), 1)
            self.assertIn("Alpha notes 5", doc[0].get_text())
            self.assertNotIn("Alpha notes 3", doc[0].get_text())
        tool.mode.setCurrentIndex(tool.mode.findData("txt"))
        self.assertEqual(tool.preview_page, 1)
        self.assertEqual(tool.page_number.text(), "2 / 5")

    def test_split_preview_and_chapter_selection(self):
        book = self.root / "book.pdf"
        with pymupdf.open(self.path) as doc:
            doc.set_toc([[1, "Book", 1], [2, "Intro", 1], [2, "Methods", 2], [2, "Results", 5]])
            doc.save(book)
        self.w.open_tool("split")
        tool = self.w.pages.currentWidget()
        tool.set_files([str(book)])
        opts = tool.split_options
        opts.radio_ranges.click()
        self.wait()
        self.assertTrue(opts.chapters.isVisible())
        self.assertEqual(opts.chapters.count(), 3)
        self.assertFalse(tool.run_button.isEnabled())
        opts.chapters.activated.emit(1)
        self.assertEqual(tool._options(), {"ranges": [(2, 4)]})
        self.assertEqual(tool.preview_page, 1)
        self.assertFalse(tool.delivery.isVisible())
        self.assertEqual(tool.filename.text(), "book_pp2-4")
        self.assertEqual(tool.extension.text(), ".pdf")
        bar = opts.split_bar
        QTest.mouseClick(bar, Qt.LeftButton, pos=QPoint(bar.width() - 2, 10))
        self.assertEqual(tool.preview_page, 4)
        QTest.keyClick(bar, Qt.Key_Left)
        self.assertEqual(tool.preview_page, 3)
        QTest.keyClick(bar, Qt.Key_Home)
        self.assertEqual(tool.preview_page, 0)
        self.assertEqual(tool._options(), {"ranges": [(2, 4)]})
        opts.chapters.activated.emit(0)
        self.assertTrue(opts.combine.isVisible())
        self.assertEqual(tool.extension.text(), ".zip")
        opts.combine.click()
        self.assertIn("4 pages", tool.summary.text())
        self.assertEqual(tool._options(), {"ranges": [(2, 4), (1, 1)], "combine": True})
        opts.radio_all.click()
        self.assertFalse(opts.combine.isVisible())
        self.assertEqual(tool.delivery.currentData(), "zip")
        tool.set_files([str(self.path)])
        tool.split_options.radio_ranges.click()
        self.assertFalse(tool.split_options.chapters.isVisible())
        tool.split_options.edit_ranges.setText("3-8")
        self.assertFalse(tool.run_button.isEnabled())
        tool.split_options.edit_ranges.setText("3")
        self.assertEqual(tool.filename.text(), "notes_p3")
        self.assertEqual(tool.preview_page, 2)

    def test_existing_output_must_be_confirmed(self):
        self.w.open_tool("split")
        tool = self.w.pages.currentWidget()
        tool.set_files([str(self.path)])
        target = self.root / "existing.zip"
        target.write_bytes(b"previous")
        tool.filename.setText("existing")
        tool.run_button.click()
        self.assertEqual(tool.currentIndex(), 1)
        self.key(Qt.Key_Escape)
        self.assertEqual(tool.currentIndex(), 0)
        self.assertIsNone(tool.process)
        self.assertEqual(target.read_bytes(), b"previous")
        tool.run_button.click()
        replace = next(b for b in tool.currentWidget().findChildren(QPushButton) if b.text() == "Replace file")
        replace.click()
        self.finish_tool(tool)
        self.assertTrue(target.read_bytes().startswith(b"PK"))

    def test_split_output_switch_and_reselect(self):
        home = self.w.new_tab()
        home.btn_tools_tab.click()
        home.toolRequested.emit("split")
        tool = self.w.pages.currentWidget()
        tool.set_files([str(self.path)])
        tool.set_files([str(self.other)])
        self.assertEqual(tool.extension.text(), ".zip")
        tool.delivery.setCurrentIndex(1)
        self.assertTrue(tool.folder_output)
        tool.split_options.radio_ranges.click()
        tool.split_options.edit_ranges.setText("3, 1-2")
        tool.split_options.combine.click()
        self.assertEqual(tool.extension.text(), ".pdf")
        self.assertFalse(tool.folder_output)
        tool.back_button.click()
        self.assertIs(self.w.pages.currentWidget(), home)
        home.toolRequested.emit("split")
        self.assertIs(self.w.pages.currentWidget(), tool)
        tool.run_button.click()
        self.finish_tool(tool)
        with pymupdf.open(tool.result) as doc:
            self.assertEqual(len(doc), 3)
            self.assertIn("Delta notes 3", doc[0].get_text())

    def test_organizer_batch_select_keep_rotate_remove(self):
        dialog = Organizer(self.v)
        dialog.show()
        dialog.selection.setText("1, 3-4")
        dialog.select_range()
        self.assertEqual(len(dialog.grid.selectedItems()), 3)
        dialog.rotate()
        dialog.keep.click()
        out = self.root / "kept.pdf"
        dialog.export(out)
        with pymupdf.open(out) as doc:
            self.assertEqual([p.rotation for p in doc], [90, 90, 90])
            self.assertIn("Alpha notes 3", doc[1].get_text())
        dialog.reset()
        dialog.selection.setText("1, 3-4")
        dialog.select_range()
        dialog.remove.click()
        self.assertEqual([dialog.grid.item(i).text() for i in range(2)], ["Page 2", "Page 5"])
        dialog.reject()
        dialog.deleteLater()

    def test_tool_forms_and_background_jobs(self):
        picture = self.root / "image.png"
        Image.new("RGB", (64, 64), "blue").save(picture)
        for name in TOOLS:
            with self.subTest(tool=name):
                self.w.open_tool(name)
                tool = self.w.pages.currentWidget()
                paths = [str(picture if name == "convert" else self.path)]
                if name == "merge":
                    paths.append(str(self.other))
                tool.set_files(paths)
                if hasattr(tool, "ranges"):
                    tool.ranges.setText("1–2")
                if name == "security":
                    tool.password.setText("sample")
                if name == "split":
                    options = tool.split_options
                    options.spin_num_splits.setValue(3)
                    options._distribute_evenly()
                    self.assertEqual(len(tool._options()["cut_points"]), 2)
                    options.edit_cut_points.setText("1, 3")
                    self.assertEqual(tool._options(), {"cut_points": [1, 3]})
                    options.radio_ranges.click()
                    options.edit_ranges.setText("1-3,4-5")
                    self.assertEqual(tool._options(), {"ranges": [(1, 3), (4, 5)]})
                    options.radio_all.click()
                    self.assertEqual(tool._options(), {})
                dest = self.root / name
                if tool.folder_output:
                    dest.mkdir()
                else:
                    dest = dest.with_suffix(tool.extension.text())
                tool._start(str(dest), tool._options())
                self.w.tabbar.setCurrentIndex(0)
                self.assertTrue(tool.process.waitForFinished(10000))
                self.wait()
                self.assertTrue(tool.form.isEnabled())
                self.assertTrue(dest.exists(), tool.status.text())
                if tool.folder_output:
                    self.assertTrue(list(dest.iterdir()), tool.status.text())
                else:
                    self.assertGreater(dest.stat().st_size, 0)
                if name == "merge":
                    tool.open_btn.click()
                    self.assertEqual(self.w.pages.currentWidget().viewer.doc.pageCount(), 10)

    def test_long_search_replacement_and_scan_without_text(self):
        path = self.root / "long.pdf"
        with pymupdf.open() as doc:
            for i in range(150):
                page = doc.new_page()
                page.insert_text((100, 750), f"Section {i + 1}")
            doc.new_page()
            doc.save(path)
        self.page = self.w.open_document(str(path))
        self.v = self.page.viewer
        self.wait()
        self.assertLessEqual(len(self.v.text_manager.pdf_spans), 1)
        self.assertLess(len(self.page.sidebar._rendered), 10)
        self.page.btn_find.click()
        bar = self.page.find_bar
        bar.input.setText("Section")
        bar.input.setText("Section 150")
        for _ in range(60):
            if not bar.timer.isActive():
                break
            self.wait()
        self.assertEqual(bar.counter.text(), "1 / 1")
        self.assertEqual(self.v.current_page, 149)
        self.assertLessEqual(len(self.v.text_manager.pdf_spans), 32)
        self.assertIn("Section 1", self.v.page_text(0).text)
        QTest.qWait(100)
        self.assertIn(149, self.page.sidebar._rendered)
        self.assertEqual(self.v.page_text(150).text, "")
        box = next(self.v.page_text(149).rectangles(0, 11))
        match = self.v._page_to_screen_rect(149, box)
        self.assertTrue(self.v.viewport().rect().contains(match.center().toPoint()))
        bar.input.setText("Section")
        bar.dismiss()
        self.assertFalse(bar.timer.isActive())
        self.assertFalse(bar.matches)

    def test_zoom_gesture_autoscroll_and_hud(self):
        v = self.v
        old = v.zoom
        pos = QPointF(120, 80)
        event = QNativeGestureEvent(Qt.ZoomNativeGesture, QPointingDevice.primaryPointingDevice(),
                                    2, pos, pos, pos, .15, QPointF())
        self.app.sendEvent(v.viewport(), event)
        self.assertAlmostEqual(v.zoom, old * 1.15)
        v.fit_width()
        v.scroll_to_page(0)
        self.wait()
        view = v.viewport()
        QTest.mousePress(view, Qt.LeftButton, pos=self.point(40, 54))
        end = QPoint(180, view.height() - 2)
        QTest.mouseMove(view, end)
        QTest.qWait(125)
        self.assertGreater(v.verticalScrollBar().value(), 0)
        QTest.mouseRelease(view, Qt.LeftButton, pos=end)
        self.assertFalse(v._selection_scroll.isActive())
        self.assertIn("Unchanged", v.selected_text())
        v.hud.spin_page.setValue(3)
        v.hud.spin_page.editingFinished.emit()
        self.wait()
        self.assertEqual(v.current_page, 2)

    def test_compact_split_header_and_inline_editor(self):
        self.w.resize(910, 720)
        other = self.w.open_document(str(self.other))
        self.w.btn_split.click()
        self.wait()
        self.assertLessEqual(self.w.width(), 910)
        self.assertAlmostEqual(self.page.width(), other.width(), delta=2)
        for page in (self.page, other):
            self.assertGreater(page.doc_title.width(), 0)
            for btn in (page.btn_open, page.btn_save_as, page.btn_header_save):
                self.assertTrue(btn.isVisible() and page.header.rect().contains(btn.geometry()))
        editor = self.edit()
        self.assertTrue(self.v.viewport().rect().contains(editor.geometry()))
        editor.cancel()

    def test_two_panes_save_only_active_and_restore_multiple(self):
        other = self.w.open_document(str(self.other))
        self.w.vertical_action.setChecked(True)
        self.w.btn_split.click()
        self.wait()
        e = self.edit()
        QTest.keyClicks(e.edit, "Left only")
        self.key(Qt.Key_Return)
        self.key(Qt.Key_S, Qt.ControlModifier)
        with pymupdf.open(self.path) as left, pymupdf.open(self.other) as right:
            self.assertIn("Left only", left[0].get_text())
            self.assertIn("Delta notes 1", right[0].get_text())
        self.w.tabbar.setCurrentIndex(1)
        self.assertIs(self.w.pages.currentWidget(), other)
        self.w.btn_split.click()
        self.w.close_tab(1)
        self.w.close_tab(0)
        for path in (self.path, self.other):
            self.w.reopen_tab()
            self.wait()
            self.assertEqual(self.w.pages.currentWidget().viewer.current_pdf_path, str(path))
        self.assertFalse(self.w.closed_tabs)

    def test_new_text_selection_and_save_after_style_change(self):
        e = self.edit(180, 40, tool=ToolType.TEXT_ADD)
        QTest.keyClicks(e.edit, "New text for selection")
        e.btn_bold.click()
        e.btn_italic.click()
        self.key(Qt.Key_Return)
        self.key(Qt.Key_Escape)
        self.drag(self.point(40, 175), self.point(235, 175))
        self.assertEqual(self.v.selected_text(), "New text for selection")
        doc = self.saved()
        span = next(span for b in doc[0].get_text("dict")["blocks"] for line in b["lines"]
                    for span in line["spans"] if "New text for selection" in span["text"])
        self.assertEqual(span["flags"] & 18, 18)
        self.assertIn("Alpha notes 1", doc[0].get_text())
