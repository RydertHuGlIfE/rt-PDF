import tempfile
import unittest
from pathlib import Path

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
        writer.add_outline_item("Lecture", 0)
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

    def test_split_collision_preserves_existing_file(self):
        existing = self.folder / "lecture_page_2.pdf"
        existing.write_bytes(b"previous file")
        with self.assertRaises(ValueError):
            run_job("split", [self.source], self.folder, {})
        self.assertEqual(existing.read_bytes(), b"previous file")
        self.assertFalse((self.folder / "lecture_page_1.pdf").exists())


if __name__ == "__main__":
    unittest.main()
