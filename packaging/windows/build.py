"""Build the offline Windows x64 installer from Linux or Windows."""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZipFile


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CACHE = ROOT / "build/windows"
PYTHON = "3.14.11"
PYTHON_SHA256 = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"
ZIG = "0.15.2"
DEJAVU_SHA256 = "7576310b219e04159d35ff61dd4a4ec4cdba4f35c00e002a136f00e96a908b0a"
SETUP = "rt-PDF-Setup.exe"


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def download(url, expected):
    CACHE.mkdir(parents=True, exist_ok=True)
    archive = CACHE / url.rsplit("/", 1)[1]
    if not archive.is_file() or sha256(archive) != expected:
        with urlopen(url, timeout=90) as source, archive.open("wb") as output:
            shutil.copyfileobj(source, output)
        if sha256(archive) != expected:
            raise SystemExit(f"Checksum mismatch for {archive.name}")
    return archive


def nsis_compiler(work):
    if compiler := shutil.which("makensis"):
        return compiler
    # Arch and other x64 Linux hosts can use NSIS without a system installation.
    if sys.platform != "linux" or platform.machine() != "x86_64" or not shutil.which("bsdtar"):
        raise SystemExit("Install NSIS 3 and put makensis on PATH.")
    packages = {
        "nsis_3.11-1_amd64.deb": "e6eb6ffb70f0df09e95dedb2d2cf55ad3c2679f7c2ae357d0c00cc4c83178690",
        "nsis-common_3.11-1_all.deb": "103a3284c1a5356efa0aba90fdfc391c3cde8e7df8726377cef0f98471584047",
    }
    for filename, digest in packages.items():
        deb = download(f"https://deb.debian.org/debian/pool/main/n/nsis/{filename}", digest)
        data = subprocess.check_output(["bsdtar", "-xOf", deb, "data.tar.xz"])
        subprocess.run(["bsdtar", "-xf", "-", "-C", work], input=data, check=True)
    os.environ["NSISDIR"] = str(work / "usr/share/nsis")
    return work / "usr/bin/makensis"


def runtime(app):
    url = f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip"
    archive = download(url, PYTHON_SHA256)
    with ZipFile(archive) as bundle:
        bundle.extractall(app)
    # Only load modules from the installation, regardless of the opened PDF's folder.
    (app / "python314._pth").write_text("python314.zip\n.\npackages\n", encoding="ascii")


def editor_fonts(app):
    # PDF subsets can omit Unicode maps or glyphs needed for newly typed text.
    archive = download("https://github.com/dejavu-fonts/dejavu-fonts/releases/download/"
                       "version_2_37/dejavu-fonts-ttf-2.37.zip", DEJAVU_SHA256)
    folder = app / "assets/fonts"
    folder.mkdir(parents=True)
    with ZipFile(archive) as bundle:
        root = "dejavu-fonts-ttf-2.37/"
        (folder / "LICENSE-DejaVu.txt").write_bytes(bundle.read(root + "LICENSE"))
        for style in ("", "-Bold", "-Oblique", "-BoldOblique"):
            name = f"DejaVuSans{style}.ttf"
            (folder / name).write_bytes(bundle.read(root + "ttf/" + name))


def dependencies(work, app):
    source = work / "wheels"
    subprocess.run([
        "uv", "pip", "install", "--target", str(source), "--no-progress",
        "--python-version", "3.14", "--python-platform", "x86_64-pc-windows-msvc",
        "--only-binary", ":all:", "-r", str(HERE / "requirements.txt"),
    ], check=True)
    packages = app / "packages"
    shutil.copytree(source, packages, ignore=shutil.ignore_patterns(
        "PySide6", "__pycache__", "*.pyc", "mupdf-devel", "bin", ".lock"))

    # Keep Qt Widgets, PDF, multimedia, printing and their runtime plugins.
    # Designer, QML tooling, WebEngine and the development SDK are unused.
    qt = source / "PySide6"
    output = packages / "PySide6"
    output.mkdir()
    for module in ("Core", "Gui", "Widgets", "Network", "Svg", "Pdf", "PrintSupport", "Multimedia"):
        for name in (f"Qt{module}.pyd", f"Qt6{module}.dll"):
            shutil.copy2(qt / name, output)
    for pattern in ("*.py", "pyside6.abi3.dll", "av*.dll", "sw*.dll", "opengl32sw.dll"):
        for path in qt.glob(pattern):
            shutil.copy2(path, output)
    for name in ("support", "resources", "plugins/platforms", "plugins/styles",
                 "plugins/imageformats", "plugins/iconengines", "plugins/multimedia",
                 "plugins/networkinformation", "plugins/tls"):
        shutil.copytree(qt / name, output / name, ignore=shutil.ignore_patterns("__pycache__"))
    for path in qt.glob("msvcp140*.dll"):
        shutil.copy2(path, app)


def launcher(work, app, version):
    compiler = work / "compiler"
    subprocess.run(["uv", "pip", "install", "--python", sys.executable,
                    "--target", str(compiler), "--no-progress", "--only-binary", ":all:",
                    f"ziglang=={ZIG}"], check=True)
    zig = compiler / "ziglang" / ("zig.exe" if os.name == "nt" else "zig")
    for name in ("launcher.c", "launcher.rc"):
        shutil.copy2(HERE / name, work)
    shutil.copy2(ROOT / "assets/logo/logo.ico", work)
    subprocess.run([zig, "rc", f"-DAPP_FILE_VERSION={version.replace('.', ',')},0",
                    f'-DAPP_VERSION="{version}"', "launcher.rc", "launcher.res"],
                   cwd=work, check=True)
    subprocess.run([zig, "cc", "-target", "x86_64-windows-gnu", "-municode",
                    "-Wl,--subsystem,windows", "-Os", "-s", "-o", app / "rt-PDF.exe",
                    "launcher.c", "launcher.res", "-lshell32", "-luser32"],
                   cwd=work, check=True)


def package(work, app, version, makensis):
    for name in (ROOT / "packaging/modules.txt").read_text().splitlines():
        if not re.fullmatch(r"rt_pdf/[\w/]+\.py", name):
            raise SystemExit(f"Invalid module path {name!r}")
        (app / name).parent.mkdir(exist_ok=True, parents=True)
        shutil.copy2(ROOT / name, app / name)
    shutil.copy2(ROOT / "LICENSE", app)
    shutil.copy2(ROOT / "assets/logo/logo.png", app)

    # Remove only the files shipped by this build. User-created files survive.
    with (work / "remove.nsh").open("w", encoding="utf-8") as script:
        for path in sorted(app.rglob("*"), reverse=True):
            name = str(path.relative_to(work).as_posix()).replace("/", "\\").replace("$", "$$")
            command = "RMDir" if path.is_dir() else "Delete"
            script.write(f'{command} "$INSTDIR\\{name}"\n')
    shutil.copy2(HERE / "setup.nsi", work)
    prefix = "/" if os.name == "nt" else "-"
    subprocess.run([makensis, prefix + "V2", prefix + "DVERSION=" + version, "setup.nsi"],
                   cwd=work, check=True)
    dest = ROOT / "dist" / SETUP
    dest.parent.mkdir(exist_ok=True)
    shutil.copy2(work / SETUP, dest)
    checksum = f"{sha256(dest)}  {SETUP}\n"
    dest.with_suffix(".exe.sha256").write_text(checksum, encoding="ascii")
    print(f"Created {dest} ({dest.stat().st_size / 1024**2:.1f} MiB)\n{checksum}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="Three-part version, e.g. 0.6.1")
    version = parser.parse_args().version.removeprefix("v")
    if not re.fullmatch(r"\d{1,4}\.\d{1,4}\.\d{1,4}", version, flags=re.ASCII):
        parser.error("Expected a version such as 0.6.1")
    if not shutil.which("uv"):
        parser.error("Install uv and put it on PATH first.")
    with TemporaryDirectory(prefix="rt-pdf-build-") as folder:
        work = Path(folder)
        app = work / "app"
        print(f"[1/4] Preparing Windows x64 runtime and installer for rt-PDF {version}")
        makensis = nsis_compiler(work)
        runtime(app)
        print("[2/4] Collecting Windows dependencies")
        editor_fonts(app)
        dependencies(work, app)
        print("[3/4] Compiling the Windows launcher")
        launcher(work, app, version)
        print("[4/4] Compressing the offline installer")
        package(work, app, version, makensis)


if __name__ == "__main__":
    main()
