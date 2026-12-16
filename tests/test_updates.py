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


def response(tag="v1.10.0", names=(), **extra):
    payload = {"tag_name": tag, "draft": False, "prerelease": False,
               "assets": [{"name": name, "state": "uploaded"} for name in names]}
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
        assets = [{"name": name, "state": "uploaded", "browser_download_url": "https://invalid.example/"}
                  for names in targets.values() for name in names]
        assets.append({"name": "dockshelf_all.deb", "state": "uploaded"})
        for target, expected in targets.items():
            with self.subTest(target=target), patch.object(updates, "current_target", return_value=target):
                self.urlopen.return_value = response(assets=assets, html_url="https://invalid.example/")
                self.assertEqual(self.updater.check()["assets"], expected)
                for name in expected:
                    self.updater.open_release(name)
                    self.browser.assert_called_with(f"{updates.RELEASES}/download/v1.10.0/{name}")
        self.browser.reset_mock()
        for invalid in ("../file", "https://invalid.example", "DockShelf-windows-amd64.exe"):
            with self.assertRaises(UserError):
                self.updater.open_release(invalid)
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
