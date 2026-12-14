"""
text_editor.py - Sejda-style In-PDF Text Editing Engine & Inline Overlay
"""
from array import array
from collections import OrderedDict
import glob
import hashlib
import os
import re
import subprocess
from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import Qt, QEvent, QPointF, QRectF, QSize, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetrics, QImage, QRegion, QShortcut
from PySide6.QtWidgets import (
    QBoxLayout, QColorDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QSlider, QDoubleSpinBox, QVBoxLayout, QWidget,
)

from ui_icons import icon


# Cache: key -> (ttf_path_or_None, base14_code, qt_family_name)
_FONT_CACHE: Dict[str, Tuple[Optional[str], str, str]] = {}
_LOCAL_FONTS_LOADED = False
_LOCAL_FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")


def _load_local_fonts():
    """Loads all .ttf/.otf fonts from <project>/fonts/ if that folder exists."""
    global _LOCAL_FONTS_LOADED
    if _LOCAL_FONTS_LOADED:
        return
    _LOCAL_FONTS_LOADED = True
    if not os.path.isdir(_LOCAL_FONT_DIR):
        return
    for ext in ("*.ttf", "*.otf", "*.TTF", "*.OTF"):
        for path in sorted(glob.glob(os.path.join(_LOCAL_FONT_DIR, ext))):
            QFontDatabase.addApplicationFont(path)


def _clean_font_family(pdf_font_name: str) -> str:
    """Strips PDF subset prefix and style suffixes without corrupting 'TimesNewRoman'."""
    name = pdf_font_name.split("+", 1)[-1]
    name = name.split(",")[0].strip()

    name = re.sub(
        r"(?:PS)?[-_]?(?:Bold|Italic|Oblique|Regular|Medium|SemiBold|DemiBold|Demi|ExtraBold|Light|Heavy|Condensed)*(?:MT|PS|Std|Pro)?$",
        lambda m: re.sub(r"(PS|MT|Std|Pro)$", "", m.group(0)),
        name,
    )
    name = re.sub(r"[-_ ](Roman|Book|Black)\b", "", name, flags=re.IGNORECASE)
    name = re.sub(
        r"[-_ ]?(Bold|Italic|Oblique|Regular|Medium|SemiBold|DemiBold|Demi|ExtraBold|Light|Heavy|Condensed)+",
        "",
        name,
        flags=re.IGNORECASE,
    )
    name = re.sub(r"(PS|MT)$", "", name).strip(" -_")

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
        "Calibri": "Carlito",
        "Cambria": "Caladea",
        "Nimbus Sans": "Nimbus Sans",
        "Nimbus Roman": "Nimbus Roman",
        "Nimbus Mono": "Nimbus Mono PS",
    }
    return aliases.get(name, name)


def _is_variable_font_file(path: str) -> bool:
    base = os.path.basename(path).lower()
    return "[" in base or "variable" in base or "-vf." in base


def _find_local_font_file(clean_family: str, is_bold: bool, is_italic: bool) -> Optional[str]:
    if not os.path.isdir(_LOCAL_FONT_DIR):
        return None
    target = re.sub(r"[^a-z0-9]", "", clean_family.lower())
    best: Optional[Tuple[int, str]] = None
    for path in glob.glob(os.path.join(_LOCAL_FONT_DIR, "*")):
        if not path.lower().endswith((".ttf", ".otf")):
            continue
        bn = os.path.basename(path).lower()
        bn_norm = re.sub(r"[^a-z0-9]", "", bn)
        if target and target not in bn_norm:
            continue
        has_b = any(w in bn for w in ("bold", "bd", "heavy"))
        has_i = any(w in bn for w in ("italic", "oblique", "it", "bi"))
        score = (2 if has_b == is_bold else 0) + (2 if has_i == is_italic else 0)
        if best is None or score > best[0]:
            best = (score, path)
    return best[1] if best else None


def _pick_installed_qt_family(clean: str, candidates: List[str]) -> str:
    installed = set(QFontDatabase.families())
    for fam in ([clean] + candidates if clean else candidates):
        if fam in installed and len(QFontDatabase.styles(fam)) >= 2:
            return fam
    for fam in ([clean] + candidates if clean else candidates):
        if fam in installed:
            return fam
    return ""


def resolve_linux_font(pdf_font_name: str, flags: int) -> Tuple[Optional[str], str, str]:
    """
    Returns (system_ttf_path_or_None, base14_fallback, qt_family_name).
    Honors `flags` strictly for bold/italic and never pollutes QFontDatabase with
    single-weight subset fonts.
    """
    _load_local_fonts()

    low = pdf_font_name.lower()
    is_italic = bool(flags & 2)
    is_bold = bool(flags & 16)
    is_mono = bool(flags & 8) or any(w in low for w in ("mono", "courier", "consolas", "menlo", "code"))
    is_serif = bool(flags & 4) or any(w in low for w in ("times", "serif", "georgia", "garamond", "palatino", "cambria", "caladea"))

    if is_mono:
        base14 = {
            (False, False): "cour", (True, False): "cobo",
            (False, True): "coit", (True, True): "cobi",
        }[(is_bold, is_italic)]
        qt_candidates = ["Liberation Mono", "Courier New", "DejaVu Sans Mono", "Noto Sans Mono", "Nimbus Mono PS"]
        fallback_chain = ",".join(qt_candidates) + ",monospace"
    elif is_serif:
        base14 = {
            (False, False): "tiro", (True, False): "tibo",
            (False, True): "tiit", (True, True): "tibi",
        }[(is_bold, is_italic)]
        qt_candidates = ["Times New Roman", "Liberation Serif", "Caladea", "Noto Serif", "DejaVu Serif", "Nimbus Roman"]
        fallback_chain = ",".join(qt_candidates) + ",serif"
    else:
        base14 = {
            (False, False): "helv", (True, False): "hebo",
            (False, True): "heit", (True, True): "hebi",
        }[(is_bold, is_italic)]
        qt_candidates = ["Arial", "Liberation Sans", "Carlito", "Noto Sans", "DejaVu Sans", "Nimbus Sans"]
        fallback_chain = ",".join(qt_candidates) + ",sans-serif"

    clean = _clean_font_family(pdf_font_name)
    cache_key = f"{clean}|{is_bold}|{is_italic}|{is_mono}|{is_serif}"
    if cache_key in _FONT_CACHE:
        return _FONT_CACHE[cache_key]

    ttf_path = _find_local_font_file(clean, is_bold, is_italic)
    qt_family = _pick_installed_qt_family(clean, qt_candidates)

    if not ttf_path:
        query_family = f"{clean},{fallback_chain}" if clean and len(clean) > 2 else fallback_chain
        pattern = f"{query_family}:weight={'bold' if is_bold else 'regular'}:slant={'italic' if is_italic else 'roman'}"
        try:
            res = subprocess.run(
                ["fc-match", "-f", "%{file}\n%{family}", pattern],
                capture_output=True, text=True, timeout=0.4
            )
            lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip()]
            if lines:
                candidate = lines[0]
                if (
                    os.path.isfile(candidate)
                    and candidate.lower().endswith((".ttf", ".otf"))
                    and not _is_variable_font_file(candidate)
                ):
                    ttf_path = candidate
                if len(lines) > 1 and not qt_family:
                    qt_family = lines[1].split(",")[0].strip()
        except Exception:
            pass

    if not qt_family:
        qt_family = qt_candidates[0]

    _FONT_CACHE[cache_key] = (ttf_path, base14, qt_family)
    return _FONT_CACHE[cache_key]


def build_qt_font(
    pdf_font_name: str,
    flags: int,
    pixel_size: int,
    bold_weight: Optional[int] = None,
) -> QFont:
    _, _, qt_family = resolve_linux_font(pdf_font_name, flags)
    f = QFont(qt_family)
    f.setPixelSize(max(6, pixel_size))
    f.setItalic(bool(flags & 2))
    if flags & 16:
        w = bold_weight if (bold_weight and bold_weight > 400) else 700
        f.setWeight(QFont.Weight(w))
    else:
        f.setWeight(QFont.Weight.Normal)
    return f


def _int_to_qcolor(rgb_int: int) -> QColor:
    return QColor((rgb_int >> 16) & 255, (rgb_int >> 8) & 255, rgb_int & 255)


class EmbeddedFace:
    def __init__(self, data: bytes):
        import pymupdf

        self.data = data
        self.key = hashlib.sha256(data).hexdigest()
        self.font = pymupdf.Font(fontbuffer=data)

    def covers(self, text: str) -> bool:
        return all(self.font.has_glyph(ord(char)) for char in set(text))


def _pdf_font_key(name: str) -> str:
    name = re.sub(r"^[A-Z]{6}\+", "", name).casefold()
    name = re.sub(r"[ _-](book|regular)$", "", name)
    return re.sub(r"[ _-]", "", name)


def build_edit_font(op, pixel_size: int, text: Optional[str] = None) -> QFont:
    # Always render Qt preview with clean multi-weight system/local families so
    # single-weight embedded PDF fonts never poison Regular vs Bold across spans.
    return build_qt_font(op.fallback_font_name(), op.flags, pixel_size, op.bold_weight)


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
    edges: Optional[array] = None
    vertical: bool = False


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
    original_flags: Optional[int] = None
    bold_weight: int = 400  # Qt 6 scale: 400=Normal, 700=Bold, 900=Black

    def __post_init__(self):
        if self.original_flags is None:
            self.original_flags = self.flags
        if (self.flags & 16) and self.bold_weight <= 400:
            self.bold_weight = 700

    def fallback_font_name(self) -> str:
        if self.embedded_face:
            return re.sub(r"[ _-](Book|Regular)$", "", self.embedded_face.font.name)
        return self.font_name

    def matching_face(self, text: str) -> Optional[EmbeddedFace]:
        if (
            self.embedded_face
            and not ((self.flags ^ (self.original_flags or 0)) & 18)
            and self.embedded_face.covers(text)
        ):
            return self.embedded_face
        return None


class TextEditManager:
    def __init__(self):
        self.rotations = {}
        self.pdf_spans = OrderedDict()
        self._source = None
        self._faces = OrderedDict()
        self.edits: Dict[int, Dict[str, TextEditOp]] = {}
        self.undo_stack: List[Tuple[int, str, Optional[TextEditOp], Optional[TextEditOp]]] = []
        self.redo_stack: List[Tuple[int, str, Optional[TextEditOp], Optional[TextEditOp]]] = []
        self._new_counter = 0

    def close(self):
        if self._source is not None:
            self._source.close()
            self._source = None
        self._faces.clear()
        self.pdf_spans.clear()
        self.rotations.clear()

    def load_from_pdf(self, path: str):
        import pymupdf

        self.close()
        self.edits.clear()
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._new_counter = 0
        try:
            pymupdf.TOOLS.set_small_glyph_heights(True)
            self._source = pymupdf.open(path)
        except (OSError, RuntimeError, ValueError) as error:
            print(f"Error opening text layer: {error}")

    def spans(self, page):
        """Index only requested pages. Keep search and long reading sessions bounded."""
        if page not in self.pdf_spans:
            if len(self.pdf_spans) >= 32:
                old, _ = self.pdf_spans.popitem(last=False)
                self.rotations.pop(old, None)
            try:
                self.pdf_spans[page] = self._index_page(self._source, page) if self._source else []
            except (RuntimeError, ValueError, IndexError, KeyError) as error:
                print(f"Error indexing page {page + 1}: {error}")
                self.pdf_spans[page] = []
        self.pdf_spans.move_to_end(page)
        return self.pdf_spans[page]

    def _index_page(self, doc, p_idx):
        import pymupdf

        page = doc[p_idx]
        spans: List[TextSpanInfo] = []
        font_refs = {}
        for xref, _, _, name, *_ in page.get_fonts():
            font_refs.setdefault(_pdf_font_key(name), set()).add(xref)
        self.rotations[p_idx] = page.rotation_matrix
        d = page.get_text("rawdict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)
        for b_i, block in enumerate(d.get("blocks", [])):
            if block.get("type") != 0:
                continue
            for l_i, line in enumerate(block.get("lines", [])):
                for s_i, sp in enumerate(line.get("spans", [])):
                    chars = sp["chars"]
                    txt = "".join(ch["c"] for ch in chars)
                    if not txt.strip():
                        continue
                    dx, dy = line["dir"]
                    vertical = abs(dy) > abs(dx)
                    axis = int(vertical)
                    edge = axis + (2 if (dy if vertical else dx) < 0 else 0)
                    edges = array("f", (ch["bbox"][edge] for ch in chars))
                    edges.append(chars[-1]["bbox"][edge ^ 2])
                    x0, y0, x1, y1 = sp["bbox"]
                    ox, oy = sp["origin"]
                    name = sp.get("font", "Helvetica")
                    low_name = name.lower()
                    sp_flags = int(sp.get("flags", 0))
                    if re.search(r"(?:^|[-_ ,])(bold|heavy|black|semibold|demi|bd)\b|bold", low_name):
                        sp_flags |= 16
                    if re.search(r"(?:^|[-_ ,])(italic|oblique|slant)\b|italic|oblique", low_name):
                        sp_flags |= 2
                    if any(w in low_name for w in ("times", "serif", "georgia", "garamond", "palatino", "cambria", "caladea")):
                        sp_flags |= 4
                    refs = font_refs.get(_pdf_font_key(name), ())
                    face = self._embedded_face(doc, next(iter(refs)), self._faces) if len(refs) == 1 else None
                    spans.append(TextSpanInfo(
                        span_id=f"{p_idx}:{b_i}:{l_i}:{s_i}",
                        page_index=p_idx,
                        bbox=QRectF(x0, y0, max(2.0, x1 - x0), max(4.0, y1 - y0)),
                        origin=QPointF(ox, oy),
                        text=txt,
                        font_name=name,
                        font_size=float(sp.get("size", 12.0)),
                        flags=sp_flags,
                        color=_int_to_qcolor(int(sp.get("color", 0))),
                        embedded_face=face, edges=edges, vertical=vertical,
                    ))
        return spans

    @staticmethod
    def _embedded_face(doc, xref, cache):
        if xref not in cache:
            if len(cache) >= 64:
                cache.popitem(last=False)
            cache[xref] = None
            try:
                _, kind, _, data = doc.extract_font(xref)
                if data and kind in {"ttf", "otf", "cff", "cid"}:
                    cache[xref] = EmbeddedFace(data)
            except (ValueError, RuntimeError):
                pass
        cache.move_to_end(xref)
        return cache[xref]

    def next_new_id(self, page_index: int) -> str:
        self._new_counter += 1
        return f"new:{page_index}:{self._new_counter}"

    def find_span_at(self, page_index: int, pt: QPointF) -> Optional[Tuple[TextSpanInfo, Optional[TextEditOp]]]:
        page_edits = self.edits.get(page_index, {})
        for op in reversed(list(page_edits.values())):
            if op.new_text and op.hit_bbox.adjusted(-1, -1, 1, 1).contains(pt):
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
                    embedded_face=op.embedded_face,
                )
                return info, op

        spans = [sp for sp in self.spans(page_index) if sp.span_id not in page_edits]

        # 1. Exact bounding box hit first so tightly spaced lines never steal clicks
        exact = [sp for sp in spans if sp.bbox.contains(pt)]
        if exact:
            exact.sort(key=lambda sp: abs(sp.bbox.center().y() - pt.y()))
            return exact[0], None

        # 2. Small padding fallback, picking closest vertical center
        near = [sp for sp in spans if sp.bbox.adjusted(-2, -1.5, 2, 1.5).contains(pt)]
        if near:
            near.sort(key=lambda sp: abs(sp.bbox.center().y() - pt.y()))
            return near[0], None

        return None

    def commit_edit(self, op: TextEditOp) -> bool:
        page_dict = self.edits.setdefault(op.page_index, {})
        prev = page_dict.get(op.span_id)
        # A change can affect formatting alone, including on a previously edited span.
        if prev is not None:
            if (prev.new_text, prev.flags, prev.font_size, prev.color, prev.bold_weight) == (
                    op.new_text, op.flags, op.font_size, op.color, op.bold_weight):
                return False
        elif not op.is_new:
            original = next((sp for sp in self.spans(op.page_index)
                             if sp.span_id == op.span_id), None)
            if (original and op.new_text == original.text and op.flags == original.flags
                    and op.font_size == original.font_size and op.color == original.color
                    and op.bold_weight == (700 if original.flags & 16 else 400)):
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

    def apply_to_pdf_doc(self, doc):
        import pymupdf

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
            font_names = (f"rtF{i}" for i in range(len(used_names) + len(page_edits) + 10))
            for op in page_edits.values():
                if not op.new_text:
                    continue
                face = op.matching_face(op.new_text)
                standard = op.font_name.casefold()
                if face:
                    if face.key not in installed_fonts:
                        sym = next(name for name in font_names if name not in used_names)
                        used_names.add(sym)
                        page.insert_font(fontname=sym, fontbuffer=face.data)
                        installed_fonts[face.key] = sym
                    font_ref = installed_fonts[face.key]
                elif (
                    not op.is_new
                    and not (((op.original_flags or 0) ^ op.flags) & 18)
                    and standard in pymupdf.Base14_fontdict
                ):
                    font_ref = standard
                else:
                    ttf_path, base14, _ = resolve_linux_font(op.fallback_font_name(), op.flags)
                    if ttf_path:
                        if ttf_path not in installed_fonts:
                            sym = next(name for name in font_names if name not in used_names)
                            used_names.add(sym)
                            page.insert_font(fontname=sym, fontfile=ttf_path)
                            installed_fonts[ttf_path] = sym
                        font_ref = installed_fonts[ttf_path]
                    else:
                        font_ref = base14

                c = (op.color.redF(), op.color.greenF(), op.color.blueF())
                page.insert_text(
                    pymupdf.Point(op.origin.x(), op.origin.y()),
                    op.new_text,
                    fontname=font_ref,
                    fontsize=op.font_size,
                    color=c,
                )


def sample_background_color(page_img: Optional[QImage], page_pt_size, pdf_rect: QRectF) -> QColor:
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
    draftChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.op: Optional[TextEditOp] = None
        self._scale = 1.0
        self._anchor_rect = QRectF()
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self.bar = QFrame(self)
        self.bar.setObjectName("FormatBar")
        self.bar.setStyleSheet("""
            QFrame#FormatBar {
                background: #191d26;
                border: 1px solid #394354;
                border-radius: 10px;
            }
            QFrame#SizeGroup {
                background: #282f3c;
                border: 1px solid #414d61;
                border-radius: 6px;
            }
            QPushButton {
                background: transparent;
                color: #eaf0fa;
                font-size: 15px;
                font-weight: 700;
                padding: 0;
                border: 1px solid transparent;
                border-radius: 5px;
            }
            QPushButton:hover { background: #354053; }
            QPushButton:pressed { background: #465674; }
            QPushButton:checked { background: #294f86; border-color: #487bc3; color: white; }
            QPushButton#Delete:hover { background: #522c38; }
            QPushButton#Done { background: #2866d5; color: white; font-size: 13px; font-weight: 600; }
            QPushButton#Done:hover { background: #377be9; }
            QPushButton:focus { border-color: #97c4ff; }
            QDoubleSpinBox {
                background: #151a23;
                color: #f1f5fc;
                border: 1px solid transparent;
                font-size: 13px;
                padding: 0;
                selection-background-color: #356ab8;
            }
            QDoubleSpinBox:focus { border-color: #75abff; }
            QFrame#Rule { background: #414b5f; }
            QSlider { background: transparent; }
            QSlider::groove:horizontal { background: #414b5f; height: 4px; border-radius: 2px; }
            QSlider::sub-page:horizontal { background: #649fff; border-radius: 2px; }
            QSlider::handle:horizontal {
                background: #e6f1ff;
                width: 12px;
                margin: -4px 0;
                border-radius: 6px;
            }
            QLabel { color: #b9c7dc; font-size: 12px; background: transparent; }
        """)
        layout = QVBoxLayout(self.bar)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(5)
        self.controls = QBoxLayout(QBoxLayout.LeftToRight)
        self.controls.setSpacing(7)
        layout.addLayout(self.controls)

        size_group = QFrame()
        size_group.setObjectName("SizeGroup")
        sizes = QHBoxLayout(size_group)
        sizes.setContentsMargins(0, 0, 0, 0)
        sizes.setSpacing(0)
        self.controls.addWidget(size_group)
        self.spin_size = QDoubleSpinBox()
        self.spin_size.setDecimals(1)
        self.spin_size.setRange(6, 120)
        self.spin_size.setSingleStep(0.5)
        self.spin_size.setButtonSymbols(QDoubleSpinBox.NoButtons)
        self.spin_size.setSuffix(" pt")
        self.spin_size.setAlignment(Qt.AlignCenter)
        self.spin_size.setFixedSize(70, 30)
        self.spin_size.setAccessibleName("Font size in points")
        self.spin_size.setToolTip("Font size in points")
        self.spin_size.valueChanged.connect(self._on_size_changed)
        self.btn_size_down = self._button("Decrease font size by 0.5 pt (Shift + -)", lambda: self._step_size(-1),
                                          symbol="chevron_down")
        self.btn_size_up = self._button("Increase font size by 0.5 pt (Shift + +)", lambda: self._step_size(1),
                                        symbol="chevron_up")
        for btn in (self.btn_size_down, self.btn_size_up):
            btn.setAutoRepeat(True)
            btn.setAutoRepeatInterval(100)
        sizes.addWidget(self.btn_size_down)
        sizes.addWidget(self.spin_size, 1)
        sizes.addWidget(self.btn_size_up)

        self.action_layout = actions = QHBoxLayout()
        actions.setSpacing(3)
        self.controls.addLayout(actions)
        self.btn_bold = self._button("Bold (Ctrl+B)", self._on_bold_toggled, text="B")
        self.btn_bold.setCheckable(True)
        bold = QShortcut("Ctrl+B", self)
        bold.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        bold.setAutoRepeat(False)
        bold.activated.connect(self.btn_bold.click)
        self.btn_italic = self._button("Italic", self._on_style_toggle, symbol="italic")
        self.btn_italic.setCheckable(True)
        self.btn_color = self._button("Text color", self._pick_color, text="A")
        self.btn_color.setStyleSheet("QPushButton { padding-bottom: 6px; font-weight: 600; }")
        self.swatch = QFrame(self.btn_color)
        self.swatch.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.swatch.setGeometry(6, 21, 18, 5)
        actions.addWidget(self.btn_bold)
        actions.addWidget(self.btn_italic)
        actions.addWidget(self.btn_color)
        divider = QFrame()
        divider.setObjectName("Rule")
        divider.setFixedSize(1, 20)
        actions.addSpacing(3)
        actions.addWidget(divider)
        actions.addSpacing(3)
        self.btn_delete = self._button("Delete this text", self._delete_span, symbol="trash", color="#ff9494")
        self.btn_delete.setObjectName("Delete")
        self.btn_done = self._button("Apply edit (Enter)", self.commit, symbol="check", color="#ffffff")
        self.btn_done.setObjectName("Done")
        actions.addWidget(self.btn_delete)
        actions.addWidget(self.btn_done)

        self.weight_row = QWidget()
        weights = QHBoxLayout(self.weight_row)
        weights.setContentsMargins(5, 0, 5, 0)
        weights.setSpacing(8)
        self.slider_bold = QSlider(Qt.Horizontal)
        self.slider_bold.setRange(0, 100)
        self.slider_bold.setFixedHeight(22)
        self.slider_bold.setCursor(Qt.PointingHandCursor)
        self.slider_bold.setAccessibleName("Bold weight")
        self.slider_bold.valueChanged.connect(self._on_bold_slider)
        self.lbl_bold = QLabel()
        self.lbl_bold.setFixedWidth(26)
        self.lbl_bold.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        weights.addWidget(QLabel("Weight"))
        weights.addWidget(self.slider_bold, 1)
        weights.addWidget(self.lbl_bold)
        layout.addWidget(self.weight_row)

        self.edit = QLineEdit(self)
        self._edit_selection = None
        self.edit.returnPressed.connect(self.commit)
        self.edit.textChanged.connect(self._on_text_changed)
        # Printable Shift combinations are normally consumed by the focused input.
        for control in (self.edit, self.spin_size, self.spin_size.lineEdit(), self.slider_bold,
                        *self.bar.findChildren(QPushButton)):
            control.installEventFilter(self)
        self.hide()

    def _button(self, title, action, *, text="", symbol=None, color="#eaf0fa"):
        button = QPushButton(text, self.bar)
        button.setToolTip(title)
        button.setAccessibleName(title)
        button.setFixedSize(30, 30)
        button.setCursor(Qt.PointingHandCursor)
        if symbol:
            button.setIcon(icon(symbol, color))
            button.setIconSize(QSize(18, 18))
        button.clicked.connect(action)
        return button

    def eventFilter(self, watched, event):
        if watched is self.edit and event.type() == QEvent.FocusOut:
            # QLineEdit clears its selection when the user clicks another control.
            cursor = self.edit.cursorPosition()
            anchor = self.edit.selectionStart()
            if anchor == cursor:
                anchor = self.edit.selectionEnd()
            self._edit_selection = (anchor, cursor - anchor) if anchor >= 0 else None
        if self.op and event.type() == QEvent.KeyPress:
            modifiers = event.modifiers() & ~Qt.KeypadModifier
            if modifiers == Qt.ShiftModifier:
                # Qt reports either the base key or its shifted symbol, depending on layout.
                if event.key() in (Qt.Key_Plus, Qt.Key_Equal):
                    self._step_size(1)
                    return True
                if event.key() in (Qt.Key_Minus, Qt.Key_Underscore):
                    self._step_size(-1)
                    return True
        return super().eventFilter(watched, event)

    def _focus_edit(self):
        if not self.edit.hasFocus():
            self.edit.setFocus()
            if self._edit_selection:
                self.edit.setSelection(*self._edit_selection)

    def start_edit(self, op: TextEditOp, screen_rect: QRectF, scale: float):
        self.op = op
        self._scale = max(0.1, scale)
        self._anchor_rect = QRectF(screen_rect)

        self.spin_size.blockSignals(True)
        self.spin_size.setValue(op.font_size)
        self.spin_size.blockSignals(False)
        self._sync_size_buttons()

        is_bold = bool(op.flags & 16)
        is_italic = bool(op.flags & 2)
        self.btn_bold.setChecked(is_bold)
        self.btn_italic.setChecked(is_italic)

        self.slider_bold.blockSignals(True)
        self.weight_row.setVisible(is_bold)
        if is_bold:
            val = self._weight_to_slider(op.bold_weight) if op.bold_weight > 400 else 60
            self.slider_bold.setValue(val)
            op.bold_weight = self._slider_to_weight(val)
        else:
            self.slider_bold.setValue(0)
            op.bold_weight = 400
        self.lbl_bold.setText(str(self.slider_bold.value()))
        self.slider_bold.blockSignals(False)

        self._update_color_btn()

        self.edit.blockSignals(True)
        self.edit.setText(op.new_text)
        self.edit.blockSignals(False)

        self._apply_editor_font()
        self._relayout_widgets()

        self.show()
        self.raise_()
        self.edit.setFocus()
        self.edit.selectAll()

    def _relayout_widgets(self):
        if not self.op:
            return

        fm = QFontMetrics(self.edit.font())
        ed_w = max(130, int(self._anchor_rect.width()) + 32, fm.horizontalAdvance(self.edit.text()) + 28)
        ed_h = max(24, int(self._anchor_rect.height()) + 8, fm.height() + 8)

        vp = self.parentWidget()
        vp_w = vp.width() if vp else 1000
        vp_h = vp.height() if vp else 800

        # Keep the arrows and actions at usable sizes in narrow split panes.
        narrow = vp_w < 380
        self.btn_done.setText("" if narrow else " Done")
        self.btn_done.setFixedWidth(30 if narrow else 72)
        self.controls.setDirection(QBoxLayout.TopToBottom if vp_w < 340 else QBoxLayout.LeftToRight)
        # The bar can still be hidden when its first geometry is calculated.
        self.action_layout.invalidate()
        self.controls.invalidate()
        self.bar.layout().invalidate()
        bar_sz = self.bar.sizeHint()
        bar_w, bar_h = bar_sz.width(), bar_sz.height()
        gap = 6
        ed_w = min(ed_w, max(130, vp_w - 8))

        edit_vx = max(4, min(int(self._anchor_rect.x()) - 4, max(4, vp_w - ed_w - 4)))
        edit_vy = max(4, min(int(self._anchor_rect.y()) - 4, max(4, vp_h - ed_h - 4)))

        # Anchor the arrows to the original line so repeated clicks stay on target.
        bar_vx = max(4, min(int(self._anchor_rect.x()) - 4, vp_w - bar_w - 4))
        # Expand the weight control away from the line being edited.
        above = edit_vy - bar_h - gap >= 4
        self.bar.layout().setDirection(QBoxLayout.BottomToTop if above else QBoxLayout.TopToBottom)
        if above:
            bar_vy = edit_vy - bar_h - gap
        else:
            bar_vy = min(edit_vy + ed_h + gap, max(4, vp_h - bar_h - 4))

        box_x = min(bar_vx, edit_vx)
        box_y = min(bar_vy, edit_vy)
        box_r = max(bar_vx + bar_w, edit_vx + ed_w)
        box_b = max(bar_vy + bar_h, edit_vy + ed_h)

        self.setGeometry(box_x, box_y, box_r - box_x, box_b - box_y)
        self.bar.setGeometry(bar_vx - box_x, bar_vy - box_y, bar_w, bar_h)
        self.edit.setGeometry(edit_vx - box_x, edit_vy - box_y, ed_w, ed_h)
        # Click-through mask so empty area around the bar/input still lets you click other lines
        self.setMask(QRegion(self.bar.geometry()) | QRegion(self.edit.geometry()))

    def _apply_editor_font(self):
        if not self.op:
            return
        px_size = max(9, round(self.op.font_size * self._scale))
        f = build_edit_font(self.op, px_size, self.edit.text())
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

    def _on_text_changed(self, _text: str):
        if not self.op:
            return
        self.draftChanged.emit()
        self._relayout_widgets()

    def _on_bold_toggled(self):
        is_bold = self.btn_bold.isChecked()
        self.slider_bold.blockSignals(True)
        self.weight_row.setVisible(is_bold)
        if is_bold and self.slider_bold.value() == 0:
            self.slider_bold.setValue(60)
        elif not is_bold:
            self.slider_bold.setValue(0)
        self.lbl_bold.setText(str(self.slider_bold.value()))
        self.slider_bold.blockSignals(False)
        self._on_style_toggle()

    def _on_style_toggle(self):
        self._on_style_changed()
        self._focus_edit()

    def _on_bold_slider(self, value: int):
        if not self.op:
            return
        self.lbl_bold.setText(str(value))
        self.op.bold_weight = self._slider_to_weight(value)
        self._on_style_changed()
        self._focus_edit()

    def _step_size(self, direction):
        self.spin_size.setValue(self.spin_size.value() + direction * self.spin_size.singleStep())
        self._focus_edit()

    def _sync_size_buttons(self):
        self.btn_size_down.setEnabled(self.spin_size.value() > self.spin_size.minimum())
        self.btn_size_up.setEnabled(self.spin_size.value() < self.spin_size.maximum())

    def _on_size_changed(self, size):
        self._sync_size_buttons()
        if self.op:
            self.op.font_size = size
            self._on_style_changed()

    def _on_style_changed(self):
        if not self.op:
            return
        if self.btn_bold.isChecked():
            self.op.flags |= 16
            self.op.bold_weight = self._slider_to_weight(self.slider_bold.value())
        else:
            self.op.flags &= ~16
            self.op.bold_weight = 400
        if self.btn_italic.isChecked():
            self.op.flags |= 2
        else:
            self.op.flags &= ~2
        self._apply_editor_font()
        self._relayout_widgets()
        self.draftChanged.emit()

    @staticmethod
    def _slider_to_weight(value: int) -> int:
        return 400 + int(value * 500 / 100)

    @staticmethod
    def _weight_to_slider(weight: int) -> int:
        return max(0, min(100, int((weight - 400) * 100 / 500)))

    def _update_color_btn(self):
        c = self.op.color.name() if self.op else "#000000"
        self.swatch.setStyleSheet(f"background: {c}; border: 1px solid #a5b4c9; border-radius: 2px;")
        self.btn_color.setToolTip(f"Text color ({c})")

    def _pick_color(self):
        if not self.op:
            return
        c = QColorDialog.getColor(self.op.color, self, "Text Color")
        if c.isValid():
            self.op.color = c
            self.draftChanged.emit()
            self._update_color_btn()
            self._apply_editor_font()
        self._focus_edit()

    def _delete_span(self):
        if not self.op:
            return
        self.op.new_text = ""
        op = self.op
        self.op = None
        self.hide()
        self.committed.emit(op)

    def snapshot(self):
        op = replace(self.op, new_text=self.edit.text())
        fm = QFontMetrics(self.edit.font())
        pt_w = max(1.0, fm.horizontalAdvance(op.new_text) / self._scale)
        pt_h = max(op.orig_bbox.height(), op.font_size * 1.2)
        op.hit_bbox = QRectF(op.origin.x(), op.origin.y() - op.font_size * 0.9, pt_w, pt_h)
        return op

    def commit(self):
        if not self.op:
            return
        op = self.snapshot()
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
