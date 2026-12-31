import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile
from io import BytesIO

import pymupdf
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from rt_pdf.tools.compression import compress_pdf, compress_pdf_to_target
from rt_pdf.tools.operations import parse_page_ranges
from rt_pdf.tools.worker import run_job


class PdfToolsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.source = self.folder / "lecture.pdf"
        writer = PdfWriter()
        for i in range(3):
            page = writer.add_blank_page(500, 300)
            font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                     NameObject("/Subtype"): NameObject("/Type1"),
                                     NameObject("/BaseFont"): NameObject("/Helvetica")})
            page[NameObject("/Resources")] = DictionaryObject({
                NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
            content = DecodedStreamObject()
            content.set_data(f"BT /F1 16 Tf 20 150 Td (Slide {i + 1}) Tj ET".encode())
            page.replace_contents(content)
            if i == 1:
                page.rotate(90)
        writer.add_outline_item(title="Lecture", page_number=0)
        writer.write(self.source)

    def test_presets_keep_searchable_pages_and_outline(self):
        for preset in ("medium", "lossless", "strong"):
            dest = self.folder / f"{preset}.pdf"
            path, before, after = compress_pdf(self.source, dest, preset)
            self.assertEqual(after, path.stat().st_size)
            self.assertLessEqual(after, before)
            doc = PdfReader(path)
            self.assertEqual(len(doc.pages), 3)
            self.assertIn("Slide 2", doc.pages[1].extract_text())
            self.assertEqual(doc.outline[0].title, "Lecture")

    def test_scan_size_and_target_reporting(self):
        scan = self.folder / "scan.pdf"
        Image.effect_noise((1550, 2200), 36).save(scan, "PDF", quality=95)
        dest = self.folder / "reduced.pdf"
        _, before, after = compress_pdf(scan, dest)
        self.assertLess(after, before)
        self.assertLessEqual(max(PdfReader(dest).pages[0].images[0].image.size), 2200)
        target = after / 1024**2
        _, _, actual, met = compress_pdf_to_target(scan, dest, target)
        self.assertTrue(met)
        self.assertLessEqual(actual, after)
        _, _, actual, met = compress_pdf_to_target(scan, dest, 0.0001, max_attempts=1)
        self.assertFalse(met)
        self.assertEqual(actual, dest.stat().st_size)

    def test_slide_images_below_old_cutoff_shrink(self):
        source = self.folder / "slide-photo.pdf"
        Image.effect_noise((640, 480), 40).convert("RGB").save(source, "PDF", quality=97)
        output = self.folder / "smaller.pdf"
        _, before, after = compress_pdf(source, output, "medium")
        self.assertLess(after, before * 0.85)
        self.assertEqual(len(PdfReader(output).pages), 1)

    def test_already_within_target_and_invalid_target(self):
        dest = self.folder / "small.pdf"
        self.assertTrue(compress_pdf_to_target(self.source, dest, 5)[3])
        self.assertEqual(dest.read_bytes(), self.source.read_bytes())
        for invalid in (float("nan"), 0, float("inf")):
            with self.assertRaises(ValueError):
                compress_pdf_to_target(self.source, dest, invalid)

    def test_study_outputs_and_existing_destination(self):
        handout = self.folder / "handout.pdf"
        run_job("handout", [self.source], handout, {"per_sheet": 2})
        doc = PdfReader(handout)
        self.assertEqual(len(doc.pages), 2)
        self.assertIn("Slide 2", doc.pages[0].extract_text())
        self.assertIn("Slide 3", doc.pages[1].extract_text())
        notes = self.folder / "notes.txt"
        run_job("text", [self.source], notes, {"range_str": "2-3"})
        text = notes.read_text(encoding="utf-8")
        self.assertIn("Slide 3", text)
        self.assertNotIn("Slide 1", text)
        with self.assertRaises(FileExistsError):
            run_job("text", [self.source], notes, {"range_str": "1"})
        self.assertEqual(notes.read_text(encoding="utf-8"), text)

    def test_revision_notes_preserve_marked_text_and_comments(self):
        source = self.folder / "review.pdf"
        with pymupdf.open() as doc:
            page = doc.new_page()
            page.insert_text((40, 100), "Ignore this line\nPick only these words\nand this phrase\nAlso ignore",
                             fontsize=16, lineheight=1.05)
            page.add_text_annot((50, 200), "Check <sources>")
            mark = page.add_highlight_annot(page.search_for("these words") + page.search_for("and this"))
            mark.set_info(content="Exam topic")
            mark.update()
            page = doc.new_page()
            page.insert_text((40, 100), "Second passage")
            page.add_underline_annot(page.search_for("Second"))
            page.set_rotation(90)
            doc.new_page()
            doc.save(source)
        original = source.read_bytes()
        result = run_job("notes", [source], "", {}, delivery="clipboard")
        self.assertEqual(result["paths"], [])
        self.assertEqual(result["text"], "# review\n\n## Page 1\n\n> these words and this\n\n"
                         "**Note** Exam topic\n\n**Note** Check &lt;sources&gt;\n\n## Page 2\n\n> Second\n")
        self.assertFalse(list(self.folder.glob("*.md")))
        target = self.folder / "review.md"
        run_job("notes", [source], target, {"range_str": "2-3"})
        self.assertEqual(target.read_text(), "# review\n\n## Page 2\n\n> Second\n")
        self.assertEqual(source.read_bytes(), original)

    def test_empty_revision_export_preserves_existing_files(self):
        target = self.folder / "notes.md"
        target.write_text("prior notes")
        with self.assertRaisesRegex(ValueError, "No saved"):
            run_job("notes", [self.source], target, {}, replace_existing=True)
        self.assertEqual(target.read_text(), "prior notes")
        self.assertEqual(set(self.folder.iterdir()), {self.source, target})

    def test_lecture_sheets_keep_rotation_text_and_original_numbers(self):
        output = self.folder / "ruled.pdf"
        original = self.source.read_bytes()
        run_job("lecture", [self.source], output, {"per_sheet": 2})
        with pymupdf.open(output) as doc:
            self.assertEqual(len(doc), 2)
            sheet = doc[0]
            self.assertEqual(sheet.rect, pymupdf.Rect(0, 0, 595, 842))
            self.assertIn("Slide 1", sheet.get_text())
            rotated = sheet.search_for("Slide 2")[0]
            self.assertGreater(rotated.height, rotated.width)
            self.assertLess(rotated.x1, 310)
            self.assertIn("Slide 3", doc[1].get_text())
            self.assertGreater(sum(len(d["items"]) for d in sheet.get_drawings() if d["rect"].x0 > 310), 20)
        run_job("lecture", [self.source], output, {"per_sheet": 3, "range_str": "1,3"}, True)
        with pymupdf.open(output) as doc:
            self.assertEqual(len(doc), 1)
            self.assertIn("Page 3", doc[0].get_text())
            self.assertNotIn("Slide 2", doc[0].get_text())
        self.assertEqual(self.source.read_bytes(), original)
        with self.assertRaises(ValueError):
            run_job("lecture", [self.source], output, {"per_sheet": 0}, True)

    def test_merge_split_modes_and_page_order(self):
        merged = self.folder / "merged.pdf"
        run_job("merge", [self.source, self.source], merged, {})
        self.assertEqual(len(PdfReader(merged).pages), 6)
        for i, (options, counts) in enumerate((
                ({"split_at": 2}, [2, 4]),
                ({"cut_points": [1, 3, 5]}, [1, 2, 2, 1]),
                ({"ranges": [(2, 3), (4, 6)]}, [2, 3]),
                ({}, [1] * 6))):
            folder = self.folder / str(i)
            folder.mkdir()
            result = run_job("split", [merged], folder, options)
            outputs = [PdfReader(path) for path in result["paths"]]
            self.assertEqual([len(doc.pages) for doc in outputs], counts)
            first = 2 if "ranges" in options else 1
            self.assertIn(f"Slide {first}", outputs[0].pages[0].extract_text())

    def test_extract_delete_rotate_and_overwrite(self):
        out = self.folder / "pages.pdf"
        for mode, selected in (("extract", [1, 3]), ("delete", [2])):
            run_job("pages", [self.source], out, {"mode": mode, "range_str": "1,3"},
                    replace_existing=out.exists())
            self.assertEqual([page.extract_text().strip() for page in PdfReader(out).pages],
                             [f"Slide {n}" for n in selected])
        with self.assertRaises(ValueError):
            run_job("pages", [self.source], out, {"mode": "delete", "range_str": "1-3"}, True)
        self.assertEqual(len(PdfReader(out).pages), 1)
        for angle in (90, 180, 270):
            run_job("rotate", [self.source], out, {"range_str": "1,3", "angle": angle}, True)
            self.assertEqual([page.rotation for page in PdfReader(out).pages], [angle, 90, angle])

    def test_image_exports_and_conversion(self):
        paths = []
        for fmt, dpi in (("png", 96), ("jpg", 150), ("png", 300)):
            folder = self.folder / str(dpi)
            folder.mkdir()
            result = run_job("images", [self.source], folder,
                             {"fmt": fmt, "dpi": dpi, "range_str": "2"})
            self.assertEqual(len(result["paths"]), 1)
            path = result["paths"][0]
            with Image.open(path) as img:
                self.assertEqual(img.format, "JPEG" if fmt == "jpg" else "PNG")
                self.assertAlmostEqual(img.width, 300*dpi/72, delta=1)
                self.assertAlmostEqual(img.height, 500*dpi/72, delta=1)
            paths.append(path)
        for ext in ("bmp", "webp"):
            image = self.folder / ("slide." + ext)
            Image.new("RGB", (48, 32), "red").save(image)
            paths.append(str(image))
        out = self.folder / "converted.pdf"
        run_job("convert", paths, out, {})
        self.assertEqual(len(PdfReader(out).pages), len(paths))

    def test_photo_orientation_and_transparent_background(self):
        photo = self.folder / "portrait.jpg"
        original = Image.new("RGB", (160, 100), "red")
        metadata = original.getexif()
        metadata[274] = 6
        original.save(photo, exif=metadata)
        overlay = self.folder / "overlay.png"
        Image.new("RGBA", (120, 80), (0, 0, 0, 0)).save(overlay)
        output = self.folder / "photos.pdf"
        run_job("convert", [photo, overlay], output, {})
        with pymupdf.open(output) as doc:
            self.assertEqual((doc[0].rect.width, doc[0].rect.height), (100, 160))
            self.assertEqual(doc[1].get_pixmap().pixel(0, 0), (255, 255, 255))

    def test_protect_and_unlock(self):
        secure = self.folder / "locked.pdf"
        original = self.folder / "unlocked.pdf"
        run_job("security", [self.source], secure, {"protect": True, "password": "sample"})
        with pymupdf.open(secure) as doc:
            self.assertTrue(doc.needs_pass)
            self.assertTrue(doc.authenticate("sample"))
            self.assertRegex(doc.metadata["encryption"], "256.*AES|AES.*256")
        with self.assertRaises(ValueError):
            run_job("security", [secure], original, {"protect": False, "password": "invalid"})
        self.assertFalse(original.exists())
        run_job("security", [secure], original, {"protect": False, "password": "sample"})
        reader = PdfReader(original)
        self.assertFalse(reader.is_encrypted)
        self.assertIn("Slide 3", reader.pages[2].extract_text())

    def test_four_slide_handout(self):
        out = self.folder / "four.pdf"
        run_job("handout", [self.source], out, {"per_sheet": 4})
        doc = PdfReader(out)
        self.assertEqual(len(doc.pages), 1)
        for i in range(1, 4):
            self.assertIn(f"Slide {i}", doc.pages[0].extract_text())

    def test_zip_and_single_outputs_leave_no_loose_files(self):
        archive = self.folder / "sections.zip"
        result = run_job("split", [self.source], archive, {"cut_points": [1]}, delivery="zip")
        self.assertEqual(result["paths"], [str(archive)])
        with ZipFile(archive) as z:
            self.assertEqual([len(PdfReader(BytesIO(z.read(name))).pages) for name in z.namelist()], [1, 2])
        one = self.folder / "excerpt.pdf"
        run_job("split", [self.source], one, {"ranges": [[3, 3], [1, 1]], "combine": True}, delivery="single")
        self.assertEqual([p.extract_text().strip() for p in PdfReader(one).pages], ["Slide 3", "Slide 1"])
        images = self.folder / "pages.zip"
        run_job("images", [self.source], images, {"range_str": "2-3"}, delivery="zip")
        with ZipFile(images) as z:
            self.assertEqual(z.namelist(), ["lecture_page_2.png", "lecture_page_3.png"])
        png = self.folder / "image.png"
        run_job("images", [self.source], png, {"range_str": "1"}, delivery="single")
        with Image.open(png) as image:
            self.assertEqual(image.format, "PNG")
        self.assertEqual(set(self.folder.iterdir()), {self.source, archive, one, images, png})

    def test_no_source_overwrite_invalid_range_or_redundant_output(self):
        before = self.source.read_bytes()
        with self.assertRaises(ValueError):
            run_job("stamp", [self.source], self.source, {}, replace_existing=True)
        self.assertEqual(self.source.read_bytes(), before)
        self.assertEqual(parse_page_ranges("2–3,5-", 7), [(2, 3), (5, 7)])
        dest = self.folder / "invalid.pdf"
        for invalid in ("99", "-1,3-1", "0", "1,,3", "1-2-3", "four"):
            with self.assertRaises(ValueError):
                run_job("stamp", [self.source], dest, {"range_str": invalid})
        result = run_job("compress", [self.source], dest, {"target_size_mb": 2})
        self.assertFalse(result["paths"])
        self.assertEqual(set(self.folder.iterdir()), {self.source})

    def test_numbers_and_watermarks_honor_rotation_and_range(self):
        dest = self.folder / "numbered.pdf"
        run_job("stamp", [self.source], dest, {"position": "right", "start": 12,
                                               "watermark": "DRAFT", "range_str": "2-3"})
        with pymupdf.open(dest) as doc:
            self.assertNotIn("DRAFT", doc[0].get_text())
            for i in (1, 2):
                page = doc[i]
                words = {w[4]: pymupdf.Rect(w[:4]) * page.rotation_matrix for w in page.get_text("words")}
                number = words[str(11 + i)]
                self.assertGreater(number.x0, page.rect.width * .8)
                self.assertGreater(number.y0, page.rect.height * .8)
                self.assertTrue(page.rect.contains(number))
                self.assertAlmostEqual((words["DRAFT"].x0 + words["DRAFT"].x1) / 2,
                                       page.rect.width / 2, delta=1)
            self.assertIn("Slide 2", doc[1].get_text())
        with pymupdf.open(self.source) as doc:
            self.assertNotIn("DRAFT", doc[1].get_text())

    def test_split_collision_preserves_existing_file(self):
        existing = self.folder / "lecture_page_2.pdf"
        existing.write_bytes(b"previous file")
        with self.assertRaises(ValueError):
            run_job("split", [self.source], self.folder, {})
        self.assertEqual(existing.read_bytes(), b"previous file")
        self.assertFalse((self.folder / "lecture_page_1.pdf").exists())


if __name__ == "__main__":
    unittest.main()
