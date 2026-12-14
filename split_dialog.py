from PySide6.QtCore import Qt, QRect, Signal
from PySide6.QtGui import QPainter, QColor, QFont
from PySide6.QtWidgets import (
    QCheckBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QRadioButton,
    QSpinBox, QVBoxLayout, QWidget,
)
from pdf_ops import parse_page_ranges, split_ranges


class VisualSplitBar(QWidget):
    """Show the relative lengths of the requested sections."""
    COLORS = [
        QColor("#2563eb"),  # Royal Blue
        QColor("#0284c7"),  # Sky Blue
        QColor("#059669"),  # Emerald
        QColor("#7c3aed"),  # Purple
        QColor("#d97706"),  # Amber
        QColor("#db2777"),  # Pink
    ]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(34)
        self.total_pages = 1
        self.segments = []

    def set_data(self, segments):
        self.total_pages = sum(b - a + 1 for a, b in segments) or 1
        self.setVisible(1 < len(segments) <= 24)
        self.segments = segments
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w = self.width()
        h = self.height()
        r = 6  # border radius

        # Background track
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#27272a"))
        painter.drawRoundedRect(0, 0, w, h, r, r)

        if not self.segments or self.total_pages <= 0:
            return

        font = QFont()
        font.setPointSize(9)
        font.setBold(True)
        painter.setFont(font)

        curr_x = 0
        for idx, (start, end) in enumerate(self.segments):
            pages_in_seg = max(1, end - start + 1)
            frac = pages_in_seg / self.total_pages
            seg_w = round(frac * w) if idx < len(self.segments) - 1 else (w - curr_x)
            seg_w = max(2, seg_w)

            color = self.COLORS[idx % len(self.COLORS)]
            painter.setBrush(color)
            painter.setPen(Qt.PenStyle.NoPen)

            # Draw segment rect
            rect = QRect(curr_x, 0, seg_w, h)
            painter.drawRoundedRect(rect, r, r)

            # Inner text if segment is wide enough
            if seg_w > 45:
                painter.setPen(QColor("#ffffff"))
                text = f"{start}–{end}" if start != end else str(start)
                if painter.fontMetrics().horizontalAdvance(text) > seg_w - 6:
                    text = str(idx + 1)
                painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

            curr_x += seg_w


class SplitOptions(QWidget):
    changed = Signal()

    def __init__(self, total_pages):
        super().__init__()
        self.total_pages = total_pages
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(14)
        modes = QHBoxLayout()
        layout.addLayout(modes)
        self.radio_cut = QRadioButton("Parts")
        self.radio_ranges = QRadioButton("Ranges")
        self.radio_all = QRadioButton("Every page")
        self.radio_cut.setChecked(True)
        for mode in (self.radio_cut, self.radio_ranges, self.radio_all):
            modes.addWidget(mode)
            mode.clicked.connect(self.refresh)

        self.form = QFormLayout()
        layout.addLayout(self.form)
        self.spin_num_splits = QSpinBox()
        self.spin_num_splits.setRange(2, min(100, total_pages))
        self.form.addRow("Number of parts", self.spin_num_splits)
        self.spin_split_page = QSpinBox()
        self.spin_split_page.setRange(1, total_pages - 1)
        self.spin_split_page.setValue(max(1, total_pages // 2))
        self.form.addRow("Split after page", self.spin_split_page)
        self.edit_cut_points = QLineEdit()
        self.form.addRow("Split after pages", self.edit_cut_points)
        self.even = QPushButton("Space cuts evenly")
        self.form.addRow(self.even)
        self.edit_ranges = QLineEdit()
        self.edit_ranges.setPlaceholderText(f"1-2, {total_pages}")
        self.form.addRow("Pages", self.edit_ranges)
        self.combine = QCheckBox("Combine ranges into one PDF")
        self.form.addRow(self.combine)
        self.split_bar = VisualSplitBar()
        layout.addWidget(self.split_bar)

        self.spin_num_splits.valueChanged.connect(self._distribute_evenly)
        self.even.clicked.connect(self._distribute_evenly)
        self.spin_split_page.valueChanged.connect(self.refresh)
        self.edit_cut_points.textChanged.connect(self.refresh)
        self.edit_ranges.textChanged.connect(self.refresh)
        self.combine.toggled.connect(self.refresh)
        self.refresh()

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
        self.form.setRowVisible(self.spin_num_splits, cuts)
        self.form.setRowVisible(self.spin_split_page, cuts and two)
        self.form.setRowVisible(self.edit_cut_points, cuts and not two)
        self.form.setRowVisible(self.even, cuts and not two)
        self.form.setRowVisible(self.edit_ranges, ranges)
        self.form.setRowVisible(self.combine, ranges)
        try:
            params = self.parameters()
            params.pop("combine", None)
            parts = split_ranges(self.total_pages, **params) if params else []
        except ValueError:
            parts = []
        self.split_bar.set_data(parts)
        self.changed.emit()

    def parameters(self):
        if self.radio_all.isChecked():
            return {}
        if self.radio_ranges.isChecked():
            ranges = parse_page_ranges(self.edit_ranges.text(), self.total_pages)
            if not ranges:
                raise ValueError("Enter page ranges, separated by commas.")
            options = {"ranges": ranges}
            if self.combine.isChecked():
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
