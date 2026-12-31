"""Dark Material surfaces and controls shared by the desktop reader."""
from PySide6.QtCore import Qt, QRectF, QSize, QVariantAnimation, QEasingCurve
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPalette, QPen, QIcon
from PySide6.QtWidgets import QComboBox, QListView, QProxyStyle, QPushButton, QSlider, QStyle, QWidget

from rt_pdf.ui.appearance import ink, theme

SURFACE = "#151219"
LOW = "#1d1923"
CONTAINER = "#25212e"
HIGH = "#302a3c"
HIGHEST = "#3a3349"
TONAL = "#493968"
PRIMARY = "#cfb4ff"
ON_PRIMARY = "#35155e"
TEXT = "#f1eaf8"
MUTED = "#cac0d7"
OUTLINE = "#51475f"
PEACH = "#ffc1aa"
PINK = "#ffb4ce"


class WindowOpacityLayer(QWidget):
    """Apply alpha to the dirty region of Qt's translucent backing store."""

    def __init__(self, window):
        super().__init__(window)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.hide()
        self.mask_color = QColor(0, 0, 0)

    def set_transparency(self, percent):
        if not percent:
            self.hide()
            return
        self.mask_color.setAlpha(round(255 * (1 - percent / 100)))
        if self.isHidden():
            self.setGeometry(self.parentWidget().rect())
            self.raise_()
            self.show()
        self.update()

    def paintEvent(self, event):
        # This child paints last. Scale the existing pixels in place, without
        # taking screenshots or rendering the PDF into a second full-size image.
        with QPainter(self) as painter:
            painter.setCompositionMode(QPainter.CompositionMode_DestinationIn)
            painter.fillRect(event.rect(), self.mask_color)


class ReaderStyle(QProxyStyle):
    """Match the built-in Qt dialogs to the document controls."""

    glyphs = {
        QStyle.SP_ArrowBack: "back", QStyle.SP_ArrowForward: "forward",
        QStyle.SP_FileDialogBack: "back", QStyle.SP_FileDialogToParent: "up",
        QStyle.SP_FileDialogNewFolder: "new_folder", QStyle.SP_FileDialogListView: "tools",
        QStyle.SP_FileDialogDetailedView: "list", QStyle.SP_ComputerIcon: "desktop",
        QStyle.SP_DirIcon: "folder", QStyle.SP_FileIcon: "document",
        QStyle.SP_DirHomeIcon: "home", QStyle.SP_DirClosedIcon: "folder",
        QStyle.SP_MessageBoxInformation: "info", QStyle.SP_MessageBoxQuestion: "question",
        QStyle.SP_MessageBoxWarning: "warning", QStyle.SP_MessageBoxCritical: "warning",
    }

    def standardIcon(self, which, option=None, widget=None):
        if which in self.glyphs:
            from rt_pdf.ui.icons import icon
            color = PINK if which == QStyle.SP_MessageBoxCritical else PRIMARY
            return icon(self.glyphs[which], color)
        return super().standardIcon(which, option, widget)


def setup(app):
    app.setStyle(ReaderStyle("Fusion"))
    # Use local typefaces, including the user's configured sans fallback.
    font = app.font()
    font.setFamilies(["Roboto Flex", "Roboto", "Adwaita Sans", "Noto Sans", "sans-serif"])
    font.setPixelSize(14)
    app.setFont(font)
    theme.load()
    apply_palette(app)


def apply_palette(app):
    palette = app.palette()
    for role, color in (
        (QPalette.Window, SURFACE), (QPalette.WindowText, TEXT),
        (QPalette.Base, LOW), (QPalette.AlternateBase, CONTAINER),
        (QPalette.ToolTipBase, HIGH), (QPalette.ToolTipText, TEXT),
        (QPalette.Text, TEXT), (QPalette.Button, HIGH), (QPalette.ButtonText, TEXT),
        (QPalette.BrightText, "#ffffff"), (QPalette.Highlight, TONAL),
        (QPalette.HighlightedText, TEXT), (QPalette.PlaceholderText, "#b4a9c2"),
        (QPalette.Link, PRIMARY), (QPalette.LinkVisited, ON_PRIMARY),
        (QPalette.Mid, OUTLINE), (QPalette.Midlight, HIGHEST),
    ):
        palette.setColor(role, ink(color))
    app.setPalette(palette)


# A stable root stylesheet avoids re-polishing every tab on each accent change.
SCROLL = """
    QScrollBar:vertical { width: 8px; background: transparent; margin: 0; }
    QScrollBar:horizontal { height: 8px; background: transparent; margin: 0; }
    QScrollBar::handle { background: #696571; border-radius: 4px; }
    QScrollBar::handle:vertical { min-height: 28px; }
    QScrollBar::handle:horizontal { min-width: 28px; }
    QScrollBar::handle:hover { background: palette(link); }
    QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
    QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
"""

WINDOW = SCROLL + """
    QStackedWidget, QDialog { background: palette(window); color: palette(window-text); }
    QToolTip { color: palette(base); background: #ede3fc; padding: 5px 9px; border: none; }
    QMenu { color: palette(window-text); background: palette(button); border: 1px solid palette(mid); padding: 5px; }
    QMenu::item { padding: 8px 16px; border-radius: 10px; }
    QMenu::item:selected { background: palette(highlight); }
    QStatusBar { background: palette(alternate-base); color: palette(text); padding: 3px 12px; }
    QStatusBar::item { border: none; }
    QMessageBox QLabel, QDialog QLabel { color: palette(window-text); }
    QFileDialog, QColorDialog, QMessageBox { background: palette(base); }
    QFileDialog QTreeView, QFileDialog QListView, QFileDialog QLineEdit, QFileDialog QComboBox,
    QColorDialog QLineEdit {
        background: palette(button); color: palette(window-text); border-radius: 12px; padding: 7px;
        border: 1px solid transparent; selection-background-color: palette(highlight);
    }
    QFileDialog QHeaderView::section { background: palette(alternate-base); color: palette(text); padding: 6px; border: 0; }
    QFileDialog QLineEdit:focus, QColorDialog QLineEdit:focus { border-color: palette(link); }
    QFileDialog QToolButton { background: palette(midlight); border-radius: 12px; padding: 5px; }
    QFileDialog QToolButton:hover, QFileDialog QToolButton:checked { background: palette(highlight); }
    QFileDialog QTreeView::item, QFileDialog QListView::item { padding: 4px; border-radius: 9px; }
    QFileDialog QTreeView::item:selected, QFileDialog QListView::item:selected { background: palette(highlight); }
    QColorDialog QSpinBox { color: palette(window-text); padding: 5px; }
    QColorDialog QGroupBox { border: none; background: palette(alternate-base); border-radius: 14px; }
    QMessageBox QPushButton, QFileDialog QPushButton, QColorDialog QPushButton {
        color: palette(link); background: palette(button); border: 0; border-radius: 16px;
        font-size: 14px; padding: 8px 16px;
    }
    QMessageBox QPushButton:default, QDialogButtonBox QPushButton:default {
        background: palette(link); color: palette(link-visited);
    }
    QMessageBox QPushButton:hover, QDialogButtonBox QPushButton:hover { background: palette(highlight); color: palette(window-text); }
"""

# Scoped to forms and dialogs. The PDF text editor owns its exact font metrics.
FORM = f"""
    QDialog {{ background: {LOW}; }}
    QLabel {{ color: {TEXT}; font-size: 14px; }}
    QLabel#Muted {{ color: {MUTED}; font-size: 13px; }}
    QLabel#Title {{ font-size: 24px; font-weight: 600; }}
    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit {{
        background: {HIGHEST}; color: {TEXT}; selection-background-color: #654d8c;
        selection-color: white; padding: 8px 12px; font-size: 14px;
        border-radius: 12px; border: 1px solid transparent;
    }}
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus {{
        border-color: {PRIMARY};
    }}
    ComboField::drop-down {{ border: none; width: 0; }}
    ComboField::down-arrow {{ image: none; }}
    QComboBox:hover {{ background: #473d58; }}
    QComboBox QAbstractItemView::item {{ min-height: 32px; padding: 0 8px; border-radius: 12px; }}
    QComboBox QAbstractItemView::item:selected {{ background: {TONAL}; }}
    QComboBox QAbstractItemView {{ color: {TEXT}; background: {HIGH}; selection-background-color: {TONAL};
        border: 1px solid {OUTLINE}; padding: 6px; }}
    QListWidget, QListView {{ background: {CONTAINER}; color: {TEXT}; border: none;
        border-radius: 20px; outline: 0; padding: 6px; }}
    QListWidget::item {{ padding: 8px; border-radius: 12px; }}
    QListWidget::item:hover {{ background: {HIGH}; }}
    QListWidget::item:selected {{ background: {TONAL}; color: {TEXT}; }}
    QPushButton {{ background: {HIGHEST}; color: #ebdefd; border: 1px solid transparent;
        border-radius: 17px; font-size: 13px; font-weight: 500; padding: 8px 14px; }}
    QPushButton:hover {{ background: #534563; }}
    QPushButton:checked {{ background: {TONAL}; color: white; }}
    QPushButton#Link {{ background: transparent; color: {PRIMARY}; padding: 6px 9px; border-radius: 12px; }}
    QPushButton#Link:hover {{ background: {HIGHEST}; }}
    QPushButton#Primary, QPushButton#Save, QPushButton#Action:default {{
        background: {PRIMARY}; color: {ON_PRIMARY}; font-weight: 600; border-radius: 16px;
    }}
    QPushButton#Primary:hover, QPushButton#Save:hover, QPushButton#Action:default:hover {{ background: #e1cbff; }}
    QPushButton:focus, QPushButton#Link:focus {{ border-color: {PRIMARY}; }}
    QPushButton:pressed, QPushButton#Primary:pressed, QPushButton#Save:pressed {{ border-radius: 9px; }}
    QPushButton:disabled, QPushButton#Action:disabled, QPushButton#Primary:disabled,
    QPushButton#Save:disabled {{ background: #332e3d; color: #998fa7; }}
    QPushButton#Link:disabled {{ background: transparent; color: #8b8096; }}
    QProgressBar {{ background: {HIGHEST}; border: none; }}
    QProgressBar::chunk {{ background: {PRIMARY}; }}
"""


class ComboField(QComboBox):
    """Keep Qt's keyboard and popup behavior with the reader's own chevron."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setView(QListView())

    def paintEvent(self, event):
        from rt_pdf.ui.icons import icon
        super().paintEvent(event)
        with QPainter(self) as painter:
            x = 10 if self.isRightToLeft() else self.width() - 28
            icon("chevron_down", PRIMARY).paint(painter, x, (self.height() - 18) // 2, 18, 18)


class ShapeButton(QPushButton):
    """A filled or connected button with a local, spring-eased shape change."""

    def __init__(self, text="", *, symbol=None, edge="round", filled=False,
                 height=40, padding=14, size=14, parent=None):
        super().__init__(text, parent)
        self.edge = edge
        self.filled = filled
        self.padding = padding
        self._press = 0.
        self._motion = None
        self.setFixedHeight(height)
        self.setCursor(Qt.PointingHandCursor)
        self.setAutoDefault(False)
        font = QFont(self.font())
        font.setPixelSize(size)
        font.setWeight(QFont.DemiBold if filled else QFont.Medium)
        self.setFont(font)
        self._material_painted = True
        if symbol:
            from rt_pdf.ui.icons import set_glyph
            set_glyph(self, symbol, active=True)
            self.setIconSize(QSize(20, 20))
        self.pressed.connect(lambda: self._animate(1.))
        self.released.connect(lambda: self._animate(0.))

    def sizeHint(self):
        width = self.fontMetrics().horizontalAdvance(self.text())
        if not self.icon().isNull():
            width += self.iconSize().width() + (8 if self.text() else 0)
        return QSize(width + self.padding * 2, self.height())

    def minimumSizeHint(self):
        return self.sizeHint()

    def _animate(self, target):
        if not self.isVisible() or theme["motion"] == "Off":
            if self._motion:
                self._motion.stop()
            self._press = 0.
            return
        if self._motion is None:
            self._motion = QVariantAnimation(self)
            self._motion.valueChanged.connect(self._advance)
        self._motion.stop()
        self._motion.setStartValue(self._press if target else max(.65, self._press))
        self._motion.setEndValue(target)
        self._motion.setDuration(theme.duration(80 if target else 240))
        self._motion.setEasingCurve(QEasingCurve.OutCubic if target else QEasingCurve.OutBack)
        self._motion.start()

    def _advance(self, value):
        self._press = value
        self.update()

    def paintEvent(self, event):
        active = self.isChecked() or self.filled
        bg = ink(PRIMARY if active else HIGH)
        fg = ink(ON_PRIMARY if active else TEXT)
        if not self.isEnabled():
            bg, fg = ink(HIGH), ink("#91869e")
        elif self.underMouse() or self.isDown():
            bg = bg.lighter(108 if active else 125)
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            area = QRectF(self.rect()).adjusted(1, 1, -1, -1)
            half = min(area.width(), area.height()) / 2
            half *= theme.radius
            outer = half * (1 - .5 * self._press)
            inner = min(6, outer)
            if self.edge == "round":
                inner = outer
            if active and self.isCheckable():
                inner = outer = half * (.6 + .3 * self._press)
            tl = outer if self.edge in ("first", "top") else inner
            tr = outer if self.edge in ("last", "top") else inner
            bl = outer if self.edge in ("first", "bottom") else inner
            br = outer if self.edge in ("last", "bottom") else inner
            x, y, w, h = area.getRect()
            path = QPainterPath()
            path.moveTo(x + tl, y)
            path.lineTo(x + w - tr, y)
            path.arcTo(x + w - 2*tr, y, 2*tr, 2*tr, 90, -90)
            path.lineTo(x + w, y + h - br)
            path.arcTo(x + w - 2*br, y + h - 2*br, 2*br, 2*br, 0, -90)
            path.lineTo(x + bl, y + h)
            path.arcTo(x, y + h - 2*bl, 2*bl, 2*bl, -90, -90)
            path.lineTo(x, y + tl)
            path.arcTo(x, y, 2*tl, 2*tl, 180, -90)
            path.closeSubpath()
            p.fillPath(path, bg)
            if self.hasFocus() and self.focusPolicy() != Qt.NoFocus:
                p.setPen(QPen(ink("#faf0ff" if active else PRIMARY), 1.6))
                p.drawPath(path)
            p.setPen(fg)
            text = self.text()
            left = (self.width() - self.sizeHint().width()) // 2 + self.padding
            if not self.icon().isNull():
                size = self.iconSize()
                self.icon().paint(p, left, (self.height() - size.height()) // 2,
                                  size.width(), size.height(), Qt.AlignCenter,
                                  QIcon.Normal if self.isEnabled() else QIcon.Disabled,
                                  QIcon.On if active else QIcon.Off)
                left += size.width() + 8
            if text:
                p.drawText(left, 0, self.width() - left, self.height(), Qt.AlignVCenter | Qt.AlignLeft, text)


class WaveSlider(QSlider):
    """Use the native slider's range, keyboard controls and direction."""
    def __init__(self, parent=None):
        super().__init__(Qt.Horizontal, parent)
        self._material_painted = True
        self.setMinimumHeight(22)
        self.setCursor(Qt.PointingHandCursor)

    def _upside_down(self):
        return self.invertedAppearance() != self.isRightToLeft()

    def _seek(self, event):
        value = QStyle.sliderValueFromPosition(self.minimum(), self.maximum(),
            round(event.position().x()) - 6, max(1, self.width() - 12), self._upside_down())
        self.setSliderPosition(value)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.setSliderDown(True)
            self._seek(event)
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.isSliderDown():
            self._seek(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.setSliderDown(False)
        else:
            super().mouseReleaseEvent(event)

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            if self._upside_down():
                p.translate(self.width(), 0)
                p.scale(-1, 1)
            mid = self.height() / 2
            thumb = 6 + QStyle.sliderPositionFromValue(self.minimum(), self.maximum(),
                        self.sliderPosition(), max(1, self.width() - 12))
            if thumb < self.width() - 12:
                p.setPen(QPen(ink("#625873"), 5, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(thumb + 8, int(mid), self.width() - 5, int(mid))
            active = ink("#e9d7ff" if self.hasFocus() or self.isSliderDown() else PRIMARY)
            if thumb > 13:
                path = QPainterPath()
                path.moveTo(5, mid)
                wave = 8 if theme["waves"] else 0
                count = max(1, round((thumb - 13) / 25))
                step = (thumb - 13) / count
                for i in range(count):
                    x = 5 + step*i
                    path.cubicTo(x + step*.38, mid - wave, x + step*.62, mid + wave, x + step, mid)
                p.setPen(QPen(active, 4, Qt.SolidLine, Qt.RoundCap))
                p.drawPath(path)
            p.setPen(QPen(active, 5 if self.isSliderDown() else 4, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(thumb, 3, thumb, self.height() - 3)
