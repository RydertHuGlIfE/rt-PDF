"""
annotation.py - Core Annotation Engine & Tool Types
"""
import os
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from tempfile import NamedTemporaryFile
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
    boxes: List[QRectF] = field(default_factory=list)

    def render(self, painter: QPainter, page_rect: QRectF, page_point_size, dark_pages=False):
        if page_point_size.width() <= 0 or page_point_size.height() <= 0:
            return
        painter.save()
        scale_x = page_rect.width() / page_point_size.width()
        scale_y = page_rect.height() / page_point_size.height()

        if self.boxes:
            color = QColor(self.color)
            color.setAlphaF(self.opacity)
            painter.setCompositionMode(QPainter.CompositionMode_Screen if dark_pages
                                       else QPainter.CompositionMode_Multiply)
            for box in self.boxes:
                painter.fillRect(QRectF(page_rect.x() + box.x() * scale_x,
                                        page_rect.y() + box.y() * scale_y,
                                        box.width() * scale_x, box.height() * scale_y), color)
        elif self.tool in (ToolType.PEN, ToolType.HIGHLIGHTER) and len(self.points) > 1:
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


def save_pdf_copy(doc, path, **options):
    """Finish writing beside the destination before replacing it, even on another drive."""
    import pymupdf

    path = Path(path)
    with NamedTemporaryFile(dir=path.parent, suffix=".pdf", delete=False) as tmp:
        temp = Path(tmp.name)
    try:
        doc.save(temp, encryption=pymupdf.PDF_ENCRYPT_KEEP, **options)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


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
            if any(box.contains(pt) for box in stroke.boxes):
                self.remove_stroke(stroke)
                return True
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
                    if atype == pymupdf.PDF_ANNOT_HIGHLIGHT and a.info.get("subject") == "rt-PDF highlight":
                        vertices = a.vertices
                        boxes = []
                        for i in range(0, len(vertices), 4):
                            rect = pymupdf.Quad(vertices[i:i + 4]).rect * page.rotation_matrix
                            boxes.append(QRectF(rect.x0, rect.y0, rect.width, rect.height))
                        color = QColor.fromRgbF(*a.colors["stroke"])
                        self.pages_annotations.setdefault(page_idx, []).append(AnnotationStroke(
                            ToolType.HIGHLIGHTER, page_idx, boxes=boxes, opacity=opacity, color=color,
                        ))
                    elif atype == pymupdf.PDF_ANNOT_INK:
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

    def apply_to_document(self, doc, text_manager=None):
        import pymupdf
        changed_pages = {stroke.page_index for _, stroke in self.undo_stack}
        for index in changed_pages:
            page = doc[index]
            for annot in list(page.annots()):
                if annot.type[0] in (
                    pymupdf.PDF_ANNOT_INK,
                    pymupdf.PDF_ANNOT_SQUARE,
                ) or (annot.type[0] == pymupdf.PDF_ANNOT_HIGHLIGHT
                      and annot.info.get("subject") == "rt-PDF highlight"):
                    page.delete_annot(annot)

        if text_manager is not None and text_manager.has_pending_edits():
            text_manager.apply_to_pdf_doc(doc)

        for page_idx in changed_pages:
            page = doc[page_idx]
            for s in self.pages_annotations.get(page_idx, []):
                r, g, b = s.color.redF(), s.color.greenF(), s.color.blueF()
                if s.boxes:
                    quads = [(pymupdf.Rect(box.getCoords()) * page.derotation_matrix).quad
                             for box in s.boxes]
                    annot = page.add_highlight_annot(quads)
                    annot.set_info(subject="rt-PDF highlight")
                    annot.set_colors(stroke=(r, g, b))
                    annot.set_opacity(s.opacity)
                    annot.update()
                elif s.tool in (ToolType.PEN, ToolType.HIGHLIGHTER) and len(s.points) > 1:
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

    def save_to_pdf(self, input_path: str, output_path: str, text_manager=None) -> bool:
        try:
            import pymupdf

            with pymupdf.open(input_path) as doc:
                self.apply_to_document(doc, text_manager)
                save_pdf_copy(doc, output_path)
            return True
        except Exception as e:
            print(f"Error saving PDF: {e}")
            return False
