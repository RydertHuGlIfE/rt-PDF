"""Shared appearance preferences. Only application chrome uses this palette."""
from functools import lru_cache
import re

from PySide6.QtCore import QEvent, QObject, QSettings, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication


ACCENTS = {
    "Purple": "#cfb4ff", "Red": "#ffb4ab", "Orange": "#ffbe89", "Gold": "#efcf70",
    "Green": "#a2db94", "Teal": "#7ed9cd", "Blue": "#a4c9ff", "Pink": "#ffb0d3",
}
# The first choice is the default. Values written to disk are stable identifiers.
OPTIONS = {
    "accent": tuple(ACCENTS) + ("Custom",),
    "surfaces": ("Tonal", "Neutral", "Black"),
    "shape": ("Round", "Soft", "Crisp"),
    "icons": ("Rounded", "Bold", "Sharp"),
    "motion": ("Expressive", "Quick", "Off"),
    "canvas": ("Theme", "Gray", "Black"),
    "controls": ("Bottom", "Top", "Hidden"),
    "resume": (False, True),
    "home": ("Auto", "Recent", "Tools"),
    "window": range(41),
    "floating": range(36),
    "waves": (True, False),
    "art": (True, False),
    "covers": (True, False),
    "folders": (True, False),
    "compact": (False, True),
    "labels": (True, False),
    "presets": (True, False),
}
DEFAULTS = {key: choices[0] for key, choices in OPTIONS.items()}
DEFAULTS["custom"] = "#baedac"
_HEX = re.compile(r"#[0-9a-fA-F]{6}\b")
_RADIUS = re.compile(r"(border(?:-(?:top|bottom)-(?:left|right))?-radius:\s*)(\d+)px")


def tint(seed):
    """Give a custom hue the same lightness range as the dark-mode accents."""
    h, s, _, _ = QColor(seed).getHslF()
    return QColor.fromHslF(h, min(s, .95), .82).name()


class Appearance(QObject):
    changed = Signal(object)

    def __init__(self):
        super().__init__()
        self.values = DEFAULTS.copy()

    def __getitem__(self, key):
        return self.values[key]

    @property
    def primary(self):
        return ACCENTS.get(self["accent"]) or tint(self["custom"])

    @property
    def radius(self):
        return {"Round": 1., "Soft": .62, "Crisp": .24}[self["shape"]]

    def duration(self, ms):
        return round(ms * {"Expressive": 1., "Quick": .55, "Off": 0.}[self["motion"]])

    def load(self):
        settings = QSettings("rt-PDF", "rt-PDF")
        settings.beginGroup("appearance")
        values = DEFAULTS.copy()
        for key, default in DEFAULTS.items():
            try:
                value = settings.value(key, default, type=type(default))
            except (TypeError, ValueError, OverflowError):
                continue
            valid = _HEX.fullmatch(value) if key == "custom" else value in OPTIONS[key]
            if valid:
                values[key] = value
        self._apply(values)

    def change(self, **updates):
        values = self.values | updates
        settings = QSettings("rt-PDF", "rt-PDF")
        settings.beginGroup("appearance")
        for key, value in updates.items():
            if value != self[key]:
                settings.setValue(key, value)
        self._apply(values)

    def reset(self):
        QSettings("rt-PDF", "rt-PDF").remove("appearance")
        self._apply(DEFAULTS.copy())

    def _apply(self, values):
        changed = {k for k, v in values.items() if self[k] != v}
        if not changed:
            return
        self.values = values
        colors = bool(changed & {"accent", "custom", "surfaces"})
        if colors:
            self.color.cache_clear()
            from rt_pdf.ui.material import apply_palette
            from rt_pdf.ui.icons import brand_icon
            brand_icon.cache_clear()
            apply_palette(QApplication.instance())
        sheets = colors or "shape" in changed
        icons = colors or "icons" in changed
        if sheets or icons or changed & {"floating", "waves"}:
            self.sheet.cache_clear()
            # A theme switch should only repolish the current view. Defer hidden
            # tabs, tool forms and popovers until just before their next paint.
            for widget in QApplication.allWidgets():
                source = getattr(widget, "_material_sheet", None)
                restyle = source and (sheets or ("floating" in changed and "@glass" in source))
                if restyle or (icons and hasattr(widget, "_material_glyph")):
                    if widget.isVisible():
                        self._refresh(widget)
                    else:
                        widget.installEventFilter(self)
                if getattr(widget, "_material_painted", False):
                    widget.update()
        self.changed.emit(changed)

    def eventFilter(self, widget, event):
        if event.type() == QEvent.Show:
            widget.removeEventFilter(self)
            self._refresh(widget)
        return False

    def _refresh(self, widget):
        source = getattr(widget, "_material_sheet", None)
        if source:
            rendered = self.sheet(source)
            if widget.styleSheet() != rendered:
                widget.setStyleSheet(rendered)
        if hasattr(widget, "_material_glyph"):
            from rt_pdf.ui.icons import set_glyph
            set_glyph(widget, *widget._material_glyph)

    @lru_cache(maxsize=384)
    def color(self, source):
        """Map the original violet UI tones, retaining their light/dark hierarchy."""
        if source == "#cfb4ff":
            return self.primary
        if self["surfaces"] == "Black" and source in ("#151219", "#100e15"):
            return "#000000"
        if self["accent"] == "Purple" and self["surfaces"] == "Tonal":
            return source
        h, s, light, _ = QColor(source).getHslF()
        if not .67 <= h <= .83:
            return source
        accent = QColor(self.primary)
        if s < .31 and light < .39:
            if self["surfaces"] == "Neutral":
                return QColor.fromHslF(.65, .052, light).name()
            if self["surfaces"] == "Black":
                light *= .62
                s *= .5
        if self["accent"] == "Purple":
            return QColor.fromHslF(h, s, light).name()
        # Keep dark fill colors dark even for high-luminance hues like yellow.
        saturation = min(s, accent.hslSaturationF())
        return QColor.fromHslF(accent.hslHueF(), saturation, light).name()

    def glass(self, source):
        c = QColor(self.color(source))
        return f"rgba({c.red()}, {c.green()}, {c.blue()}, {round(255 * (1 - self['floating'] / 100))})"

    @lru_cache(maxsize=192)
    def sheet(self, source):
        if self["shape"] != "Round":
            source = _RADIUS.sub(lambda m: f"{m[1]}{round(int(m[2]) * self.radius)}px", source)
        if "@glass" in source:
            source = re.sub(r"@glass(#[0-9a-f]{6})", lambda m: self.glass(m[1]), source)
        if self["accent"] == "Purple" and self["surfaces"] == "Tonal":
            return source
        return _HEX.sub(lambda m: self.color(m[0]), source)


theme = Appearance()


def style(widget, source):
    """Keep a pristine template so switching themes never accumulates color shifts."""
    widget._material_sheet = source
    widget.setStyleSheet(theme.sheet(source))


def ink(source, alpha=255):
    color = QColor(theme.color(source))
    color.setAlpha(alpha)
    return color
