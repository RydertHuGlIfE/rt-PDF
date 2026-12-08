import os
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
    """
    Parses a string like '1-10, 11-29, 30' into a list of (start, end) 1-based tuples.
    """
    ranges = []
    parts = [p.strip() for p in range_str.split(",") if p.strip()]

    for part in parts:
        if "-" in part:
            sub = part.split("-", 1)
            start_str = sub[0].strip()
            end_str = sub[1].strip()
            start = int(start_str) if start_str else 1
            end = int(end_str) if end_str else total_pages
        else:
            start = int(part)
            end = start

        start = max(1, min(start, total_pages))
        end = max(1, min(end, total_pages))
        if start > end:
            start, end = end, start
        ranges.append((start, end))

    return ranges


def expand_ranges_to_indices(range_str: str, total_pages: int):
    """Expands a 1-based range string into a sorted list of unique 0-based page indices."""
    indices = set()
    for s, e in parse_page_ranges(range_str, total_pages):
        for p in range(s - 1, e):
            if 0 <= p < total_pages:
                indices.add(p)
    return sorted(indices)


def split_pdf_at_page(input_path: str, split_page: int, output_dir: str = None):
    if not os.path.exists(input_path):
        raise FileNotFoundError(f"File not found: {input_path}")

    reader = PdfReader(input_path)
    total_pages = len(reader.pages)
    base_name = os.path.splitext(os.path.basename(input_path))[0]

    if not output_dir:
        output_dir = os.path.dirname(input_path) or "."
    os.makedirs(output_dir, exist_ok=True)

    split_page = max(1, min(split_page, total_pages - 1))
    generated_files = []

    w1 = PdfWriter()
    for i in range(0, split_page):
        w1.add_page(reader.pages[i])
    p1_suffix = f"pg1-{split_page}" if split_page > 1 else "pg1"
    f1 = os.path.join(output_dir, f"{base_name}_part1_{p1_suffix}.pdf")
    with open(f1, "wb") as out:
        w1.write(out)
    generated_files.append(f1)

    w2 = PdfWriter()
    for i in range(split_page, total_pages):
        w2.add_page(reader.pages[i])
    p2_start = split_page + 1
    p2_suffix = f"pg{p2_start}-{total_pages}" if p2_start < total_pages else f"pg{total_pages}"
    f2 = os.path.join(output_dir, f"{base_name}_part2_{p2_suffix}.pdf")
    with open(f2, "wb") as out:
        w2.write(out)
    generated_files.append(f2)

    return generated_files


def split_pdf_by_cut_points(input_path: str, cut_points: list, output_dir: str = None):
    if not os.path.exists(input_path):
        raise FileNotFoundError(f"File not found: {input_path}")

    reader = PdfReader(input_path)
    total_pages = len(reader.pages)

    valid_cuts = sorted(list(set(
        max(1, min(int(c), total_pages - 1)) for c in cut_points
    )))
    if not valid_cuts:
        valid_cuts = [max(1, total_pages // 2)]

    ranges = []
    prev = 1
    for cut in valid_cuts:
        ranges.append((prev, cut))
        prev = cut + 1
    ranges.append((prev, total_pages))

    return split_pdf_by_ranges(input_path, ranges, output_dir=output_dir)


def split_pdf_by_ranges(input_path: str, page_ranges, output_dir: str = None):
    if not os.path.exists(input_path):
        raise FileNotFoundError(f"File not found: {input_path}")

    reader = PdfReader(input_path)
    total_pages = len(reader.pages)
    base_name = os.path.splitext(os.path.basename(input_path))[0]

    if not output_dir:
        output_dir = os.path.dirname(input_path) or "."
    os.makedirs(output_dir, exist_ok=True)

    generated_files = []
    for idx, (start, end) in enumerate(page_ranges):
        writer = PdfWriter()
        for p in range(start - 1, end):
            if 0 <= p < total_pages:
                writer.add_page(reader.pages[p])

        range_suffix = f"pg{start}-{end}" if start != end else f"pg{start}"
        filename = os.path.join(output_dir, f"{base_name}_part{idx + 1}_{range_suffix}.pdf")
        with open(filename, "wb") as out:
            writer.write(out)
        generated_files.append(filename)

    return generated_files


def split_pdf(input_path, output_dir=None, split_at=None, cut_points=None, ranges=None):
    if split_at is not None:
        return split_pdf_at_page(input_path, split_at, output_dir=output_dir)
    if cut_points is not None:
        return split_pdf_by_cut_points(input_path, cut_points, output_dir=output_dir)
    if ranges is not None:
        return split_pdf_by_ranges(input_path, ranges, output_dir=output_dir)

    if not os.path.exists(input_path):
        raise FileNotFoundError(f"File not found: {input_path}")

    reader = PdfReader(input_path)
    base_name = os.path.splitext(os.path.basename(input_path))[0]
    if not output_dir:
        output_dir = os.path.dirname(input_path) or "."
    os.makedirs(output_dir, exist_ok=True)

    generated_files = []
    for page_num, page in enumerate(reader.pages):
        writer = PdfWriter()
        writer.add_page(page)
        output_filename = os.path.join(output_dir, f"{base_name}_page_{page_num + 1}.pdf")
        with open(output_filename, "wb") as output_file:
            writer.write(output_file)
        generated_files.append(output_filename)

    return generated_files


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
    import pymupdf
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
    reader = PdfReader(input_path)
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.encrypt(password, algorithm="AES-256")
    with open(output_path, "wb") as f:
        writer.write(f)
    return output_path


def unlock_pdf(input_path: str, output_path: str, password: str):
    """Removes password protection from an encrypted PDF."""
    reader = PdfReader(input_path)
    if reader.is_encrypted:
        res = reader.decrypt(password)
        if res == 0:
            raise ValueError("Incorrect password.")
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    with open(output_path, "wb") as f:
        writer.write(f)
    return output_path

def export_text(input_path, output_path, range_str=""):
    reader = PdfReader(input_path)
    indices = (expand_ranges_to_indices(range_str, len(reader.pages))
               if range_str.strip() else range(len(reader.pages)))
    found_text = False
    with open(output_path, "w", encoding="utf-8") as out:
        for i in indices:
            text = reader.pages[i].extract_text() or ""
            found_text |= bool(text.strip())
            out.write(f"Page {i + 1}\n{text.strip()}\n\n")
    if not found_text:
        raise ValueError("These pages have no selectable text. Scanned pages need OCR first.")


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
