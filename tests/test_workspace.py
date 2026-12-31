import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, QPoint, Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from rt_pdf.app import PDFReader
from rt_pdf.editing.annotations import ToolType
from rt_pdf.reader.page import ViewerPage
from rt_pdf.tools import TOOLS
from rt_pdf.ui.appearance import DEFAULTS, OPTIONS, theme
from rt_pdf.ui.home import HomePage
from rt_pdf.ui.material import WaveSlider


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

    def test_settings_on_home_and_tool_esc_does_not_switch_tabs(self):
        window = self.window
        self.assertIsNone(window.settings_panel)
        self.assertTrue(window.btn_settings.isVisible())
        window.resize(630, 490)
        QTest.keyClick(window, Qt.Key_Comma, Qt.ControlModifier)
        panel = window.settings_panel
        self.assertTrue(panel.isVisible())
        window.resize(610, 480)
        self.app.processEvents()
        self.assertTrue(window.rect().contains(panel.geometry()))
        self.assertGreater(panel.stack.currentWidget().verticalScrollBar().maximum(), 0)
        QTest.mouseClick(panel, Qt.LeftButton, pos=QPoint(16, 30))
        self.assertTrue(panel.isVisible())
        QTest.mouseClick(window.btn_settings, Qt.LeftButton)
        self.assertFalse(panel.isVisible())
        window.open_tool("split")
        tool = window.pages.currentWidget()
        window.btn_settings.click()
        QTest.keyClick(panel, Qt.Key_Escape)
        self.assertFalse(panel.isVisible())
        self.assertIs(window.pages.currentWidget(), tool)
        window.btn_settings.click()
        QTest.mouseClick(tool, Qt.LeftButton, pos=QPoint(4, 10))
        self.assertFalse(panel.isVisible())
        self.assertFalse(window.btn_settings.isChecked())

    def test_custom_accent_reaches_hidden_tabs_and_checks_invalid_settings(self):
        self.addCleanup(theme.reset)
        window = self.window
        home = window.pages.currentWidget()
        window.open_tool("stamp")
        window.btn_settings.click()
        panel = window.settings_panel
        with patch("rt_pdf.ui.preferences.QColorDialog.getColor", return_value=QColor("#318542")):
            panel.custom.click()
        self.assertEqual(theme["custom"], "#318542")
        self.assertEqual(theme["accent"], "Custom")
        self.assertTrue(QColor(theme.primary).isValid())
        self.assertGreater(QColor(theme.primary).lightnessF(), .7)
        window.tabbar.setCurrentIndex(window.pages.indexOf(home))
        self.app.processEvents()
        self.assertIn(theme.primary, home.styleSheet())
        self.assertFalse(panel.isVisible())
        # Guard against unusable transparency or malformed accent settings.
        settings = QSettings("rt-PDF", "rt-PDF")
        settings.setValue("appearance/window", 200)
        settings.setValue("appearance/custom", "invalid")
        theme.load()
        self.assertEqual(theme["window"], 0)
        self.assertEqual(theme["custom"], DEFAULTS["custom"])

    def test_wayland_transparency_on_start_drag_resize_and_reset(self):
        self.addCleanup(theme.reset)
        theme.change(window=25)
        # Exercise the Wayland path on the offscreen Qt raster backend.
        with patch.object(QApplication, "platformName", return_value="wayland"), \
                patch.object(PDFReader, "setWindowOpacity") as native:
            window = PDFReader()
            self.addCleanup(window.close)
            window.show()
            self.app.processEvents()

            def alpha():
                return window.grab().toImage().pixelColor(12, 12).alpha()

            self.assertEqual(alpha(), 191)
            window.btn_settings.click()
            panel = window.settings_panel
            panel.reveal.setCurrentTime(panel.reveal.duration())
            slider = panel.sliders["window"][0]
            QTest.mousePress(slider, Qt.LeftButton, pos=QPoint(6, 10))
            QTest.mouseMove(slider, QPoint(slider.width() - 6, 10))
            self.assertEqual(alpha(), 153)
            QTest.mouseRelease(slider, Qt.LeftButton, pos=QPoint(slider.width() - 6, 10))
            self.assertEqual(theme["window"], 40)
            window.resize(960, 680)
            self.app.processEvents()
            self.assertEqual(window._opacity_layer.geometry(), window.rect())
            self.assertEqual(window.childAt(slider.mapTo(window, slider.rect().center())), slider)
            panel.reset.click()
            self.assertTrue(window._opacity_layer.isHidden())
            self.assertEqual(alpha(), 255)
            native.assert_not_called()

    def test_xcb_uses_native_window_opacity(self):
        with patch.object(QApplication, "platformName", return_value="xcb"), \
                patch.object(PDFReader, "setWindowOpacity") as native:
            window = PDFReader()
            self.addCleanup(window.close)
            window.set_window_transparency(25)
            native.assert_called_with(.75)
            self.assertIsNone(window._opacity_layer)

    def test_appearance_persistence_reset_and_undo(self):
        self.addCleanup(theme.reset)
        window = self.window
        window.btn_settings.click()
        panel = window.settings_panel
        panel.swatches["Red"].click()
        self.assertIn(theme.primary, window.pages.currentWidget().styleSheet())
        panel.sliders["window"][0].setValue(25)
        self.assertEqual(theme["window"], 25)
        for key, group in panel.groups.items():
            group.button(2).click()
            self.assertEqual(theme[key], OPTIONS[key][2])
        for key, switch in panel.switches.items():
            switch.click()
            self.assertEqual(theme[key], not DEFAULTS[key])
        self.assertTrue(window.pages.currentWidget().art.isHidden())
        self.assertEqual(theme.duration(240), 0)
        chosen = theme.values.copy()
        settings = QSettings("rt-PDF", "rt-PDF")
        settings.setValue("verticalTabs", True)
        panel.reset.click()
        self.assertEqual(theme.values, DEFAULTS)
        self.assertTrue(settings.value("verticalTabs", type=bool))
        panel.reset.click()
        self.assertEqual(theme.values, chosen)
        # Re-read from disk after clearing only the in-memory appearance.
        theme._apply(DEFAULTS.copy())
        theme.load()
        self.assertEqual(theme.values, chosen)
        home = window.new_tab()
        self.assertFalse(panel.isVisible())
        self.assertTrue(home.btn_tools_tab.isChecked())
        self.assertTrue(home.art.isHidden())
        self.assertIn(theme.primary, home.styleSheet())
        window.btn_settings.click()
        self.assertEqual(panel.reveal.state(), panel.reveal.State.Stopped)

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

    def test_tab_close_buttons_keep_their_inset_and_target_after_switching_layout(self):
        window = self.window
        window.vertical_action.setChecked(False)
        bar = window.tabbar
        first = window.pages.currentWidget()
        window.open_tool("split")
        last = window.new_tab()
        self.app.processEvents()

        def row(index):
            return window.vertical_tabs.itemWidget(window.vertical_tabs.item(index))

        for index in range(bar.count()):
            rect = bar.tabRect(index)
            button = row(index).horizontal_close
            center = button.mapTo(bar, button.rect().center())
            self.assertEqual(center.y(), rect.center().y())
            self.assertEqual(button.focusPolicy(), Qt.NoFocus)
            self.assertEqual(row(index).close_button.focusPolicy(), Qt.NoFocus)
            self.assertGreaterEqual(rect.right() - center.x() - button.width() // 2, 8)
            self.assertGreaterEqual(button.width(), 26)
            self.assertIs(bar.childAt(center), button)

        QTest.mouseClick(row(1).horizontal_close, Qt.LeftButton)
        self.assertEqual(bar.count(), 2)
        self.assertIs(window.pages.currentWidget(), last)
        window.vertical_action.setChecked(True)
        window.expand_tabs_button.click()
        self.app.processEvents()
        QTest.mouseClick(row(1).close_button, Qt.LeftButton)
        self.assertIs(window.pages.currentWidget(), first)
        self.assertEqual(bar.count(), 1)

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
