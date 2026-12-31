"""Size-bounded PDF optimization. Each candidate starts with the original PDF."""
from contextlib import closing
import math
import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject

# Long-edge limits suit scanned A4/Letter pages. Preserve small diagrams,
# bitonal scans, color profiles and transparency in every mode.
BALANCED = (2000, 82)
STRONG = (1400, 66)
TARGET_STEPS = ((2400, 86), BALANCED, (1700, 75), STRONG, (1100, 58), (900, 50), (720, 44))
SIMPLE_IMAGE_KEYS = {
    "/Type", "/Subtype", "/Name", "/Width", "/Height", "/BitsPerComponent",
    "/ColorSpace", "/Filter", "/Length", "/DecodeParms", "/Interpolate", "/Intent",
}


def _scan_images(document):
    """Yield shared, ordinary page scans once, without decoding other images."""
    seen = set()
    for page in document.pages:
        resources = page.get_inherited("/Resources") or {}
        pending = [((), resources)]
        while pending:
            prefix, resources = pending.pop()
            objects = resources.get("/XObject")
            if not objects:
                continue
            for name, ref in objects.get_object().items():
                obj = ref.get_object()
                identity = obj.indirect_reference
                if identity in seen:
                    continue
                seen.add(identity)
                key = (*prefix, name)
                if obj.get("/Subtype") == "/Form" and "/Resources" in obj:
                    pending.append((key, obj["/Resources"]))
                elif (obj.get("/Subtype") == "/Image" and obj.keys() <= SIMPLE_IMAGE_KEYS
                      and obj.get("/ColorSpace") in ("/DeviceRGB", "/DeviceGray")
                      and obj.get("/BitsPerComponent") == 8
                      and obj.get("/Filter") in ("/DCTDecode", "/FlateDecode", None)
                      and int(obj["/Width"]) * int(obj["/Height"]) >= 16_384):
                    yield page, key if prefix else name, obj


def _candidate(reader, destination, recipe):
    with closing(PdfWriter(clone_from=reader)) as writer:
        changed = False
        if recipe:
            edge, quality = recipe
            for page, name, obj in _scan_images(writer):
                image_file = page.images[name]
                with image_file.image as image:
                    image.thumbnail((edge, edge), Image.Resampling.LANCZOS, reducing_gap=2.0)
                    image_file.replace(image, quality=quality, optimize=True)
                    replacement = image_file.indirect_reference.get_object()
                    for key in ("/Interpolate", "/Intent"):
                        if key in obj:
                            replacement[NameObject(key)] = obj[key]
                changed = True
            if not changed:
                return False
        for page in writer.pages:
            if "/Contents" in page:
                page.compress_content_streams()
        writer.compress_identical_objects()
        writer.write(destination)
    return True


def _compact_native(source, trial, recipe):
    # MuPDF can pack the object table and recompress fonts and image formats
    # that the conservative Pillow path leaves alone (including inline images).
    try:
        import pymupdf
    except ImportError:
        return False
    with pymupdf.open(source) as doc:
        if recipe and not hasattr(doc, "rewrite_images"):
            return False
        if recipe:
            edge, quality = recipe
            dpi = round(edge / 11.7)  # approximate longest edge of an A4 scan
            doc.rewrite_images(dpi_threshold=round(dpi * 1.2), dpi_target=dpi,
                               quality=quality, bitonal=False)
        options = {"use_objstms": 1} if tuple(map(int, pymupdf.VersionBind.split(".")[:2])) >= (1, 24) else {}
        doc.save(trial, garbage=4, deflate=True, deflate_fonts=True,
                 deflate_images=True, encryption=pymupdf.PDF_ENCRYPT_KEEP, **options)
    return True


def _optimize(input_path, output_path, recipes, target=None):
    source, destination = Path(input_path), Path(output_path)
    original = source.stat().st_size
    best_size = original
    with TemporaryDirectory(dir=destination.parent, prefix=".rtpdf-") as directory:
        best = Path(directory) / "best.pdf"
        trial = Path(directory) / "trial.pdf"
        with source.open("rb") as stream:
            reader = PdfReader(stream)
            if reader.is_encrypted:
                raise ValueError("Unlock the PDF before compressing it.")
            has_images = None
            for recipe in recipes:
                if target is not None and best_size <= target:
                    break
                if recipe and has_images is None:
                    has_images = next(_scan_images(reader), None) is not None
                    if not has_images and not any(page.images.keys() for page in reader.pages):
                        break
                if not recipe or has_images:
                    if _candidate(reader, trial, recipe) and trial.stat().st_size < best_size:
                        best_size = trial.stat().st_size
                        os.replace(trial, best)
                if target is not None and best_size <= target:
                    break
                try:
                    native_result = _compact_native(source, trial, recipe)
                except (RuntimeError, ValueError):
                    # Some repairable PDFs can be rewritten by only one of the two engines.
                    native_result = False
                if native_result and trial.stat().st_size < best_size:
                    best_size = trial.stat().st_size
                    os.replace(trial, best)
        if not best.exists():
            shutil.copyfile(source, best)
        os.replace(best, destination)
    return output_path, original, best_size


def compress_pdf(input_path: str, output_path: str, level: str = "medium"):
    """Return (path, input bytes, output bytes). Always consider a lossless copy."""
    recipes = {"lossless": (None,), "medium": (None, BALANCED), "strong": (None, STRONG)}
    return _optimize(input_path, output_path, recipes[level])


def compress_pdf_to_target(input_path, output_path, target_size_mb, max_attempts=8):
    """Return the first target hit, or the smallest candidate if the budget is infeasible."""
    if not math.isfinite(target_size_mb) or target_size_mb <= 0 or max_attempts < 1:
        raise ValueError("Enter a positive target size and at least one attempt.")
    target = target_size_mb * 1024**2
    recipes = (None, *TARGET_STEPS)[:max_attempts]
    result = _optimize(input_path, output_path, recipes, target)
    return (*result, result[2] <= target)
