"""Paths shared by the source checkout and the per-user installation."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"


def logo_sources():
    """Prefer a local override or the installer-generated icon over the bundled artwork."""
    for folder in (ROOT, ASSETS / "logo"):
        for name in ("logo.png", "logo.ico"):
            path = folder / name
            if path.is_file():
                yield path
