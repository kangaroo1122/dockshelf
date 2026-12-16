import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    import yaml
except ImportError:
    yaml = None

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "packaging"), *sys.path]):
    import github_actions as ci
    import release


class ActionsTests(unittest.TestCase):
    def test_select_native_runner(self):
        expected = {"linux-amd64": "ubuntu-24.04", "linux-arm64": "ubuntu-24.04-arm",
                    "windows-amd64": "windows-2025", "windows-arm64": "windows-11-arm",
                    "macos-amd64": "macos-15-intel", "macos-arm64": "macos-15"}
        rows = ci.matrix("all")["include"]
        self.assertEqual({r["target"]: r["runner"] for r in rows}, expected)
        for row in rows:
            self.assertEqual(ci.matrix(row["target"]), {"include": [row]})
            self.assertEqual(row["arch"], "arm64" if row["target"].endswith("arm64") else "x64")
        with self.assertRaises(KeyError):
            ci.matrix("unsupported")

    @unittest.skipUnless(yaml, "Release builds include PyYAML")
    def test_workflow_dispatch_and_permissions(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/build.yml").read_text(encoding="utf-8"))
        self.assertEqual(workflow["on"]["push"]["branches"], ["main"])
        target = workflow["on"]["workflow_dispatch"]["inputs"]["target"]
        self.assertEqual(target["options"], ["all", *ci.RUNNERS])
        self.assertEqual(target["default"], "all")
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        jobs = workflow["jobs"]
        self.assertFalse(jobs["build"]["strategy"]["fail-fast"])
        self.assertEqual(jobs["release"]["permissions"], {"contents": "write"})
        self.assertIn("refs/heads/main", jobs["release"]["if"])
        self.assertEqual(jobs["release"]["needs"], "build")
        for job in jobs.values():
            for step in job["steps"]:
                if "uses" in step:
                    self.assertRegex(step["uses"], r"^actions/[\w-]+@[a-f0-9]{40}$")
        self.assertIn("packaging/release.py", jobs["release"]["steps"][-1]["run"])

    def test_python_architecture_wins_on_windows(self):
        with patch("sys.platform", "win32"), patch("platform.machine", return_value="ARM64"), \
                patch("sysconfig.get_platform", return_value="win-amd64"):
            self.assertEqual(ci.current_target(), "windows-amd64")

    @unittest.skipUnless(hasattr(hashlib, "file_digest"), "Release builds use Python 3.12")
    def test_stage_only_products_and_recheck_before_publishing(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(ci, "current_target", return_value="macos-arm64"):
            folder = Path(tmp)
            file = folder / "DockShelf-macos-arm64.dmg"
            file.write_bytes(b"one")
            sums = folder / "SHA256SUMS"
            row = hashlib.sha256(b"one").hexdigest() + "  " + file.name + "\n"
            sums.write_text(row)
            (folder / "unrelated").write_bytes(b"private")
            destination = folder / "dockshelf-macos-arm64"
            with self.assertRaises(ValueError):
                ci.stage("macos-amd64", folder, destination)
            ci.stage("macos-arm64", folder, destination)
            self.assertEqual({item.name for item in destination.iterdir()}, {file.name, sums.name})
            self.assertEqual(list(release.collect(folder)), [file.name])
            (destination / file.name).write_bytes(b"changed")
            with self.assertRaises(ValueError):
                release.collect(folder)
            sums.write_text(row + "extra file\n")
            with self.assertRaises(ValueError):
                ci.verified_files("macos-arm64", folder)

    @unittest.skipUnless(hasattr(hashlib, "file_digest"), "Release builds use Python 3.12")
    def test_six_successful_jobs_yield_nine_installers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with self.assertRaises(ValueError):
                release.collect(root)
            for target in ci.RUNNERS:
                folder = root / ("dockshelf-" + target)
                folder.mkdir()
                data = target.encode()
                sums = []
                for name in ci.products(target):
                    (folder / name).write_bytes(data)
                    sums.append(hashlib.sha256(data).hexdigest() + "  " + name + "\n")
                (folder / "SHA256SUMS").write_text("".join(sums))
            files = release.collect(root)
            self.assertEqual(set(files), release.INSTALLERS)
            self.assertEqual(len(files), 9)
            self.assertEqual(files["dockshelf_all.deb"][0].read_bytes(), b"linux-amd64")
