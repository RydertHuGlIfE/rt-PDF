#!/usr/bin/env bash
# Build the offline Windows x64 installer without installing rt-PDF on this host.
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")" && pwd -P)
cd "$root"

version=0.6.1
case ${1:-} in
    -h|--help)
        echo "Usage: ./installer_windows.sh [version]"
        echo "Build dist/rt-PDF-Setup.exe for Windows x64 (default version $version)."
        exit 0
        ;;
esac
if (( $# == 0 )); then set -- "$version"; fi

SECONDS=0
python3 -u packaging/windows/build.py "$@"
(cd dist && sha256sum -c rt-PDF-Setup.exe.sha256)
printf 'Build finished in %dm %02ds\n' "$((SECONDS / 60))" "$((SECONDS % 60))"
