#!/usr/bin/env bash
# Produce the same square icon for the app and the desktop menu.
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")" && pwd -P)
output=${1:-"$root/dist/rt-pdf.png"}
python=${RT_PDF_PYTHON:-python3}
if [[ -z ${RT_PDF_PYTHON:-} ]]; then
    for candidate in "$root/.venv/bin/python" "$root/venv/bin/python"; do
        if [[ -x $candidate ]]; then python=$candidate; break; fi
    done
fi
QT_QPA_PLATFORM=offscreen "$python" - "$root" "$output" <<'PY'
import sys
from pathlib import Path

root, target = map(Path, sys.argv[1:])
target.parent.mkdir(parents=True, exist_ok=True)
source = next((root / name for name in ("logo.png", "logo.ico") if (root / name).is_file()), None)
if source:
    from PIL import Image, ImageOps

    if source.resolve() == target.resolve():
        raise SystemExit("Choose an output path different from the source logo.")
    with Image.open(source) as image:
        # Pillow opens the largest embedded ICO size by default.
        if image.format not in ("PNG", "ICO"):
            raise SystemExit("Use a PNG or ICO for the logo.")
        logo = ImageOps.contain(image.convert("RGBA"), (256, 256), Image.Resampling.LANCZOS)
        canvas = Image.new("RGBA", (256, 256))
        canvas.alpha_composite(logo, ((256 - logo.width) // 2, (256 - logo.height) // 2))
        canvas.save(target, format="PNG")
else:
    sys.path.insert(0, str(root))
    from PySide6.QtGui import QGuiApplication
    from ui_icons import brand_icon

    app = QGuiApplication([])
    if not brand_icon().pixmap(256, 256).save(str(target), "PNG"):
        raise SystemExit("Could not write the default icon.")
print(f"Prepared {target} from {source.name if source else 'the built-in logo'}")
PY
