from PySide6.QtCore import Qt, QRect, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import (
    QAbstractSpinBox, QButtonGroup, QComboBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QSpinBox, QVBoxLayout, QWidget,
)
from pdf_ops import parse_page_ranges, split_ranges
from appearance import ink
from material import ComboField, ShapeButton


def chapter_ranges(outline, total_pages):
    """Use the first outline level with multiple distinct chapter starts."""
    levels = {}
    for depth, title, page in outline:
        if 1 <= page <= total_pages and title.strip():
            levels.setdefault(depth, {}).setdefault(page, title.strip())
    for depth in sorted(levels):
        chapters = levels[depth]
        if len(chapters) < 2:
            continue
        starts = sorted(chapters)
        for start, stop in zip(starts, starts[1:] + [total_pages + 1]):
            yield chapters[start], start, stop - 1
        return


class ChoiceBar(QWidget):
    """A small set of always visible, mutually exclusive choices."""
    changed = Signal()

    def __init__(self, choices):
        super().__init__()
        self.setObjectName("ChoiceBar")
        self.setAttribute(Qt.WA_StyledBackground)
        self.group = QButtonGroup(self)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(1)
        self.buttons = {}
        for index, (title, value) in enumerate(choices):
            edge = "first" if index == 0 else "last" if index == len(choices) - 1 else "middle"
            button = ShapeButton(title, edge=edge, height=40, size=13, padding=7)
            button.setObjectName("Choice")
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            self.group.addButton(button, index)
            row.addWidget(button, 1)
            self.buttons[value] = button
        self.setCurrentIndex(0)
        self.group.buttonClicked.connect(lambda _: self.changed.emit())

    def setCurrentIndex(self, index):
        button = self.group.button(index)
        if button and not button.isChecked():
            button.click()

    def currentData(self):
        return next(value for value, button in self.buttons.items() if button.isChecked())


class VisualSplitBar(QWidget):
    """Show selected pages in their original positions. Click to preview a page."""
    preview = Signal(int)

    def __init__(self, total_pages):
        super().__init__()
        self.setFixedHeight(32)
        self.setCursor(Qt.PointingHandCursor)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("Preview a page with the arrow keys")
        self.total_pages = total_pages
        self.current = 0
        self.segments = []

    def set_data(self, segments):
        self.segments = segments
        self.update()

    def set_current(self, index):
        self.current = index
        self.update()

    def _index(self, event):
        return max(0, min(self.total_pages - 1, int(event.position().x() * self.total_pages / self.width())))

    def keyPressEvent(self, event):
        targets = {Qt.Key_Left: self.current - 1, Qt.Key_Right: self.current + 1,
                   Qt.Key_Home: 0, Qt.Key_End: self.total_pages - 1}
        if event.key() in targets:
            self.preview.emit(max(0, min(self.total_pages - 1, targets[event.key()])))
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.preview.emit(self._index(event))

    def mouseMoveEvent(self, event):
        self.setToolTip(f"Preview page {self._index(event) + 1}")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        step = self.width() / self.total_pages
        painter.setPen(Qt.NoPen)
        painter.setBrush(ink("#443856"))
        painter.drawRoundedRect(0, 0, self.width(), 26, 4, 4)
        numbered = step >= 23
        for i, (start, end) in enumerate(self.segments):
            left, right = round((start - 1) * step), round(end * step)
            rect = QRect(left, 0, max(1, right - left - 1), 26)
            painter.setPen(Qt.NoPen)
            painter.setBrush(ink("#714f9f" if i % 2 == 0 else "#864964"))
            painter.drawRoundedRect(rect, 4, 4)
            if not numbered:
                text = f"{start}–{end}" if start != end else str(start)
                if painter.fontMetrics().horizontalAdvance(text) + 8 <= rect.width():
                    painter.setPen(ink("#f5f9ff"))
                    painter.drawText(rect, Qt.AlignCenter, text)
        if numbered:
            for index in range(self.total_pages):
                page = index + 1
                chosen = any(a <= page <= b for a, b in self.segments)
                painter.setPen(ink("#ffffff" if chosen else "#d2c1de"))
                painter.drawText(QRect(round(index * step), 0, round(step), 26), Qt.AlignCenter, str(page))
        if self.hasFocus():
            painter.setPen(ink("#eee2ff"))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(0, 0, self.width() - 1, 26, 4, 4)
        # Match the marker to the page currently shown in the preview.
        width = max(3, round(step) - 2)
        x = min(self.width() - width, round(step * self.current))
        painter.fillRect(x, 29, width, 3, ink("#d2b3ff"))


def stepper(spin, name):
    row = QHBoxLayout()
    row.setSpacing(4)
    spin.setAccessibleName(name)
    spin.setButtonSymbols(QAbstractSpinBox.NoButtons)
    spin.setAlignment(Qt.AlignCenter)
    for text, change, description in [("−", spin.stepDown, "Decrease"), ("+", spin.stepUp, "Increase")]:
        btn = ShapeButton(text, height=38, padding=0, size=19)
        btn.setAccessibleName(f"{description} {name.lower()}")
        btn.setCursor(Qt.PointingHandCursor)
        btn.setAutoRepeat(True)
        btn.setFixedWidth(38)
        btn.clicked.connect(change)
        row.addWidget(btn)
    row.insertWidget(1, spin, 1)
    return row


class SplitOptions(QWidget):
    changed = Signal()

    def __init__(self, total_pages, delivery, outline=()):
        super().__init__()
        self.total_pages = total_pages
        self.combine = delivery.buttons["single"]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.modes = ChoiceBar([("By parts", "cuts"), ("Page ranges", "ranges"), ("Every page", "all")])
        layout.addWidget(self.modes)
        self.radio_cut, self.radio_ranges, self.radio_all = self.modes.buttons.values()
        self.modes.changed.connect(self.refresh)

        self.form = QFormLayout()
        self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.form.setVerticalSpacing(8)
        self.form.setHorizontalSpacing(14)
        layout.addLayout(self.form)
        self.spin_num_splits = QSpinBox()
        self.spin_num_splits.setRange(2, min(100, total_pages))
        self.parts_row = stepper(self.spin_num_splits, "Number of parts")
        self.form.addRow("Number of parts", self.parts_row)
        self.spin_split_page = QSpinBox()
        self.spin_split_page.setRange(1, total_pages - 1)
        self.spin_split_page.setValue(max(1, total_pages // 2))
        self.cut_row = stepper(self.spin_split_page, "Split after page")
        self.form.addRow("Split after page", self.cut_row)
        self.edit_cut_points = QLineEdit()
        self.even = QPushButton("Space evenly")
        self.even.setToolTip("Space the cuts evenly")
        self.even.setCursor(Qt.PointingHandCursor)
        self.cuts_row = QHBoxLayout()
        self.cuts_row.setSpacing(6)
        self.cuts_row.addWidget(self.edit_cut_points, 1)
        self.cuts_row.addWidget(self.even)
        self.form.addRow("Split after pages", self.cuts_row)
        self.edit_ranges = QLineEdit()
        self.edit_ranges.setPlaceholderText(f"e.g. 1–3, 5, 7–{total_pages}" if total_pages > 7 else "e.g. 1–2")
        self.edit_ranges.setClearButtonEnabled(True)
        self.form.addRow("Pages", self.edit_ranges)
        self.chapters = ComboField()
        self.chapters.setAccessibleName("Add a chapter from PDF bookmarks")
        self.chapters.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.chapters.setPlaceholderText("Add a chapter from bookmarks…")
        for title, first, last in chapter_ranges(outline, total_pages):
            pages = str(first) if first == last else f"{first}–{last}"
            short = self.chapters.fontMetrics().elidedText(title, Qt.ElideRight, 205)
            self.chapters.addItem(f"{pages}   ·   {short}", (first, pages))
            self.chapters.setItemData(self.chapters.count() - 1, title, Qt.ToolTipRole)
        self.chapters.activated.connect(self._add_chapter)
        self.form.addRow("Chapter", self.chapters)
        self.hint = QLabel()
        self.hint.setObjectName("Muted")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)
        self.split_bar = VisualSplitBar(total_pages)
        layout.addWidget(self.split_bar)

        self.spin_num_splits.valueChanged.connect(self._distribute_evenly)
        self.even.clicked.connect(self._distribute_evenly)
        self.spin_split_page.valueChanged.connect(self.refresh)
        self.edit_cut_points.textChanged.connect(self.refresh)
        self.edit_ranges.textChanged.connect(self.refresh)
        self.refresh()

    def _add_chapter(self, index):
        first, pages = self.chapters.itemData(index)
        current = self.edit_ranges.text().strip().rstrip(",")
        self.edit_ranges.setText(f"{current}, {pages}" if current else pages)
        self.chapters.setCurrentIndex(-1)
        self.split_bar.preview.emit(first - 1)

    def _distribute_evenly(self):
        n = self.spin_num_splits.value()
        if n == 2:
            self.spin_split_page.setValue(self.total_pages // 2)
        else:
            self.edit_cut_points.setText(", ".join(str(i * self.total_pages // n) for i in range(1, n)))
        self.refresh()

    def refresh(self):
        cuts = self.radio_cut.isChecked()
        ranges = self.radio_ranges.isChecked()
        two = self.spin_num_splits.value() == 2
        self.form.setRowVisible(self.parts_row, cuts)
        self.form.setRowVisible(self.cut_row, cuts and two)
        self.form.setRowVisible(self.cuts_row, cuts and not two)
        self.form.setRowVisible(self.edit_ranges, ranges)
        self.form.setRowVisible(self.chapters, ranges and self.chapters.count() > 0)
        if ranges:
            self.hint.setText("Separate ranges with commas. Click the strip to preview.")
        elif cuts:
            self.hint.setText("Click the strip to preview a page.")
        else:
            self.hint.setText(f"Each of the {self.total_pages} pages becomes its own PDF.")
        self.split_bar.setVisible(cuts or ranges)
        try:
            params = self.parameters()
            params.pop("combine", None)
            parts = split_ranges(self.total_pages, **params) if params else []
        except ValueError:
            parts = []
        self.parts = parts
        self.split_bar.set_data(parts)
        self.changed.emit()

    def parameters(self):
        if self.radio_all.isChecked():
            return {}
        if self.radio_ranges.isChecked():
            ranges = parse_page_ranges(self.edit_ranges.text(), self.total_pages)
            if not ranges:
                raise ValueError("Enter the pages to extract.")
            options = {"ranges": ranges}
            if len(ranges) > 1 and self.combine.isChecked():
                options["combine"] = True
            return options
        if self.spin_num_splits.value() == 2:
            return {"split_at": self.spin_split_page.value()}
        parts = self.edit_cut_points.text().split(",")
        if len(parts) != self.spin_num_splits.value() - 1 or not all(p.strip().isdecimal() for p in parts):
            raise ValueError("Enter one cut page between each pair of parts.")
        cuts = sorted(int(p) for p in parts)
        split_ranges(self.total_pages, cut_points=cuts)
        return {"cut_points": cuts}

    def output_count(self):
        options = self.parameters()
        if options.get("combine"):
            return 1
        return len(split_ranges(self.total_pages, **options)) if options else self.total_pages
