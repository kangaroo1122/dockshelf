import hashlib
import runpy
import shutil
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("dpkg"), "Linux packaging")
class PackageTests(unittest.TestCase):
    def test_publishing_twice_keeps_only_latest_and_unrelated_files(self):
        build = Path(__file__).resolve().parents[1] / "packaging/build_linux.py"
        publish = runpy.run_path(str(build))["publish"]
        with tempfile.TemporaryDirectory() as work:
            dest = Path(work)
            stage = dest / "stage"
            stage.mkdir()
            old = ["dockshelf_1.0.0-1_arm64.deb","dockshelf_1.1.0-1_all.deb",
                   "dockshelf-1.2.0-linux-arm64.tar.gz"]
            keep = ["unrelated.deb","backup.tar.gz","dockshelf_1.2.0-1_amd64.deb"]
            for filename in old + keep:
                (dest / filename).write_bytes(b"old")
            current = ["dockshelf_arm64.deb","dockshelf_all.deb","dockshelf-linux-arm64.tar.gz"]
            for payload in [b"new",b"latest"]:
                for filename in current:
                    (stage / filename).write_bytes(payload)
                publish(stage,dest)
                self.assertTrue(all(not (dest / name).exists() for name in old))
                self.assertTrue(all((dest / name).read_bytes()==b"old" for name in keep))
                self.assertTrue(all((dest / name).read_bytes()==payload for name in current))
                digest = hashlib.sha256(payload).hexdigest()
                self.assertEqual((dest / "SHA256SUMS").read_text().splitlines(),
                                 [digest+"  "+name for name in sorted(current)])
