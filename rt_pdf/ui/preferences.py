"""On-demand Material settings sheet shared by Home, tools and the reader."""
from PySide6.QtCore import (Qt, QEvent, QPoint, QRectF, QPropertyAnimation,
                            QVariantAnimation, QEasingCurve, QSignalBlocker)
from PySide6.QtGui import QColor, QPainter, QPen
from shiboken6 import isValid
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QColorDialog,
                               QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea,
                               QSizePolicy, QStackedWidget, QVBoxLayout, QWidget)

from rt_pdf.ui.appearance import ACCENTS, OPTIONS, ink, style, theme
from rt_pdf.ui.icons import icon
from rt_pdf.ui.material import ShapeButton, WaveSlider, PRIMARY


class Swatch(QPushButton):
    def __init__(self, name):
        super().__init__()
        self.name = name
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.setCheckable(True)
        self.setFixedSize(42, 42)
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, event):
        color = QColor(ACCENTS[self.name])
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            p.setBrush(color.lighter(110) if self.underMouse() else color)
            if self.isChecked():
                p.drawRoundedRect(QRectF(5, 5, 32, 32), 10, 10)
                icon("check", "#161319").paint(p, 10, 10, 22, 22)
            else:
                p.drawEllipse(QRectF(4, 4, 34, 34))
            if self.isChecked() or self.hasFocus():
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor("white") if self.hasFocus() else color, 2))
                radius = 13 if self.isChecked() else 20
                p.drawRoundedRect(QRectF(1, 1, 40, 40), radius, radius)


class Switch(QCheckBox):
    """A full-row switch. The standard checkbox handles focus and Space."""
    def __init__(self, text):
        super().__init__(text)
        self.setFixedHeight(42)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.position = 0.
        self.slide = QVariantAnimation(self)
        self.slide.valueChanged.connect(self._move)
        self.slide.setEasingCurve(QEasingCurve.OutCubic)
        self.toggled.connect(self._toggle)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def _toggle(self, checked):
        self.slide.stop()
        if not self.isVisible() or not theme.duration(185):
            self._move(float(checked))
            return
        self.slide.setDuration(theme.duration(185))
        self.slide.setStartValue(self.position)
        self.slide.setEndValue(float(checked))
        self.slide.start()

    def _move(self, value):
        self.position = value
        self.update()

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
            if self.underMouse() or self.hasFocus():
                p.setBrush(ink("#373043"))
                p.setPen(QPen(ink(PRIMARY), 1.5) if self.hasFocus() else Qt.NoPen)
                p.drawRoundedRect(box, 14, 14)
            p.setPen(ink("#f1eaf8"))
            p.drawText(self.rect().adjusted(10, 0, -66, 0), Qt.AlignVCenter, self.text())
            x = self.width() - 57
            checked = self.isChecked()
            p.setBrush(ink(PRIMARY if checked else "#393144"))
            p.setPen(Qt.NoPen if checked else QPen(ink("#9a90a9"), 2))
            p.drawRoundedRect(QRectF(x, 8, 46, 26), 13, 13)
            r = 7 + 3 * self.position
            p.setPen(Qt.NoPen)
            p.setBrush(ink("#35155e" if checked else "#bab0c9"))
            p.drawEllipse(QRectF(x + 13 + 20 * self.position - r, 21 - r, 2*r, 2*r))


class SettingsPanel(QFrame):
    def __init__(self, window):
        super().__init__(window.centralWidget())
        self.reader = window
        self.previous_focus = None
        self.setObjectName("Settings")
        self.setAccessibleName("Settings")
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAttribute(Qt.WA_NoMousePropagation, True)
        self.hide()
        style(self, """
            QFrame#Settings { background: #25212e; border: 1px solid #594d6a; border-radius: 28px; }
            QLabel { color: #f1eaf8; font-size: 14px; background: transparent; }
            QLabel#Heading { font-size: 25px; font-weight: 600; }
            QLabel#Section { font-size: 15px; font-weight: 600; }
            QLabel#Caption { color: #cac0d7; font-size: 12px; }
            QLabel#Accent { color: #cfb4ff; font-size: 14px; font-weight: 600; }
            QScrollArea, QStackedWidget, QWidget#Preferences { border: none; background: transparent; }
            QFrame#Rule { background: #51475f; border: none; }
        """)
        self.groups = {}
        self.switches = {}
        self.sliders = {}
        self.undo = None
        self.reveal = QPropertyAnimation(self, b"pos", self)
        self.reveal.setEasingCurve(QEasingCurve.OutCubic)
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 16)
        root.setSpacing(12)
        header = QHBoxLayout()
        header.addWidget(self._label("Settings", "Heading"))
        header.addStretch()
        self.close_button = ShapeButton(symbol="close", height=38, padding=9)
        self.close_button.setAccessibleName("Close settings")
        self.close_button.setToolTip("Close settings (Esc)")
        self.close_button.clicked.connect(self.dismiss)
        header.addWidget(self.close_button)
        root.addLayout(header)
        self.stack = QStackedWidget()
        self.tabs = self._segments(root, "sections", ("Colors", "Style", "Layout"),
                                   ("palette", "shapes", "layout"))
        root.addWidget(self.stack, 1)
        self._colors()
        self._style()
        self._layout()
        self.tabs.button(0).setChecked(True)
        self._rule(root)
        footer = QHBoxLayout()
        self.reset = ShapeButton("Reset", symbol="reset", height=40)
        self.reset.setToolTip("Reset appearance and layout settings")
        self.reset.clicked.connect(self._reset)
        footer.addWidget(self.reset)
        footer.addStretch()
        done = ShapeButton("Done", height=42, padding=26, filled=True)
        done.clicked.connect(self.dismiss)
        footer.addWidget(done)
        root.addLayout(footer)
        theme.changed.connect(self._sync)
        self._sync(set(theme.values))

    @staticmethod
    def _label(text, role=""):
        label = QLabel(text)
        label.setObjectName(role)
        return label

    @staticmethod
    def _rule(layout):
        line = QFrame()
        line.setObjectName("Rule")
        line.setFixedHeight(1)
        layout.addWidget(line)

    def _page(self):
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        page = QWidget()
        page.setObjectName("Preferences")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 4, 6, 6)
        layout.setSpacing(9)
        scroll.setWidget(page)
        scroll.viewport().setAutoFillBackground(False)
        page.setAutoFillBackground(False)
        self.stack.addWidget(scroll)
        return layout

    def _segments(self, layout, key, labels=None, symbols=None):
        options = labels or OPTIONS[key]
        group = QButtonGroup(self)
        row = QHBoxLayout()
        row.setSpacing(1)
        for i, name in enumerate(options):
            edge = "first" if i == 0 else "last" if i == len(options)-1 else "middle"
            symbol = symbols[i] if symbols else None
            button = ShapeButton(name, symbol=symbol, edge=edge, height=44 if symbols else 40,
                                 padding=8, size=14 if symbols else 13)
            button.setCheckable(True)
            button.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            group.addButton(button, i)
            row.addWidget(button, 1)
        layout.addLayout(row)
        if key == "sections":
            group.idClicked.connect(self.stack.setCurrentIndex)
        else:
            self.groups[key] = group
            group.idClicked.connect(lambda i: self._change(key, options[i]))
        return group

    def _section(self, layout, text, key):
        layout.addWidget(self._label(text, "Section"))
        self._segments(layout, key)

    def _switch(self, layout, key, title):
        button = Switch(title)
        button.clicked.connect(lambda value: self._change(key, value))
        layout.addWidget(button)
        self.switches[key] = button

    def _slider(self, layout, key, title):
        row = QHBoxLayout()
        row.addWidget(self._label(title))
        row.addStretch()
        label = self._label("", "Accent")
        row.addWidget(label)
        layout.addLayout(row)
        slider = WaveSlider()
        slider.setRange(0, OPTIONS[key][-1])
        slider.setAccessibleName(title)
        slider.setPageStep(5)
        # Avoid restyling open tabs on every pixel of a drag.
        slider.setTracking(False)
        if key == "window":
            slider.sliderMoved.connect(self.reader.set_window_transparency)
        slider.sliderMoved.connect(lambda v: label.setText(f"{v}%"))
        slider.valueChanged.connect(lambda value: self._change(key, value))
        layout.addWidget(slider)
        self.sliders[key] = (slider, label)

    def _colors(self):
        page = self._page()
        heading = QHBoxLayout()
        heading.addWidget(self._label("Accent", "Section"))
        self.accent_name = self._label("", "Accent")
        heading.addWidget(self.accent_name)
        heading.addStretch()
        self.custom = ShapeButton("Custom", symbol="palette", height=34, size=13, padding=11)
        self.custom.clicked.connect(self._custom_color)
        heading.addWidget(self.custom)
        page.addLayout(heading)
        row = QHBoxLayout()
        row.setSpacing(2)
        self.swatches = {}
        for name in ACCENTS:
            swatch = Swatch(name)
            swatch.clicked.connect(lambda _, choice=name: self._change("accent", choice))
            row.addWidget(swatch)
            self.swatches[name] = swatch
        page.addLayout(row)
        page.addSpacing(5)
        self._section(page, "Dark surfaces", "surfaces")
        self._section(page, "Background around pages", "canvas")
        page.addSpacing(5)
        self._rule(page)
        page.addWidget(self._label("Transparency", "Section"))
        self._slider(page, "window", "Whole window")
        self._slider(page, "floating", "Floating controls")
        hint = self._label("Use Floating controls to keep PDF pages fully opaque.", "Caption")
        hint.setWordWrap(True)
        page.addWidget(hint)
        page.addStretch()

    def _style(self):
        page = self._page()
        self._section(page, "Corners", "shape")
        self._section(page, "Icon style", "icons")
        self._section(page, "Motion", "motion")
        self._switch(page, "waves", "Wavy sliders")
        self._rule(page)
        page.addWidget(self._label("Document toolbar", "Section"))
        self._switch(page, "labels", "Show labels when space allows")
        self._switch(page, "presets", "Show pen and highlighter shortcuts")
        page.addStretch()

    def _layout(self):
        page = self._page()
        self._section(page, "Page and zoom controls", "controls")
        self._switch(page, "resume", "Remember last page")
        page.addWidget(self._label("Reopen each PDF where you left off.", "Caption"))
        self._rule(page)
        self._section(page, "Open new tabs on", "home")
        page.addWidget(self._label("Auto opens Tools when your recent list is empty.", "Caption"))
        self._rule(page)
        page.addWidget(self._label("Home", "Section"))
        self._switch(page, "art", "Header illustration")
        self._switch(page, "compact", "Compact recent files")
        self._switch(page, "covers", "Document thumbnails")
        self._switch(page, "folders", "Folder paths")
        page.addStretch()

    def _sync(self, changed):
        for key, group in self.groups.items():
            group.button(OPTIONS[key].index(theme[key])).setChecked(True)
        for key, switch in self.switches.items():
            switch.setChecked(theme[key])
        for key, (slider, label) in self.sliders.items():
            with QSignalBlocker(slider):
                slider.setValue(theme[key])
            label.setText(f"{theme[key]}%")
        for name, swatch in self.swatches.items():
            swatch.setChecked(name == theme["accent"])
        self.accent_name.setText(theme["accent"])
        self.custom.filled = theme["accent"] == "Custom"
        self.custom.update()
        if "motion" in changed and theme["motion"] == "Off":
            self.reposition()
        self.update()

    def _change(self, key, value):
        self.undo = None
        self.reset.setText("Reset")
        theme.change(**{key: value})
        if key == "accent":
            self.swatches[value].setChecked(True)

    def _reset(self):
        if self.undo is None:
            self.undo = theme.values.copy()
            theme.reset()
            self.reset.setText("Undo reset")
        else:
            theme.change(**self.undo)
            self.undo = None
            self.reset.setText("Reset")

    def _custom_color(self):
        chosen = QColorDialog.getColor(QColor(theme["custom"]), self, "Custom accent")
        if chosen.isValid():
            self.undo = None
            self.reset.setText("Reset")
            theme.change(accent="Custom", custom=chosen.name())

    def reposition(self):
        self.reveal.stop()
        self.resize(min(436, self.reader.width()-20), min(692, self.parentWidget().height()-66))
        self.move(self.reader.width() - self.width() - 10, 54)

    def open(self):
        self.previous_focus = field = QApplication.focusWidget()
        self.selection = None
        if isinstance(field, QLineEdit) and field.hasSelectedText():
            cursor = field.cursorPosition()
            start, end = field.selectionStart(), field.selectionEnd()
            anchor = start if cursor == end else end
            self.selection = (anchor, cursor - anchor)
        self.reposition()
        self.reader.btn_settings.setChecked(True)
        self.show()
        self.raise_()
        self.setFocus(Qt.ShortcutFocusReason)
        QApplication.instance().installEventFilter(self)
        if theme.duration(220):
            end = self.pos()
            self.reveal.setStartValue(end + QPoint(72, 0))
            self.reveal.setEndValue(end)
            self.reveal.setDuration(theme.duration(220))
            self.reveal.start()

    def dismiss(self):
        previous = self.previous_focus
        self.hide()
        if previous is not None and isValid(previous) and previous.isVisible():
            previous.setFocus(Qt.OtherFocusReason)
            if self.selection:
                previous.setSelection(*self.selection)
        else:
            self.reader.btn_settings.setFocus(Qt.OtherFocusReason)

    def hideEvent(self, event):
        QApplication.instance().removeEventFilter(self)
        self.previous_focus = None
        self.reader.btn_settings.setChecked(False)
        self.reveal.stop()
        super().hideEvent(event)

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind in (QEvent.ShortcutOverride, QEvent.KeyPress, QEvent.MouseButtonPress):
            if not isinstance(obj, QWidget) or obj.window() is not self.reader:
                return False
            if kind == QEvent.MouseButtonPress:
                if obj is not self.reader.btn_settings and not (obj is self or self.isAncestorOf(obj)):
                    self.hide()
            elif event.key() == Qt.Key_Escape:
                event.accept()
                if kind == QEvent.KeyPress:
                    self.dismiss()
                return True
        return False
