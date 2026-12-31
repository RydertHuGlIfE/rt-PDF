"""Local certificate signing. Import this module only when the user chooses Sign."""
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import pymupdf
from pyhanko.pdf_utils import generic
from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
from pyhanko.pdf_utils.layout import BoxConstraints
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.sign import fields, signers
from pyhanko.stamp import TextStamp, TextStampStyle
from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QVBoxLayout, QWidget,
)

from rt_pdf.editing.recovery import version
from rt_pdf.ui.appearance import style
from rt_pdf.ui.material import ComboField, FORM, ShapeButton


def load_identity(path, password):
    secret = password.encode("utf-8") or None
    try:
        if hasattr(signers.SimpleSigner, "load_pkcs12_data"):
            signer = signers.SimpleSigner.load_pkcs12_data(
                Path(path).read_bytes(), other_certs=[], passphrase=secret)
        else:
            signer = signers.SimpleSigner.load_pkcs12(str(path), passphrase=secret)
        if signer is None:
            raise ValueError("Invalid certificate")
    except (ValueError, TypeError, AttributeError) as error:
        raise ValueError("Check the password and choose a .p12 or .pfx with a private key.") from error
    cert = signer.signing_cert
    if not cert.not_valid_before <= datetime.now(timezone.utc) <= cert.not_valid_after:
        raise ValueError("This certificate has expired or is not yet valid.")
    usage = cert.key_usage_value
    if usage is not None and not {"digital_signature", "non_repudiation"} & usage.native:
        raise ValueError("This certificate does not permit signing documents.")
    return signer


class _UprightStamp(TextStamp):
    def as_form_xobject(self):
        appearance = super().as_form_xobject()
        # Counter-rotate the appearance inside the PDF widget before signing.
        width, height = self.box.width, self.box.height
        matrix = {
            90: (0, 1, -1, 0, height, 0),
            180: (-1, 0, 0, -1, width, height),
            270: (0, -1, 1, 0, 0, width),
        }[self.style.rotation]
        appearance[generic.pdf_name("/Matrix")] = generic.ArrayObject(
            generic.NumberObject(n) for n in matrix)
        return appearance


@dataclass(frozen=True)
class _StampStyle(TextStampStyle):
    rotation: int = 0

    def create_stamp(self, writer, box, text_params):
        if not self.rotation:
            return super().create_stamp(writer, box, text_params)
        if self.rotation in (90, 270):
            box = BoxConstraints(width=box.height, height=box.width)
        return _UprightStamp(writer, self, text_params=text_params, box=box)


def _write_signature(source, output, signer, page_index, box, field, reason, rotation):
    with source.open("rb") as stream, output.open("xb") as result:
        writer = IncrementalPdfFileWriter(stream)
        available = {name: (value, ref) for name, value, ref in fields.enumerate_sig_fields(writer)}
        spec = None
        if field:
            if field not in available or available[field][0] is not None:
                raise ValueError("This signature field is no longer available.")
            # Never let a PDF choose a remote timestamp server for us.
            seed = available[field][1].get_object().get("/SV")
            if seed and "/TimeStamp" in seed.get_object():
                raise ValueError("Timestamp servers are unsupported in offline signing.")
        else:
            number = 1
            while f"Signature{number}" in available:
                number += 1
            field = f"Signature{number}"
            spec = fields.SigFieldSpec(field, on_page=page_index, box=box)
        meta = signers.PdfSignatureMetadata(
            field_name=field, reason=reason or None, subfilter=fields.SigSeedSubFilter.PADES)
        stamp = _StampStyle(
            rotation=rotation,
            stamp_text="Digitally signed by %(signer)s\n%(ts)s", border_width=1,
            border_color=(0.33, 0.21, 0.51), timestamp_format="%Y-%m-%d %H:%M %z")
        signers.PdfSigner(meta, signer, stamp_style=stamp, new_field_spec=spec).sign_pdf(
            writer, existing_fields_only=spec is None, output=result)


def sign_copy(viewer, output, signer, *, source_version, page_index, placement=None,
              field=None, reason=""):
    source = Path(viewer.current_pdf_path)
    output = Path(output)
    if output.resolve() == source.resolve() or (output.exists() and output.samefile(source)):
        raise ValueError("Choose a different filename to keep the original PDF.")
    if version(source) != source_version:
        raise ValueError("The original PDF changed on disk. Reopen it before signing.")
    viewer.inline_editor.commit()
    edited = viewer.text_manager.has_pending_edits() or bool(viewer.ann_manager.undo_stack)
    # Preserve the original byte ranges for co-signing. A full rewrite of a
    # previously signed PDF would invalidate the earlier signatures.
    with TemporaryDirectory(dir=output.parent) as temp:
        prepared = source
        box = None
        rotation = 0
        if edited:
            with source.open("rb") as stream:
                if any(fields.enumerate_sig_fields(PdfFileReader(stream), filled_status=True)):
                    raise ValueError("Undo edits before co-signing an already signed PDF.")
        if placement is not None:
            # MuPDF's transformation matrix includes crop offsets at rotation 0.
            # Use a separate read of the page so its saved rotation never changes.
            with pymupdf.open(source) as doc:
                page = doc[page_index]
                rotation = page.rotation
                bounds = pymupdf.Rect(placement) * page.derotation_matrix
                if rotation:
                    page.set_rotation(0)
                box = tuple(round(v) for v in bounds * ~page.transformation_matrix)
        if edited:
            with pymupdf.open(source) as doc:
                viewer.ann_manager.apply_to_document(doc, viewer.text_manager)
                prepared = Path(temp) / "edited.pdf"
                doc.save(prepared)
        staged = Path(temp) / "signed.pdf"
        _write_signature(prepared, staged, signer, page_index, box, field, reason, rotation)
        if version(source) != source_version:
            raise ValueError("The PDF changed while signing. Reopen it and try again.")
        staged.replace(output)


class Placement(QWidget):
    """The displayed page and the stamp use the viewer's rotated page coordinates."""

    def __init__(self, viewer, index):
        super().__init__()
        self.size_pt = viewer.doc.pagePointSize(index)
        size = self.size_pt.toSize().scaled(QSize(290, 350), Qt.KeepAspectRatio)
        self.setFixedSize(size)
        self.setCursor(Qt.CrossCursor)
        image = viewer.render_page(index, size)
        self.preview = QPixmap(size)
        with QPainter(self.preview) as painter:
            viewer.draw_page(painter, index, self.rect(), image, presenting=True)
        width = min(210, self.size_pt.width() * .55, self.size_pt.height() * 1.5)
        self.box = QRectF(0, 0, width, width * .27)
        self.box.moveRight(self.size_pt.width() * .95)
        self.box.moveBottom(self.size_pt.height() * .95)

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.drawPixmap(0, 0, self.preview)
            if self.isEnabled():
                sx, sy = self.width() / self.size_pt.width(), self.height() / self.size_pt.height()
                rect = QRectF(self.box.left()*sx, self.box.top()*sy,
                              self.box.width()*sx, self.box.height()*sy)
                painter.setPen(QPen(QColor("#57378a"), 1.5))
                painter.setBrush(QColor(225, 211, 255, 218))
                painter.drawRoundedRect(rect, 3, 3)
                if rect.width() >= 80 and rect.height() >= 18:
                    painter.drawText(rect, Qt.AlignCenter, "Signature")

    def mousePressEvent(self, event):
        if event.buttons() & Qt.LeftButton:
            x = event.position().x() * self.size_pt.width() / self.width()
            y = event.position().y() * self.size_pt.height() / self.height()
            self.box.moveLeft(max(0, min(x - self.box.width()/2, self.size_pt.width() - self.box.width())))
            self.box.moveTop(max(0, min(y - self.box.height()/2, self.size_pt.height() - self.box.height())))
            self.update()

    mouseMoveEvent = mousePressEvent


class SignDialog(QDialog):
    def __init__(self, viewer, source_version):
        super().__init__(viewer)
        self.viewer = viewer
        self.source = Path(viewer.current_pdf_path)
        self.source_version = source_version
        self.page = viewer.current_page
        self.output = None
        self.setWindowTitle("Digitally sign PDF")
        style(self, FORM)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(14)
        title = QLabel("Sign a copy")
        title.setObjectName("Title")
        layout.addWidget(title)
        body = QHBoxLayout()
        body.setSpacing(22)
        layout.addLayout(body)
        left = QVBoxLayout()
        left.setSpacing(8)
        body.addLayout(left)
        self.preview = Placement(viewer, self.page)
        left.addWidget(self.preview, 0, Qt.AlignCenter)
        self.hint = QLabel("Click or drag to place the signature")
        self.hint.setAlignment(Qt.AlignCenter)
        self.hint.setObjectName("Muted")
        left.addWidget(self.hint)
        form = QVBoxLayout()
        form.setSpacing(8)
        body.addLayout(form)
        form.addWidget(QLabel("Signing certificate"))
        self.certificate = QLineEdit()
        self.certificate.setPlaceholderText("PKCS#12 (.p12 or .pfx)")
        self.certificate.setAccessibleName("Certificate file")
        self.certificate.setMinimumWidth(214)
        browse = QPushButton("Browse…")
        browse.setAutoDefault(False)
        browse.clicked.connect(self.choose_certificate)
        row = QHBoxLayout()
        row.addWidget(self.certificate)
        row.addWidget(browse)
        form.addLayout(row)
        self.password = QLineEdit()
        self.password.setAccessibleName("Certificate password")
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setPlaceholderText("Certificate password")
        form.addWidget(self.password)
        form.addWidget(QLabel("Signature field"))
        self.target = ComboField()
        self.target.setAccessibleName("Signature field")
        with self.source.open("rb") as stream:
            reader = PdfFileReader(stream)
            for name, _, _ in fields.enumerate_sig_fields(reader, filled_status=False):
                self.target.addItem(name, name)
        self.target.addItem(f"New stamp on page {self.page + 1}", None)
        self.target.addItem("Invisible signature", None)
        self.target.currentIndexChanged.connect(self.update_target)
        self.update_target()
        form.addWidget(self.target)
        self.reason = QLineEdit()
        self.reason.setPlaceholderText("Reason for signing (optional)")
        self.reason.setAccessibleName("Reason for signing")
        form.addWidget(self.reason)
        info = QLabel("The copy includes your edits and public certificate. Your private key and password stay local.")
        info.setWordWrap(True)
        info.setObjectName("Muted")
        form.addWidget(info)
        form.addStretch()
        self.error = QLabel()
        self.error.setTextFormat(Qt.PlainText)
        self.error.setWordWrap(True)
        self.error.hide()
        layout.addWidget(self.error)
        actions = QHBoxLayout()
        actions.addStretch()
        cancel = ShapeButton("Cancel")
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        self.submit = ShapeButton("Sign and save copy…", symbol="signature", filled=True)
        self.submit.clicked.connect(self.save)
        actions.addWidget(self.submit)
        layout.addLayout(actions)

    def update_target(self):
        visible = self.target.currentIndex() == self.target.count() - 2
        self.preview.setEnabled(visible)
        self.hint.setText("Click or drag to place the signature" if visible
                          else "Existing field" if self.target.currentData() else "No visible stamp")

    def choose_certificate(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose certificate", "",
                                              "PKCS#12 files (*.p12 *.pfx *.P12 *.PFX)")
        if path:
            self.certificate.setText(path)
            self.password.clear()
            self.password.setFocus()

    def done(self, result):
        self.password.clear()
        super().done(result)

    def save(self):
        self.error.hide()
        try:
            keyfile = Path(self.certificate.text().strip()).expanduser()
            if not keyfile.is_file():
                raise ValueError("Choose a .p12 or .pfx certificate file.")
            signer = load_identity(keyfile, self.password.text())
            self.password.clear()
            default = self.source.with_name(self.source.stem + "_signed.pdf")
            path, _ = QFileDialog.getSaveFileName(self, "Save signed PDF", str(default), "PDF files (*.pdf)")
            if not path:
                return
            output = Path(path if path.lower().endswith(".pdf") else path + ".pdf")
            if str(output) != path and output.exists():
                raise ValueError(f"{output.name} already exists. Choose a different filename.")
            if output.exists() and output.samefile(keyfile):
                raise ValueError("Choose a different file from the certificate.")
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                sign_copy(self.viewer, output, signer, source_version=self.source_version,
                          page_index=self.page, field=self.target.currentData(),
                          placement=self.preview.box.getCoords() if self.preview.isEnabled() else None,
                          reason=self.reason.text().strip())
            finally:
                QApplication.restoreOverrideCursor()
        except Exception as error:
            self.password.clear()
            self.error.setText(str(error))
            self.error.show()
            return
        self.output = output
        self.accept()
