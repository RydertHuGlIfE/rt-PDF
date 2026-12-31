#!/usr/bin/env bash
# Per-user installation on Linux. Run from a checkout or an unpacked release.
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")" && pwd -P)
# The release script uses the same allowlist. Never package a venv or personal PDFs.
files=(
    main.py LICENSE README.md requirements.txt
    rt_pdf/{__init__,__main__,app,paths}.py
    rt_pdf/editing/{__init__,annotations,recovery,signing,text_editor}.py
    rt_pdf/printing/{__init__,dialog,layout}.py
    rt_pdf/reader/{__init__,audio,controls,page,presentation,reading,sidebar,study,viewer}.py
    rt_pdf/tools/{__init__,compression,operations,organizer,panel,split,worker}.py
    rt_pdf/ui/{__init__,appearance,file_picker,home,icons,material,preferences,widgets,workspace}.py
)
# Preserve the README's relative links without bundling other local files.
for asset in docs/nav/{install,study,split,edit,tools,shortcuts}.svg \
             docs/screenshots/{reader,split-view,editing,radial,wheel,tools,organize,lecture-sheets,settings}.png; do
    if [[ -f "$root/$asset" ]]; then files+=("$asset"); fi
done
isolated=true
path_mode=auto
if [[ ${1:-} == --no-path ]]; then
    path_mode=skip
    shift
fi
case "${1:-}" in
    --list-files) printf '%s\n' "${files[@]}"; exit 0 ;;
    --setup-path)
        [[ $# == 1 && $path_mode == auto ]] || { echo "Usage: ./install.sh --setup-path" >&2; exit 2; }
        path_mode=only ;;
    --use-python)
        [[ $# == 2 ]] || { echo "Usage: ./install.sh --use-python /path/to/python" >&2; exit 2; }
        isolated=false
        python=$2 ;;
    -h|--help)
        echo "Usage: ./install.sh [--no-path] [--use-python PATH]"
        echo "Default: install in a private Python environment and enable the rt-pdf command."
        echo "Use --use-python for an existing Python with all dependencies installed."
        echo "Use --no-path to leave shell and login settings unchanged."
        echo "Use --setup-path alone to enable rt-pdf for an existing installation."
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

# Installs run in a child process. New terminals need the launcher on their own
# PATH, including those which start without a POSIX login shell.
add_path_entry() {
    local file=$1 entry=$2
    if [[ "$file" != /* || -L "$file" || ( -e "$file" && ! -f "$file" ) ]]; then
        printf 'Skipping shell configuration %s\n' "$file" >&2
        return
    fi
    if [[ -f "$file" ]] && grep -Fqx -- "$entry" "$file"; then
        return
    fi
    mkdir -p -- "${file%/*}"
    printf '\n# rt-PDF terminal launcher\n%s\n' "$entry" >> "$file"
    printf 'Enabled rt-pdf in %s\n' "$file"
}

setup_terminal_path() {
    local config=${XDG_CONFIG_HOME:-"$HOME/.config"} profile
    # Preserve command precedence and handle login profiles that source .bashrc.
    local entry='case ":${PATH-}:" in *":$HOME/.local/bin:"*) ;; *) export PATH="${PATH:+$PATH:}$HOME/.local/bin" ;; esac'
    add_path_entry "$HOME/.profile" "$entry"
    add_path_entry "$HOME/.bashrc" "$entry"
    # Creating a Bash-specific login file would shadow an existing .profile.
    for profile in "$HOME/.bash_profile" "$HOME/.bash_login"; do
        if [[ -f "$profile" ]]; then
            add_path_entry "$profile" "$entry"
            break
        fi
    done
    if command -v zsh >/dev/null; then
        add_path_entry "${ZDOTDIR:-$HOME}/.zshenv" "$entry"
    fi
    if command -v fish >/dev/null; then
        add_path_entry "$config/fish/conf.d/rt-pdf.fish" \
            'contains -- "$HOME/.local/bin" $PATH; or set -gx PATH $PATH "$HOME/.local/bin"'
    fi
    # Other shells can inherit PATH from the desktop's systemd user session.
    if command -v systemctl >/dev/null; then
        add_path_entry "$config/environment.d/90-rt-pdf.conf" 'PATH=${PATH}:${HOME}/.local/bin'
    fi
    if [[ ":${PATH}:" == *":$bin:"* ]]; then
        echo "Run rt-pdf to open the reader."
    else
        echo "Open a new terminal and run rt-pdf. In this terminal, run $bin/rt-pdf."
    fi
}

if [[ $path_mode == only ]]; then
    [[ -x "$bin/rt-pdf" ]] || { echo "Install rt-PDF first with ./install.sh." >&2; exit 1; }
    setup_terminal_path
    exit 0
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
"$python" -c 'from PySide6 import QtWidgets, QtMultimedia, QtPdf, QtPrintSupport, QtSvg; import pymupdf, PIL, pypdf, pyhanko.sign' || {
    echo "Missing PDF or Qt dependencies. See README.md for Linux requirements." >&2
    exit 1
}
# Prepare a complete copy before updating the launchers.
stage=$(mktemp -d "$base/.install.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
for file in "${files[@]}"; do install -D -m 644 "$root/$file" "$stage/$file"; done
RT_PDF_PYTHON="$python" bash "$root/logo.sh" "$stage/logo.png"
# Launchers can keep an icon cached by name across reinstalls. Only change
# the name when the rendered artwork changes, keeping the desktop ID stable.
digest=$(sha256sum < "$stage/logo.png")
icon_name="rt-pdf-logo-${digest:0:16}"
{
    echo '#!/usr/bin/env bash'
    printf 'exec %q %q "$@"\n' "$python" "$base/app/main.py"
} > "$stage/rt-pdf"
"$python" - "$stage/rt-pdf.desktop" "$bin/rt-pdf" "$icon_name" <<'PY'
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
Icon={sys.argv[3]}
Terminal=false
Categories=Office;Viewer;
MimeType=application/pdf;
StartupNotify=true
""", encoding="utf-8")
PY
install -d "$base/app"
for file in "${files[@]}" logo.png; do install -D -m 644 "$stage/$file" "$base/app/$file"; done
"$python" -m compileall -q "$base/app"
install -m 644 "$stage/logo.png" "$icons/rt-pdf.png"
ln -sfn rt-pdf.png "$icons/$icon_name.png"
install -m 755 "$stage/rt-pdf" "$bin/rt-pdf"
install -m 644 "$stage/rt-pdf.desktop" "$desktop"
# Retire only aliases created by this installer. Keep rt-pdf.png for docks.
for link in "$icons"/rt-pdf-logo-*.png; do
    if [[ -L "$link" && "${link##*/}" =~ ^rt-pdf-logo-[0-9a-f]{16}\.png$ &&
          "$link" != "$icons/$icon_name.png" && $(readlink -- "$link") == rt-pdf.png ]]; then
        unlink "$link"
    fi
done
touch "$data/icons/hicolor"
if [[ -f "$data/icons/hicolor/icon-theme.cache" ]] && command -v gtk-update-icon-cache >/dev/null; then
    gtk-update-icon-cache -f -t "$data/icons/hicolor" || true
fi
if command -v update-desktop-database >/dev/null; then
    update-desktop-database "$data/applications" || true
fi
echo "Installed rt-PDF. Open it from your applications menu or run $bin/rt-pdf."
# The installer may inherit a temporary PATH that other shells don't share.
if [[ $path_mode == auto ]]; then
    setup_terminal_path
fi
