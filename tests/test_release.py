"""Exercise the Linux release scripts without touching the user's desktop or GitHub."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest

from PIL import Image


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux installer")
class ReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / "test user"
        self.data = self.home / "custom data"
        self.src = Path(temp.name) / "source dir"
        self.src.mkdir()
        self.env = dict(os.environ, HOME=str(self.home), XDG_DATA_HOME=str(self.data),
                        XDG_CONFIG_HOME=str(self.home / ".config"), RT_PDF_PYTHON=sys.executable,
                        QT_QPA_PLATFORM="offscreen", PYTHONPATH="", PIP_NO_INDEX="1")
        files = self.command("bash", ROOT / "install.sh", "--list-files").stdout.splitlines()
        for name in files + ["install.sh", "logo.sh", "release.sh"]:
            shutil.copy2(ROOT / name, self.src / name)

    def command(self, *args, check=True, cwd=None):
        return subprocess.run(args, check=check, text=True, capture_output=True, timeout=30,
                              env=self.env, cwd=cwd or self.src)

    def test_logo_formats(self):
        self.command("bash", "logo.sh")
        preview = self.src / "dist/rt-pdf.png"
        with Image.open(preview) as icon:
            self.assertEqual(icon.size, (256, 256))
            self.assertIsNotNone(icon.getbbox())
        Image.new("RGBA", (64, 64), "blue").save(self.src / "logo.ico", sizes=[(16, 16), (64, 64)])
        self.command("bash", "logo.sh")
        with Image.open(preview) as icon:
            self.assertEqual(icon.getpixel((128, 128)), (0, 0, 255, 255))
        Image.new("RGBA", (120, 60), "red").save(self.src / "logo.png")
        self.command("bash", "logo.sh")
        with Image.open(preview) as icon:
            self.assertEqual(icon.size, (256, 256))
            self.assertEqual(icon.getbbox(), (0, 64, 256, 192))
            self.assertEqual(icon.getpixel((128, 128)), (255, 0, 0, 255))

    def test_build_extract_and_install(self):
        for name in (".env", "private.pdf", "debug.py"):
            (self.src / name).write_text("private")
        Image.new("RGBA", (64, 64), "blue").save(self.src / "logo.ico")
        name = "rt-PDF-v1.2.3"
        archive = self.src / "dist" / (name + ".tar.gz")
        self.assertNotEqual(self.command("bash", "release.sh", "../bad", check=False).returncode, 0)
        self.command("bash", "release.sh", "1.2.3")
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        self.command("bash", "release.sh", "v1.2.3")
        self.assertEqual(digest, hashlib.sha256(archive.read_bytes()).hexdigest())
        self.command("sha256sum", "-c", archive.name + ".sha256", cwd=archive.parent)
        with tarfile.open(archive) as bundle:
            paths = set(bundle.getnames())
            self.assertTrue(all(p == name or p.startswith(name + "/") for p in paths))
            self.assertIn(f"{name}/logo.ico", paths)
            for private in (".env", "private.pdf", "debug.py"):
                self.assertNotIn(f"{name}/{private}", paths)
            for script in ("logo.sh", "install.sh", "release.sh"):
                self.assertTrue(bundle.getmember(f"{name}/{script}").mode & 0o111)
        self.command("tar", "-xzf", archive)
        self.command("./install.sh", "--use-python", sys.executable, cwd=self.src / name)
        launcher = self.home / ".local/bin/rt-pdf"
        self.assertTrue(os.access(launcher, os.X_OK))
        self.command("bash", "-n", launcher)
        self.assertTrue((self.data / "rt-pdf/app/study.py").is_file())
        for module in ("material.py", "appearance.py", "preferences.py"):
            self.assertTrue((self.data / "rt-pdf/app" / module).is_file())
        desktop = self.data / "applications/rt-pdf.desktop"
        self.assertIn(f'Exec="{launcher}" %f', desktop.read_text())
        if shutil.which("desktop-file-validate"):
            self.command("desktop-file-validate", desktop)
        with Image.open(self.data / "icons/hicolor/256x256/apps/rt-pdf.png") as icon:
            self.assertEqual(icon.size, (256, 256))
            self.assertEqual(icon.getpixel((128, 128)), (0, 0, 255, 255))

