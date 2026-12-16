import hashlib
import os
import runpy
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
PACK = ROOT / "packaging"
with patch.object(sys, "path", [str(PACK), *sys.path]):
    ci = runpy.run_path(str(PACK / "publish_cnb.py"))


class CNB(unittest.TestCase):
    @unittest.skipUnless(yaml, "Build environment includes PyYAML")
    def test_main_pipelines_match_platforms_and_buttons(self):
        config = yaml.safe_load((ROOT / ".cnb.yml").read_text(encoding="utf-8"))
        menu = yaml.safe_load((ROOT / ".cnb/web_trigger.yml").read_text(encoding="utf-8"))
        branch, = menu["branch"]
        self.assertEqual(branch["reg"], "^main$")
        self.assertEqual(list(config), ["main"])
        jobs = config["main"]
        self.assertEqual(len(jobs["push"]), 2)
        events = {item["event"] for item in branch["buttons"]}
        self.assertEqual(events | {"push"}, set(jobs))
        self.assertEqual(len(events), 4)
        for index, arch in enumerate(["amd64", "arm64"]):
            linux = jobs["push"][index]
            self.assertEqual(linux["runner"]["tags"], "cnb:arch:" + ("amd64" if index == 0 else "arm64:v8"))
            self.assertEqual(linux["docker"]["image"], "ubuntu:24.04")
            self.check_scripts(linux, "linux-" + arch)
            for system, tag in [("windows", "windows"), ("macos", "mac")]:
                job, = jobs[f"web_trigger_{system}_{arch}"]
                self.assertEqual(job["runner"], dict(namespace="group", tags=[tag, arch]))
                self.check_scripts(job, f"{system}-{arch}")

    def check_scripts(self, job, target):
        build, publish = job["stages"][-2:]
        self.assertIn("packaging/build.py " + target, build["script"])
        self.assertIn("packaging/publish_cnb.py " + target, publish["script"])
        self.assertNotIn("--dry-run", publish["script"])

    def test_python_architecture_wins_on_windows(self):
        with patch("sys.platform", "win32"), patch("platform.machine", return_value="ARM64"), \
                patch("sysconfig.get_platform", return_value="win-amd64"):
            self.assertEqual(ci["current_target"](), "windows-amd64")

    @unittest.skipUnless(hasattr(hashlib, "file_digest"), "Release builds use Python 3.12")
    def test_products_only_and_checksum_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            file = folder / "DockShelf-macos-arm64.dmg"
            file.write_bytes(b"one")
            sums = folder / "SHA256SUMS"
            row = hashlib.sha256(b"one").hexdigest() + "  " + file.name + "\n"
            sums.write_text(row)
            (folder / "unrelated").write_bytes(b"do not upload")
            verify = ci["verified_files"]
            self.assertEqual(verify("macos-arm64", folder), [file.name, sums.name])
            sums.write_text(row + "extra file\n")
            with self.assertRaises(SystemExit):
                verify("macos-arm64", folder)
            sums.write_text(row)
            file.write_bytes(b"changed")
            with self.assertRaises(SystemExit):
                verify("macos-arm64", folder)

    @patch.dict(os.environ, CNB_OCI_REGISTRY="oci.cnb.cool", CNB_REPO_SLUG_LOWERCASE="test/team/app",
                CNB_TOKEN="test-token", CNB_TOKEN_USER_NAME="cnb")
    @patch("subprocess.run")
    @patch("shutil.which", return_value="oras")
    def test_login_uses_temporary_credentials_and_stdin(self, which, run):
        with patch("builtins.print"):
            ci["publish"]("windows-arm64", ["DockShelf-windows-arm64.exe", "SHA256SUMS"])
        login, upload = run.call_args_list
        self.assertEqual(login.kwargs["input"], b"test-token")
        self.assertIn("--password-stdin", login.args[0])
        for call in (login, upload):
            self.assertNotIn("CNB_TOKEN", call.kwargs["env"])
            self.assertNotIn("test-token", call.args[0])
            config = call.args[0][call.args[0].index("--registry-config")+1]
            self.assertFalse(Path(config).parent.exists())
        self.assertEqual(upload.args[0][-3], "oci.cnb.cool/test/team/app/dockshelf-windows-arm64:latest")
        with patch.dict(os.environ, CNB_OCI_REGISTRY="other.invalid"), self.assertRaises(SystemExit):
            ci["publish"]("windows-arm64", [])
        self.assertEqual(run.call_count, 2)
