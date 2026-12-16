import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import call, patch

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

    def test_plan_compares_version_values_across_the_whole_push(self):
        before, after = "b" * 40, "a" * 40
        with patch.object(ci.subprocess, "check_output") as show:
            show.side_effect = [b'VERSION = "1.2.3"', b"# Formatting only\nVERSION: str = '1.2.3'\n"]
            self.assertFalse(ci.should_package("push", before, after))
            self.assertEqual(show.call_args_list, [
                call(["git", "show", f"{sha}:dockshelf/__init__.py"], cwd=ROOT)
                for sha in (before, after)
            ])
            show.side_effect = [b'VERSION = "1.2.3"', b'VERSION = "1.2.4"']
            self.assertTrue(ci.should_package("push", before, after))

    def test_manual_build_and_new_branch_do_not_need_a_previous_commit(self):
        with patch.object(ci, "version_at") as previous:
            self.assertTrue(ci.should_package("workflow_dispatch", "", "a" * 40))
            self.assertFalse(ci.should_package("push", "0" * 40, "a" * 40))
            previous.assert_not_called()

    @unittest.skipUnless(yaml, "Release builds include PyYAML")
    def test_workflow_dispatch_and_permissions(self):
        workflow = yaml.safe_load((ROOT / ".github/workflows/build.yml").read_text(encoding="utf-8"))
        self.assertEqual(workflow["on"]["push"]["branches"], ["main"])
        self.assertEqual(set(workflow["on"]["push"]["paths-ignore"]), {"**.md", "docs/**", ".gitignore"})
        target = workflow["on"]["workflow_dispatch"]["inputs"]["target"]
        self.assertEqual(target["options"], ["all", *ci.RUNNERS])
        self.assertEqual(target["default"], "all")
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        jobs = workflow["jobs"]
        plan = jobs["plan"]["steps"]
        self.assertEqual(plan[0]["with"]["fetch-depth"], 0)
        self.assertIn("github.event.before", plan[1]["env"]["BEFORE"])
        self.assertEqual(plan[-1]["if"], "steps.select.outputs.package == 'false'")
        self.assertIn("unittest discover", plan[-1]["run"])
        self.assertEqual(jobs["build"]["if"], "needs.plan.outputs.package == 'true'")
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
