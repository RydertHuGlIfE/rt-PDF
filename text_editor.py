"""
text_editor.py - Sejda-style In-PDF Text Editing Engine & Inline Overlay
"""
import os
import hashlib
import re
import subprocess
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import pymupdf
from PySide6.QtCore import Qt, QPointF, QRectF, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetrics, QImage
from PySide6.QtWidgets import (
    QColorDialog, QFrame, QHBoxLayout, QLineEdit, QPushButton,
    QSpinBox, QWidget
)

pymupdf.TOOLS.set_small_glyph_heights(True)

# Cache: key -> (ttf_path_or_None, base14_code, qt_family_name)
_FONT_CACHE: Dict[str, Tuple[Optional[str], str, str]] = {}
_QT_LOADED_PATHS: Dict[str, str] = {}


def _clean_font_family(pdf_font_name: str) -> str:
    """Strips PDF subset prefix and style/encoding suffixes, inserting spaces in CamelCase."""
    name = pdf_font_name.split("+", 1)[-1]
    name = name.split(",")[0].strip()
    name = re.sub(
        r"[-_ ]?(Bold|Italic|Oblique|Regular|Roman|Medium|SemiBold|Demi|Light|Heavy|Black|MT|PS|Std|Pro|Condensed)+",
        "",
        name,
        flags=re.IGNORECASE,
    )
    # Split CamelCase: TimesNewRoman -> Times New Roman
    if " " not in name:
        name = re.sub(r"([a-z])([A-Z])", r"\1 \2", name)
    name = name.strip()
    aliases = {
        "Times New Roman": "Times New Roman",
        "Times": "Liberation Serif",
        "Helvetica": "Liberation Sans",
        "Arial": "Liberation Sans",
        "Courier": "Liberation Mono",
        "Courier New": "Liberation Mono",
        "Nimbus Sans": "Nimbus Sans",
        "Nimbus Roman": "Nimbus Roman",
        "Nimbus Mono": "Nimbus Mono PS",
    }
    return aliases.get(name, name)


def resolve_linux_font(pdf_font_name: str, flags: int) -> Tuple[Optional[str], str, str]:
    """
    Returns (system_ttf_path_or_None, base14_fallback, qt_family_name).
    Registers any matched TTF/OTF in QFontDatabase so live Qt preview matches PyMuPDF output.
    """
    low = pdf_font_name.lower()
    is_italic = bool(flags & 2) or any(w in low for w in ("italic", "oblique", "slant"))
    is_mono = bool(flags & 8) or any(w in low for w in ("mono", "courier", "consolas", "menlo", "code"))
    is_serif = bool(flags & 4) or any(w in low for w in ("times", "serif", "georgia", "garamond", "palatino", "cambria", "roman"))
    is_bold = bool(flags & 16) or any(w in low for w in ("bold", "heavy", "black", "semibold", "demi"))

    if is_mono:
        base14 = {
            (False, False): "cour", (True, False): "cobo",
            (False, True): "coit", (True, True): "cobi",
        }[(is_bold, is_italic)]
    elif is_serif:
        base14 = {
            (False, False): "tiro", (True, False): "tibo",
            (False, True): "tiit", (True, True): "tibi",
        }[(is_bold, is_italic)]
    else:
        base14 = {
            (False, False): "helv", (True, False): "hebo",
            (False, True): "heit", (True, True): "hebi",
        }[(is_bold, is_italic)]

    clean = _clean_font_family(pdf_font_name)
    cache_key = f"{clean}|{is_bold}|{is_italic}|{is_mono}|{is_serif}"
    if cache_key in _FONT_CACHE:
        return _FONT_CACHE[cache_key]

    fallback_family = "monospace" if is_mono else ("serif" if is_serif else "sans-serif")
    pattern = clean if clean and len(clean) > 2 else fallback_family
    pattern += f":weight={'bold' if is_bold else 'regular'}:slant={'italic' if is_italic else 'roman'}"

    ttf_path: Optional[str] = None
    qt_family: str = clean or fallback_family

    try:
        res = subprocess.run(
            ["fc-match", "-f", "%{file}\n%{family}", pattern],
            capture_output=True, text=True, timeout=0.4
        )
        lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
        if lines:
            candidate = lines[0]
            if os.path.isfile(candidate) and candidate.lower().endswith((".ttf", ".otf")):
                ttf_path = candidate
                if candidate in _QT_LOADED_PATHS:
                    qt_family = _QT_LOADED_PATHS[candidate]
                else:
                    fid = QFontDatabase.addApplicationFont(candidate)
                    fams = QFontDatabase.applicationFontFamilies(fid) if fid != -1 else []
                    if fams:
                        _QT_LOADED_PATHS[candidate] = fams[0]
                        qt_family = fams[0]
            if not ttf_path and len(lines) > 1:
                qt_family = lines[1].split(",")[0].strip()
    except Exception:
        pass

    _FONT_CACHE[cache_key] = (ttf_path, base14, qt_family)
    return _FONT_CACHE[cache_key]


def build_qt_font(pdf_font_name: str, flags: int, pixel_size: int) -> QFont:
    _, _, qt_family = resolve_linux_font(pdf_font_name, flags)
    low = pdf_font_name.lower()
    is_italic = bool(flags & 2) or any(w in low for w in ("italic", "oblique", "slant"))
    is_bold = bool(flags & 16) or any(w in low for w in ("bold", "heavy", "black", "semibold", "demi"))

    f = QFont(qt_family)
    f.setPixelSize(max(6, pixel_size))
    f.setBold(is_bold)
    f.setItalic(is_italic)
    return f


def _int_to_qcolor(rgb_int: int) -> QColor:
    return QColor((rgb_int >> 16) & 255, (rgb_int >> 8) & 255, rgb_int & 255)


class EmbeddedFace:
    def __init__(self, data):
        self.data = data
        self.key = hashlib.sha256(data).hexdigest()
        self.font = pymupdf.Font(fontbuffer=data)

    def covers(self, text):
        return all(self.font.has_glyph(ord(char)) for char in set(text))


_EMBEDDED_FAMILIES = {}


def _pdf_font_key(name):
    name = re.sub(r"^[A-Z]{6}\+", "", name).casefold()
    name = re.sub(r"[ _-](book|regular)$", "", name)
    return re.sub(r"[ _-]", "", name)


def build_edit_font(op, pixel_size, text=None):
    text = op.new_text if text is None else text
    face = op.matching_face(text)
    if face:
        if face.key not in _EMBEDDED_FAMILIES:
            fid = QFontDatabase.addApplicationFontFromData(face.data)
            families = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
            _EMBEDDED_FAMILIES[face.key] = families[0] if families else None
        family = _EMBEDDED_FAMILIES[face.key]
        if family:
            font = QFont(family)
            font.setPixelSize(max(6, pixel_size))
            font.setBold(bool(op.flags & 16))
            font.setItalic(bool(op.flags & 2))
            return font
    return build_qt_font(op.fallback_font_name(), op.flags, pixel_size)


@dataclass
class TextSpanInfo:
    span_id: str
    page_index: int
    bbox: QRectF
    origin: QPointF
    text: str
    font_name: str
    font_size: float
    flags: int
    color: QColor
    embedded_face: Optional[EmbeddedFace] = None


@dataclass
class TextEditOp:
    span_id: str
    page_index: int
    orig_bbox: QRectF
    hit_bbox: QRectF
    origin: QPointF
    orig_text: str
    new_text: str
    font_name: str
    font_size: float
    flags: int
    color: QColor
    bg_color: Optional[QColor] = None
    is_new: bool = False
    embedded_face: Optional[EmbeddedFace] = None
    original_flags: int = 0

    def fallback_font_name(self):
        if self.embedded_face:
            return re.sub(r"[ _-](Book|Regular)$", "", self.embedded_face.font.name)
        return self.font_name

    def matching_face(self, text):
        if (self.embedded_face and not ((self.flags ^ self.original_flags) & 18)
                and self.embedded_face.covers(text)):
            return self.embedded_face
        return None


class TextEditManager:
    def __init__(self):
        self.pdf_spans: Dict[int, List[TextSpanInfo]] = {}
        self.edits: Dict[int, Dict[str, TextEditOp]] = {}
        self.undo_stack: List[Tuple[int, str, Optional[TextEditOp], Optional[TextEditOp]]] = []
        self.redo_stack: List[Tuple[int, str, Optional[TextEditOp], Optional[TextEditOp]]] = []
        self._new_counter = 0

    def load_from_pdf(self, path: str):
        self.pdf_spans.clear()
        self.edits.clear()
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._new_counter = 0
        try:
            doc = pymupdf.open(path)
            face_cache = {}
            for p_idx in range(len(doc)):
                page = doc[p_idx]
                spans: List[TextSpanInfo] = []
                font_refs = {}
                for xref, _, _, name, *_ in page.get_fonts():
                    font_refs.setdefault(_pdf_font_key(name), set()).add(xref)
                d = page.get_text("dict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)
                for b_i, block in enumerate(d.get("blocks", [])):
                    if block.get("type") != 0:
                        continue
                    for l_i, line in enumerate(block.get("lines", [])):
                        for s_i, sp in enumerate(line.get("spans", [])):
                            txt = sp.get("text", "")
                            if not txt.strip():
                                continue
                            x0, y0, x1, y1 = sp["bbox"]
                            ox, oy = sp["origin"]
                            name = sp.get("font", "Helvetica")
                            refs = font_refs.get(_pdf_font_key(name), ())
                            face = self._embedded_face(doc, next(iter(refs)), face_cache) if len(refs) == 1 else None
                            spans.append(TextSpanInfo(
                                span_id=f"{p_idx}:{b_i}:{l_i}:{s_i}",
                                page_index=p_idx,
                                bbox=QRectF(x0, y0, max(2.0, x1 - x0), max(4.0, y1 - y0)),
                                origin=QPointF(ox, oy),
                                text=txt,
                                font_name=name,
                                embedded_face=face,
                                font_size=float(sp.get("size", 12.0)),
                                flags=int(sp.get("flags", 0)),
                                color=_int_to_qcolor(int(sp.get("color", 0))),
                            ))
                self.pdf_spans[p_idx] = spans
            doc.close()
        except Exception as e:
            print(f"Error indexing PDF text: {e}")

    @staticmethod
    def _embedded_face(doc, xref, cache):
        if xref not in cache:
            cache[xref] = None
            try:
                _, kind, _, data = doc.extract_font(xref)
                if data and kind in {"ttf", "otf", "cff"}:
                    cache[xref] = EmbeddedFace(data)
            except (ValueError, RuntimeError):
                pass
        return cache[xref]

    def next_new_id(self, page_index: int) -> str:
        self._new_counter += 1
        return f"new:{page_index}:{self._new_counter}"

    def find_span_at(self, page_index: int, pt: QPointF) -> Optional[Tuple[TextSpanInfo, Optional[TextEditOp]]]:
        page_edits = self.edits.get(page_index, {})
        for op in reversed(list(page_edits.values())):
            if op.new_text and op.hit_bbox.adjusted(-3, -3, 3, 3).contains(pt):
                info = TextSpanInfo(
                    span_id=op.span_id,
                    page_index=page_index,
                    bbox=op.hit_bbox,
                    origin=op.origin,
                    text=op.new_text,
                    font_name=op.font_name,
                    font_size=op.font_size,
                    flags=op.flags,
                    color=op.color,
                )
                return info, op

        for sp in self.pdf_spans.get(page_index, []):
            if sp.span_id in page_edits:
                continue
            if sp.bbox.adjusted(-2, -2, 2, 2).contains(pt):
                return sp, None
        return None

    def commit_edit(self, op: TextEditOp) -> bool:
        page_dict = self.edits.setdefault(op.page_index, {})
        prev = page_dict.get(op.span_id)
        if not op.is_new and prev is None and op.new_text == op.orig_text:
            return False
        if op.is_new and prev is None and not op.new_text.strip():
            return False
        page_dict[op.span_id] = op
        self.undo_stack.append((op.page_index, op.span_id, prev, op))
        self.redo_stack.clear()
        return True

    def undo(self):
        if not self.undo_stack:
            return
        p_idx, sid, prev, curr = self.undo_stack.pop()
        page_dict = self.edits.setdefault(p_idx, {})
        if prev is None:
            page_dict.pop(sid, None)
        else:
            page_dict[sid] = prev
        self.redo_stack.append((p_idx, sid, prev, curr))

    def redo(self):
        if not self.redo_stack:
            return
        p_idx, sid, prev, curr = self.redo_stack.pop()
        page_dict = self.edits.setdefault(p_idx, {})
        if curr is None:
            page_dict.pop(sid, None)
        else:
            page_dict[sid] = curr
        self.undo_stack.append((p_idx, sid, prev, curr))

    def has_pending_edits(self) -> bool:
        return any(bool(v) for v in self.edits.values())

    def apply_to_pdf_doc(self, doc: pymupdf.Document):
        for p_idx, page_edits in self.edits.items():
            if p_idx >= len(doc) or not page_edits:
                continue
            page = doc[p_idx]

            has_redact = False
            for op in page_edits.values():
                if not op.is_new:
                    r = op.orig_bbox
                    pad_y = min(1.0, r.height() * 0.08)
                    redact_rect = pymupdf.Rect(
                        r.x(), r.y() + pad_y,
                        r.x() + r.width(), r.y() + r.height() - pad_y,
                    )
                    page.add_redact_annot(redact_rect, fill=False)
                    has_redact = True

            if has_redact:
                page.apply_redactions(
                    images=pymupdf.PDF_REDACT_IMAGE_NONE,
                    graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                )

            installed_fonts: Dict[str, str] = {}
            used_names = {entry[4] for entry in page.get_fonts()}
            font_names = (f"rtF{i}" for i in range(len(used_names) + len(page_edits)))
            for op in page_edits.values():
                if not op.new_text:
                    continue
                face = op.matching_face(op.new_text)
                standard = op.font_name.casefold()
                if face:
                    if face.key not in installed_fonts:
                        sym = next(name for name in font_names if name not in used_names)
                        page.insert_font(fontname=sym, fontbuffer=face.data)
                        installed_fonts[face.key] = sym
                    font_ref = installed_fonts[face.key]
                elif not op.is_new and not ((op.original_flags ^ op.flags) & 18) and standard in pymupdf.Base14_fontdict:
                    font_ref = standard
                else:
                    ttf_path, font_ref, _ = resolve_linux_font(op.fallback_font_name(), op.flags)
                    if ttf_path:
                        if ttf_path not in installed_fonts:
                            sym = next(name for name in font_names if name not in used_names)
                            page.insert_font(fontname=sym, fontfile=ttf_path)
                            installed_fonts[ttf_path] = sym
                        font_ref = installed_fonts[ttf_path]

                c = (op.color.redF(), op.color.greenF(), op.color.blueF())
                page.insert_text(
                    pymupdf.Point(op.origin.x(), op.origin.y()),
                    op.new_text,
                    fontname=font_ref,
                    fontsize=op.font_size,
                    color=c,
                )


def sample_background_color(page_img: Optional[QImage], page_pt_size, pdf_rect: QRectF) -> QColor:
    """
    Samples multiple points around the span, compositing QPdfDocument's transparent
    background onto white paper so unrendered pixels never read as solid black.
    """
    if page_img is None or page_img.isNull() or page_pt_size.width() <= 0 or page_pt_size.height() <= 0:
        return QColor("white")

    sx = page_img.width() / page_pt_size.width()
    sy = page_img.height() / page_pt_size.height()

    pts = [
        (pdf_rect.x() - 2, pdf_rect.center().y()),
        (pdf_rect.right() + 2, pdf_rect.center().y()),
        (pdf_rect.center().x(), pdf_rect.y() - 2),
        (pdf_rect.center().x(), pdf_rect.bottom() + 2),
        (pdf_rect.x() + 1, pdf_rect.y() + 1),
    ]
    candidates = []
    for px, py in pts:
        ix = max(0, min(page_img.width() - 1, int(px * sx)))
        iy = max(0, min(page_img.height() - 1, int(py * sy)))
        c = page_img.pixelColor(ix, iy)
        a = c.alphaF()
        r = round(c.red() * a + 255.0 * (1.0 - a))
        g = round(c.green() * a + 255.0 * (1.0 - a))
        b = round(c.blue() * a + 255.0 * (1.0 - a))
        luma = 0.299 * r + 0.587 * g + 0.114 * b
        candidates.append((luma, QColor(r, g, b)))

    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


class InlineTextEditor(QWidget):
    """
    Sejda-style inline editor + floating mini formatting bar over the PDF viewport.
    """
    committed = Signal(object)
    cancelled = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.op: Optional[TextEditOp] = None
        self._scale = 1.0
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self.bar = QFrame(self)
        self.bar.setFixedHeight(34)
        self.bar.setStyleSheet("""
            QFrame {
                background-color: #18181b;
                border: 1px solid #3f3f46;
                border-radius: 8px;
            }
            QPushButton {
                background: transparent;
                color: #e4e4e7;
                font-size: 12px;
                font-weight: 700;
                border-radius: 5px;
                padding: 2px 8px;
            }
            QPushButton:hover { background-color: #27272a; }
            QPushButton:checked { background-color: #3b82f6; color: #ffffff; }
            QSpinBox {
                background: #27272a;
                color: #ffffff;
                border: 1px solid #3f3f46;
                border-radius: 5px;
                padding: 1px 4px;
                font-size: 11px;
            }
        """)
        bl = QHBoxLayout(self.bar)
        bl.setContentsMargins(6, 3, 6, 3)
        bl.setSpacing(4)

        self.spin_size = QSpinBox(self.bar)
        self.spin_size.setRange(6, 120)
        self.spin_size.setSuffix("pt")
        self.spin_size.valueChanged.connect(self._on_style_changed)
        bl.addWidget(self.spin_size)

        self.btn_bold = QPushButton("B", self.bar)
        self.btn_bold.setCheckable(True)
        self.btn_bold.setFixedWidth(26)
        self.btn_bold.clicked.connect(self._on_style_toggle)
        bl.addWidget(self.btn_bold)

        self.btn_italic = QPushButton("I", self.bar)
        self.btn_italic.setCheckable(True)
        self.btn_italic.setFixedWidth(26)
        self.btn_italic.clicked.connect(self._on_style_toggle)
        bl.addWidget(self.btn_italic)

        self.btn_color = QPushButton("", self.bar)
        self.btn_color.setFixedSize(22, 22)
        self.btn_color.clicked.connect(self._pick_color)
        bl.addWidget(self.btn_color)

        self.btn_delete = QPushButton("Del", self.bar)
        self.btn_delete.setStyleSheet("QPushButton { color: #f87171; } QPushButton:hover { background: #451a1a; }")
        self.btn_delete.clicked.connect(self._delete_span)
        bl.addWidget(self.btn_delete)

        self.btn_done = QPushButton("✓", self.bar)
        self.btn_done.setStyleSheet("QPushButton { color: #4ade80; } QPushButton:hover { background: #14532d; }")
        self.btn_done.clicked.connect(self.commit)
        bl.addWidget(self.btn_done)

        self.edit = QLineEdit(self)
        self.edit.returnPressed.connect(self.commit)
        self.edit.textChanged.connect(self._auto_grow)
        self.hide()

    def start_edit(self, op: TextEditOp, screen_rect: QRectF, scale: float):
        self.op = op
        self._scale = max(0.1, scale)

        self.spin_size.blockSignals(True)
        self.spin_size.setValue(max(6, round(op.font_size)))
        self.spin_size.blockSignals(False)

        low = op.font_name.lower()
        self.btn_bold.setChecked(bool(op.flags & 16) or any(w in low for w in ("bold", "heavy", "black")))
        self.btn_italic.setChecked(bool(op.flags & 2) or any(w in low for w in ("italic", "oblique")))
        self._update_color_btn()

        self.edit.setText(op.new_text)
        self._apply_editor_font()

        bar_h = 38
        bar_w = 276
        fm = QFontMetrics(self.edit.font())
        ed_h = max(24, int(screen_rect.height()) + 8, fm.height() + 8)
        ed_w = max(140, int(screen_rect.width()) + 36, fm.horizontalAdvance(op.new_text) + 32)
        total_w = max(ed_w, bar_w)

        vp_w = self.parentWidget().width() if self.parentWidget() else 1000
        x = max(4, min(int(screen_rect.x()) - 4, max(4, vp_w - total_w - 8)))

        if screen_rect.y() - bar_h - 4 >= 4:
            y = int(screen_rect.y()) - bar_h - 4
            self.bar.setGeometry(0, 0, bar_w, 34)
            self.edit.setGeometry(0, bar_h, ed_w, ed_h)
        else:
            y = max(4, int(screen_rect.y()) - 2)
            self.edit.setGeometry(0, 0, ed_w, ed_h)
            self.bar.setGeometry(0, ed_h + 4, bar_w, 34)

        self.setGeometry(x, y, total_w, bar_h + ed_h + 8)
        self.show()
        self.raise_()
        self.edit.setFocus()
        self.edit.selectAll()

    def _apply_editor_font(self):
        if not self.op:
            return
        px_size = max(9, round(self.op.font_size * self._scale))
        f = build_edit_font(self.op, px_size, self.edit.text())
        f.setBold(self.btn_bold.isChecked())
        f.setItalic(self.btn_italic.isChecked())
        self.edit.setFont(f)

        bg = self.op.bg_color or QColor("white")
        fg = self.op.color
        self.edit.setStyleSheet(f"""
            QLineEdit {{
                background-color: {bg.name()};
                color: {fg.name()};
                selection-background-color: #3b82f6;
                selection-color: #ffffff;
                border: 1.5px solid #3b82f6;
                border-radius: 4px;
                padding: 0px 4px;
            }}
        """)

    def _auto_grow(self, text: str):
        if self.op and self.op.embedded_face:
            self._apply_editor_font()
        fm = QFontMetrics(self.edit.font())
        needed = max(140, fm.horizontalAdvance(text) + 32)
        self.edit.setFixedWidth(needed)
        if needed > self.width():
            self.setFixedWidth(needed)

    def _on_style_toggle(self):
        self._on_style_changed()
        self.edit.setFocus()

    def _on_style_changed(self):
        if not self.op:
            return
        self.op.font_size = float(self.spin_size.value())
        if self.btn_bold.isChecked():
            self.op.flags |= 16
        else:
            self.op.flags &= ~16
        if self.btn_italic.isChecked():
            self.op.flags |= 2
        else:
            self.op.flags &= ~2
        self._apply_editor_font()
        fm = QFontMetrics(self.edit.font())
        self.edit.setFixedHeight(max(24, fm.height() + 8))
        self.setFixedHeight(38 + self.edit.height() + 8)
        self._auto_grow(self.edit.text())

    def _update_color_btn(self):
        c = self.op.color.name() if self.op else "#000000"
        self.btn_color.setStyleSheet(
            f"QPushButton {{ background-color: {c}; border: 1.5px solid #ffffff; border-radius: 11px; }}"
        )

    def _pick_color(self):
        if not self.op:
            return
        c = QColorDialog.getColor(self.op.color, self, "Text Color")
        if c.isValid():
            self.op.color = c
            self._update_color_btn()
            self._apply_editor_font()
        self.edit.setFocus()

    def _delete_span(self):
        if not self.op:
            return
        self.op.new_text = ""
        op = self.op
        self.op = None
        self.hide()
        self.committed.emit(op)

    def commit(self):
        if not self.op:
            return
        self.op.new_text = self.edit.text()
        fm = QFontMetrics(self.edit.font())
        pt_w = max(self.op.orig_bbox.width(), fm.horizontalAdvance(self.op.new_text) / self._scale)
        pt_h = max(self.op.orig_bbox.height(), self.op.font_size * 1.2)
        self.op.hit_bbox = QRectF(
            self.op.origin.x(),
            self.op.origin.y() - self.op.font_size * 0.9,
            pt_w,
            pt_h,
        )
        op = self.op
        self.op = None
        self.hide()
        self.committed.emit(op)

    def cancel(self):
        if self.op is not None:
            self.op = None
            self.hide()
            self.cancelled.emit()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.cancel()
            event.accept()
        else:
            super().keyPressEvent(event)