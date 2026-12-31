"""Embedded recordings and real, disposable PKCS#12 signatures."""
from datetime import datetime, timedelta, timezone
import io
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import wave

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pymupdf
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from PySide6.QtCore import QRectF, QSettings, QSize, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from rt_pdf.app import PDFReader
from rt_pdf.editing.signing import load_identity, SignDialog, sign_copy
from rt_pdf.reader.audio import Recording


def identity():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Test Signer")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=1))
            .sign(key, hashes.SHA256()))
    return pkcs12.serialize_key_and_certificates(
        b"Disposable", key, cert, None, serialization.BestAvailableEncryption(b"example"))


def attach_audio(doc, page):
    samples = (0, 500, 1000, 500, 0, -500, -1000, -500)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setparams((1, 2, 8000, 0, "NONE", ""))
        wav.writeframes(struct.pack("<8h", *samples) * 2000)
    stream = doc.get_new_xref()
    doc.update_object(stream, "<< /Type /Sound /R 8000 /C 1 /B 16 /E /Signed >>")
    doc.update_stream(stream, struct.pack(">8h", *samples) * 2000)
    speaker = page.add_text_annot((40, 90), "Tone")
    doc.xref_set_key(speaker.xref, "Subtype", "/Sound")
    doc.xref_set_key(speaker.xref, "Name", "/Speaker")
    doc.xref_set_key(speaker.xref, "Sound", f"{stream} 0 R")
    doc.xref_set_key(speaker.xref, "AP", "null")
    page.add_file_annot((40, 135), buf.getvalue(), "voice.wav")
    doc.embfile_add("recording-1", buf.getvalue(), filename="sample.wav", ufilename="sample.wav")
    doc.embfile_add("readme.txt", b"Not audio")
    return buf.getvalue()


class DocumentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.pfx = identity()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope, tmp.name)
        self.source = self.root / "original.pdf"
        self.key = self.root / "identity.p12"
        self.key.write_bytes(self.pfx)
        self.output = self.root / "signed.pdf"
        with pymupdf.open() as doc:
            page = doc.new_page(width=500, height=700)
            page.insert_text((48, 56), "Lecture notes", fontsize=16)
            self.wav = attach_audio(doc, page)
            doc.save(self.source)
        self.window = PDFReader()
        self.addCleanup(self.window.deleteLater)
        self.addCleanup(self.window.close)
        self.window.show()
        self.page = self.window.open_document(str(self.source))
        self.viewer = self.page.viewer
        QTest.qWait(30)

    def verify(self, path, count=1):
        with pymupdf.open(path) as doc:
            self.assertEqual(sum(bool(w.is_signed) for p in doc for w in p.widgets()), count)
        if shutil.which("pdfsig"):
            result = subprocess.run(["pdfsig", "-nocert", str(path)], capture_output=True,
                                    text=True, timeout=10, env=dict(os.environ, LC_ALL="C"))
            self.assertEqual(result.stdout.count("Signature is Valid"), count, result.stdout)
            self.assertIn("Total document signed", result.stdout)

    def test_recording_types_pcm_conversion_and_reject_playlists(self):
        recordings = self.viewer.ann_manager.recordings
        self.assertEqual([c.name for c in recordings], ["Tone", "voice.wav", "sample.wav"])
        for clip in recordings:
            self.assertEqual(clip.read(self.source), self.wav)
        self.assertIsNone(self.window.audio_dialog)
        with self.assertRaises(ValueError):
            Recording("readme.txt").read(self.source)
        self.window.new_tab()
        self.assertFalse(self.window.btn_audio.isVisible())
        self.assertFalse(self.window.btn_sign.isVisible())

    def test_speaker_click_decodes_pauses_seeks_and_closes(self):
        from PySide6 import QtMultimedia as media
        if not hasattr(media, "QAudioBufferOutput"):
            self.skipTest("Decoded buffer capture requires Qt 6.8+")
        # Capture decoded samples without ever sending sound to a speaker.
        with patch.object(media, "QAudioOutput", return_value=None):
            self.window.btn_audio.click()
        dialog = self.window.audio_dialog
        sink = media.QAudioBufferOutput()
        dialog.player.setAudioBufferOutput(sink)
        frames = []
        sink.audioBufferReceived.connect(
            lambda b: frames.append(b.data().tobytes()) if b.isValid() else None)
        self.assertEqual(dialog.player.playbackState(), media.QMediaPlayer.StoppedState)
        for index in range(3):
            dialog.track.setCurrentIndex(index)
            frames.clear()
            if index == 0:
                button = self.viewer.ann_manager.recordings[index].rect
                pos = self.viewer._page_to_screen_rect(0, button).center().toPoint()
                QTest.mouseClick(self.viewer.viewport(), Qt.LeftButton, pos=pos)
            else:
                dialog.play.click()
            for _ in range(100):
                QTest.qWait(15)
                if frames:
                    break
            self.assertTrue(frames, dialog.error.text())
            self.assertTrue(any(frames[0]))
            self.assertEqual(dialog.player.duration(), 2000)
            dialog.play.click()
            self.assertEqual(dialog.player.playbackState(), media.QMediaPlayer.PausedState)
            dialog.seek.sliderMoved.emit(900)
            self.assertAlmostEqual(dialog.player.position(), 900, delta=100)
            dialog.play.click()
        self.window.new_tab()
        self.assertIsNone(self.window.audio_dialog)
        self.assertEqual(dialog.player.playbackState(), media.QMediaPlayer.StoppedState)

    def test_sign_shortcut_unsaved_edits_and_reopen(self):
        original = self.source.read_bytes()
        self.viewer.edit_note(0, "Keep my note")
        QTest.keyClick(self.viewer, Qt.Key_T)
        pos = self.viewer._page_to_screen_rect(0, QRectF(49, 48, 15, 3)).center().toPoint()
        QTest.mouseClick(self.viewer.viewport(), Qt.LeftButton, pos=pos)
        self.assertTrue(self.viewer.inline_editor.isVisible())
        self.viewer.inline_editor.edit.setText("Edited before signing")

        def submit(dialog):
            dialog.certificate.setText(str(self.key))
            dialog.password.setText("example")
            dialog.reason.setText("Reviewed")
            dialog.show()
            QTest.mouseClick(dialog.preview, Qt.LeftButton, pos=dialog.preview.rect().center())
            dialog.submit.click()
            self.assertEqual(dialog.password.text(), "")
            self.assertEqual(dialog.output, self.output, dialog.error.text())
            return dialog.result()
        with patch.object(QFileDialog, "getSaveFileName", return_value=(str(self.output), "")), \
                patch.object(SignDialog, "exec", submit), patch.object(QMessageBox, "warning") as warning:
            QTest.keyClick(self.viewer, Qt.Key_D, Qt.ControlModifier | Qt.ShiftModifier)
        warning.assert_not_called()
        self.verify(self.output)
        self.assertEqual(self.source.read_bytes(), original)
        self.assertTrue(self.page.property("dirty"))
        signed = self.window.pages.currentWidget().viewer
        self.assertEqual(signed.current_pdf_path, str(self.output))
        self.assertTrue(signed.ann_manager.has_signatures)
        self.assertIn("Edited before signing", signed.page_text(0).text)
        self.assertEqual(signed.ann_manager.recordings[0].read(self.output), self.wav)
        self.assertIn("Keep my note", [s.text for s in signed.ann_manager.pages_annotations[0]])
        box = signed.ann_manager.signature_rects[0][0]
        self.assertAlmostEqual(box.x0 + box.x1, 500, delta=8)
        self.assertAlmostEqual(box.y0 + box.y1, 700, delta=8)
        result = signed.render_page(0, QSize(500, 700))
        self.assertTrue(any(result.pixelColor(x, 350).value() < 200 for x in range(140, 360)))
        self.assertFalse(signed.save_document(str(self.output)))
        copy = self.root / "copy.pdf"
        self.assertTrue(signed.save_document(str(copy)))
        self.assertEqual(self.output.read_bytes(), copy.read_bytes())

    def test_stamp_stays_upright_on_cropped_rotated_page(self):
        path = self.root / "cropped.pdf"
        with pymupdf.open() as doc:
            page = doc.new_page(width=600, height=780)
            page.set_cropbox(pymupdf.Rect(45, 50, 545, 650))
            page.set_rotation(90)
            doc.save(path)
        tab = self.window.open_document(str(path))
        placement = (70, 140, 280, 197)
        sign_copy(tab.viewer, self.output, load_identity(self.key, "example"),
                  source_version=tab.draft.source, page_index=0, placement=placement)
        self.verify(self.output)
        signed = self.window.open_document(str(self.output))
        self.assertEqual(tuple(signed.viewer.ann_manager.signature_rects[0][0]), placement)
        with pymupdf.open(self.output) as doc:
            page = doc[0]
            self.assertEqual(page.rotation, 90)
            field = next(page.widgets())
            self.assertEqual(doc.xref_get_key(field.xref, "AP/N/Matrix")[0], "array")

    def test_existing_field_and_incremental_cosigning(self):
        form = self.root / "form.pdf"
        with pymupdf.open(self.source) as doc:
            page = doc[0]
            field = pymupdf.Widget()
            field.field_type = pymupdf.PDF_WIDGET_TYPE_SIGNATURE
            field.field_name = "Reviewer"
            field.rect = pymupdf.Rect(20, 500, 240, 550)
            page.add_widget(field)
            doc.save(form)
        page = self.window.open_document(str(form))
        self.assertFalse(page.viewer.ann_manager.has_signatures)
        dialog = SignDialog(page.viewer, page.draft.source)
        self.assertEqual(dialog.target.currentData(), "Reviewer")
        dialog.reject()
        signer = load_identity(self.key, "example")
        sign_copy(page.viewer, self.output, signer, page_index=0, field="Reviewer",
                  source_version=page.draft.source)
        self.verify(self.output)
        signed = self.window.open_document(str(self.output))
        second = self.root / "twice.pdf"
        sign_copy(signed.viewer, second, signer, page_index=0, source_version=signed.draft.source)
        self.assertTrue(second.read_bytes().startswith(self.output.read_bytes()))
        self.verify(second, 2)
        signed.viewer.edit_note(0, "Would invalidate the first signature")
        with self.assertRaisesRegex(ValueError, "Undo edits"):
            sign_copy(signed.viewer, second, signer, page_index=0, source_version=signed.draft.source)
        self.verify(second, 2)

    def test_bad_password_changed_source_and_failed_signing_preserve_files(self):
        with self.assertRaisesRegex(ValueError, "password"):
            load_identity(self.key, "incorrect")
        signer = load_identity(self.key, "example")
        self.output.write_bytes(b"existing")
        with self.assertRaisesRegex(ValueError, "different filename"):
            sign_copy(self.viewer, self.source, signer, page_index=0, source_version=self.page.draft.source)
        with self.assertRaisesRegex(ValueError, "no longer available"):
            sign_copy(self.viewer, self.output, signer, page_index=0, field="Missing",
                      source_version=self.page.draft.source)
        with self.source.open("ab") as f:
            f.write(b"\n")
        with self.assertRaisesRegex(ValueError, "changed on disk"):
            sign_copy(self.viewer, self.output, signer, page_index=0, source_version=self.page.draft.source)
        self.assertEqual(self.output.read_bytes(), b"existing")
