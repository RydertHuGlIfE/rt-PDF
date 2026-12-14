#!/usr/bin/env bash
# Per-user installation on Linux. Run from a checkout or an unpacked release.
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")" && pwd -P)
# The release script uses the same allowlist. Never package a venv or personal PDFs.
files=(
    annotation.py appearance.py preferences.py homepage.py main.py material.py newui.py organizer.py pdf_compression.py
    pdf_ops.py pdf_picker.py presentation.py reading.py recovery.py sidebar.py
    smooth_pdf.py split_dialog.py study.py text_editor.py tool_jobs.py toolkit.py
    ui_icons.py workspace.py LICENSE README.md requirements.txt
)
isolated=true
case "${1:-}" in
    --list-files) printf '%s\n' "${files[@]}"; exit 0 ;;
    --use-python)
        [[ $# == 2 ]] || { echo "Usage: ./install.sh --use-python /path/to/python" >&2; exit 2; }
        isolated=false
        python=$2 ;;
    -h|--help)
        echo "Usage: ./install.sh [--use-python PATH]"
        echo "Default: install dependencies into a private virtual environment."
        echo "Use --use-python for an existing Python with all dependencies installed."
        exit 0 ;;
    "") python=${PYTHON:-python3} ;;
    *) echo "Unknown option. Run ./install.sh --help" >&2; exit 2 ;;
esac
data=${XDG_DATA_HOME:-"$HOME/.local/share"}
base="$data/rt-pdf"
bin="$HOME/.local/bin"
desktop="$data/applications/rt-pdf.desktop"
icons="$data/icons/hicolor/256x256/apps"
if [[ "$data" != /* || "$HOME" != /* || "$HOME" == *$'\n'* ]]; then
    echo "HOME and XDG_DATA_HOME must be absolute paths." >&2
    exit 1
fi
command -v "$python" >/dev/null || { echo "Install Python 3.10 or newer first." >&2; exit 1; }
# Keep a venv interpreter's path, even when it is a symlink to the system Python.
python=$("$python" -c 'import sys; sys.exit("Python 3.10+ required") if sys.version_info < (3,10) else print(sys.executable)')
for file in "${files[@]}" logo.sh; do
    [[ -f "$root/$file" ]] || { echo "Missing $file in $root" >&2; exit 1; }
done
mkdir -p "$base" "$bin" "$data/applications" "$icons"
if [[ $isolated == true ]]; then
    "$python" -m venv "$base/venv" || {
        echo "Install your distribution's Python venv and pip packages, then retry." >&2
        exit 1
    }
    python="$base/venv/bin/python"
    "$python" -m pip install --disable-pip-version-check --prefer-binary -r "$root/requirements.txt"
fi
"$python" -c 'from PySide6 import QtWidgets, QtPdf, QtSvg; import pymupdf, PIL, pypdf' || {
    echo "Missing PDF or Qt dependencies. See README.md for Linux requirements." >&2
    exit 1
}
# Prepare a complete copy before updating the launchers.
stage=$(mktemp -d "$base/.install.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
for file in "${files[@]}"; do install -m 644 "$root/$file" "$stage/$file"; done
RT_PDF_PYTHON="$python" bash "$root/logo.sh" "$stage/logo.png"
{
    echo '#!/usr/bin/env bash'
    printf 'exec %q %q "$@"\n' "$python" "$base/app/main.py"
} > "$stage/rt-pdf"
"$python" - "$stage/rt-pdf.desktop" "$bin/rt-pdf" <<'PY'
import sys
from pathlib import Path

# Escape the desktop entry's string layer and its quoted Exec argument.
command = sys.argv[2].replace("%", "%%")
for ch in ('\\', '"', '\x60', '$'):
    command = command.replace(ch, '\\' + ch)
command = command.replace('\\', '\\\\')
Path(sys.argv[1]).write_text(f"""[Desktop Entry]
Type=Application
Name=rt-PDF
Comment=Read, study and annotate PDF documents
Exec="{command}" %f
Icon=rt-pdf
Terminal=false
Categories=Office;Viewer;
MimeType=application/pdf;
StartupNotify=true
""", encoding="utf-8")
PY
install -d "$base/app"
for file in "${files[@]}" logo.png; do install -m 644 "$stage/$file" "$base/app/$file"; done
"$python" -m compileall -q "$base/app"
install -m 644 "$stage/logo.png" "$icons/rt-pdf.png"
install -m 755 "$stage/rt-pdf" "$bin/rt-pdf"
install -m 644 "$stage/rt-pdf.desktop" "$desktop"
if command -v update-desktop-database >/dev/null; then
    update-desktop-database "$data/applications" || true
fi
echo "Installed rt-PDF. Open it from your applications menu or run $bin/rt-pdf."
