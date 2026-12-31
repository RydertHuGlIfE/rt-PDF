"""PDF text editing and inline formatting controls."""
from array import array
from collections import OrderedDict
import glob
from functools import lru_cache
import hashlib
import os
import re
import subprocess
import sys
from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import Qt, QEvent, QPointF, QRectF, QSize, Signal
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetrics, QFontMetricsF,
                           QImage, QRegion, QShortcut, QTransform)
from PySide6.QtWidgets import (
    QBoxLayout, QColorDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QDoubleSpinBox, QVBoxLayout, QWidget,
)

from rt_pdf.paths import ASSETS, ROOT
from rt_pdf.ui.appearance import style, theme
from rt_pdf.ui.icons import set_glyph
from rt_pdf.ui.material import WaveSlider, ON_PRIMARY


# Cache: key -> (ttf_path_or_None, base14_code, qt_family_name)
_FONT_CACHE: Dict[str, Tuple[Optional[str], str, str]] = {}
_LOCAL_FONTS_LOADED = False
_LOCAL_FONT_DIR = ASSETS / "fonts" if (ASSETS / "fonts").is_dir() else ROOT / "fonts"


def _load_local_fonts():
    """Loads all .ttf/.otf fonts from assets/fonts/ or the legacy fonts/ folder."""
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
    name = re.sub(r"^[A-Z]{6}\+", "", pdf_font_name).split(",")[0].strip()
    name = re.sub(r"(?:PS)?(?:MT|PS)$", "", name)
    name = re.sub(
        r"(?:[ _-]?(?:Bold|Italic|Oblique|Regular|Medium|SemiBold|DemiBold|Demi|ExtraBold|Light|Heavy)"
        r"|[ _-](?:Book|Black))+$", "", name, flags=re.IGNORECASE,
    )
    name = re.sub(r"(?<!New)[-_ ]Roman$|(?:PS|MT)$", "", name).strip(" -_")
    return name


def _family_key(name):
    # Match PostScript and display names, e.g. DejaVuSans and DejaVu Sans.
    return re.sub(r"[ _-]", "", name.casefold())


def _is_variable_font_file(path: str) -> bool:
    base = os.path.basename(path).lower()
    return "[" in base or "variable" in base or "-vf." in base


def _find_local_font_file(clean_family: str, is_bold: bool, is_italic: bool) -> Optional[str]:
    if not os.path.isdir(_LOCAL_FONT_DIR):
        return None
    family = _family_key(clean_family)
    styles = {
        (False, False): ("", "regular", "book"),
        (True, False): ("bold", "bd"),
        (False, True): ("italic", "oblique", "it"),
        (True, True): ("bolditalic", "boldoblique", "bi"),
    }
    matches = {family + style for style in styles[is_bold, is_italic]}
    for path in glob.glob(os.path.join(_LOCAL_FONT_DIR, "*")):
        stem, ext = os.path.splitext(os.path.basename(path))
        if ext.lower() in (".ttf", ".otf") and _family_key(stem) in matches:
            return path
    return None


def _pick_installed_qt_family(clean: str, candidates: List[str]) -> str:
    installed = {_family_key(family): family for family in QFontDatabase.families()}
    equivalents = {
        "helvetica": ("Arial", "Liberation Sans"),
        "times": ("Times New Roman", "Liberation Serif"),
        "courier": ("Courier New", "Liberation Mono"),
        "calibri": ("Carlito",), "cambria": ("Caladea",),
        "liberationsans": ("Arial",), "liberationserif": ("Times New Roman",),
        "liberationmono": ("Courier New",),
    }
    for family in (clean, *equivalents.get(_family_key(clean), ()), *candidates):
        if match := installed.get(_family_key(family)):
            return match
    return ""


@lru_cache(maxsize=1)
def _windows_font_files():
    """Read system and per-user font registrations once, on the first edit."""
    import winreg

    files = {}
    folder = os.path.join(os.environ["WINDIR"], "Fonts")
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts") as key:
                for index in range(winreg.QueryInfoKey(key)[1]):
                    name, value, kind = winreg.EnumValue(key, index)
                    if kind not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
                        continue
                    if not value.lower().endswith((".ttf", ".otf")):
                        continue
                    name = re.sub(r"\s*\((TrueType|OpenType)\)$", "", name, flags=re.I)
                    files[_family_key(name)] = os.path.join(folder, os.path.expandvars(value))
        except OSError:
            continue
    return files


def _windows_font(family, bold, italic):
    styles = (("","regular","book"), ("bold",), ("italic","oblique"), ("bolditalic","boldoblique"))
    files = _windows_font_files()
    for suffix in styles[int(bold) + 2 * int(italic)]:
        path = files.get(_family_key(family) + suffix)
        if path and os.path.isfile(path):
            return path
    return None


def resolve_font(pdf_font_name: str, flags: int) -> Tuple[Optional[str], str, str]:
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
    # Some subset fonts (including DejaVu Sans in the audio sample) set the
    # serif flag even when the family explicitly identifies a sans face.
    sans = any(w in low for w in ("sans", "arial", "helvetica", "calibri", "segoe"))
    is_serif = not sans and (bool(flags & 4) or any(
        w in low for w in ("times", "serif", "georgia", "garamond", "palatino", "cambria", "caladea")
    ))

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

    if not ttf_path and sys.platform == "win32":
        ttf_path = _windows_font(qt_family, is_bold, is_italic)
    elif not ttf_path:
        query_family = f"{qt_family or clean},{fallback_chain}"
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
    _, _, qt_family = resolve_font(pdf_font_name, flags)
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
        self.edits.clear()
        self.undo_stack.clear()
        self.redo_stack.clear()
        self._new_counter = 0
        self.reopen_source(path)

    def reopen_source(self, path: str):
        """Reacquire the source without discarding a pending edit or undo history."""
        import pymupdf

        self.close()
        try:
            pymupdf.TOOLS.set_small_glyph_heights(True)
            self._source = pymupdf.open(path)
        except (OSError, RuntimeError, ValueError) as error:
            print(f"Error opening text layer: {error}")

    @property
    def source_document(self):
        return self._source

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
        # Text, styling and position can each change independently.
        if prev is not None:
            if (prev.new_text, prev.flags, prev.font_size, prev.color, prev.bold_weight, prev.origin) == (
                    op.new_text, op.flags, op.font_size, op.color, op.bold_weight, op.origin):
                return False
        elif not op.is_new:
            original = next((sp for sp in self.spans(op.page_index)
                             if sp.span_id == op.span_id), None)
            if (original and op.origin == original.origin and op.new_text == original.text
                    and op.flags == original.flags and op.font_size == original.font_size and op.color == original.color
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
                    ttf_path, base14, _ = resolve_font(op.fallback_font_name(), op.flags)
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
        self._drag = None
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self.bar = QFrame(self)
        self.bar.setObjectName("FormatBar")
        style(self.bar, """
            QFrame#FormatBar { background: @glass#251e30; border: 1px solid #655777; border-radius: 22px; }
            QFrame#SizeGroup { background: #413451; border: none; border-radius: 17px; }
            QPushButton { background: transparent; color: #efe4fc; font-size: 15px;
                font-weight: 700; padding: 0; border: 1px solid transparent; border-radius: 17px; }
            QPushButton:hover { background: #534069; }
            QPushButton:checked { background: #6d4d9d; border-radius: 10px; color: white; }
            QPushButton#Delete:hover { background: #633143; }
            QPushButton#Done { background: #cfb4ff; color: #35155e; font-size: 14px; font-weight: 600; }
            QPushButton#Done:hover { background: #e1ccff; }
            QPushButton:pressed { background: #755593; border-radius: 9px; }
            QPushButton:focus { border-color: #f3e6ff; }
            QDoubleSpinBox { background: #302739; color: #f7eeff; border: 1px solid transparent;
                font-size: 14px; padding: 0; border-radius: 8px; selection-background-color: #7958a8; }
            QDoubleSpinBox:focus { border-color: #cfb4ff; }
            QFrame#Rule { background: #544767; }
            QLabel { color: #d4c6e1; font-size: 13px; background: transparent; }
        """)
        layout = QVBoxLayout(self.bar)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(5)
        self.controls = QBoxLayout(QBoxLayout.LeftToRight)
        self.controls.setSpacing(7)
        layout.addLayout(self.controls)

        leading = QHBoxLayout()
        leading.setSpacing(6)
        self.controls.addLayout(leading)
        self.btn_move = self._button("Drag to move text (Alt + arrow keys to nudge)",
                                     symbol="move", color="#cfb4ff")
        self.btn_move.setFocusPolicy(Qt.NoFocus)
        self.btn_move.setCursor(Qt.SizeAllCursor)
        self.btn_move.setIconSize(QSize(21, 21))
        leading.addWidget(self.btn_move)
        size_group = QFrame()
        size_group.setObjectName("SizeGroup")
        sizes = QHBoxLayout(size_group)
        sizes.setContentsMargins(0, 0, 0, 0)
        sizes.setSpacing(0)
        leading.addWidget(size_group)
        self.spin_size = QDoubleSpinBox()
        self.spin_size.setDecimals(1)
        self.spin_size.setRange(6, 120)
        self.spin_size.setSingleStep(0.5)
        self.spin_size.setButtonSymbols(QDoubleSpinBox.NoButtons)
        self.spin_size.setSuffix(" pt")
        self.spin_size.setAlignment(Qt.AlignCenter)
        self.spin_size.setFixedSize(72, 32)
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
        style(self.btn_color, "QPushButton { padding-bottom: 6px; font-weight: 600; }")
        self.swatch = QFrame(self.btn_color)
        self.swatch.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.swatch.setGeometry(8, 23, 18, 5)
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
        self.btn_done = self._button("Apply edit (Enter)", self.commit, symbol="check", color=ON_PRIMARY)
        self.btn_done.setObjectName("Done")
        actions.addWidget(self.btn_delete)
        actions.addWidget(self.btn_done)

        self.weight_row = QWidget()
        weights = QHBoxLayout(self.weight_row)
        weights.setContentsMargins(5, 0, 5, 0)
        weights.setSpacing(8)
        self.slider_bold = WaveSlider()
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
        theme.changed.connect(self._theme_changed)
        self._edit_selection = None
        self.edit.returnPressed.connect(self.commit)
        self.edit.textChanged.connect(self._on_text_changed)
        # Printable Shift combinations are normally consumed by the focused input.
        for control in (self.edit, self.spin_size, self.spin_size.lineEdit(), self.slider_bold,
                        *self.bar.findChildren(QPushButton)):
            control.installEventFilter(self)
        self.hide()

    def _button(self, title, action=None, *, text="", symbol=None, color="#f3edff"):
        button = QPushButton(text, self.bar)
        button.setToolTip(title)
        button.setAccessibleName(title)
        button.setFixedSize(34, 34)
        button.setCursor(Qt.PointingHandCursor)
        if symbol:
            set_glyph(button, symbol, color)
            button.setIconSize(QSize(18, 18))
        if action is not None:
            button.clicked.connect(action)
        return button

    def eventFilter(self, watched, event):
        if self.op and watched is self.btn_move and self._handle_move(event):
            return True
        if watched is self.edit and event.type() == QEvent.FocusOut:
            # QLineEdit clears its selection when the user clicks another control.
            cursor = self.edit.cursorPosition()
            anchor = self.edit.selectionStart()
            if anchor == cursor:
                anchor = self.edit.selectionEnd()
            self._edit_selection = (anchor, cursor - anchor) if anchor >= 0 else None
        if self.op and event.type() == QEvent.KeyPress:
            modifiers = event.modifiers() & ~Qt.KeypadModifier
            if modifiers == Qt.AltModifier:
                step = {Qt.Key_Left: QPointF(-self._scale, 0), Qt.Key_Right: QPointF(self._scale, 0),
                        Qt.Key_Up: QPointF(0, -self._scale_y), Qt.Key_Down: QPointF(0, self._scale_y)}
                if event.key() in step:
                    self._move_text(self.snapshot(), step[event.key()])
                    self._relayout_widgets()
                    return True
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

    @property
    def dragging(self):
        return self._drag is not None

    def _handle_move(self, event):
        kind = event.type()
        if kind in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick) and event.button() == Qt.LeftButton:
            self._focus_edit()
            self.op = self.snapshot()
            self._drag = (event.globalPosition(), self.op, self.pos())
            self.btn_move.setDown(True)
            # Show the actual PDF text baseline and rotation during placement.
            self.setMask(QRegion(self.bar.geometry()))
            self.parentWidget().update()
            return True
        if not self.dragging:
            return False
        if kind in (QEvent.MouseMove, QEvent.MouseButtonRelease):
            start, original, pos = self._drag
            previous = self.op.hit_bbox
            offset = self._move_text(original, event.globalPosition() - start)
            self.move(pos + offset.toPoint())
            # Invalidate just the two text positions, even on a large zoomed page.
            for box in (previous, self.op.hit_bbox):
                rect = self._to_screen.mapRect(box).toAlignedRect()
                self.parentWidget().update(rect.adjusted(-6, -6, 6, 6))
            if kind == QEvent.MouseMove:
                return True
        if kind in (QEvent.MouseButtonRelease, QEvent.WindowDeactivate, QEvent.UngrabMouse):
            self._end_drag()
            self._relayout_widgets()
            self.parentWidget().update()
        return kind == QEvent.MouseButtonRelease

    def _end_drag(self):
        self._drag = None
        self.btn_move.setDown(False)

    def _move_text(self, start, offset):
        # Use the press position for the whole gesture. Never move orig_bbox,
        # which identifies the source text that must be removed when saving.
        delta = self._to_page.map(offset) - self._to_page.map(QPointF())
        box = start.hit_bbox
        page = self._page_bounds
        dx = max(page.left() - box.left(), min(delta.x(), page.right() - box.right())) if delta.x() else 0
        dy = max(page.top() - box.top(), min(delta.y(), page.bottom() - box.bottom())) if delta.y() else 0
        origin = start.origin + QPointF(dx, dy)
        if origin != self.op.origin:
            self.op = replace(start, origin=origin, hit_bbox=box.translated(dx, dy))
            self.draftChanged.emit()
        return self._to_screen.map(origin) - self._to_screen.map(start.origin)

    def set_page_geometry(self, page_rect, page_size, rotation: QTransform):
        self._end_drag()
        self._scale = page_rect.width() / page_size.width()
        self._scale_y = page_rect.height() / page_size.height()
        self._to_screen = rotation * QTransform(self._scale, 0, 0, self._scale_y,
                                               page_rect.x(), page_rect.y())
        self._to_page = self._to_screen.inverted()[0]
        self._page_bounds = self._to_page.mapRect(QRectF(page_rect))
        self._apply_editor_font()
        self._relayout_widgets()

    def start_edit(self, op: TextEditOp, page_rect, page_size, rotation: QTransform):
        self.op = op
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

        self.set_page_geometry(page_rect, page_size, rotation)

        self.show()
        self.raise_()
        self.edit.setFocus()
        self.edit.selectAll()

    def _relayout_widgets(self):
        if not self.op:
            return

        anchor = self._to_screen.mapRect(self.op.hit_bbox)
        fm = QFontMetrics(self.edit.font())
        ed_w = max(130, int(anchor.width()) + 32, fm.horizontalAdvance(self.edit.text()) + 28)
        ed_h = max(24, fm.height() + 8)

        vp = self.parentWidget()
        vp_w = vp.width() if vp else 1000
        vp_h = vp.height() if vp else 800

        # Keep the arrows and actions at usable sizes in narrow split panes.
        narrow = vp_w < 470
        self.btn_done.setText("" if narrow else " Done")
        self.btn_done.setFixedWidth(34 if narrow else 78)
        self.controls.setDirection(QBoxLayout.TopToBottom if vp_w < 410 else QBoxLayout.LeftToRight)
        # The bar can still be hidden when its first geometry is calculated.
        self.action_layout.invalidate()
        self.controls.invalidate()
        self.bar.layout().invalidate()
        bar_sz = self.bar.sizeHint()
        bar_w, bar_h = bar_sz.width(), bar_sz.height()
        gap = 6
        ed_w = min(ed_w, max(130, vp_w - 8))

        edit_vx = max(4, min(int(anchor.x()) - 4, max(4, vp_w - ed_w - 4)))
        edit_vy = max(4, min(int(anchor.y()) - 4, max(4, vp_h - ed_h - 4)))

        # Anchor the arrows to the original line so repeated clicks stay on target.
        bar_vx = max(4, min(int(anchor.x()) - 4, vp_w - bar_w - 4))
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
        self._set_editor_colors()

    def _theme_changed(self, changed):
        if self.op and changed & {"accent", "custom"}:
            self._set_editor_colors()

    def _set_editor_colors(self):
        bg = self.op.bg_color or QColor("white")
        fg = self.op.color
        accent = theme.color("#7850b5")
        self.edit.setStyleSheet(f"""
            QLineEdit {{
                background-color: {bg.name()};
                color: {fg.name()};
                selection-background-color: {accent};
                selection-color: #ffffff;
                border: 1.5px solid {accent};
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
        self.swatch.setStyleSheet(f"background: {c}; border: 1px solid #cebddc; border-radius: 2px;")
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
        self._end_drag()
        self.op.new_text = ""
        op = self.op
        self.op = None
        self.hide()
        self.committed.emit(op)

    def snapshot(self):
        op = replace(self.op, new_text=self.edit.text())
        # The on-screen input uses a minimum font size. Measure in PDF points
        # so the hit area and page limits are independent of the current zoom.
        fm = QFontMetricsF(build_edit_font(op, 100))
        pt_w = max(1.0, fm.horizontalAdvance(op.new_text) * op.font_size / 100)
        op.hit_bbox = QRectF(op.origin.x(), op.origin.y() - op.font_size * 0.9, pt_w, op.font_size * 1.2)
        return op

    def commit(self):
        if not self.op:
            return
        self._end_drag()
        op = self.snapshot()
        self.op = None
        self.hide()
        self.committed.emit(op)

    def cancel(self):
        if self.op is not None:
            self._end_drag()
            self.op = None
            self.hide()
            self.cancelled.emit()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.cancel()
            event.accept()
        else:
            super().keyPressEvent(event)
