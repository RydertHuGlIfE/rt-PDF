from html import escape
from io import BytesIO
from pathlib import Path
import re


def merge_pdf(pdf_list, output_path):
    """Merges a list of PDF filepaths into a single output PDF."""
    from pypdf import PdfWriter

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
    from pypdf import PdfReader, PdfWriter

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
    """Embed JPEGs directly and process other images one at a time."""
    import pymupdf

    from PIL import Image, ImageOps

    paths = [image_input] if isinstance(image_input, (str, Path)) else image_input
    if not paths:
        raise ValueError("Choose at least one image.")
    with pymupdf.open() as doc:
        for path in paths:
            with Image.open(path) as image:
                if image.format in {"JPEG", "PNG"} and image.getexif().get(274, 1) == 1:
                    page = doc.new_page(width=image.width, height=image.height)
                    page.insert_image(page.rect, filename=str(path))
                else:
                    oriented = ImageOps.exif_transpose(image)
                    page = doc.new_page(width=oriented.width, height=oriented.height)
                    with BytesIO() as buffer:
                        oriented.convert("RGBA").save(buffer, "PNG")
                        page.insert_image(page.rect, stream=buffer.getvalue())
        doc.save(output_pdf_path, deflate=True, garbage=3)
    return output_pdf_path


def rotate_pdf(input_path: str, output_path: str, angle: int = 90, range_str: str = ""):
    """Rotates all pages or specific page ranges by angle (90, 180, 270 clockwise)."""
    from pypdf import PdfReader, PdfWriter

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
    from pypdf import PdfReader, PdfWriter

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
    import pymupdf

    folder = Path(output_dir)
    folder.mkdir(parents=True, exist_ok=True)
    base = Path(input_path).stem
    generated = []
    with pymupdf.open(input_path) as doc:
        indices = expand_ranges_to_indices(range_str, len(doc)) if range_str.strip() else range(len(doc))
        for idx in indices:
            out_file = folder / f"{base}_page_{idx + 1}.{fmt}"
            doc[idx].get_pixmap(dpi=dpi).save(str(out_file))
            generated.append(str(out_file))
    return generated


def protect_pdf(input_path: str, output_path: str, password: str):
    """Encrypts a PDF with AES-256."""
    import pymupdf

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
    import pymupdf

    with pymupdf.open(input_path) as doc:
        if not doc.needs_pass:
            raise ValueError("This PDF already opens without a password.")
        if not doc.authenticate(password):
            raise ValueError("Incorrect password.")
        doc.save(output_path, encryption=pymupdf.PDF_ENCRYPT_NONE)
    return output_path


def study_text(input_path, range_str=""):
    from pypdf import PdfReader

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


def _page_characters(page):
    # A text box query returns even slightly overlapping neighbouring lines.
    # Test character centres instead, retaining the PDF's reading order.
    import pymupdf

    flags = pymupdf.TEXTFLAGS_RAWDICT & ~pymupdf.TEXT_PRESERVE_IMAGES
    for block in page.get_text("rawdict", flags=flags)["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                for char in span["chars"]:
                    x0, y0, x1, y1 = char["bbox"]
                    yield (x0 + x1) / 2, (y0 + y1) / 2, char["c"]


def revision_entries(page):
    """Collect marked passages and sticky notes, in visual page order."""
    import pymupdf

    entries = []
    characters = None
    for mark in page.annots():
        kind = mark.type[0]
        quote = ""
        if kind in (pymupdf.PDF_ANNOT_HIGHLIGHT, pymupdf.PDF_ANNOT_UNDERLINE):
            if characters is None:
                characters = list(_page_characters(page))
            vertices = mark.vertices or []
            lines = []
            for i in range(0, len(vertices) - 3, 4):
                quad = pymupdf.Quad(vertices[i:i + 4])
                left, top, right, bottom = quad.rect
                rectangular = quad.is_rectangular
                line = "".join(c for x, y, c in characters
                               if left <= x <= right and top <= y <= bottom
                               and (rectangular or pymupdf.Point(x, y) in quad))
                if line.strip():
                    lines.append(line.strip())
            quote = " ".join(lines)
        elif kind not in (pymupdf.PDF_ANNOT_TEXT, pymupdf.PDF_ANNOT_INK):
            continue
        comment = (mark.info.get("content") or "").strip()
        if comment == quote:
            comment = ""
        if quote or comment:
            rect = mark.rect * page.rotation_matrix
            entries.append((rect.y0, rect.x0, quote, comment))
    entries.sort(key=lambda entry: entry[:2])
    return [(quote, comment) for _, _, quote, comment in entries]


def revision_notes(input_path, range_str=""):
    """Format passages with their original page numbers for a Markdown notebook."""
    import pymupdf

    def literal(text):
        # Treat content from the PDF as text, even in Markdown renderers.
        return re.sub(r"([\\`*_\[\]~|])", r"\\\1", escape(" ".join(text.split()), quote=False))

    sections = []
    with pymupdf.open(input_path) as doc:
        indices = expand_ranges_to_indices(range_str, len(doc)) if range_str.strip() else range(len(doc))
        for index in indices:
            entries = revision_entries(doc[index])
            if not entries:
                continue
            sections.append(f"## Page {index + 1}")
            for quote, comment in entries:
                if quote:
                    sections.append(f"> {literal(quote)}")
                if comment:
                    sections.append(f"**Note** {literal(comment)}")
    if not sections:
        raise ValueError("No saved text highlights, underlines or sticky notes on these pages. "
                         "Freehand marks and image-only highlights have no text to copy.")
    sections.insert(0, f"# {literal(Path(input_path).stem)}")
    return "\n\n".join(sections) + "\n"


def add_lecture_sheet(output, source, indices, per_sheet, original=None):
    """Place vector slides beside writing lines, labelled by original page number."""
    import pymupdf

    sheet = output.new_page(width=595, height=842)
    top, margin, gap = 28, 28, 20
    row_height = (sheet.rect.height - 2 * top + gap) / per_sheet
    for row, index in enumerate(indices):
        page = source[index]
        if page.rotation:
            page.remove_rotation()
        y = top + row * row_height
        area = pymupdf.Rect(margin, y + 18, 307, y + row_height - gap)
        number = (original[row] if original is not None else index) + 1
        sheet.insert_text((margin, y + 10), f"Page {number}", fontsize=10, fontname="hebo",
                          color=(.24, .31, .4))
        if page.get_contents():
            sheet.show_pdf_page(area, source, index)
        sheet.draw_rect(area, color=(.74, .78, .83), width=.6)
        lines = sheet.new_shape()
        for i in range(int(area.height // 21) + 1):
            baseline = area.y1 - i * 21
            lines.draw_line((area.x1 + gap, baseline), (sheet.rect.width - margin, baseline))
        lines.finish(width=.55, color=(.67, .72, .78))
        lines.commit()
    return sheet


def lecture_sheets(input_path, output_path, per_sheet=3, range_str=""):
    import pymupdf

    if per_sheet not in (2, 3):
        raise ValueError("Choose two or three slides per sheet.")
    with pymupdf.open(input_path) as doc, pymupdf.open() as output:
        indices = expand_ranges_to_indices(range_str, len(doc)) if range_str.strip() else range(len(doc))
        doc.bake()
        for i in range(0, len(indices), per_sheet):
            add_lecture_sheet(output, doc, indices[i:i + per_sheet], per_sheet)
        output.save(output_path, deflate=True, garbage=3)


def stamp_page(page, number, position, watermark):
    """Place marks in visible page coordinates, including on rotated sheets."""
    import pymupdf

    width, height = page.rect.width, page.rect.height
    font = pymupdf.Font("helv")

    def write(text, size, x, y, opacity):
        import pymupdf

        origin = pymupdf.Point(x, y) * page.derotation_matrix
        page.insert_text(origin, text, fontname="helv", fontsize=size, rotate=page.rotation,
                         color=(0.12, 0.17, 0.24), fill_opacity=opacity)

    if watermark:
        size = min(height * 0.12, width * 0.78 / max(1, font.text_length(watermark, fontsize=1)))
        if watermark.isascii():
            x = (width - font.text_length(watermark, fontsize=size)) / 2
            write(watermark, size, x, height / 2 + 0.34 * size, 0.22)
        else:
            # Use MuPDF's shaping and fallback fonts for non-Latin text.
            area = pymupdf.Rect(0, height / 2 - size * .65, width, height / 2 + size * .85)
            css = f"body {{margin:0; text-align:center; font: {size}pt sans-serif; color:#1f2b3d}}"
            page.insert_htmlbox(area * page.derotation_matrix, escape(watermark), css=css,
                                rotate=page.rotation, opacity=.22)
    if position != "none":
        size = min(11, width / 18, height / 12)
        text = str(number)
        length = font.text_length(text, fontsize=size)
        x = (width - length) / 2 if position == "center" else width - 2 * size - length
        y = 2 * size if position == "top" else height - 1.5 * size
        write(text, size, x, y, 1)


def stamp_pdf(input_path, output_path, position="center", start=1, watermark="", range_str=""):
    import pymupdf

    if position == "none" and not watermark.strip():
        raise ValueError("Enter a watermark or turn on page numbers.")
    with pymupdf.open(input_path) as doc:
        indices = expand_ranges_to_indices(range_str, len(doc)) if range_str.strip() else range(len(doc))
        for number, index in enumerate(indices, start):
            stamp_page(doc[index], number, position, watermark.strip())
        if not watermark.isascii():
            doc.subset_fonts()
        doc.save(output_path, deflate=True, garbage=3, encryption=pymupdf.PDF_ENCRYPT_KEEP)


def make_handout(input_path, output_path, per_sheet=2):
    """Lay slides into a printable A4 grid, preserving their vector content."""
    from pypdf import PdfReader, PdfWriter, Transformation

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
