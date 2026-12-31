"""Index PDF recordings without loading media bytes or starting an audio device."""
from dataclasses import dataclass
from pathlib import Path
from struct import pack

from PySide6.QtCore import QBuffer, QIODevice, QRectF, Qt, QUrl
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QSlider, QVBoxLayout

from rt_pdf.ui.appearance import style
from rt_pdf.ui.material import ComboField, FORM, ShapeButton


@dataclass
class Recording:
    name: str
    page: int | None = None
    xref: int = 0
    rect: QRectF | None = None
    sound: bool = False
    attachment_key: str | None = None

    def read(self, path):
        import pymupdf

        with pymupdf.open(path) as doc:
            if self.page is None:
                data = doc.embfile_get(self.attachment_key or self.name)
            else:
                page = doc[self.page]
                annot = page.load_annot(self.xref)
                if self.sound:
                    return _wave(annot.get_sound())
                data = annot.get_file()

        # Accept audio containers only. Never resolve a PDF filename, URL or playlist.
        if (data.startswith((b"ID3", b"fLaC", b"OggS"))
                or (data.startswith(b"RIFF") and data[8:12] == b"WAVE")
                or (data.startswith(b"FORM") and data[8:12] in (b"AIFF", b"AIFC"))
                or (data[4:8] == b"ftyp" and self.name.lower().endswith(".m4a"))
                or (len(data) > 2 and data[0] == 255 and data[1] & 0xe0 == 0xe0)):
            return data
        raise ValueError("This attachment is not a supported audio recording.")


def audio_filename(name):
    return Path(name or "").suffix.lower() in {
        ".wav", ".mp3", ".ogg", ".opus", ".flac", ".aac", ".m4a", ".aif", ".aiff"}


def _wave(sound):
    """Wrap PDF Sound samples in a WAV header for Qt's in-memory decoder."""
    rate = int(sound["rate"])
    channels = sound.get("channels", 1)
    bits = sound.get("bps", 8)
    encoding = sound.get("encoding", "Raw")
    samples = sound["stream"]
    if (sound.get("compression") or encoding not in ("Raw", "Signed", "muLaw", "ALaw")
            or bits not in (8, 16) or channels not in (1, 2) or not 1 <= rate <= 384000):
        raise ValueError("Unsupported PDF sound encoding.")
    frame = channels * (bits // 8)
    fmt = {"muLaw": 7, "ALaw": 6}.get(encoding, 1)
    if not samples or len(samples) % frame or (fmt != 1 and bits != 8):
        raise ValueError("Invalid PDF audio samples.")
    # PDF uses big endian. WAV PCM uses unsigned 8-bit and signed little-endian 16-bit.
    if bits == 16:
        data = bytearray(len(samples))
        data[::2], data[1::2] = samples[1::2], samples[::2]
        if encoding == "Raw":
            data[1::2] = data[1::2].translate(_FLIP_SIGN)
        samples = data
    elif encoding == "Signed":
        samples = samples.translate(_FLIP_SIGN)
    return pack("<4sI8sIHHIIHH4sI", b"RIFF", 36 + len(samples), b"WAVEfmt ", 16,
                fmt, channels, rate, rate * frame, frame, bits, b"data", len(samples)) + samples


_FLIP_SIGN = bytes(i ^ 128 for i in range(256))


def _time(ms):
    return "%d:%02d" % divmod(ms // 1000, 60)


class AudioDialog(QDialog):
    """Non-modal player, scoped to one open PDF."""

    def __init__(self, viewer):
        super().__init__(viewer)
        from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

        self.setWindowTitle("Embedded audio")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setMinimumWidth(380)
        style(self, FORM)
        self.path = viewer.current_pdf_path
        self.clips = viewer.ann_manager.recordings
        self.player = QMediaPlayer(self)
        self.output = QAudioOutput(self)
        self.player.setAudioOutput(self.output)
        self.buffer = QBuffer(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)
        self.track = ComboField()
        self.track.setMinimumContentsLength(18)
        self.track.setSizeAdjustPolicy(ComboField.AdjustToMinimumContentsLengthWithIcon)
        self.track.setAccessibleName("Recording")
        for clip in self.clips:
            prefix = f"Page {clip.page + 1}" if clip.page is not None else "Attachment"
            self.track.addItem(f"{prefix}  ·  {clip.name}")
        layout.addWidget(self.track)
        self.seek = QSlider(Qt.Horizontal)
        self.seek.setAccessibleName("Playback position")
        self.seek.setRange(0, 0)
        layout.addWidget(self.seek)
        row = QHBoxLayout()
        self.play = ShapeButton("Play", filled=True)
        self.play.clicked.connect(self.toggle)
        row.addWidget(self.play)
        self.elapsed = QLabel("0:00 / 0:00")
        row.addWidget(self.elapsed)
        row.addStretch()
        close = ShapeButton("Close")
        close.clicked.connect(self.close)
        row.addWidget(close)
        layout.addLayout(row)
        self.error = QLabel()
        self.error.setTextFormat(Qt.PlainText)
        self.error.setWordWrap(True)
        self.error.hide()
        layout.addWidget(self.error)
        self.track.currentIndexChanged.connect(self.reset)
        self.seek.sliderMoved.connect(self.player.setPosition)
        self.player.durationChanged.connect(self.seek.setMaximum)
        self.player.positionChanged.connect(self.update_position)
        self.player.errorOccurred.connect(lambda _, message: self.fail(message))
        self.player.playbackStateChanged.connect(
            lambda state: self.play.setText("Pause" if state == QMediaPlayer.PlayingState else "Play"))
        self.finished.connect(self.reset)
        viewer.documentLoaded.connect(self.close)

    def update_position(self, position):
        if not self.seek.isSliderDown():
            self.seek.setValue(position)
        self.elapsed.setText(f"{_time(position)} / {_time(self.player.duration())}")

    def reset(self):
        self.player.stop()
        self.player.setSource(QUrl())
        self.buffer.close()
        self.buffer.setData(b"")
        self.seek.setRange(0, 0)
        self.update_position(0)
        self.error.hide()

    def fail(self, message):
        self.error.setText(message or "Could not play this recording.")
        self.error.show()

    def toggle(self):
        if self.player.isPlaying():
            self.player.pause()
            return
        if self.output and self.output.device().isNull():
            self.fail("No audio output available. Connect a speaker or headphones and try again.")
            return
        if not self.buffer.isOpen():
            try:
                data = self.clips[self.track.currentIndex()].read(self.path)
            except Exception as error:
                self.fail(str(error))
                return
            self.buffer.setData(data)
            self.buffer.open(QIODevice.ReadOnly)
            self.player.setSourceDevice(self.buffer, QUrl())
        self.player.play()
