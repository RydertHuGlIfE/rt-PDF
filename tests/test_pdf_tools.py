import tempfile
import unittest
from pathlib import Path

import pymupdf
from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from pdf_compression import compress_pdf, compress_pdf_to_target
from tool_jobs import run_job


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

    def test_split_collision_preserves_existing_file(self):
        existing = self.folder / "lecture_page_2.pdf"
        existing.write_bytes(b"previous file")
        with self.assertRaises(ValueError):
            run_job("split", [self.source], self.folder, {})
        self.assertEqual(existing.read_bytes(), b"previous file")
        self.assertFalse((self.folder / "lecture_page_1.pdf").exists())


if __name__ == "__main__":
    unittest.main()
