import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import ANY, Mock, call, patch

import main
from dockshelf.desktop import load_webview

ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "packaging"), *sys.path]):
    import build
    import windows_runtime


class DesktopBuildTests(unittest.TestCase):
    def test_macos_signs_and_verifies_bundle_before_test_and_dmg_before_publish(self):
        for machine, target in (("arm64", "macos-arm64"), ("x86_64", "macos-amd64")):
            with self.subTest(machine=machine), tempfile.TemporaryDirectory() as tmp, \
                    patch("sys.platform", "darwin"), patch("platform.machine", return_value=machine), \
                    patch.object(Path, "symlink_to"), patch.object(build, "OUT", Path(tmp)), \
                    patch.object(build, "run") as run:
                stage = Path(tmp) / "stage"
                stage.mkdir()
                app = ROOT / "build" / f"darwin-{machine}" / "DockShelf.app"
                exe = app / "Contents/MacOS/DockShelf"
                dmg = stage / f"DockShelf-{target}.dmg"
                dmg.write_bytes(b"installer")
                build.desktop_package("python", target, stage)
                self.assertEqual(run.call_args_list, [
                    call("python", build.PACK / "freeze.py"),
                    call("lipo", exe, "-verify_arch", machine),
                    call("codesign", "--force", "--sign", "-", "--timestamp=none", app),
                    call("codesign", "--verify", "--deep", "--strict", "--verbose=2", app),
                    call(exe, "--self-test", timeout=120, env=ANY),
                    call("ditto", app, stage / "volume" / app.name),
                    call("hdiutil", "create", "-volname", "DockShelf", "-srcfolder", stage / "volume",
                         "-format", "UDZO", dmg),
                    call("codesign", "--force", "--sign", "-", "--timestamp=none",
                         "--identifier", "io.dockshelf.Dockshelf.dmg", dmg),
                    call("codesign", "--verify", "--strict", "--verbose=2", dmg),
                    call("hdiutil", "verify", dmg),
                ])
                self.assertTrue((build.OUT / dmg.name).is_file())

    def test_macos_signature_failure_prevents_publishing(self):
        def fail_verification(*args, **kwargs):
            if args[:2] == ("codesign", "--verify") and args[-1].suffix == ".dmg":
                raise subprocess.CalledProcessError(1, args)

        with tempfile.TemporaryDirectory() as tmp, patch("sys.platform", "darwin"), \
                patch.object(Path, "symlink_to"), patch.object(build, "OUT", Path(tmp)), \
                patch.object(build, "run", side_effect=fail_verification):
            stage = Path(tmp) / "stage"
            stage.mkdir()
            dmg = stage / "DockShelf-macos-arm64.dmg"
            dmg.write_bytes(b"invalid")
            with self.assertRaises(subprocess.CalledProcessError):
                build.desktop_package("python", "macos-arm64", stage)
            self.assertFalse((build.OUT / dmg.name).exists())

    def test_windows_only_bundles_runtime_on_arm64(self):
        for target in ("windows-amd64", "windows-arm64"):
            with self.subTest(target=target), patch("sys.platform", "win32"), \
                    patch.object(build, "windows_compiler", return_value="ISCC.exe"), \
                    patch.object(sys, "path", [str(ROOT / "packaging"), *sys.path]), \
                    patch.object(windows_runtime, "bundle_runtime") as bundle, \
                    patch.object(build, "run"), \
                    patch.object(build, "self_test", side_effect=RuntimeError("stop before ISCC")) as check:
                with self.assertRaisesRegex(RuntimeError, "stop before ISCC"):
                    build.desktop_package("python", target, ROOT)
                if target == "windows-arm64":
                    bundle.assert_called_once_with(check.call_args.args[0].parent)
                else:
                    bundle.assert_not_called()

    def test_arm64_webview_loads_private_desktop_runtime(self):
        pythonnet, clr, webview = Mock(), Mock(), Mock()
        with patch.dict(sys.modules, pythonnet=pythonnet, clr=clr, webview=webview), \
                patch("sys.platform", "win32"), patch.object(sys, "frozen", True, create=True), \
                patch("sysconfig.get_platform", return_value="win-arm64"):
            self.assertIs(load_webview(), webview)
        config = ROOT / "dockshelf/windows.runtimeconfig.json"
        settings = json.loads(config.read_text())["runtimeOptions"]
        self.assertEqual(settings["framework"]["name"], "Microsoft.WindowsDesktop.App")
        self.assertEqual(settings["framework"]["version"].split(".")[0], windows_runtime.VERSION.split(".")[0])
        pythonnet.load.assert_called_once_with("coreclr", runtime_config=str(config),
                                               dotnet_root=str(Path(sys.executable).parent / "dotnet"))
        clr.AddReference.assert_called_once_with("Microsoft.Win32.SystemEvents")

    def test_x64_webview_keeps_default_runtime(self):
        pythonnet, webview = Mock(), Mock()
        with patch.dict(sys.modules, pythonnet=pythonnet, webview=webview), \
                patch("sys.platform", "win32"), patch("sysconfig.get_platform", return_value="win-amd64"):
            self.assertIs(load_webview(), webview)
        pythonnet.load.assert_not_called()

    @unittest.skipUnless(hasattr(hashlib, "file_digest"), "Release builds use Python 3.12")
    def test_bad_runtime_download_is_rejected_before_extracting(self):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w") as z:
            z.writestr("dotnet.exe", b"invalid")
        archive.seek(0)
        with tempfile.TemporaryDirectory() as folder, patch("urllib.request.urlopen", return_value=archive), \
                patch("builtins.print"):
            with self.assertRaisesRegex(RuntimeError, "SHA-512 mismatch"):
                windows_runtime.bundle_runtime(Path(folder))
            self.assertEqual(list((Path(folder) / "dotnet").iterdir()), [])

    def test_windowed_self_test_forwards_exception_and_fails_build(self):
        def invoke(*args, env, timeout):
            with patch.dict(os.environ, env), patch.object(main, "self_test", side_effect=ImportError("WinForms")):
                code = main.run_self_test()
                if code:
                    raise subprocess.CalledProcessError(code, args)

        with tempfile.TemporaryDirectory() as folder, patch.object(build, "run", side_effect=invoke), \
                patch.dict(os.environ, GITHUB_ACTIONS="true"), patch("sys.stdout", new_callable=io.StringIO) as log:
            with self.assertRaises(subprocess.CalledProcessError):
                build.self_test("DockShelf.exe", Path(folder))
            self.assertIn("::error title=DockShelf build::Desktop self-test: ImportError: WinForms", log.getvalue())
