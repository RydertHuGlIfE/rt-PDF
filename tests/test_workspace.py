import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from annotation import ToolType
from main import PDFReader, ViewerPage


class WorkspaceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.config = tempfile.TemporaryDirectory()
        QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, cls.config.name)
        cls.addClassCleanup(cls.config.cleanup)

    def setUp(self):
        self.window = PDFReader()
        self.window.show()
        self.app.processEvents()
        self.addCleanup(self.window.close)

    def test_file_picker_survives_tab_changes(self):
        window = self.window
        window.open_tool("compress")
        tool = window.pages.currentWidget()
        tool.mode.setCurrentIndex(3)
        tool.choose_input()
        window.new_tab()
        window.close_tab(0)
        window.tabbar.setCurrentIndex(0)
        self.assertIs(window.pages.currentWidget(), tool)
        self.assertIs(tool.currentWidget(), tool.picker)
        self.assertFalse(tool.picker.isWindow())
        self.assertIsNone(self.app.activeModalWidget())
        tool.picker.reject()
        self.assertEqual(tool.mode.currentData(), "target")
        window.close_tab(0)
        self.assertEqual(window.tabbar.count(), 1)

    def test_sidebar_reopens_and_wheel_can_be_dragged(self):
        page = ViewerPage()
        self.window._insert(page, "Canvas")
        self.app.processEvents()
        page.btn_sidebar.click()
        self.assertTrue(page.sidebar.isHidden())
        self.window.new_tab()
        self.window.tabbar.setCurrentIndex(self.window.pages.indexOf(page))
        page.btn_sidebar.click()
        self.assertTrue(page.sidebar.isVisible())
        self.assertGreater(page.viewer_splitter.sizes()[0], 0)
        page.btn_radial.setChecked(True)
        self.app.processEvents()
        handle = page.radial.btn_props
        start = page.radial.pos()
        delta = QPoint(-100, 20)
        QTest.mousePress(handle, Qt.MouseButton.LeftButton, pos=handle.rect().center())
        QTest.mouseMove(handle, handle.rect().center() + delta)
        QTest.mouseRelease(handle, Qt.MouseButton.LeftButton, pos=handle.rect().center())
        self.assertEqual(page.radial.pos(), start + delta)
        self.assertFalse(page.tool_popover.isVisible())

    def test_radial_and_rail_settings_follow_the_palette(self):
        page = ViewerPage()
        self.window._insert(page, "Canvas")
        for radial in (False, True, False):
            page.btn_radial.setChecked(radial)
            self.app.processEvents()
            palette = page.radial if radial else page.tool_rail
            self.assertTrue(palette.isVisible())
            self.assertNotEqual(page.radial.isVisible(), page.tool_rail.isVisible())
            palette.buttons[ToolType.PEN].click()
            if not page.tool_popover.isVisible():
                palette.buttons[ToolType.PEN].click()
            for width in (920, 1200):
                self.window.resize(width, 740)
                self.app.processEvents()
                self.assertTrue(page.tool_popover.isVisible())
                self.assertLess(page.tool_popover.geometry().right(), palette.x())
                self.assertTrue(page.workspace.rect().contains(page.tool_popover.geometry()))
            palette.btn_props.click()
            self.assertFalse(page.tool_popover.isVisible())
