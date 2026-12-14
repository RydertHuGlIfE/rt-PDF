import os
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from annotation import ToolType
from homepage import HomePage
from main import PDFReader, ViewerPage
from material import WaveSlider
from toolkit import TOOLS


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

    def test_vertical_tabs_only_expand_or_collapse_on_command(self):
        window = self.window
        window.vertical_action.setChecked(True)
        tabs = window.vertical_tabs
        button = window.expand_tabs_button
        first = tabs.itemWidget(tabs.item(0))
        self.app.processEvents()
        collapsed = tabs.width()
        QTest.mouseMove(tabs.viewport(), QPoint(10, 10))
        self.assertTrue(first.title_label.isHidden())
        self.assertTrue(first.close_button.isHidden())
        self.assertEqual(button.text(), "Expand")

        QTest.mouseClick(button, Qt.LeftButton)
        QTest.mouseMove(window.pages, QPoint(20, 20))
        window.new_tab()
        self.app.processEvents()
        self.assertGreater(tabs.width(), collapsed)
        self.assertEqual(button.text(), "Collapse")
        for i in range(tabs.count()):
            row = tabs.itemWidget(tabs.item(i))
            self.assertTrue(row.title_label.isVisible())
            self.assertTrue(row.close_button.isVisible())

        QTest.keyClick(button, Qt.Key_Space)
        self.assertEqual(tabs.width(), collapsed)
        self.assertTrue(first.title_label.isHidden())

    def test_recent_files_fit_after_window_shrinks(self):
        home = self.window.pages.currentWidget()
        old_files = home.settings.value("recentFiles", [], type=list)
        self.addCleanup(home.settings.setValue, "recentFiles", old_files)
        with tempfile.NamedTemporaryFile(suffix=".pdf") as pdf:
            home.settings.setValue("recentFiles", [pdf.name])
            home.refresh_recent_files()
            home.btn_recent_tab.click()
            self.app.processEvents()
            files = home.file_list
            row = files.itemWidget(files.item(0))
            self.window.resize(650, 550)
            self.app.processEvents()
            self.assertEqual(row.width(), files.viewport().width())
            self.assertEqual(home.columns, 1)
            self.window.resize(1200, 780)
            self.app.processEvents()
            self.assertEqual(row.width(), files.viewport().width())
            self.assertEqual(home.columns, 2)

    def test_wave_slider_click_drag_and_keyboard(self):
        slider = WaveSlider()
        self.addCleanup(slider.close)
        slider.setRange(10, 110)
        slider.resize(212, 32)
        slider.show()
        self.app.processEvents()
        values = []
        slider.valueChanged.connect(values.append)
        QTest.mousePress(slider, Qt.LeftButton, pos=QPoint(106, 16))
        self.assertEqual(slider.value(), 60)
        QTest.mouseMove(slider, QPoint(211, 16))
        QTest.mouseRelease(slider, Qt.LeftButton, pos=QPoint(211, 16))
        self.assertFalse(slider.isSliderDown())
        self.assertEqual(values, [60, 110])
        QTest.keyClick(slider, Qt.Key_Left)
        self.assertEqual(slider.value(), 109)
        QTest.keyClick(slider, Qt.Key_Home)
        self.assertEqual(slider.value(), 10)
        slider.setLayoutDirection(Qt.RightToLeft)
        QTest.mouseClick(slider, Qt.LeftButton, pos=QPoint(1, 16))
        self.assertEqual(slider.value(), 110)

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

    def test_escape_returns_from_each_tool_with_form_state_intact(self):
        window = self.window
        home = window.pages.currentWidget()
        for name in TOOLS:
            with self.subTest(tool=name):
                window.open_tool(name)
                tool = window.pages.currentWidget()
                if name == "compress":
                    tool.mode.setCurrentIndex(3)
                    tool.target.setFocus()
                elif hasattr(tool, "ranges"):
                    tool.ranges.setText("1-3")
                    tool.ranges.setFocus()
                elif tool.multiple:
                    tool.order.setFocus()
                elif name == "security":
                    tool.password.setFocus()
                else:
                    tool.back_button.setFocus()
                self.app.processEvents()
                QTest.keyClick(self.app.focusWidget(), Qt.Key_Escape)
                self.assertIs(window.pages.currentWidget(), home)
                self.assertTrue(home.btn_tools_tab.isChecked())
                self.assertGreaterEqual(window.pages.indexOf(tool), 0)
                if hasattr(tool, "ranges"):
                    self.assertEqual(tool.ranges.text(), "1-3")

    def test_back_button_returns_to_origin_or_recreates_home(self):
        window = self.window
        window.vertical_action.setChecked(True)
        home = window.pages.currentWidget()
        window.open_tool("export")
        tool = window.pages.currentWidget()
        window.new_tab()
        window.tabbar.setCurrentIndex(window.pages.indexOf(tool))
        tool.form.setEnabled(False)  # A running job disables only the form.
        QTest.mouseClick(tool.back_button, Qt.LeftButton)
        self.assertIs(window.pages.currentWidget(), home)
        window.close_tab(2)
        window.close_tab(0)
        QTest.qWait(10)
        self.assertIs(window.pages.currentWidget(), tool)
        QTest.keyClick(window, Qt.Key_Escape)
        new_home = window.pages.currentWidget()
        self.assertIsInstance(new_home, HomePage)
        self.assertTrue(new_home.btn_tools_tab.isChecked())
        self.assertEqual(window.vertical_tabs.currentRow(), window.pages.indexOf(new_home))

    def test_escape_dismisses_nested_tool_controls_first(self):
        window = self.window
        home = window.pages.currentWidget()
        window.open_tool("export")
        tool = window.pages.currentWidget()
        tool.mode.setFocus()
        self.app.processEvents()
        tool.mode.showPopup()
        QTest.keyClick(tool.mode.view(), Qt.Key_Escape)
        self.assertFalse(tool.mode.view().isVisible())
        self.assertIs(window.pages.currentWidget(), tool)
        # Qt's offscreen platform loses the active window when a popup closes.
        window.activateWindow()
        self.app.processEvents()
        tool.choose_input()
        self.app.processEvents()
        self.assertTrue(tool.picker.isAncestorOf(self.app.focusWidget()))
        QTest.keyClick(self.app.focusWidget(), Qt.Key_Escape)
        self.assertIsNone(tool.picker)
        self.assertIs(window.pages.currentWidget(), tool)
        tool._confirm_output(__file__, {})
        QTest.keyClick(self.app.focusWidget(), Qt.Key_Escape)
        self.assertEqual(tool.currentIndex(), 0)
        self.assertIsNone(tool.process)
        self.assertIs(window.pages.currentWidget(), tool)
        QTest.keyClick(window, Qt.Key_Escape)
        self.assertIs(window.pages.currentWidget(), home)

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
