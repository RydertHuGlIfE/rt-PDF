"""Exercise the Linux release scripts without touching the user's desktop or GitHub."""
import hashlib
import os
from pathlib import Path
import re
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
        # A real per-user installation would shadow the disposable test launcher.
        self.env["PATH"] = os.pathsep.join(p for p in os.get_exec_path()
                                          if not Path(p).match(".local/bin"))
        self.env.pop("ZDOTDIR", None)
        files = self.command("bash", ROOT / "install.sh", "--list-files").stdout.splitlines()
        for name in files + ["install.sh", "logo.sh", "release.sh"]:
            (self.src / name).parent.mkdir(parents=True, exist_ok=True)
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

    def test_launcher_refreshes_only_when_logo_changes(self):
        icons = self.data / "icons/hicolor/256x256/apps"
        desktop = self.data / "applications/rt-pdf.desktop"

        def install():
            self.command("./install.sh", "--no-path", "--use-python", sys.executable)
            name = re.search(r"^Icon=(.+)$", desktop.read_text(), re.MULTILINE).group(1)
            icon = icons / (name + ".png")
            self.assertEqual(icon.read_bytes(), (self.data / "rt-pdf/app/logo.png").read_bytes())
            self.assertEqual(icon.read_bytes(), (icons / "rt-pdf.png").read_bytes())
            return icon

        first = install()
        self.assertEqual(install(), first)
        unrelated = icons / "rt-pdf-logo-custom.png"
        unrelated.symlink_to("rt-pdf.png")
        Image.new("RGBA", (256, 256), "orange").save(self.src / "logo.png")
        updated = install()
        self.assertNotEqual(first, updated)
        self.assertFalse(first.is_symlink())
        self.assertTrue(unrelated.is_symlink())
        with Image.open(updated) as icon:
            self.assertEqual(icon.getpixel((128, 128)), (255, 165, 0, 255))
        self.assertEqual(install(), updated)

    def test_build_extract_and_install(self):
        private_files = (".env", "private.pdf", "debug.py", "rt_pdf/debug.py", "docs/screenshots/private.png")
        for name in private_files:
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
            for private in private_files:
                self.assertNotIn(f"{name}/{private}", paths)
            for script in ("logo.sh", "install.sh", "release.sh"):
                self.assertTrue(bundle.getmember(f"{name}/{script}").mode & 0o111)
        self.command("tar", "-xzf", archive)
        self.command("./install.sh", "--use-python", sys.executable, cwd=self.src / name)
        launcher = self.home / ".local/bin/rt-pdf"
        self.assertTrue(os.access(launcher, os.X_OK))
        self.command("bash", "-n", launcher)
        app = self.data / "rt-pdf/app"
        for module in (ROOT / "rt_pdf").rglob("*.py"):
            relative = module.relative_to(ROOT)
            self.assertTrue((app / relative).is_file(), f"Missing {relative} in install.sh")
        readme = (app / "README.md").read_text(encoding="utf-8")
        for path in re.findall(r'src="(docs/nav/[^"]+\.svg)"', readme):
            self.assertTrue((app / path).is_file(), path)
        screenshots = re.findall(r"!\[[^\]]*\]\((docs/screenshots/[^)]+)\)", readme)
        self.assertTrue(screenshots)
        for path in screenshots:
            with Image.open(app / path) as image:
                image.verify()
        desktop = self.data / "applications/rt-pdf.desktop"
        self.assertIn(f'Exec="{launcher}" %f', desktop.read_text())
        if shutil.which("desktop-file-validate"):
            self.command("desktop-file-validate", desktop)
        with Image.open(self.data / "icons/hicolor/256x256/apps/rt-pdf.png") as icon:
            self.assertEqual(icon.size, (256, 256))
            self.assertEqual(icon.getpixel((128, 128)), (0, 0, 255, 255))

    def test_bundled_logo_and_installed_worker_outside_project(self):
        logo = Path("assets/logo/logo.png")
        (self.src / logo.parent).mkdir(parents=True)
        shutil.copy2(ROOT / logo, self.src / logo)
        self.command("./release.sh", "1.2.3")
        self.command("tar", "-xzf", "dist/rt-PDF-v1.2.3.tar.gz")
        release = self.src / "rt-PDF-v1.2.3"
        self.assertEqual((release / logo).read_bytes(), (ROOT / logo).read_bytes())
        self.command("./install.sh", "--no-path", "--use-python", sys.executable, cwd=release)
        app = self.data / "rt-pdf/app"
        # The reader can be launched from the user's home or a document folder.
        self.command(sys.executable, "-c", """
import os
from pathlib import Path
from PySide6.QtWidgets import QApplication
from rt_pdf.app import PDFReader
from rt_pdf.paths import logo_sources

os.chdir(Path.home())
app = QApplication([])
window = PDFReader()
window.open_tool("convert")
tool = window.pages.currentWidget()
tool.set_files([str(next(logo_sources()))])
tool._start(str(Path.home() / "converted.pdf"), {})
assert tool.process.waitForFinished(10000)
assert tool.result, tool.status.text()
window.close()
""", cwd=app)
        self.assertTrue((self.home / "converted.pdf").read_bytes().startswith(b"%PDF"))

    def test_terminal_command_across_shells(self):
        self.home.mkdir()
        self.env["ZDOTDIR"] = str(self.home / "zsh settings")
        bashrc = self.home / ".bashrc"
        bashrc.write_text("# existing preferences")
        (self.home / ".bash_profile").write_text('. "$HOME/.bashrc"\n')
        original_path = self.env["PATH"]
        self.env["PATH"] = f"{self.home}/.local/bin:{original_path}"
        self.command("./install.sh", "--use-python", sys.executable)
        self.env["PATH"] = original_path
        self.assertTrue(bashrc.read_text().startswith("# existing preferences\n"))

        configs = (".profile", ".bashrc", ".bash_profile", "zsh settings/.zshenv",
                   ".config/fish/conf.d/rt-pdf.fish", ".config/environment.d/90-rt-pdf.conf")
        before = {p: p.read_bytes() for p in map(self.home.joinpath, configs) if p.is_file()}
        self.command("./install.sh", "--use-python", sys.executable)
        self.assertEqual(before, {p: p.read_bytes() for p in before})

        # Check discovery and argument forwarding without starting a GUI.
        entry = self.data / "rt-pdf/app/main.py"
        entry.write_text("import sys\nprint(repr(sys.argv[1:]))\n")
        launcher = self.home / ".local/bin/rt-pdf"
        for shell, option in (("sh", "-lc"), ("bash", "-ic"), ("bash", "-lc"),
                              ("zsh", "-ic"), ("fish", "-ic")):
            if not shutil.which(shell):
                continue
            with self.subTest(shell=shell, option=option):
                output = self.command(shell, option, 'command -v rt-pdf; rt-pdf "lecture notes.pdf"').stdout
                self.assertIn(str(launcher), output)
                self.assertIn("['lecture notes.pdf']", output)

    def test_terminal_path_opt_out_and_existing_install(self):
        self.command("./install.sh", "--no-path", "--use-python", sys.executable)
        self.assertFalse((self.home / ".bashrc").exists())
        self.assertFalse((self.home / ".profile").exists())
        self.assertFalse((self.home / ".config/fish/conf.d/rt-pdf.fish").exists())
        launcher = self.home / ".local/bin/rt-pdf"
        original = launcher.stat().st_mtime_ns
        self.command("./install.sh", "--setup-path")
        self.assertEqual(launcher.stat().st_mtime_ns, original)
        self.assertFalse((self.home / ".bash_profile").exists())
        path = self.command("sh", "-c", '. "$HOME/.profile"; . "$HOME/.profile"; echo "$PATH"')
        self.assertEqual(path.stdout.strip().split(":").count(str(launcher.parent)), 1)

