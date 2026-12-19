"""Use the same PDF clips and sheet geometry for preview and printer output."""
from bisect import bisect_left
from dataclasses import dataclass
from math import ceil, sqrt

import pymupdf
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QPageLayout, QPainter


@dataclass
class View:
    bounds: QRectF
    # Page number, clip in rotated PDF points, position in the viewport.
    parts: list[tuple[int, pymupdf.Rect, QRectF]]


def capture_view(viewer, doc):
    """Freeze the active pane's visible pages, without screen overlays or zoom loss."""
    viewport = viewer.viewport().rect()
    start = bisect_left(viewer._row_bottoms, viewer.verticalScrollBar().value()) * viewer.columns
    bounds = QRectF()
    parts = []
    for index in range(start, len(doc)):
        page = viewer._screen_rect(index)
        if page.top() > viewport.bottom():
            break
        visible = QRectF(page.intersected(viewport))
        if visible.isEmpty():
            continue
        # Use the rendered page rectangle, not the unrotated PDF media box.
        rect = doc[index].rect
        sx, sy = rect.width / page.width(), rect.height / page.height()
        clip = pymupdf.Rect((visible.left() - page.x()) * sx, (visible.top() - page.y()) * sy,
                            (visible.right() - page.x()) * sx, (visible.bottom() - page.y()) * sy)
        bounds = bounds.united(visible)
        parts.append((index, clip, visible))
    return View(bounds, parts)


def _fit(width, height, area):
    scale = min(area.width() / width, area.height() / height)
    result = QRectF(0, 0, width * scale, height * scale)
    result.moveCenter(area.center())
    return result


def _draw_page(painter, page, target, dpi, gray, clip=None):
    # Cap each raster even with high-resolution drivers and very large sheets.
    rect = page.rect if clip is None else clip
    scale = min(target.width() / rect.width * min(1, 300 / dpi),
                sqrt(9_000_000 / rect.get_area()))
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=clip, annots=True,
                          colorspace=pymupdf.csGRAY if gray else pymupdf.csRGB, alpha=False)
    fmt = QImage.Format_Grayscale8 if gray else QImage.Format_RGB888
    image = QImage(pix.samples_mv, pix.width, pix.height, pix.stride, fmt)
    if image.isNull():
        raise RuntimeError(f"Could not render page {page.number + 1}.")
    painter.setRenderHint(QPainter.LosslessImageRendering, not page.get_images())
    painter.drawImage(target, image)


@dataclass
class PrintPlan:
    pages: list[int] | range
    view: View | None = None
    per_sheet: int = 1
    down_first: bool = False
    gray: bool = False

    @property
    def sheets(self):
        return ceil(len(self.pages) / self.per_sheet)

    def draw_sheet(self, painter, doc, sheet, area, dpi):
        columns, rows = {1: (1, 1), 2: (1, 2), 4: (2, 2), 6: (2, 3),
                         9: (3, 3), 16: (4, 4)}[self.per_sheet]
        if area.width() > area.height():
            columns, rows = rows, columns
        width, height = area.width() / columns, area.height() / rows
        start = sheet * self.per_sheet
        for slot, index in enumerate(self.pages[start:start + self.per_sheet]):
            if self.down_first:
                col, row = divmod(slot, rows)
            else:
                row, col = divmod(slot, columns)
            cell = QRectF(area.x() + col * width, area.y() + row * height, width, height)
            if self.view is None:
                page = doc[index]
                target = _fit(page.rect.width, page.rect.height, cell)
                _draw_page(painter, page, target, dpi, self.gray)
            else:
                bounds = self.view.bounds
                target = _fit(bounds.width(), bounds.height(), cell)
                scale = target.width() / bounds.width()
                for number, clip, pos in self.view.parts:
                    point = target.topLeft() + (pos.topLeft() - bounds.topLeft()) * scale
                    part = QRectF(point, pos.size() * scale)
                    _draw_page(painter, doc[number], part, dpi, self.gray, clip)

    def preview(self, doc, sheet, layout, size):
        paper = layout.fullRect(QPageLayout.Point)
        paint = layout.paintRect(QPageLayout.Point)
        scale = min(size.width() / paper.width(), size.height() / paper.height())
        image = QImage((paper.size() * scale).toSize(), QImage.Format_RGB32)
        image.fill(Qt.white)
        with QPainter(image) as painter:
            area = QRectF(paint.topLeft() * scale, paint.size() * scale)
            self.draw_sheet(painter, doc, sheet, area, 72 * scale)
        return image
