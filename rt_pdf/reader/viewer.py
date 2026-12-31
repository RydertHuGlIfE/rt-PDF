import math
import os
import shutil
import sys
from tempfile import TemporaryDirectory
from collections import deque, OrderedDict
from dataclasses import replace
from time import monotonic
from bisect import bisect_left

from PySide6.QtCore import (
    Qt, QEvent, QFile, QIODevice, QTimer, QSize, QRect, QRectF, QPointF, QElapsedTimer, Signal
)
from PySide6.QtGui import QPainter, QColor, QPen, QImage
from PySide6.QtWidgets import QAbstractScrollArea, QApplication
from PySide6.QtPdf import QPdfDocument, QPdfPageRenderer

from rt_pdf.editing.annotations import ToolType, AnnotationStroke, AnnotationManager
from rt_pdf.editing.text_editor import (
    TextEditManager, TextEditOp, InlineTextEditor,
    sample_background_color, build_edit_font
)
from rt_pdf.reader.controls import FloatingBottomHud, darken_page
from rt_pdf.reader.reading import PageText, FindBar
from rt_pdf.ui.appearance import ink, theme
from rt_pdf.ui.icons import icon


class SmoothPdfViewer(QAbstractScrollArea):
    pageChanged = Signal(int)
    zoomChanged = Signal(float)
    dirtyChanged = Signal(bool)
    documentLoaded = Signal()
    audioRequested = Signal(int)
    textLayerChanged = Signal()

    TOUCHPAD_GAIN = 1.0 if sys.platform == "win32" else 6.0
    FLICK_WINDOW = 0.10
    FLICK_DECAY = 0.24
    DRAG_GAIN = 1 if sys.platform == "win32" else 2

    MIN_ZOOM = 0.25
    MAX_ZOOM = 5.0
    GAP = 14
    PAGE_CACHE_BYTES = 64 * 1024 * 1024
    SCROLL_PREVIEW_PIXELS = 1_300_000

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pan = None
        # Qt destroys children in creation order. Stop the renderer before
        # destroying the PDF it reads, even when the tab closes mid-render.
        self._renderer = QPdfPageRenderer(self)
        self.doc = QPdfDocument(self)
        self._pdf_file = QFile(self) if sys.platform == "win32" else None
        self._renderer.pageRendered.connect(self._page_ready)
        self._pending = None
        self._direction = 1
        self._fast = False
        self._last_y = 0
        self.verticalScrollBar().setSingleStep(40)
        self.horizontalScrollBar().setSingleStep(40)
        self.viewport().setMouseTracking(True)
        self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
        self.zoom = 1.0
        self._min_zoom = self.MIN_ZOOM
        self.fit_mode = True

        self._cache = {}
        # Python callbacks can outlive the Qt tab until the next collection.
        self.destroyed.connect(self._cache.clear)
        self.dark_pages = False
        self.focus_mode = False
        self.columns = 1
        self._sizes = []
        self._pages = []
        self._row_bottoms = []
        self._requested_page = None
        self._total_h = 0
        self._total_w = 0
        self._visible = set()

        self.ann_manager = AnnotationManager()
        self.text_manager = TextEditManager()
        self.destroyed.connect(self.text_manager.close)
        self._text_pages = OrderedDict()
        self._selection = None
        self._word_click = None
        self._marker_anchor = None
        self._selecting = False
        self._selection_scroll = QTimer(self)
        self._selection_scroll.setInterval(25)
        self._selection_scroll.timeout.connect(self._scroll_selection)
        self.find_bar = FindBar(self)
        self._undo_sources = []
        self._redo_sources = []

        self.current_tool = ToolType.HAND
        self.current_color = QColor("#ef4444")
        self._marker_style = QColor("#ffcf35"), 14.0, 0.5
        self.current_width = 3.0
        self.current_opacity = 1.0
        self._current_stroke = None
        self._drawing_page = None
        self._start_pt = None
        self._hover_span = None
        self.current_pdf_path = None
        self._current_page_idx = -1

        self.inline_editor = InlineTextEditor(self.viewport())
        self.inline_editor.committed.connect(self._on_text_committed)
        self.inline_editor.cancelled.connect(self.viewport().update)
        self.inline_editor.cancelled.connect(self.setFocus)

        self.hud = FloatingBottomHud(self)
        self.hud.prevPageRequested.connect(self.prev_page)
        self.hud.nextPageRequested.connect(self.next_page)
        self.hud.jumpPageRequested.connect(lambda p: self.scroll_to_page(p - 1))
        self.hud.zoomInRequested.connect(lambda: self.zoomin(1.1))
        self.hud.zoomOutRequested.connect(lambda: self.zoomout(1.1))
        self.hud.fitWidthRequested.connect(self.fit_width)

        self.smooth_scroll = True
        self.smooth_time = 85.0 if sys.platform == "win32" else 175.0
        self.touchpad_smooth_time = 35.0 if sys.platform == "win32" else 120.0
        self._active_smooth_time = self.smooth_time
        self._pos_x = 0.0
        self._pos_y = 0.0
        self.target_x = 0.0
        self.target_y = 0.0
        self._applying_scroll = False

        self._clock = QElapsedTimer()
        self.scroll_timer = QTimer(self)
        self.scroll_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.scroll_timer.setInterval(16)
        self.scroll_timer.timeout.connect(self.animate_scroll)

        self._pan_samples = deque()
        self._flick_clock = QElapsedTimer()
        self._flick_timer = QTimer(self)
        self._flick_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._flick_timer.setInterval(16)
        self._flick_timer.timeout.connect(self._advance_flick)

        # Platform momentum events deliver positions without using scroll_timer.
        self._momentum = QTimer(self, singleShot=True, interval=100)
        self._momentum.timeout.connect(self.viewport().update)

        self._sharp = QTimer(self)
        self._sharp.setSingleShot(True)
        self._sharp.timeout.connect(self.viewport().update)

        self._prefetch_timer = QTimer(self)
        self._prefetch_timer.setSingleShot(True)
        self._prefetch_timer.timeout.connect(self._prefetch)

        for bar in (self.verticalScrollBar(), self.horizontalScrollBar()):
            bar.sliderPressed.connect(self.stop_scrolling)
            bar.actionTriggered.connect(self.stop_scrolling)
        self.verticalScrollBar().valueChanged.connect(self._on_scrolled)
        self.horizontalScrollBar().valueChanged.connect(self._on_scrolled)

    def _open_document(self, path):
        if self._pdf_file is None:
            return self.doc.load(path) == QPdfDocument.Error.None_
        # QPdfDocument.close() can retain its own Windows file handle.
        # Supply the device ourselves so it can be released before replacement.
        self.doc.close()
        self._pdf_file.close()
        self._pdf_file.setFileName(path)
        if not self._pdf_file.open(QIODevice.ReadOnly):
            return False
        self.doc.load(self._pdf_file)
        return self.doc.status() == QPdfDocument.Status.Ready

    def load(self, path: str) -> bool:
        self.stop_scrolling()
        self._end_pan()
        self._prefetch_timer.stop()
        self._pending = None
        self._direction = 1
        self._fast = False
        self._last_y = 0
        self._renderer.setDocument(None)
        self._visible.clear()
        self._requested_page = None
        self.inline_editor.cancel()
        if not self._open_document(path):
            return False
        self.current_pdf_path = path
        self._renderer.setDocument(self.doc)
        self._sizes = [self.doc.pagePointSize(i) for i in range(self.doc.pageCount())]
        self._cache.clear()
        self._undo_sources.clear()
        self._redo_sources.clear()
        self._hover_span = None

        self.fit_width()
        self._apply_scroll_values(0, 0)
        self.ann_manager.load_from_pdf(path)
        self.text_manager.load_from_pdf(path)
        self._text_changed()

        self.hud.set_document(self.doc.pageCount())
        self._current_page_idx = 0
        self.pageChanged.emit(0)
        self.documentLoaded.emit()
        self.dirtyChanged.emit(False)
        self._position_hud()
        return True

    def reload_preserving_view(self, path: str) -> bool:
        old_page = self.current_page
        old_zoom = self.zoom
        old_fit = self.fit_mode
        old_v = self.verticalScrollBar().value()
        old_h = self.horizontalScrollBar().value()
        if not self.load(path):
            return False
        if old_fit:
            self.fit_width()
        else:
            self.set_zoom(old_zoom)
        self._apply_scroll_values(old_h, old_v)
        if 0 <= old_page < len(self._pages):
            self._requested_page = old_page
        return True

    def save_document(self, output_path: str) -> bool:
        self.inline_editor.commit()
        if not self.current_pdf_path:
            return False
        if self.ann_manager.has_signatures:
            try:
                if os.path.exists(output_path) and os.path.samefile(output_path, self.current_pdf_path):
                    return False
                if not self._undo_sources:
                    # Even an unchanged full PDF rewrite invalidates a signature.
                    with TemporaryDirectory(dir=os.path.dirname(output_path) or ".") as folder:
                        temp = os.path.join(folder, "copy.pdf")
                        shutil.copyfile(self.current_pdf_path, temp)
                        os.replace(temp, output_path)
                    return self.reload_preserving_view(output_path)
            except OSError:
                return False
        if self._pdf_file is not None and os.path.normcase(os.path.abspath(output_path)) == os.path.normcase(
                os.path.abspath(self.current_pdf_path)):
            return self._save_in_place_windows(output_path)
        ok = self.ann_manager.save_to_pdf(
            self.current_pdf_path,
            output_path,
            text_manager=self.text_manager,
        )
        if ok:
            self.reload_preserving_view(output_path)
        return ok

    def _save_in_place_windows(self, path):
        # Both Qt PDF and PyMuPDF hold Windows file handles that block replacement.
        # Write everything first so a failed export leaves the live view untouched.
        try:
            with TemporaryDirectory(dir=os.path.dirname(os.path.abspath(path))) as folder:
                staged = os.path.join(folder, "edited.pdf")
                if not self.ann_manager.save_to_pdf(path, staged, text_manager=self.text_manager):
                    return False
                self._pending = None
                self._renderer.setDocument(None)
                self.doc.close()
                self._pdf_file.close()
                self.text_manager.close()
                try:
                    os.replace(staged, path)
                except OSError:
                    self._open_document(path)
                    self._renderer.setDocument(self.doc)
                    self.text_manager.reopen_source(path)
                    return False
        except OSError:
            return False
        return self.reload_preserving_view(path)

    def set_dark_pages(self, enabled):
        self.dark_pages = enabled
        self.viewport().update()

    def set_focus_mode(self, enabled):
        self.focus_mode = enabled
        # The window and its controls resize in separate events. Reuse the last
        # frame while they settle, then render once at the new fit width.
        if self.fit_mode:
            self._sharp.start(50)
        policy = Qt.ScrollBarAlwaysOff if enabled else Qt.ScrollBarAsNeeded
        self.setVerticalScrollBarPolicy(policy)
        self.setHorizontalScrollBarPolicy(policy)
        self._position_hud()

    def set_two_page(self, enabled):
        page = self.current_page
        self.columns = 2 if enabled else 1
        self.hud.columns = self.columns
        self.fit_width()
        if page >= 0:
            self.hud.set_page(page)
            self.scroll_to_page(page, animate=False)

    @property
    def current_page(self):
        return self._requested_page if self._requested_page is not None else self._current_page_idx

    def next_page(self):
        self.scroll_to_page((self.current_page // self.columns + 1) * self.columns)

    def prev_page(self):
        self.scroll_to_page((self.current_page // self.columns - 1) * self.columns)

    def zoomin(self, value=1.1, anchor=None):
        self.set_zoom(self.zoom * value, anchor)

    def zoomout(self, value=1.1, anchor=None):
        self.set_zoom(self.zoom / value, anchor)

    def set_zoom(self, z, anchor=None):
        self.stop_scrolling()
        self.inline_editor.commit()
        z = max(self._min_zoom, min(z, self.MAX_ZOOM))
        vb, hb = self.verticalScrollBar(), self.horizontalScrollBar()
        vp = self.viewport()
        ax = anchor.x() if anchor is not None else vp.width() / 2
        ay = anchor.y() if anchor is not None else vp.height() / 2

        ry = (vb.value() + ay) / max(self._total_h, 1)
        rx = (hb.value() + ax) / max(self._total_w, 1)

        self.fit_mode = False
        self.zoom = z
        self._relayout()
        self.zoomChanged.emit(self.zoom)
        self.hud.set_zoom(self.zoom)

        self._apply_scroll_values(rx * self._total_w - ax, ry * self._total_h - ay)
        self._sharp.start(120)
        vp.update()

    def fit_width(self):
        self.stop_scrolling()
        self.inline_editor.commit()
        self.fit_mode = True
        self._apply_fit()
        self._sharp.start(120)
        self.viewport().update()

    def scroll_to_page(self, page_index: int, *, animate=True):
        if not 0 <= page_index < len(self._pages):
            return
        self.stop_scrolling()
        self.inline_editor.commit()
        page = self._pages[page_index]
        vb, hb = self.verticalScrollBar(), self.horizontalScrollBar()
        y = min(vb.maximum(), max(0, page.top() - self.GAP))
        x = hb.value()
        if self.columns == 2:
            x = min(hb.maximum(), max(0, page.left() - self.GAP))
        self._requested_page = page_index
        if animate and self.smooth_scroll:
            self._pos_x, self._pos_y = hb.value(), vb.value()
            self.target_x, self.target_y = x, y
            self._active_smooth_time = self.smooth_time
            self._clock.start()
            self.scroll_timer.start()
        else:
            self._apply_scroll_values(x, y)
        self.viewport().update()

    def set_tool(self, tool: ToolType, preset=None):
        self.stop_scrolling()
        self._end_pan()
        if self.inline_editor.isVisible():
            self.inline_editor.commit()
        if tool != self.current_tool and ToolType.HIGHLIGHTER in (tool, self.current_tool):
            previous = self.current_color, self.current_width, self.current_opacity
            self.current_color, self.current_width, self.current_opacity = self._marker_style
            self._marker_style = previous
        if preset:
            self.current_color, self.current_width, self.current_opacity = preset
        if tool == ToolType.HIGHLIGHTER and self._selection:
            self._highlight_selection()
        self.clear_selection()
        self.current_tool = tool
        self._hover_span = None
        if tool == ToolType.HAND:
            self.viewport().setCursor(Qt.CursorShape.OpenHandCursor)
        elif tool == ToolType.TEXT_ADD:
            self.viewport().setCursor(Qt.CursorShape.IBeamCursor)
        elif tool == ToolType.TEXT_EDIT:
            self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
        elif tool == ToolType.ERASER:
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.viewport().setCursor(Qt.CursorShape.CrossCursor)
        self.viewport().update()

    def set_color(self, color: QColor):
        self.current_color = color

    def set_stroke_width(self, width: float):
        self.current_width = width

    def set_opacity(self, opacity: float):
        self.current_opacity = opacity

    def undo(self):
        if self.inline_editor.isVisible():
            self.inline_editor.cancel()
            return
        if not self._undo_sources:
            return
        src = self._undo_sources.pop()
        if src == "ann":
            self.ann_manager.undo()
        else:
            self.text_manager.undo()
            self._text_changed()
        self._redo_sources.append(src)
        self.dirtyChanged.emit(bool(self._undo_sources))
        self.viewport().update()

    def redo(self):
        if not self._redo_sources:
            return
        src = self._redo_sources.pop()
        if src == "ann":
            self.ann_manager.redo()
        else:
            self.text_manager.redo()
            self._text_changed()
        self._undo_sources.append(src)
        self.dirtyChanged.emit(True)
        self.viewport().update()

    def _apply_scroll_values(self, x: float, y: float):
        self._applying_scroll = True
        try:
            self.horizontalScrollBar().setValue(round(x))
            self.verticalScrollBar().setValue(round(y))
        finally:
            self._applying_scroll = False

    def _on_scrolled(self):
        if not self._applying_scroll:
            self._requested_page = None
            self.stop_scrolling()
        if self.inline_editor.isVisible():
            self.inline_editor.commit()
        self.viewport().update()

    def _on_text_committed(self, op: TextEditOp):
        if self.isVisible():
            self.setFocus()
        if self.text_manager.commit_edit(op):
            self._text_changed()
            self._undo_sources.append("text")
            self._redo_sources.clear()
        self.dirtyChanged.emit(bool(self._undo_sources))
        self.viewport().update()

    def _text_changed(self):
        self._text_pages.clear()
        self.textLayerChanged.emit()
        self.clear_selection()
        self.find_bar.refresh(jump=False)

    def page_text(self, page):
        if page not in self._text_pages:
            if len(self._text_pages) >= 16:
                self._text_pages.popitem(last=False)
            self._text_pages[page] = PageText(self.text_manager, page)
        self._text_pages.move_to_end(page)
        return self._text_pages[page]

    def reveal(self, page, bounds):
        self.stop_scrolling()
        self._requested_page = page
        match = self._page_to_screen_rect(page, bounds)
        target = self.viewport().rect().adjusted(8, 8, -8, -65)
        if not QRectF(target).contains(match):
            delta = match.center() - target.center()
            pos = self._scroll_position() + delta
            self._apply_scroll_values(pos.x(), pos.y())
        self.viewport().update()

    def clear_selection(self):
        self._selection_scroll.stop()
        self._selecting = False
        self._selection = None
        self._word_click = None
        self._marker_anchor = None
        self.viewport().update()

    def _selection_range(self, page):
        (first, start), (last, end) = sorted(self._selection)
        if first <= page <= last:
            return start if page == first else 0, end if page == last else len(self.page_text(page).text)

    def selected_text(self):
        if not self._selection:
            return ""
        (first, _), (last, _) = sorted(self._selection)
        parts = []
        for page in range(first, last + 1):
            start, end = self._selection_range(page)
            parts.append(self.page_text(page).text[start:end])
        return "\n".join(parts)

    def _scroll_selection(self):
        pos = self._drag_endpoint
        area = self.viewport().rect()
        bar = self.verticalScrollBar()
        dy = min(0, pos.y() - 14) + max(0, pos.y() - area.bottom() + 14)
        before = bar.value()
        bar.setValue(before + max(-32, min(32, dy)))
        if before == bar.value():
            self._selection_scroll.stop()
        self._extend_selection(pos)

    def _extend_selection(self, pos):
        pos.setY(max(0, min(self.viewport().height() - 1, pos.y())))
        page, pt, _ = self._screen_to_page(pos)
        if page is None:
            return
        text = self.page_text(page)
        word = text.selection_at(pt) if self._marker_anchor else None
        if word:
            left, right = word
        else:
            left = right = text.position(pt, nearest=True)
            if left is None:
                return
        if self._marker_anchor:
            start, end = self._marker_anchor
            self._selection = min(start, (page, left)), max(end, (page, right))
        else:
            self._selection = self._selection[0], (page, right)
        self.viewport().update()

    def _highlight_selection(self):
        (first, _), (last, _) = sorted(self._selection)
        for page in range(first, last + 1):
            start, end = self._selection_range(page)
            if start >= end:
                continue
            boxes = list(self.page_text(page).rectangles(start, end))
            if not boxes:
                continue
            self.ann_manager.add_stroke(AnnotationStroke(
                tool=ToolType.HIGHLIGHTER, page_index=page, boxes=boxes,
                color=QColor(self.current_color), opacity=min(self.current_opacity, 0.5),
            ))
            self._undo_sources.append("ann")
            self._redo_sources.clear()
            self.dirtyChanged.emit(True)

    def edit_note(self, page, text, stroke=None):
        """Attach a comment to a highlight, or create a page note in the margin."""
        self.inline_editor.commit()
        text = text.strip()
        if stroke is None:
            if not text:
                return
            marks = self.ann_manager.pages_annotations.get(page, [])
            y = 8
            while any(s.tool == ToolType.NOTE and s.rect.intersects(QRectF(8, y, 18, 18)) for s in marks):
                y += 23
            height = self._sizes[page].height()
            stroke = AnnotationStroke(ToolType.NOTE, page, text=text,
                                      rect=QRectF(8, min(y, max(0, height - 20)), 18, 18))
            self.ann_manager.add_stroke(stroke)
        elif stroke.tool == ToolType.NOTE and not text:
            self.ann_manager.remove_stroke(stroke)
            stroke = None
        elif text == stroke.text:
            return stroke
        else:
            stroke = self.ann_manager.set_note(stroke, text)
        self._undo_sources.append("ann")
        self._redo_sources.clear()
        self.dirtyChanged.emit(True)
        self.viewport().update()
        return stroke

    def _paint_ranges(self, painter, page, rect):
        bar = self.find_bar
        for idx in bar.by_page.get(page, ()):
            _, start, end = bar.matches[idx]
            color = QColor(255, 140, 0, 155) if bar.index == idx else QColor(255, 222, 50, 105)
            for box in self.page_text(page).rectangles(start, end):
                painter.fillRect(self._page_to_screen_rect(page, box, rect), color)
        if self._selection:
            selected = self._selection_range(page)
            if selected and selected[0] < selected[1]:
                for box in self.page_text(page).rectangles(*selected):
                    color = ink("#9565e7", 112)
                    if self.current_tool == ToolType.HIGHLIGHTER:
                        color = QColor(self.current_color)
                        color.setAlpha(120)
                    painter.fillRect(self._page_to_screen_rect(page, box, rect), color)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_C and event.modifiers() == Qt.KeyboardModifier.ControlModifier:
            text = self.selected_text()
            if text:
                QApplication.clipboard().setText(text)
                return
        if event.key() == Qt.Key.Key_Escape:
            if self.focus_mode and not self.find_bar.isVisible():
                event.ignore()  # Let the window exit focus even with selected text.
                return
            if self._selection:
                self.clear_selection()
                return
            if self.find_bar.isVisible():
                self.find_bar.dismiss()
                return
        super().keyPressEvent(event)

    def _dpi_scale(self):
        return self.logicalDpiX() / 72.0

    def _screen_rect(self, i):
        page = self._pages[i]
        offset = max((self.viewport().width() - self._total_w) / 2, 0)
        return QRect(round(page.x() + offset) - self.horizontalScrollBar().value(),
                     round(page.y()) - self.verticalScrollBar().value(),
                     max(1, round(page.width())), max(1, round(page.height())))

    def _screen_to_page(self, pos):
        row = bisect_left(self._row_bottoms, pos.y() + self.verticalScrollBar().value())
        first = row * self.columns
        for i in range(first, min(first + self.columns, len(self._pages))):
            rect = self._screen_rect(i)
            if rect.contains(pos):
                pts = self._sizes[i]
                pt_x = (pos.x() - rect.x()) / rect.width() * pts.width()
                pt_y = (pos.y() - rect.y()) / rect.height() * pts.height()
                return i, QPointF(pt_x, pt_y), rect
        return None, None, None

    def _page_to_screen_rect(self, page_idx, pdf_rect, rect=None):
        if rect is None:
            rect = self._screen_rect(page_idx)
        pts = self._sizes[page_idx]
        sx = rect.width() / max(pts.width(), 1.0)
        sy = rect.height() / max(pts.height(), 1.0)
        return QRectF(rect.x() + pdf_rect.x() * sx, rect.y() + pdf_rect.y() * sy,
                      pdf_rect.width() * sx, pdf_rect.height() * sy)

    def _audio_buttons(self, page, rect):
        for index, clip in enumerate(self.ann_manager.recordings):
            if clip.page == page and clip.rect:
                center = self._page_to_screen_rect(page, clip.rect, rect).center().toPoint()
                yield index, QRect(center.x() - 12, center.y() - 12, 24, 24)

    def _text_rect(self, page, bounds, rect=None):
        # Text operations use the unrotated PDF coordinates required at save time.
        bounds = self.page_text(page).transform.mapRect(bounds)
        return self._page_to_screen_rect(page, bounds, rect)

    def _apply_fit(self):
        n = self.doc.pageCount()
        if n == 0:
            return
        widths = [size.width() for size in self._sizes]
        # Fit the widest row, including its fixed gutter, even for mixed page sizes.
        available = self.viewport().width() - 2 * self.GAP
        scales = []
        for i in range(0, n, self.columns):
            row = widths[i:i + self.columns]
            scales.append((available - (len(row) - 1) * self.GAP) / max(sum(row), 1))
        fit_zoom = min(scales) / self._dpi_scale()
        # Two wide slides may need less than 25% to fit in a narrow window.
        self._min_zoom = self.MIN_ZOOM
        if self.columns == 2 and fit_zoom > 0:
            self._min_zoom = min(self.MIN_ZOOM, fit_zoom)
        self.zoom = max(self._min_zoom, min(fit_zoom, self.MAX_ZOOM))
        self._relayout()
        self.zoomChanged.emit(self.zoom)
        self.hud.set_zoom(self.zoom)

    def _relayout(self):
        scale = self.zoom * self._dpi_scale()
        sizes = [size * scale for size in self._sizes]
        self._pages = []
        self._row_bottoms = []
        y = self.GAP
        maxw = 0
        for i in range(0, len(sizes), self.columns):
            row = sizes[i:i + self.columns]
            width = sum(sz.width() for sz in row) + (len(row) - 1) * self.GAP
            maxw = max(maxw, width)
            x = -width / 2
            for sz in row:
                self._pages.append(QRectF(x, y, sz.width(), sz.height()))
                x += sz.width() + self.GAP
            y += max(sz.height() for sz in row)
            self._row_bottoms.append(y)
            y += self.GAP
        self._total_h = y + 64
        self._total_w = maxw + 2 * self.GAP
        for page in self._pages:
            page.translate(self._total_w / 2, 0)

        self._update_scrollbars()

    def _update_scrollbars(self):
        vp = self.viewport()
        vb, hb = self.verticalScrollBar(), self.horizontalScrollBar()
        vb.setRange(0, max(0, int(self._total_h - vp.height())))
        vb.setPageStep(vp.height())
        hb.setRange(0, max(0, int(self._total_w - vp.width())))
        hb.setPageStep(vp.width())

    @staticmethod
    def _render_size(w, h, dpr):
        return QSize(max(1, round(w * dpr)), max(1, round(h * dpr)))

    def render_page(self, index, size):
        return self._with_signatures(index, self.doc.render(index, size))

    def _with_signatures(self, index, image):
        # Qt PDF omits signature widgets, even with its Annotations flag set.
        # Composite only their bounded regions before caching the page.
        boxes = self.ann_manager.signature_rects.get(index)
        doc = self.text_manager.source_document
        size = image.size()
        if not boxes or image.isNull() or doc is None:
            return image
        import pymupdf
        with QPainter(image) as painter:
            page = doc[index]
            matrix = pymupdf.Matrix(size.width() / page.rect.width, size.height() / page.rect.height)
            for box in boxes:
                pix = page.get_pixmap(matrix=matrix, clip=box, annots=True)
                patch = QImage(pix.samples_mv, pix.width, pix.height, pix.stride, QImage.Format_RGB888)
                painter.drawImage(pix.x, pix.y, patch)
        return image

    def _render(self, i, w, h):
        dpr = self.devicePixelRatioF()
        img = self.render_page(i, self._render_size(w, h, dpr))
        img.setDevicePixelRatio(dpr)
        self._cache[i] = (self.zoom, img)
        return img

    def scrolling(self):
        return (self.scroll_timer.isActive() or self._flick_timer.isActive()
                or self._pan is not None or self._momentum.isActive())

    def _get_image(self, i, w, h):
        entry = self._cache.get(i)
        if entry:
            zoom, image = entry
            if zoom == self.zoom and image.devicePixelRatio() == self.devicePixelRatioF():
                # A single oversized visible raster can leave no space even
                # for the next preview. Shrink it once when motion begins.
                if (self.scrolling() and image.sizeInBytes() > self.PAGE_CACHE_BYTES
                        and image.width() * image.height() > self.SCROLL_PREVIEW_PIXELS):
                    ratio = math.sqrt(self.SCROLL_PREVIEW_PIXELS / (image.width() * image.height()))
                    image = image.scaled(image.size() * ratio)
                    self._cache[i] = (None, image)
                return image
            # A None zoom marks a scroll preview. Refine it in the background.
            if zoom is None or self._sharp.isActive() or self.scrolling() or self._pending:
                return image
        # Never wait on PDFium from an animation frame, even on a cache miss.
        if self.scrolling() or self._pending:
            return QImage()
        return self._render(i, w, h)

    def _page_pixels(self, i):
        rect = self._pages[i]
        size = self._render_size(round(rect.width()), round(rect.height()), self.devicePixelRatioF())
        pixels = size.width() * size.height()
        if self.scrolling() and (self._fast or 3 * pixels * 4 > self.PAGE_CACHE_BYTES):
            # Keep full resolution when it is already in the cache. Prefer
            # smaller previews if three full pages would not fit at this zoom.
            entry = self._cache.get(i)
            if entry and entry[0] == self.zoom:
                return entry[1].size()
            if pixels > self.SCROLL_PREVIEW_PIXELS:
                return size * math.sqrt(self.SCROLL_PREVIEW_PIXELS / pixels)
        return size

    def _prefetch_candidates(self):
        """Reserve space for visible pages before spending bytes on neighbors."""
        if not self._visible:
            return
        remaining = self.PAGE_CACHE_BYTES
        for i in self._visible:
            size = self._page_pixels(i)
            remaining -= 4 * size.width() * size.height()
        first, last = min(self._visible), max(self._visible)
        offsets = (1, 2, -1, -2) if self.scrolling() else (1, -1, 2, -2)
        for offset in offsets:
            if remaining <= 0:
                return
            step = self._direction * offset
            i = (last if step > 0 else first) + step
            if not 0 <= i < len(self._pages):
                continue
            size = self._page_pixels(i)
            cost = 4 * size.width() * size.height()
            if cost <= remaining:
                remaining -= cost
                yield i

    def _prefetch(self):
        # Only one job in flight. Re-evaluate the viewport after each result
        # instead of queuing every intermediate page during a long jump.
        if (self._pending or not self.isVisible() or not self._visible
                or (self._sharp.isActive() and not self.scrolling())):
            return
        for i in (*sorted(self._visible), *self._prefetch_candidates()):
            entry = self._cache.get(i)
            size = self._page_pixels(i)
            if entry and entry[1].size() == size:
                continue
            self._renderer.setRenderMode(QPdfPageRenderer.RenderMode.MultiThreaded)
            request = self._renderer.requestPage(i, size)
            self._pending = (request, self.zoom, self.devicePixelRatioF())
            return

    def _page_ready(self, i, size, image, options, request):
        if not self._pending or request != self._pending[0]:
            return
        _, zoom, dpr = self._pending
        self._pending = None
        if not self.isVisible():
            return
        if (zoom == self.zoom and dpr == self.devicePixelRatioF()
                and (i in self._visible or i in self._prefetch_candidates())):
            if image.isNull():
                return
            image = self._with_signatures(i, image)
            image.setDevicePixelRatio(dpr)
            rect = self._screen_rect(i)
            full = size == self._render_size(rect.width(), rect.height(), dpr)
            self._cache[i] = (zoom if full else None, image)
            if i in self._visible:
                self.viewport().update(rect)
        self._prefetch_timer.start()

    def _position_hud(self):
        vp = self.viewport()
        controls = "Hidden" if self.focus_mode else theme["controls"]
        self.hud.setVisible(controls != "Hidden")
        if controls == "Hidden":
            return
        self.hud.fit_viewport(vp.width())
        self.hud.adjustSize()
        x = max(8, (vp.width() - self.hud.width()) // 2)
        y = max(8, vp.height() - self.hud.height() - 16)
        self.hud.move(x, 16 if controls == "Top" else y)
        self.hud.raise_()

    def draw_page(self, p, i, rect, image, *, presenting=False):
        """Paint the PDF and pending edits at the target size without changing the PDF."""
        p.save()
        p.setClipRect(rect)
        p.fillRect(rect, QColor("white"))
        stale = abs(image.width() / image.devicePixelRatio() - rect.width()) > 1
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, stale)
        p.drawImage(rect, image)
        pts = self._sizes[i]
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        active = self.inline_editor.op if not presenting else None
        edits = self.text_manager.edits.get(i, {})
        if active and active.page_index == i:
            edits = {**edits, active.span_id: active}
        # Cover all source positions before drawing any replacements so a
        # moved line can occupy the space left by another edit.
        for op in edits.values():
            if not op.is_new:
                cover = self._text_rect(i, op.orig_bbox, rect).adjusted(-1, -1, 1, 1)
                p.fillRect(cover, op.bg_color or QColor("white"))
        for op in edits.values():
            if op is active and not self.inline_editor.dragging:
                continue
            if op.new_text:
                px_sz = round(op.font_size * rect.width() / max(pts.width(), 1))
                p.setFont(build_edit_font(op, px_sz))
                p.setPen(op.color)
                transform = self.page_text(i).transform
                origin = transform.map(op.origin)
                org = self._page_to_screen_rect(i, QRectF(origin.x(), origin.y(), 0, 0), rect)
                p.save()
                p.translate(org.topLeft())
                p.rotate(math.degrees(math.atan2(transform.m12(), transform.m11())))
                p.drawText(QPointF(), op.new_text)
                p.restore()
            if op is active:
                p.setPen(QPen(ink("#7850b5"), 1.5, Qt.PenStyle.DashLine))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(self._text_rect(i, op.hit_bbox, rect).adjusted(-2, -2, 2, 2), 3, 3)

        if self.dark_pages:
            # Invert only the display. Background sampling still uses the original image.
            darken_page(p, rect)

        if not presenting:
            self._paint_ranges(p, i, rect)
            for _, button in self._audio_buttons(i, rect):
                p.setPen(Qt.NoPen)
                p.setBrush(ink("#cfb4ff"))
                p.drawEllipse(button)
                icon("audio", "#35155e").paint(p, button.adjusted(3, 3, -3, -3))

        if (not presenting and self.current_tool == ToolType.TEXT_EDIT
                and self._hover_span is not None and self._hover_span.page_index == i):
            hr = self._text_rect(i, self._hover_span.bbox, rect).adjusted(-2, -1, 2, 1)
            p.setPen(QPen(ink("#8550d0"), 1.2, Qt.PenStyle.DashLine))
            p.setBrush(ink("#8e54da", 28))
            p.drawRoundedRect(hr, 3, 3)

        for stroke in self.ann_manager.pages_annotations.get(i, []):
            stroke.render(p, QRectF(rect), pts, self.dark_pages)
        if not presenting and self._current_stroke is not None and self._drawing_page == i:
            self._current_stroke.render(p, QRectF(rect), pts, self.dark_pages)
        p.restore()

    def paintEvent(self, event):
        p = QPainter(self.viewport())
        viewport = self.viewport().rect()
        canvas = theme["canvas"]
        background = theme.color("#100e15") if canvas == "Theme" else ("#353538" if canvas == "Gray" else "#000000")
        p.fillRect(viewport, QColor(background))
        visible = set()
        vy = self.verticalScrollBar().value()
        start = bisect_left(self._row_bottoms, vy) * self.columns
        for i in range(start, len(self._pages)):
            rect = self._screen_rect(i)
            if rect.top() > viewport.bottom():
                break
            if not rect.intersects(viewport):
                continue
            visible.add(i)
            self.draw_page(p, i, rect, self._get_image(i, rect.width(), rect.height()))
        p.end()

        active_page = None
        if self._requested_page in visible:
            active_page = self._requested_page
        elif visible:
            if not self.scroll_timer.isActive():
                self._requested_page = None
            # Prefer the row crossing the reading line, then its leftmost visible page.
            line = vy + viewport.height() / 3 if vy else 0
            row = bisect_left(self._row_bottoms, line)
            active_page = min(visible, key=lambda i: (abs(i // self.columns - row), i))
        if active_page is not None and active_page != self._current_page_idx:
            self._current_page_idx = active_page
            self.hud.set_page(active_page)
            self.pageChanged.emit(active_page)

        if not self.scrolling():
            self._fast = False
        elif vy != self._last_y and visible:
            self._direction = 1 if vy > self._last_y else -1
            # Switch to previews below eight frames per page. A lower exit
            # threshold avoids changing resolution on every uneven wheel tick.
            step = abs(vy - self._last_y)
            self._fast = step * (32 if self._fast else 8) > self._pages[min(visible)].height()
        self._last_y = vy
        self._visible = visible
        neighbors = set(self._prefetch_candidates())
        for k in self._cache.keys() - visible:
            if k not in neighbors or self._cache[k][0] not in (self.zoom, None):
                del self._cache[k]
        if not self._pending:
            self._prefetch_timer.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Startup can lay out the PDF at a temporary width before its first paint.
        initial_page = None if self._visible or self.scroll_timer.isActive() else self._requested_page
        # Height changes (e.g. hiding the header) leave every page rect intact.
        if self._pages and (not self.fit_mode or event.size().width() == event.oldSize().width()):
            self._update_scrollbars()
        elif self.fit_mode:
            # Keep the reading position when a sidebar or the tool rail changes width.
            page = self._current_page_idx
            if initial_page is None and 0 <= page < len(self._pages):
                old = self._pages[page]
                offset = (self.verticalScrollBar().value() - old.y() + self.GAP) / max(old.height(), 1)
                self._apply_fit()
                new = self._pages[page]
                self._apply_scroll_values(0, new.y() - self.GAP + offset * new.height())
            else:
                self._apply_fit()
        else:
            self._relayout()
        if initial_page is not None:
            self.scroll_to_page(initial_page, animate=False)
        if self.inline_editor.op:
            i = self.inline_editor.op.page_index
            self.inline_editor.set_page_geometry(self._screen_rect(i), self._sizes[i], self.page_text(i).transform)
        self._position_hud()

    def _select_unit(self, pos, paragraph=False):
        page, point, _ = self._screen_to_page(pos)
        if page is None:
            return False
        bounds = self.page_text(page).selection_at(point, paragraph)
        if not bounds:
            return False
        self.clear_selection()
        self._selection = ((page, bounds[0]), (page, bounds[1]))
        self._requested_page = page
        self.viewport().update()
        return True

    def mouseDoubleClickEvent(self, event):
        pos = event.position().toPoint()
        if (self.current_tool == ToolType.HAND and event.button() == Qt.LeftButton
                and self._select_unit(pos)):
            self._word_click = (monotonic(), pos)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event):
        self.stop_scrolling()
        if self.inline_editor.isVisible():
            self.inline_editor.commit()

        self.setFocus()
        button = event.button()
        if button == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            if self._word_click:
                when, previous = self._word_click
                if ((monotonic() - when) * 1000 <= QApplication.doubleClickInterval()
                        and (pos - previous).manhattanLength() <= QApplication.startDragDistance()
                        and self._select_unit(pos, paragraph=True)):
                    event.accept()
                    return
            self.clear_selection()
            page, pt, _ = self._screen_to_page(pos)
            if page is not None and self.current_tool == ToolType.HAND:
                for index, button in self._audio_buttons(page, self._screen_rect(page)):
                    if button.contains(pos):
                        self.audioRequested.emit(index)
                        event.accept()
                        return
            if self.columns == 2 and page is not None:
                self._requested_page = page
                self.viewport().update()
            snap = self.current_tool == ToolType.HIGHLIGHTER and not event.modifiers() & Qt.ShiftModifier
            if page is not None and (self.current_tool == ToolType.HAND or snap):
                text = self.page_text(page)
                word = text.selection_at(pt) if snap else None
                if word:
                    start, end = word
                else:
                    start = end = text.position(pt)
                if start is not None:
                    self._selection = ((page, start), (page, end))
                    if snap:
                        self._marker_anchor = self._selection
                        self.viewport().update()
                    self._selecting = True
                    self.viewport().setCursor(Qt.CursorShape.IBeamCursor)
                    event.accept()
                    return
        if (
            self._pages
            and self._current_stroke is None
            and self._pan is None
            and (
                button == Qt.MouseButton.MiddleButton
                or (button == Qt.MouseButton.LeftButton and self.current_tool == ToolType.HAND)
            )
        ):
            self.scroll_timer.stop()
            self._pan = (
                button,
                event.position(),
                self.horizontalScrollBar().value(),
                self.verticalScrollBar().value(),
                self.viewport().cursor(),
            )
            self._pan_samples.clear()
            self._record_pan_position()
            self.viewport().setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return
        if self._pan is not None:
            event.accept()
            return

        if self.current_tool == ToolType.HAND:
            super().mousePressEvent(event)
            return

        if button == Qt.MouseButton.LeftButton:
            if page is not None and pt is not None:
                if self.current_tool in (ToolType.TEXT_EDIT, ToolType.TEXT_ADD):
                    transform = self.page_text(page).transform
                    pt = transform.inverted()[0].map(pt)
                if self.current_tool == ToolType.TEXT_EDIT:
                    found = self.text_manager.find_span_at(page, pt)
                    if found:
                        sp, existing_op = found
                        if existing_op:
                            op = replace(existing_op)
                        else:
                            img = self._cache.get(page, (None, None))[1]
                            bg = sample_background_color(img, self._sizes[page], transform.mapRect(sp.bbox))
                            op = TextEditOp(
                                span_id=sp.span_id,
                                page_index=page,
                                orig_bbox=sp.bbox,
                                hit_bbox=sp.bbox,
                                origin=sp.origin,
                                orig_text=sp.text,
                                new_text=sp.text,
                                font_name=sp.font_name,
                                embedded_face=sp.embedded_face,
                                original_flags=sp.flags,
                                font_size=sp.font_size,
                                flags=sp.flags,
                                color=QColor(sp.color),
                                bg_color=bg,
                                is_new=False,
                            )
                        self._hover_span = None
                        self.inline_editor.start_edit(op, self._screen_rect(page), self._sizes[page], transform)
                        self.viewport().update()
                elif self.current_tool == ToolType.TEXT_ADD:
                    fsize = 13.0
                    bbox = QRectF(pt.x(), pt.y() - fsize, 110.0, fsize * 1.3)
                    img = self._cache.get(page, (None, None))[1]
                    bg = sample_background_color(img, self._sizes[page], transform.mapRect(bbox))
                    op = TextEditOp(
                        span_id=self.text_manager.next_new_id(page),
                        page_index=page,
                        orig_bbox=bbox,
                        hit_bbox=bbox,
                        origin=pt,
                        orig_text="",
                        new_text="New text",
                        font_name="Helvetica",
                        font_size=fsize,
                        flags=0,
                        color=QColor(self.current_color),
                        bg_color=bg,
                        is_new=True,
                    )
                    self.inline_editor.start_edit(op, self._screen_rect(page), self._sizes[page], transform)
                elif self.current_tool == ToolType.ERASER:
                    if self.ann_manager.erase_at(page, pt):
                        self._undo_sources.append("ann")
                        self._redo_sources.clear()
                        self.dirtyChanged.emit(True)
                        self.viewport().update()
                elif self.current_tool in (ToolType.PEN, ToolType.HIGHLIGHTER):
                    self._drawing_page = page
                    self._current_stroke = AnnotationStroke(
                        tool=self.current_tool,
                        page_index=page,
                        points=[pt],
                        color=self.current_color,
                        width=self.current_width,
                        opacity=self.current_opacity,
                    )
                    self.viewport().update()
                elif self.current_tool == ToolType.RECTANGLE:
                    self._drawing_page = page
                    self._start_pt = pt
                    self._current_stroke = AnnotationStroke(
                        tool=self.current_tool,
                        page_index=page,
                        color=self.current_color,
                        width=self.current_width,
                        opacity=self.current_opacity,
                        rect=QRectF(pt, pt),
                    )
                    self.viewport().update()
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._selecting:
            self._drag_endpoint = event.position().toPoint()
            if not 14 <= self._drag_endpoint.y() <= self.viewport().height() - 15:
                self._selection_scroll.start()
            else:
                self._selection_scroll.stop()
            self._extend_selection(self._drag_endpoint)
            event.accept()
            return
        if self._pan is not None:
            self._drag_to(event.position())
            event.accept()
            return
        if self.current_tool == ToolType.TEXT_EDIT and not self.inline_editor.isVisible():
            page, pt, _ = self._screen_to_page(event.position().toPoint())
            new_hover = None
            if page is not None and pt is not None:
                pt = self.page_text(page).transform.inverted()[0].map(pt)
                found = self.text_manager.find_span_at(page, pt)
                if found:
                    new_hover = found[0]
            if new_hover != self._hover_span:
                self._hover_span = new_hover
                self.viewport().setCursor(
                    Qt.CursorShape.IBeamCursor if new_hover else Qt.CursorShape.ArrowCursor
                )
                self.viewport().update()
            event.accept()
            return

        if self.current_tool == ToolType.HAND:
            pos = event.position().toPoint()
            page, pt, rect = self._screen_to_page(pos)
            if page is not None and any(b.contains(pos) for _, b in self._audio_buttons(page, rect)):
                self.viewport().setCursor(Qt.PointingHandCursor)
                return
            over_text = page is not None and self.page_text(page).position(pt) is not None
            self.viewport().setCursor(Qt.CursorShape.IBeamCursor if over_text else Qt.CursorShape.OpenHandCursor)
            return

        if self._current_stroke is not None and self._drawing_page is not None:
            page_i = self._drawing_page
            if 0 <= page_i < len(self._pages):
                rect = self._screen_rect(page_i)
                pts = self.doc.pagePointSize(page_i)
                if pts.width() > 0 and pts.height() > 0:
                    pt_x = (event.position().toPoint().x() - rect.x()) / max(rect.width(), 1) * pts.width()
                    pt_y = (event.position().toPoint().y() - rect.y()) / max(rect.height(), 1) * pts.height()
                    curr_pt = QPointF(pt_x, pt_y)
                    if self.current_tool == ToolType.RECTANGLE and self._start_pt:
                        x = min(self._start_pt.x(), curr_pt.x())
                        y = min(self._start_pt.y(), curr_pt.y())
                        rw = abs(curr_pt.x() - self._start_pt.x())
                        rh = abs(curr_pt.y() - self._start_pt.y())
                        self._current_stroke.rect = QRectF(x, y, rw, rh)
                    else:
                        self._current_stroke.points.append(curr_pt)
                    self.viewport().update()
            event.accept()
        elif self.current_tool == ToolType.ERASER and (event.buttons() & Qt.MouseButton.LeftButton):
            page, pt, _ = self._screen_to_page(event.position().toPoint())
            if page is not None and pt is not None:
                if self.ann_manager.erase_at(page, pt):
                    self._undo_sources.append("ann")
                    self._redo_sources.clear()
                    self.dirtyChanged.emit(True)
                    self.viewport().update()
            event.accept()
        else:
            super().mouseMoveEvent(event)

    def _drag_to(self, point):
        self._requested_page = None
        _, origin, x, y, _ = self._pan
        delta = point - origin
        self._apply_scroll_values(x - round(delta.x() * self.DRAG_GAIN), y - round(delta.y() * self.DRAG_GAIN))
        self._record_pan_position()

    def stop_scrolling(self):
        if self.scroll_timer.isActive() and self._requested_page not in self._visible:
            self._requested_page = None
        self.scroll_timer.stop()
        self._flick_timer.stop()
        self._momentum.stop()
        self._fast = False
        if self.isVisible():
            self._prefetch_timer.start()

    def _scroll_position(self):
        return QPointF(self.horizontalScrollBar().value(), self.verticalScrollBar().value())

    def _record_pan_position(self):
        now = monotonic()
        self._pan_samples.append((now, self._scroll_position()))
        while len(self._pan_samples) > 1 and now - self._pan_samples[0][0] > self.FLICK_WINDOW:
            self._pan_samples.popleft()

    def _start_flick(self):
        if not self.smooth_scroll or len(self._pan_samples) < 2:
            return
        start, origin = self._pan_samples[0]
        end, position = self._pan_samples[-1]
        velocity = (position - origin) / max(end - start, 1 / 60)
        speed = math.hypot(velocity.x(), velocity.y())
        if speed < 90:
            return
        self._flick_velocity = velocity * min(1.0, 5000 / speed)
        self._flick_position = position
        self._flick_clock.start()
        self._flick_timer.start()

    def _advance_flick(self):
        dt = min(self._flick_clock.restart() / 1000, 0.05)
        decay = math.exp(-dt / self.FLICK_DECAY)
        position = self._flick_position + self._flick_velocity * (self.FLICK_DECAY * (1 - decay))
        self._flick_velocity *= decay
        horizontal, vertical = self.horizontalScrollBar(), self.verticalScrollBar()
        x = max(horizontal.minimum(), min(horizontal.maximum(), position.x()))
        y = max(vertical.minimum(), min(vertical.maximum(), position.y()))
        if x != position.x():
            self._flick_velocity.setX(0)
        if y != position.y():
            self._flick_velocity.setY(0)
        self._flick_position = QPointF(x, y)
        self._apply_scroll_values(x, y)
        if math.hypot(self._flick_velocity.x(), self._flick_velocity.y()) < 25:
            self._flick_timer.stop()
            self._prefetch_timer.start()

    def _end_pan(self):
        if self._pan is not None:
            self.viewport().setCursor(self._pan[-1])
            self._pan = None
            self._prefetch_timer.start()

    def mouseReleaseEvent(self, event):
        if self._selecting and event.button() == Qt.MouseButton.LeftButton:
            self._extend_selection(event.position().toPoint())
            self._selecting = False
            self._selection_scroll.stop()
            if self.current_tool == ToolType.HIGHLIGHTER:
                self._highlight_selection()
                self.clear_selection()
                self.viewport().setCursor(Qt.CrossCursor)
            elif self._selection[0] == self._selection[1]:
                self.clear_selection()
            event.accept()
            return
        if self._pan is not None:
            if event.button() == self._pan[0]:
                self._drag_to(event.position())
                self._end_pan()
                self._start_flick()
            event.accept()
            return
        if self.current_tool == ToolType.HAND:
            super().mouseReleaseEvent(event)
            return

        if event.button() == Qt.MouseButton.LeftButton and self._current_stroke is not None:
            added = False
            if self.current_tool == ToolType.RECTANGLE and self._current_stroke.rect:
                if self._current_stroke.rect.width() > 2 or self._current_stroke.rect.height() > 2:
                    self.ann_manager.add_stroke(self._current_stroke)
                    added = True
            elif len(self._current_stroke.points) > 1:
                self.ann_manager.add_stroke(self._current_stroke)
                added = True

            if added:
                self._undo_sources.append("ann")
                self._redo_sources.clear()
                self.dirtyChanged.emit(True)

            self._current_stroke = None
            self._drawing_page = None
            self._start_pt = None
            self.viewport().update()
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def wheelEvent(self, event):
        self._requested_page = None
        if self._pan is not None:
            event.accept()
            return

        self._flick_timer.stop()
        pixels, angle = event.pixelDelta(), event.angleDelta()
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            steps = angle.y() / 120 if angle.y() else pixels.y() / 120
            if steps:
                self.zoomin(1.1 ** max(-10, min(10, steps)), anchor=event.position())
            event.accept()
            return

        vertical, horizontal = self.verticalScrollBar(), self.horizontalScrollBar()
        if not pixels.isNull():
            if event.phase() == Qt.ScrollPhase.ScrollMomentum:
                self.scroll_timer.stop()
                self._momentum.start()
                self._apply_scroll_values(
                    horizontal.value() - pixels.x() * self.TOUCHPAD_GAIN,
                    vertical.value() - pixels.y() * self.TOUCHPAD_GAIN,
                )
                event.accept()
                return
            dx = pixels.x() * self.TOUCHPAD_GAIN
            dy = pixels.y() * self.TOUCHPAD_GAIN
            smooth_ms = self.touchpad_smooth_time
        else:
            if sys.platform == "win32":
                # A detent is 120 angle units. Honor the Windows line count,
                # including fractional detents from precision wheels.
                lines = QApplication.wheelScrollLines()
                dx = angle.x() / 120 * min(lines * 20, horizontal.pageStep())
                dy = angle.y() / 120 * min(lines * 20, vertical.pageStep())
            else:
                gain = 6.5 if event.phase() == Qt.ScrollPhase.NoScrollPhase else 13.0
                dx = gain * angle.x() * horizontal.singleStep() / 40.0
                dy = gain * angle.y() * vertical.singleStep() / 40.0
            if (event.modifiers() & Qt.KeyboardModifier.ShiftModifier) and dx == 0:
                dx, dy = dy, 0.0
            smooth_ms = self.smooth_time

        if not (dx or dy):
            event.accept()
            return

        if not self.smooth_scroll:
            self.scroll_timer.stop()
            self._apply_scroll_values(horizontal.value() - dx, vertical.value() - dy)
            event.accept()
            return

        if not self.scroll_timer.isActive():
            self._pos_x = self.target_x = float(horizontal.value())
            self._pos_y = self.target_y = float(vertical.value())
            self._clock.start()

        self._active_smooth_time = smooth_ms
        self.target_x = min(float(horizontal.maximum()), max(float(horizontal.minimum()), self.target_x - dx))
        self.target_y = min(float(vertical.maximum()), max(float(vertical.minimum()), self.target_y - dy))

        if not self.scroll_timer.isActive() and (self.target_x != self._pos_x or self.target_y != self._pos_y):
            self.scroll_timer.start()
        event.accept()

    def animate_scroll(self):
        hb, vb = self.horizontalScrollBar(), self.verticalScrollBar()
        dt = min(self._clock.restart(), 50)
        tx = min(float(hb.maximum()), max(float(hb.minimum()), self.target_x))
        ty = min(float(vb.maximum()), max(float(vb.minimum()), self.target_y))
        self._pos_x = min(float(hb.maximum()), max(float(hb.minimum()), self._pos_x))
        self._pos_y = min(float(vb.maximum()), max(float(vb.minimum()), self._pos_y))

        factor = 1.0 - math.exp(-dt / max(1.0, self._active_smooth_time))
        self._pos_x += (tx - self._pos_x) * factor
        self._pos_y += (ty - self._pos_y) * factor

        done_x = abs(tx - self._pos_x) < 0.5
        done_y = abs(ty - self._pos_y) < 0.5
        if done_x:
            self._pos_x = tx
        if done_y:
            self._pos_y = ty

        self._apply_scroll_values(self._pos_x, self._pos_y)
        if done_x and done_y:
            self.scroll_timer.stop()
            self._prefetch_timer.start()

    def viewportEvent(self, event):
        if event.type() == QEvent.Type.Hide and hasattr(self, "_flick_timer"):
            self.stop_scrolling()
        if event.type() in (QEvent.Type.UngrabMouse, QEvent.Type.Hide):
            self._end_pan()
            self._selecting = False
            self._selection_scroll.stop()
        if event.type() == QEvent.Type.NativeGesture:
            if event.gestureType() == Qt.NativeGestureType.ZoomNativeGesture:
                factor = 1.0 + event.value()
                if factor > 0:
                    self.zoomin(factor, anchor=event.position())
                event.accept()
                return True
        return super().viewportEvent(event)
