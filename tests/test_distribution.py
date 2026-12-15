"""Check the public distribution without running historical candidates."""
import hashlib
from pathlib import Path
import subprocess
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "workspace"
ZIP = ROOT / "lab/workspace/LEVIS-WORKSPACE-0.1.3.zip"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def manifest(path):
    lines = path.read_text(encoding="utf8").splitlines()
    return {name: digest for digest, name in (line.split("  ", 1) for line in lines)}


class Distribution(unittest.TestCase):
    def test_published_download(self):
        self.assertEqual(sha(ZIP), "86ac2a04af63704951357f37aabe7d82ae3fac53165a2f24186f3fead419a23b")

    def test_source_mirror(self):
        files = manifest(APP / "MANIFEST-SHA256.txt")
        files["MANIFEST-SHA256.txt"] = sha(APP / "MANIFEST-SHA256.txt")
        with zipfile.ZipFile(ZIP) as archive:
            names = [entry.filename for entry in archive.infolist() if not entry.is_dir()]
            self.assertCountEqual(names, [ZIP.stem + "/" + name for name in files])
            for name, digest in files.items():
                with self.subTest(name=name):
                    self.assertEqual(sha(APP / name), digest)
                    self.assertEqual(archive.read(ZIP.stem + "/" + name), (APP / name).read_bytes())

    @unittest.skipUnless((ROOT / ".git").exists(), "requires Git checkout")
    def test_tracked_coverage(self):
        tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).decode().split("\0")[:-1]
        self.assertCountEqual(tracked, [*manifest(ROOT / "PUBLIC_SHA256SUMS.txt"), "PUBLIC_SHA256SUMS.txt"])
        app_files = [name[len("workspace/"):] for name in tracked if name.startswith("workspace/")]
        self.assertCountEqual(app_files, [*manifest(APP / "MANIFEST-SHA256.txt"), "MANIFEST-SHA256.txt"])

    def test_public_checksums(self):
        for name, digest in manifest(ROOT / "PUBLIC_SHA256SUMS.txt").items():
            with self.subTest(name=name):
                self.assertEqual(sha(ROOT / name), digest)
