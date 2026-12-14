"""
annotation.py - Core Annotation Engine & Tool Types
"""
from enum import Enum
from dataclasses import dataclass, field
from typing import List, Dict, Optional

from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen


class ToolType(Enum):
    HAND = "hand"
    TEXT_EDIT = "text_edit"
    TEXT_ADD = "text_add"
    PEN = "pen"
    HIGHLIGHTER = "highlighter"
    ERASER = "eraser"
    RECTANGLE = "rectangle"


@dataclass
class AnnotationStroke:
    tool: ToolType
    page_index: int
    points: List[QPointF] = field(default_factory=list)
    color: QColor = field(default_factory=lambda: QColor("#ef4444"))
    width: float = 2.0
    opacity: float = 1.0
    text: str = ""
    font_size: float = 14.0
    rect: Optional[QRectF] = None

    def render(self, painter: QPainter, page_rect: QRectF, page_point_size, dark_pages=False):
        if page_point_size.width() <= 0 or page_point_size.height() <= 0:
            return
        painter.save()
        scale_x = page_rect.width() / page_point_size.width()
        scale_y = page_rect.height() / page_point_size.height()

        if self.tool in (ToolType.PEN, ToolType.HIGHLIGHTER) and len(self.points) > 1:
            pen_color = QColor(self.color)
            if self.tool == ToolType.HIGHLIGHTER:
                pen_color.setAlpha(int(min(self.opacity, 1.0) * 128))
                painter.setCompositionMode(
                    QPainter.CompositionMode.CompositionMode_Screen if dark_pages
                    else QPainter.CompositionMode.CompositionMode_Multiply
                )
            else:
                pen_color.setAlpha(int(min(self.opacity, 1.0) * 255))
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            pen = QPen(pen_color)
            pen.setWidthF(max(1.0, self.width * scale_x))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)
            path = QPainterPath()
            start = self.points[0]
            path.moveTo(
                page_rect.x() + start.x() * scale_x,
                page_rect.y() + start.y() * scale_y,
            )
            for pt in self.points[1:]:
                path.lineTo(
                    page_rect.x() + pt.x() * scale_x,
                    page_rect.y() + pt.y() * scale_y,
                )
            painter.drawPath(path)

        elif self.tool == ToolType.RECTANGLE and self.rect:
            painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
            screen_r = QRectF(
                page_rect.x() + self.rect.x() * scale_x,
                page_rect.y() + self.rect.y() * scale_y,
                self.rect.width() * scale_x,
                self.rect.height() * scale_y,
            )
            rect_color = QColor(self.color)
            rect_color.setAlpha(int(min(self.opacity, 1.0) * 255))
            pen = QPen(rect_color, max(1.0, self.width * scale_x))
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(screen_r)

        painter.restore()


class AnnotationManager:
    def __init__(self):
        self.pages_annotations: Dict[int, List[AnnotationStroke]] = {}
        self.undo_stack = []
        self.redo_stack = []

    def add_stroke(self, stroke: AnnotationStroke):
        page = stroke.page_index
        if page not in self.pages_annotations:
            self.pages_annotations[page] = []
        self.pages_annotations[page].append(stroke)
        self.undo_stack.append(("add", stroke))
        self.redo_stack.clear()

    def remove_stroke(self, stroke: AnnotationStroke):
        page = stroke.page_index
        if page in self.pages_annotations and stroke in self.pages_annotations[page]:
            self.pages_annotations[page].remove(stroke)
            self.undo_stack.append(("remove", stroke))
            self.redo_stack.clear()

    def undo(self):
        if not self.undo_stack:
            return
        action, stroke = self.undo_stack.pop()
        page = stroke.page_index
        if action == "add":
            if stroke in self.pages_annotations.get(page, []):
                self.pages_annotations[page].remove(stroke)
            self.redo_stack.append(("add", stroke))
        elif action == "remove":
            self.pages_annotations.setdefault(page, []).append(stroke)
            self.redo_stack.append(("remove", stroke))

    def redo(self):
        if not self.redo_stack:
            return
        action, stroke = self.redo_stack.pop()
        page = stroke.page_index
        if action == "add":
            self.pages_annotations.setdefault(page, []).append(stroke)
            self.undo_stack.append(("add", stroke))
        elif action == "remove":
            if stroke in self.pages_annotations.get(page, []):
                self.pages_annotations[page].remove(stroke)
            self.undo_stack.append(("remove", stroke))

    def erase_at(self, page_index: int, pt: QPointF, radius: float = 10.0) -> bool:
        strokes = self.pages_annotations.get(page_index, [])
        for stroke in reversed(strokes):
            for sp in stroke.points:
                dist_sq = (sp.x() - pt.x()) ** 2 + (sp.y() - pt.y()) ** 2
                if dist_sq <= radius ** 2:
                    self.remove_stroke(stroke)
                    return True
            if stroke.rect and stroke.rect.adjusted(-radius, -radius, radius, radius).contains(pt):
                self.remove_stroke(stroke)
                return True
        return False

    def load_from_pdf(self, input_path: str):
        self.pages_annotations.clear()
        self.undo_stack.clear()
        self.redo_stack.clear()
        try:
            import pymupdf
            doc = pymupdf.open(input_path)
            for page_idx in range(len(doc)):
                page = doc[page_idx]
                for a in page.annots():
                    atype = a.type[0]
                    # PyMuPDF reports an unspecified opacity as -1 (fully opaque).
                    opacity = a.opacity if a.opacity >= 0 else 1.0
                    if atype == pymupdf.PDF_ANNOT_INK:
                        colors = a.colors.get("stroke") or [1.0, 0.0, 0.0]
                        c = QColor.fromRgbF(colors[0], colors[1], colors[2])
                        b = a.border
                        w = b.get("width", 2.0) if isinstance(b, dict) else 2.0
                        tool = ToolType.HIGHLIGHTER if opacity < 0.7 else ToolType.PEN
                        for stroke_pts in a.vertices:
                            qpts = [QPointF(*(pymupdf.Point(x, y) * page.rotation_matrix))
                                    for x, y in stroke_pts]
                            if len(qpts) > 1:
                                s = AnnotationStroke(
                                    tool=tool, page_index=page_idx, points=qpts,
                                    color=c, width=float(w), opacity=float(opacity),
                                )
                                self.pages_annotations.setdefault(page_idx, []).append(s)
                    elif atype == pymupdf.PDF_ANNOT_SQUARE:
                        colors = a.colors.get("stroke") or [1.0, 0.0, 0.0]
                        c = QColor.fromRgbF(colors[0], colors[1], colors[2])
                        b = a.border
                        w = b.get("width", 2.0) if isinstance(b, dict) else 2.0
                        r = a.rect * page.rotation_matrix
                        qr = QRectF(r.x0, r.y0, r.width, r.height)
                        s = AnnotationStroke(
                            tool=ToolType.RECTANGLE, page_index=page_idx, rect=qr,
                            color=c, width=float(w), opacity=float(opacity),
                        )
                        self.pages_annotations.setdefault(page_idx, []).append(s)
            doc.close()
        except Exception as e:
            print(f"Error loading PDF annotations: {e}")

    def save_to_pdf(self, input_path: str, output_path: str, text_manager=None) -> bool:
        try:
            import pymupdf
            import tempfile
            import os
            import shutil

            doc = pymupdf.open(input_path)

            for page in doc:
                for annot in list(page.annots()):
                    if annot.type[0] in (
                        pymupdf.PDF_ANNOT_INK,
                        pymupdf.PDF_ANNOT_SQUARE,
                    ):
                        page.delete_annot(annot)

            if text_manager is not None and text_manager.has_pending_edits():
                text_manager.apply_to_pdf_doc(doc)

            for page_idx, strokes in self.pages_annotations.items():
                if page_idx >= len(doc):
                    continue
                page = doc[page_idx]
                for s in strokes:
                    r, g, b = s.color.redF(), s.color.greenF(), s.color.blueF()
                    if s.tool in (ToolType.PEN, ToolType.HIGHLIGHTER) and len(s.points) > 1:
                        pts = [tuple(pymupdf.Point(p.x(), p.y()) * page.derotation_matrix)
                               for p in s.points]
                        annot = page.add_ink_annot([pts])
                        annot.set_colors(stroke=(r, g, b))
                        annot.set_border(width=s.width)
                        annot.set_opacity(min(s.opacity, 0.5) if s.tool == ToolType.HIGHLIGHTER else s.opacity)
                        annot.update()
                    elif s.tool == ToolType.RECTANGLE and s.rect:
                        rect = pymupdf.Rect(
                            s.rect.x(), s.rect.y(),
                            s.rect.x() + s.rect.width(), s.rect.y() + s.rect.height(),
                        )
                        annot = page.add_rect_annot(rect * page.derotation_matrix)
                        annot.set_colors(stroke=(r, g, b))
                        annot.set_border(width=s.width)
                        annot.set_opacity(s.opacity)
                        annot.update()

            temp_fd, temp_path = tempfile.mkstemp(suffix=".pdf")
            os.close(temp_fd)
            doc.save(temp_path, incremental=False, encryption=pymupdf.PDF_ENCRYPT_KEEP)
            doc.close()
            shutil.move(temp_path, output_path)
            return True
        except Exception as e:
            print(f"Error saving PDF: {e}")
            return False