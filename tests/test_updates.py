import hashlib
import io
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from dockshelf import storage, updates
from dockshelf.engine import UserError
from dockshelf.service import Service


PACKAGE = b"test installer"
NAME = "DockShelf-windows-amd64.exe"


def asset(name, **extra):
    return dict({"name": name, "state": "uploaded", "size": len(PACKAGE),
                 "digest": "sha256:" + hashlib.sha256(PACKAGE).hexdigest()}, **extra)


def response(tag="v1.10.0", names=(), **extra):
    payload = {"tag_name": tag, "draft": False, "prerelease": False,
               "assets": [asset(name) for name in names]}
    payload.update(extra)
    return io.BytesIO(json.dumps(payload).encode())


class UpdateTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.enterContext(patch.object(storage, "settings_path", return_value=self.root / "settings.json"))
        self.enterContext(patch.object(updates, "VERSION", "1.9.0"))
        self.urlopen = self.enterContext(patch.object(updates, "urlopen"))
        self.browser = self.enterContext(patch("webbrowser.open_new_tab", return_value=True))
        self.updater = updates.Updater()

    def test_public_latest_and_numeric_comparison(self):
        self.urlopen.return_value = response()
        result = self.updater.check()
        self.assertTrue(result["available"])
        request = self.urlopen.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.github.com/repos/kangaroo1122/dockshelf/releases/latest")
        self.assertFalse(request.has_header("Authorization"))
        self.assertGreater(self.urlopen.call_args.kwargs["timeout"], 0)
        self.browser.assert_not_called()
        for tag in ("v1.9.0", "v1.8.99", "v0.99.99"):
            self.urlopen.return_value = response(tag, ["DockShelf-macos-arm64.dmg"])
            result = self.updater.check()
            self.assertFalse(result["available"])
            self.assertEqual(result["assets"], [])

    def test_only_stable_release_metadata(self):
        for invalid in (response(draft=True), response(prerelease=True), response("v3.0.0-rc.1"),
                        response("v3.0.0/other"), io.BytesIO(b"{}"), io.BytesIO(b"<html>"),
                        io.BytesIO(b" " * updates.MAX_RESPONSE + b"{}")):
            self.urlopen.return_value = invalid
            with self.assertRaisesRegex(UserError, "版本信息"):
                self.updater.check()
        self.assertFalse((self.root / "updates.json").exists())

    def test_matching_installers_and_safe_browser_links(self):
        targets = {
            "macos-arm64": ["DockShelf-macos-arm64.dmg"],
            "macos-amd64": ["DockShelf-macos-amd64.dmg"],
            "windows-arm64": ["DockShelf-windows-arm64.exe"],
            "windows-amd64": ["DockShelf-windows-amd64.exe"],
            "linux-arm64": ["dockshelf_arm64.deb", "dockshelf-linux-arm64.tar.gz"],
            "linux-amd64": ["dockshelf_amd64.deb", "dockshelf-linux-amd64.tar.gz"],
        }
        assets = [asset(name, browser_download_url="https://invalid.example/")
                  for names in targets.values() for name in names]
        assets.append(asset("dockshelf_all.deb"))
        for target, expected in targets.items():
            with self.subTest(target=target), patch.object(updates, "current_target", return_value=target):
                self.urlopen.return_value = response(assets=assets, html_url="https://invalid.example/")
                self.assertEqual(self.updater.check()["assets"], expected)
                for name in expected:
                    self.urlopen.return_value = io.BytesIO(PACKAGE)
                    events = []
                    self.assertTrue(self.updater.download(name, events.append))
                    request = self.urlopen.call_args.args[0]
                    self.assertEqual(request.full_url, f"{updates.RELEASES}/download/v1.10.0/{name}")
                    self.assertFalse(request.has_header("Authorization"))
                    self.assertEqual(events[-1]["received"], len(PACKAGE))
                    self.assertEqual(events[-1]["kind"], "update")
                    self.assertEqual((self.updater.folder / name).read_bytes(), PACKAGE)
        for invalid in ("../file", "https://invalid.example", "DockShelf-windows-amd64.exe"):
            with self.assertRaises(UserError):
                self.updater.download(invalid, None)
        self.browser.assert_not_called()
        self.updater.open_release()
        self.browser.assert_called_once_with(f"{updates.RELEASES}/tag/v1.10.0")

    def test_missing_package_or_unsupported_platform(self):
        self.updater.open_release()
        self.browser.assert_called_once_with(f"{updates.RELEASES}/latest")
        for target in ("macos-amd64", None):
            with patch.object(updates, "current_target", return_value=target):
                self.urlopen.return_value = response(assets=[
                    {"name": "DockShelf-macos-amd64.dmg", "state": "starter"}])
                result = self.updater.check()
                self.assertTrue(result["available"])
                self.assertEqual(result["assets"], [])
        self.browser.return_value = False
        with self.assertRaisesRegex(UserError, "无法打开浏览器"):
            self.updater.open_release()

    def test_cache_reused_across_launches_but_manual_check_refreshes(self):
        self.urlopen.side_effect = [response(), response("v2.0.0"), response("v2.0.1")]
        self.assertTrue(self.updater.check(automatic=True)["available"])
        with patch.object(updates, "VERSION", "1.10.0"):
            self.assertFalse(updates.Updater().check(automatic=True)["available"])
        self.urlopen.assert_called_once()
        self.assertEqual(self.updater.check()["latest"], "v2.0.0")
        with patch("time.time", return_value=time.time() + 86401):
            self.assertEqual(self.updater.check(automatic=True)["latest"], "v2.0.1")
        self.assertEqual(self.urlopen.call_count, 3)

    def test_invalid_cache_and_unwritable_directory(self):
        path = self.root / "updates.json"
        path.write_text(json.dumps({"tag": "../bad", "checked": time.time(), "names": []}))
        self.urlopen.return_value = response()
        with patch.object(storage, "_write_json", side_effect=PermissionError):
            self.assertTrue(self.updater.check(automatic=True)["available"])

    def test_errors_and_retry_do_not_block_image_tasks(self):
        service = Service()
        with service.lock:
            for code, text in ((403, "限制"), (429, "限制"), (404, "正式版本"), (503, "503")):
                self.urlopen.side_effect = HTTPError(updates.LATEST, code, "", {}, None)
                self.assertIn(text, service.request("checkUpdate", {}, None, None)["error"])
            self.urlopen.side_effect = URLError("offline")
            self.assertIn("网络", service.request("checkUpdate", {}, None, None)["error"])
            self.urlopen.side_effect = None
            self.urlopen.return_value = response()
            self.assertTrue(service.request("checkUpdate", {"automatic": True}, None, None)["value"]["available"])
        with service.update_lock:
            self.assertIn("prefs", service.request("settings", {}, None, None)["value"])
            self.assertIn("error", service.request("checkUpdate", {}, None, None))

    def test_automatic_check_preference_is_persisted(self):
        service = Service()
        prefs = service.handle("settings", {})["prefs"]
        self.assertTrue(prefs.get("autoCheckUpdates", True))
        service.handle("saveSettings", dict(prefs, autoCheckUpdates=False))
        self.assertFalse(storage.read_settings()["autoCheckUpdates"])
        service.handle("saveSettings", dict(prefs, autoCheckUpdates=True))
        self.assertTrue(storage.read_settings().get("autoCheckUpdates", True))
        self.urlopen.assert_not_called()

    def check_package(self, updater=None, **extra):
        self.urlopen.return_value = response(names=[NAME], **extra)
        with patch.object(updates, "current_target", return_value="windows-amd64"):
            return (updater or self.updater).check()

    def test_skip_unverifiable_packages_and_hide_build_details(self):
        for invalid in ({"digest": None}, {"digest": "sha256:bad"}, {"size": -1},
                        {"size": 0}, {"size": True}, {"size": "123"}, {"size": 2**32}):
            result = self.check_package(assets=[asset(NAME, **invalid)],
                                        body=" - 修复\n\n<!-- dockshelf-installers -->build details")
            self.assertEqual(result["notes"], "- 修复")
            self.assertEqual(result["assets"], [])
            with self.assertRaises(UserError):
                self.updater.download(NAME, None)

    def test_download_failure_cleanup_and_retry(self):
        self.check_package()
        target = self.updater.folder / NAME
        target.parent.mkdir()
        target.write_bytes(b"previous")
        for bad in (io.BytesIO(b"short"), io.BytesIO(PACKAGE+b"!"),
                    io.BytesIO(b"!" * len(PACKAGE)), URLError("offline"),
                    HTTPError(updates.LATEST, 404, "", {}, None)):
            self.urlopen.side_effect = [bad]
            with self.assertRaises(UserError):
                self.updater.download(NAME, lambda data: None)
            self.assertEqual(list(target.parent.iterdir()), [target])
            self.assertEqual(target.read_bytes(), b"previous")
            self.assertIsNone(self.updater.stop)
            self.assertIsNone(self.updater.ready)
        self.urlopen.side_effect = [io.BytesIO(PACKAGE)]
        self.assertTrue(self.updater.download(NAME, lambda data: None))
        self.assertEqual(target.read_bytes(), PACKAGE)
        self.assertTrue(self.updater.download(NAME, None))
        self.browser.assert_not_called()

    def test_cancel_while_docker_busy_allows_retry_and_install_requires_idle(self):
        service = Service()
        self.check_package(service.updater)
        self.urlopen.side_effect = [io.BytesIO(PACKAGE), io.BytesIO(PACKAGE)]

        def progress(event):
            self.assertEqual(event["total"], len(PACKAGE))
            self.assertIn("error", service.request("checkUpdate", {}, None, None))
            self.assertIn("error", service.request("downloadUpdate", {"asset": NAME}, None, None))
            self.assertEqual(service.request("cancelUpdate", {}, None, None), {"value": None})

        with service.lock:
            result = service.request("downloadUpdate", {"asset": NAME}, progress, None)
            self.assertEqual(result, {"value": False})
            self.assertFalse(list(service.updater.folder.iterdir()))
            result = service.request("downloadUpdate", {"asset": NAME}, lambda data: None, None)
            self.assertEqual(result, {"value": True})
            self.assertIn("镜像操作", service.request("installUpdate", {}, None, None)["error"])
        with patch.object(updates, "launch_installer", return_value="exit") as launch:
            self.assertEqual(service.request("installUpdate", {"path": "unused"}, None, None), {"value": "exit"})
            launch.assert_called_once_with(service.updater.folder / NAME)
            (service.updater.folder / NAME).write_bytes(b"x" * len(PACKAGE))
            self.assertIn("校验", service.request("installUpdate", {}, None, None)["error"])
            self.assertIsNone(service.updater.ready)
            self.assertEqual(launch.call_count, 1)

    @patch.object(updates, "current_target", return_value="windows-amd64")
    def test_reopen_verifies_saved_package_and_refreshes_cached_metadata(self, _target):
        self.check_package()
        self.urlopen.return_value = io.BytesIO(PACKAGE)
        self.updater.download(NAME, lambda data: None)
        again = updates.Updater()
        self.assertEqual(again.check(automatic=True)["ready"], NAME)
        self.urlopen.side_effect = [response(names=[NAME])]
        with patch.object(updates, "launch_installer", return_value="exit") as launch:
            self.assertEqual(again.install(), "exit")
            launch.assert_called_once_with(again.folder / NAME)
        self.assertEqual(self.urlopen.call_count, 3)
        (again.folder / NAME).unlink()
        self.assertIsNone(again.check(automatic=True)["ready"])
        with self.assertRaises(UserError):
            again.install()

    @patch.object(updates, "current_target", return_value="windows-amd64")
    def test_local_cache_alone_cannot_authorize_an_installer(self, _target):
        self.check_package()
        self.updater.folder.mkdir()
        (self.updater.folder / NAME).write_bytes(PACKAGE)
        self.assertEqual(self.updater.check(automatic=True)["ready"], NAME)
        self.urlopen.side_effect = [URLError("offline"), response("v1.11.0", [NAME]),
                                    response(assets=[asset(NAME, digest="sha256:"+"0"*64)])]
        with patch.object(updates, "launch_installer") as launch:
            with self.assertRaises(UserError):
                self.updater.check()
            with self.assertRaisesRegex(UserError, "重新检查"):
                self.updater.install()
            with self.assertRaisesRegex(UserError, "重新检查"):
                self.updater.download(NAME, None)
            launch.assert_not_called()

    def test_launch_uses_native_installers(self):
        path = self.root / NAME
        with patch.object(updates.sys, "platform", "win32"), \
                patch.object(updates.os, "startfile", create=True) as start:
            self.assertEqual(updates.launch_installer(path), "exit")
            start.assert_called_once_with(str(path))
        dmg = self.root / "DockShelf-macos-arm64.dmg"
        with patch.object(updates.sys, "platform", "darwin"), patch.object(updates.subprocess, "run") as run:
            self.assertEqual(updates.launch_installer(dmg), "opened")
            run.assert_called_once_with(["open", str(dmg)], check=True)
        deb = self.root / "dockshelf_arm64.deb"
        with patch.object(updates.sys, "platform", "linux"), patch.object(updates.subprocess, "Popen") as popen:
            self.assertEqual(updates.launch_installer(deb), "opened")
            self.assertEqual(popen.call_args.args[0], ["xdg-open", str(deb)])

    def test_linux_user_installation_prefers_its_archive(self):
        (self.root / ".installed-by-dockshelf").touch()
        with patch.object(updates.sys, "executable", str(self.root / "dockshelf")):
            self.assertEqual(updates.installer_names("linux-arm64"), ["dockshelf-linux-arm64.tar.gz"])
