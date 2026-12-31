"""Text positions shared by Find and mouse selection, in PDF points."""
from bisect import bisect_right
from dataclasses import dataclass
from typing import Sequence
import re
from time import monotonic

from PySide6.QtCore import Qt, QTimer, QRectF
from PySide6.QtGui import QFontMetricsF, QTransform, QShortcut
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton

from rt_pdf.editing.text_editor import build_edit_font
from rt_pdf.ui.appearance import style
from rt_pdf.ui.icons import add_search_icon


@dataclass
class Run:
    start: int
    box: QRectF
    edges: Sequence[float]
    vertical: bool

    def bounds(self, start, end):
        a = self.edges[max(0, start - self.start)]
        b = self.edges[min(len(self.edges) - 1, end - self.start)]
        box = QRectF(self.box)
        if self.vertical:
            box.setTop(min(a, b))
            box.setBottom(max(a, b))
        else:
            box.setLeft(min(a, b))
            box.setRight(max(a, b))
        return box


class PageText:
    def __init__(self, manager, page):
        spans = manager.spans(page)
        rotation = manager.rotations.get(page)
        self.transform = QTransform(*rotation) if rotation is not None else QTransform()
        self.runs = []
        self.paragraphs = []
        self.words = None
        self.text = ""
        edits = manager.edits.get(page, {})
        last_line = None
        last_block = None
        for span in spans:
            line = span.span_id.rsplit(":", 1)[0]
            block = line.rsplit(":", 1)[0]
            if block != last_block:
                self.paragraphs.append(len(self.text))
                last_block = block
            if span.span_id in edits:
                self._edited(edits[span.span_id], line != last_line)
            else:
                self._append(span.text, span.bbox, span.edges, span.vertical, line != last_line)
            last_line = line
        for op in edits.values():
            if op.is_new:
                self.paragraphs.append(len(self.text))
                self._edited(op, True)
        self.starts = [run.start for run in self.runs]

    def _edited(self, op, newline):
        if not op.new_text:
            return
        metrics = QFontMetricsF(build_edit_font(op, 100))
        x = op.origin.x()
        edges = [x]
        for char in op.new_text:
            x += metrics.horizontalAdvance(char) * op.font_size / 100
            edges.append(x)
        box = QRectF(op.hit_bbox)
        box.setRight(x)
        self._append(op.new_text, box, edges, False, newline)

    def _append(self, text, box, edges, vertical, newline):
        if self.runs:
            if newline:
                self.text += "\n"
            elif (not self.text[-1].isspace() and not text[0].isspace()
                  and box.left() - self.runs[-1].box.right() > box.height() * 0.12):
                self.text += " "
        self.runs.append(Run(len(self.text), box, edges, vertical))
        self.text += text

    def position(self, point, nearest=False, character=False):
        """Find the insertion point closest to a drag endpoint."""
        point = self.transform.inverted()[0].map(point)
        best = None
        distance = float("inf")
        for run in self.runs:
            r = run.box
            dx = max(0, r.left() - point.x(), point.x() - r.right())
            dy = max(0, r.top() - point.y(), point.y() - r.bottom())
            if not nearest and (dx > 2 or dy > 2):
                continue
            score = dx + 4 * dy if not run.vertical else dy + 4 * dx
            if score < distance:
                best, distance = run, score
                if not score:
                    break
        if best is None:
            return None
        if nearest and not best.vertical:
            if point.y() < best.box.top() - 2:
                return best.start
            if point.y() > best.box.bottom() + 2:
                return best.start + len(best.edges) - 1
        coord = point.y() if best.vertical else point.x()
        index = min(range(len(best.edges)), key=lambda i: abs(coord - best.edges[i]))
        if character:
            # A caret can fall on the next character when clicking the right half of a glyph.
            if index and (coord < best.edges[index]) == (best.edges[-1] > best.edges[0]):
                index -= 1
            index = min(index, len(best.edges) - 2)
        return best.start + index

    def selection_at(self, point, paragraph=False):
        pos = self.position(point, character=True)
        if pos is None or not self.text:
            return None
        if pos and (pos == len(self.text) or self.text[pos].isspace()):
            pos -= 1
        if paragraph:
            i = bisect_right(self.paragraphs, pos)
            start = self.paragraphs[i - 1]
            end = self.paragraphs[i] if i < len(self.paragraphs) else len(self.text)
            return start + int(self.text[start] == "\n"), end
        if self.words is None:
            self.words = [m.span() for m in re.finditer(r"\w+(?:[’'-]\w+)*|[^\w\s]", self.text)]
        index = bisect_right(self.words, (pos, len(self.text))) - 1
        if index >= 0 and pos < self.words[index][1]:
            return self.words[index]
        return None

    def rectangles(self, start, end):
        i = max(0, bisect_right(self.starts, start) - 1)
        while i < len(self.runs) and self.runs[i].start < end:
            run = self.runs[i]
            if run.start + len(run.edges) - 1 > start:
                yield self.transform.mapRect(run.bounds(start, end))
            i += 1

    def marked_text(self, boxes):
        """Read only characters whose centres are inside the highlighted lines."""
        inverse = self.transform.inverted()[0]
        lines = [inverse.mapRect(box) for box in boxes]
        parts = []
        for run in self.runs:
            intervals = []
            for line in lines:
                if not line.intersects(run.box):
                    continue
                if run.vertical and line.left() <= run.box.center().x() <= line.right():
                    intervals.append((line.top(), line.bottom()))
                elif not run.vertical and line.top() <= run.box.center().y() <= line.bottom():
                    intervals.append((line.left(), line.right()))
            if intervals:
                chars = (self.text[run.start + i] for i, (a, b) in enumerate(zip(run.edges, run.edges[1:]))
                         if any(left <= (a + b) / 2 <= right for left, right in intervals))
                parts.append("".join(chars).strip())
        return " ".join(part for part in parts if part)


class FindBar(QFrame):
    def __init__(self, viewer):
        super().__init__()
        self.viewer = viewer
        self.setObjectName("FindBar")
        style(self, """
            #FindBar { background: #1d1923; }
            QLineEdit { color: #f2ebfc; background: #322a40; border: 1px solid transparent;
                        border-radius: 19px; padding: 8px 12px; font-size: 14px; }
            QLineEdit:focus { border-color: #c9a7ff; }
            QLabel { color: #ded0f1; font-size: 13px; padding: 0 5px; }
            QPushButton { color: #eee0ff; background: #413352; border: none;
                          border-radius: 16px; font-size: 18px; }
            QPushButton:hover, QPushButton:focus { background: #654d84; }
            QPushButton:disabled { color: #9e91ad; background: #302a38; }
        """)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 2, 12, 10)
        layout.setSpacing(4)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Find in PDF")
        self.input.setClearButtonEnabled(True)
        add_search_icon(self.input)
        layout.addWidget(self.input, 1)
        self.counter = QLabel()
        layout.addWidget(self.counter)

        def button(label, tip, fn):
            btn = QPushButton(label)
            btn.setToolTip(tip)
            btn.setAccessibleName(tip)
            btn.setFixedSize(34, 34)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(fn)
            layout.addWidget(btn)
            return btn

        self.prev = button("↑", "Previous match (Shift+Enter)", lambda: self.step(-1))
        self.next = button("↓", "Next match (Enter)", lambda: self.step(1))
        button("×", "Close search (Esc)", self.dismiss)
        for key, fn in (("Shift+Return", lambda: self.step(-1)), ("Shift+Enter", lambda: self.step(-1)),
                        ("Esc", self.dismiss)):
            shortcut = QShortcut(key, self)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(fn)
        self.input.returnPressed.connect(lambda: self.step(1))
        self.input.textChanged.connect(self.refresh)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._scan)
        self.hide()
        self.refresh()

    def open(self):
        self.viewer.inline_editor.commit()
        self.viewer.stop_scrolling()
        if self.isHidden():
            self.show()
            self.refresh()
        self.input.setFocus()
        self.input.selectAll()

    def dismiss(self):
        self.hide()
        self.refresh()
        self.viewer.setFocus()

    def refresh(self, *_, jump=True):
        self.jump = jump
        self.timer.stop()
        self.matches = []
        self.by_page = {}
        self.index = -1
        self.cursor = 0
        terms = self.input.text().split()
        if not self.isHidden() and terms:
            self.pattern = re.compile(r"\s+".join(map(re.escape, terms)), re.IGNORECASE)
            self.timer.start(0)
        self._update_count()
        self.viewer.viewport().update()

    def _scan(self):
        # Yield to the event loop between batches on long documents.
        count = self.viewer.doc.pageCount()
        deadline = monotonic() + .009
        for page in range(self.cursor, min(count, self.cursor + 12)):
            text = self.viewer.page_text(page).text
            for match in self.pattern.finditer(text):
                self.by_page.setdefault(page, []).append(len(self.matches))
                self.matches.append((page, *match.span()))
            self.cursor += 1
            if monotonic() >= deadline:
                break
        if self.cursor >= count:
            self.timer.stop()
        if self.matches and self.index < 0:
            if self.jump:
                self.step(1)
                return
            self.index = 0
        self._update_count()
        self.viewer.viewport().update()

    def _update_count(self):
        label = ""
        if self.matches:
            label = f"{self.index + 1} / {len(self.matches)}"
        elif self.timer.isActive():
            label = "Searching…"
        elif not self.isHidden() and self.input.text().strip():
            label = "No matches"
        self.counter.setText(label)
        for btn in (self.prev, self.next):
            btn.setEnabled(bool(self.matches))

    def step(self, delta):
        if not self.matches:
            return
        self.index = (self.index + delta) % len(self.matches)
        page, start, end = self.matches[self.index]
        rect = next(self.viewer.page_text(page).rectangles(start, end), None)
        if rect is not None:
            self.viewer.reveal(page, rect)
        self._update_count()
