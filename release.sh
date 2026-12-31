#!/usr/bin/env bash
# Build a portable source archive. Publishing is an explicit, separate option.
set -euo pipefail
root=$(cd -- "$(dirname -- "$0")" && pwd -P)
cd "$root"
version=${1:-}
if [[ ! $version =~ ^v?[0-9]+(\.[0-9]+){1,2}([.-][0-9A-Za-z]+)*$ || $# -gt 2 || ! ${2:-} =~ ^(--publish)?$ ]]; then
    echo "Usage: ./release.sh v1.0.0 [--publish]" >&2
    exit 2
fi
tag="v${version#v}"
name="rt-PDF-$tag"
archive="$name.tar.gz"
mkdir -p dist
stage=$(mktemp -d "$root/dist/.release.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
mkdir -p "$stage/$name"
bash ./install.sh --list-files > "$stage/manifest"
while IFS= read -r file; do
    install -D -m 644 "$file" "$stage/$name/$file"
done < "$stage/manifest"
for file in install.sh logo.sh release.sh; do
    bash -n "$file"
    install -m 755 "$file" "$stage/$name/$file"
done
# Keep local logo overrides ahead of the bundled artwork, as in rt_pdf.paths.
for logo in logo.png logo.ico assets/logo/logo.png assets/logo/logo.ico; do
    if [[ -f $logo ]]; then
        install -D -m 644 "$logo" "$stage/$name/$logo"
        break
    fi
done
tar --sort=name --mtime="@0" --owner=0 --group=0 --numeric-owner \
    -C "$stage" -czf "$stage/$archive" "$name"
(cd "$stage" && sha256sum "$archive" > "$archive.sha256")
mv "$stage/$archive" "$stage/$archive.sha256" dist/
echo "Built dist/$archive and dist/$archive.sha256"
if [[ ${2:-} == --publish ]]; then
    command -v gh >/dev/null || { echo "Install the GitHub CLI and sign in first." >&2; exit 1; }
    gh release create "$tag" "dist/$archive" "dist/$archive.sha256" \
        --target "$(git rev-parse HEAD)" --title "rt-PDF $tag" --generate-notes
fi
