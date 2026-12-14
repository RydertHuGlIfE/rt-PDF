import os
from pathlib import Path
import re

import pymupdf
from PIL import Image
from pypdf import PdfWriter, PdfReader, Transformation

from pdf_compression import compress_pdf, compress_pdf_to_target


def merge_pdf(pdf_list, output_path):
    """Merges a list of PDF filepaths into a single output PDF."""
    if not pdf_list:
        raise ValueError("No PDF files provided to merge.")

    writer = PdfWriter()
    for pdf in pdf_list:
        writer.append(pdf)

    with open(output_path, "wb") as output_file:
        writer.write(output_file)
    return output_path


def parse_page_ranges(range_str: str, total_pages: int):
    """Read 1-based ranges without silently substituting the first or last page."""
    ranges = []
    if not range_str.strip():
        return ranges
    for token in range_str.replace("–", "-").replace("—", "-").split(","):
        token = token.strip()
        if not re.fullmatch(r"[0-9]+|[0-9]*\s*-\s*[0-9]*", token) or token == "-":
            raise ValueError("Enter page numbers or ranges, such as 1, 3-5.")
        left, dash, right = token.partition("-")
        start = int(left.strip() or 1)
        end = int(right.strip() or total_pages) if dash else start
        if not 1 <= start <= end <= total_pages:
            raise ValueError(f"Choose ascending ranges between pages 1 and {total_pages}.")
        ranges.append((start, end))
    return ranges


def expand_ranges_to_indices(range_str: str, total_pages: int):
    ranges = parse_page_ranges(range_str, total_pages)
    return sorted({i for start, end in ranges for i in range(start - 1, end)})


def split_ranges(total, split_at=None, cut_points=None, ranges=None):
    if ranges is not None:
        if not ranges or any(not 1 <= start <= end <= total for start, end in ranges):
            raise ValueError(f"Choose ranges between pages 1 and {total}.")
        return ranges
    if split_at is not None:
        cut_points = [split_at]
    if cut_points is None:
        return [(i, i) for i in range(1, total + 1)]
    cuts = sorted(set(cut_points))
    if not cuts or cuts[0] < 1 or cuts[-1] >= total or len(cuts) != len(cut_points):
        raise ValueError(f"Enter distinct cut points between 1 and {total - 1}.")
    return [(a + 1, b) for a, b in zip([0, *cuts], [*cuts, total])]


def split_pdf(input_path, output_dir=None, split_at=None, cut_points=None, ranges=None, combine=False):
    source = Path(input_path)
    folder = Path(output_dir or source.parent)
    folder.mkdir(parents=True, exist_ok=True)
    reader = PdfReader(source)
    parts = split_ranges(len(reader.pages), split_at, cut_points, ranges)
    individual = ranges is None and split_at is None and cut_points is None
    if combine:
        out = folder / f"{source.stem}_extract.pdf"
        writer = PdfWriter()
        for start, end in parts:
            for index in range(start - 1, end):
                writer.add_page(reader.pages[index])
        writer.write(out)
        return [str(out)]
    files = []
    for part, (start, end) in enumerate(parts, 1):
        writer = PdfWriter()
        for index in range(start - 1, end):
            writer.add_page(reader.pages[index])
        suffix = f"{start}-{end}" if start != end else str(start)
        name = f"page_{start}" if individual else f"part{part}_pg{suffix}"
        out = folder / f"{source.stem}_{name}.pdf"
        writer.write(out)
        files.append(str(out))
    return files


def convert_imagestopdf(image_input, output_pdf_path):
    if isinstance(image_input, str):
        image_paths = [image_input]
    elif isinstance(image_input, list):
        image_paths = image_input
    else:
        raise TypeError("image_input must be a string or a list of strings")

    if not image_paths:
        return False

    first_image = Image.open(image_paths[0]).convert("RGB")
    remaining_images = []
    if len(image_paths) > 1:
        for path in image_paths[1:]:
            remaining_images.append(Image.open(path).convert("RGB"))
        first_image.save(
            output_pdf_path, "PDF", save_all=True, append_images=remaining_images
        )
    else:
        first_image.save(output_pdf_path, "PDF")
    return output_pdf_path


def rotate_pdf(input_path: str, output_path: str, angle: int = 90, range_str: str = ""):
    """Rotates all pages or specific page ranges by angle (90, 180, 270 clockwise)."""
    reader = PdfReader(input_path)
    total = len(reader.pages)
    target_indices = (
        set(expand_ranges_to_indices(range_str, total))
        if range_str.strip()
        else set(range(total))
    )

    writer = PdfWriter()
    for i, page in enumerate(reader.pages):
        if i in target_indices:
            page.rotate(angle)
        writer.add_page(page)

    with open(output_path, "wb") as f:
        writer.write(f)
    return output_path


def extract_or_delete_pages(input_path: str, output_path: str, range_str: str, mode: str = "extract"):
    """
    mode='extract': keeps ONLY pages matching range_str.
    mode='delete': removes pages matching range_str and keeps the rest.
    """
    reader = PdfReader(input_path)
    total = len(reader.pages)
    selected = set(expand_ranges_to_indices(range_str, total))
    if not selected:
        raise ValueError("No valid pages matched that range.")

    writer = PdfWriter()
    for i, page in enumerate(reader.pages):
        if mode == "extract" and i in selected:
            writer.add_page(page)
        elif mode == "delete" and i not in selected:
            writer.add_page(page)

    if len(writer.pages) == 0:
        raise ValueError("Resulting PDF would have 0 pages.")

    with open(output_path, "wb") as f:
        writer.write(f)
    return output_path, len(writer.pages)


def pdf_to_images(input_path: str, output_dir: str, fmt: str = "png", dpi: int = 150, range_str: str = ""):
    """Exports PDF pages as PNG or JPEG images."""
    os.makedirs(output_dir, exist_ok=True)
    base = os.path.splitext(os.path.basename(input_path))[0]
    doc = pymupdf.open(input_path)
    total = len(doc)
    indices = (
        expand_ranges_to_indices(range_str, total)
        if range_str.strip()
        else list(range(total))
    )
    generated = []
    for idx in indices:
        page = doc[idx]
        pix = page.get_pixmap(dpi=dpi)
        out_file = os.path.join(output_dir, f"{base}_page_{idx + 1}.{fmt}")
        pix.save(out_file)
        generated.append(out_file)
    doc.close()
    return generated


def protect_pdf(input_path: str, output_path: str, password: str):
    """Encrypts a PDF with AES-256."""
    if not password:
        raise ValueError("Password cannot be empty.")
    with pymupdf.open(input_path) as doc:
        if doc.needs_pass:
            raise ValueError("Unlock the PDF before setting a new password.")
        doc.save(output_path, encryption=pymupdf.PDF_ENCRYPT_AES_256,
                 user_pw=password, owner_pw=password)
    return output_path


def unlock_pdf(input_path: str, output_path: str, password: str):
    """Removes password protection from an encrypted PDF."""
    with pymupdf.open(input_path) as doc:
        if doc.needs_pass and not doc.authenticate(password):
            raise ValueError("Incorrect password.")
        doc.save(output_path, encryption=pymupdf.PDF_ENCRYPT_NONE)
    return output_path


def study_text(input_path, range_str=""):
    reader = PdfReader(input_path)
    indices = (expand_ranges_to_indices(range_str, len(reader.pages))
               if range_str.strip() else range(len(reader.pages)))
    sections = []
    for i in indices:
        text = (reader.pages[i].extract_text() or "").strip()
        if text:
            sections.append(f"Page {i + 1}\n{text}")
    if not sections:
        raise ValueError("These pages have no selectable text. Scanned pages need OCR first.")
    return "\n\n".join(sections) + "\n"


def export_text(input_path, output_path, range_str=""):
    Path(output_path).write_text(study_text(input_path, range_str), encoding="utf-8")


def stamp_page(page, number, position, watermark):
    """Place marks in visible page coordinates, including on rotated sheets."""
    width, height = page.rect.width, page.rect.height
    font = pymupdf.Font("helv")

    def write(text, size, x, y, opacity):
        origin = pymupdf.Point(x, y) * page.derotation_matrix
        page.insert_text(origin, text, fontname="helv", fontsize=size, rotate=page.rotation,
                         color=(0.12, 0.17, 0.24), fill_opacity=opacity)

    if watermark:
        if any(not 32 <= ord(char) <= 255 for char in watermark):
            raise ValueError("Use Latin characters for the watermark.")
        size = min(height * 0.12, width * 0.78 / max(1, font.text_length(watermark, fontsize=1)))
        x = (width - font.text_length(watermark, fontsize=size)) / 2
        write(watermark, size, x, height / 2 + 0.34 * size, 0.22)
    if position != "none":
        size = min(11, width / 18, height / 12)
        text = str(number)
        length = font.text_length(text, fontsize=size)
        x = (width - length) / 2 if position == "center" else width - 2 * size - length
        y = 2 * size if position == "top" else height - 1.5 * size
        write(text, size, x, y, 1)


def stamp_pdf(input_path, output_path, position="center", start=1, watermark="", range_str=""):
    if position == "none" and not watermark.strip():
        raise ValueError("Enter a watermark or turn on page numbers.")
    with pymupdf.open(input_path) as doc:
        indices = expand_ranges_to_indices(range_str, len(doc)) if range_str.strip() else range(len(doc))
        for number, index in enumerate(indices, start):
            stamp_page(doc[index], number, position, watermark.strip())
        doc.save(output_path, deflate=True, garbage=3, encryption=pymupdf.PDF_ENCRYPT_KEEP)


def make_handout(input_path, output_path, per_sheet=2):
    """Lay slides into a printable A4 grid, preserving their vector content."""
    if per_sheet not in (2, 4):
        raise ValueError("Choose two or four pages per sheet.")
    reader = PdfReader(input_path)
    width, height = (595, 842) if per_sheet == 2 else (842, 595)
    cols = per_sheet // 2
    gutter = 12
    cell_w = (width - (cols + 1) * gutter) / cols
    cell_h = (height - 3 * gutter) / 2
    writer = PdfWriter()
    for i, page in enumerate(reader.pages):
        slot = i % per_sheet
        if not slot:
            sheet = writer.add_blank_page(width, height)
        turn = Transformation().rotate(-page.rotation)
        box = page.cropbox
        corners = [turn.apply_on(point) for point in (box.lower_left, box.upper_left, box.lower_right, box.upper_right)]
        xs, ys = zip(*corners)
        w, h = max(xs) - min(xs), max(ys) - min(ys)
        scale = min(cell_w / w, cell_h / h)
        x = gutter + (slot % cols) * (cell_w + gutter) + (cell_w - w * scale) / 2
        y = height - gutter - (slot // cols) * (cell_h + gutter) - (cell_h + h * scale) / 2
        transform = turn.translate(-min(xs), -min(ys)).scale(scale).translate(x, y)
        sheet.merge_transformed_page(page, transform)
    writer.write(output_path)
