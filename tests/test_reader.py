"""End-to-end reader tests with real Qt events and disposable PDFs."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
from PySide6.QtCore import Qt, QPoint, QPointF, QSettings, QMimeData, QUrl
from PySide6.QtGui import (QColor, QWheelEvent, QDropEvent, QDragEnterEvent,
                           QNativeGestureEvent, QPointingDevice)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

from annotation import ToolType
from main import PDFReader
from homepage import FilenameLabel
from toolkit import TOOLS
from PIL import Image
from presentation import Presentation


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
        with patch("main.QFileDialog.getOpenFileName", return_value=("", "")):
            self.w.btn_split.click()
            self.assertFalse(self.w.btn_split.isChecked())
        with patch("main.QFileDialog.getOpenFileName", return_value=(str(self.other), "")):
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
        with patch("text_editor.QColorDialog.getColor", return_value=QColor("#009933")):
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
        with patch("main.QFileDialog.getSaveFileName", return_value=(str(output), "")):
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
        self.assertEqual(types, sorted([pymupdf.PDF_ANNOT_INK]*2 + [pymupdf.PDF_ANNOT_SQUARE]))
        self.assertEqual(len(self.v.ann_manager.pages_annotations[0]), 3)

    def test_dirty_close_cancel_discard_and_history(self):
        self.edit().btn_delete.click()
        with patch("main.QMessageBox.question", return_value=QMessageBox.Cancel):
            self.w.close_tab(0)
        self.assertFalse(self.w.closed_tabs)
        with patch("main.QMessageBox.question", return_value=QMessageBox.Discard):
            self.w.close_tab(0)
        self.assertEqual(len(self.w.closed_tabs), 1)
        self.w.reopen_tab()
        self.assertIn("Alpha notes 1", self.w.pages.currentWidget().viewer.page_text(0).text)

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
                    dest = dest.with_suffix(".txt" if name == "text" else ".pdf")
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
