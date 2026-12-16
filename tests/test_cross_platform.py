import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from dockshelf.connections import secret
from dockshelf.desktop import native_window_mode
from dockshelf.engine import Docker, UserError, local_manifests
from dockshelf.remote import preferred_platform
from dockshelf.storage import read_settings, write_settings
from tests.test_dockshelf import ONE


class CrossPlatform(unittest.TestCase):
    @patch("dockshelf.connections.desktop_vault")
    def test_native_password_scope_and_removal(self, vault):
        cfg = dict(id="one", user="demo", url="https://example.test")
        for system in ("darwin", "win32"):
            backend = vault.return_value = Mock()
            with self.subTest(system=system), patch("sys.platform", system):
                backend.get_password.return_value = "sample"
                secret("store", cfg, "sample")
                target = backend.set_password.call_args.args[0]
                backend.set_password.assert_called_once_with(target, cfg["user"], "sample")
                self.assertEqual(secret("lookup", cfg), "sample")
                backend.get_password.assert_called_once_with(target, cfg["user"])
                for change in [dict(id="two"), dict(user="other"), dict(url="https://new.test")]:
                    secret("lookup", {**cfg, **change})
                    self.assertNotEqual(backend.get_password.call_args.args[0], target)
                secret("clear", cfg)
                backend.delete_password.assert_called_once_with(target, cfg["user"])
                backend.get_password.side_effect = OSError("unavailable")
                with self.assertRaises(UserError):
                    secret("lookup", cfg)

    def test_window_modes(self):
        with patch("sys.platform", "darwin"):
            window = Mock()
            window.styleMask.return_value = 1 << 14
            self.assertEqual(native_window_mode(window, "normal"), "fullscreen")
            window.styleMask.return_value = 0
            window.isMiniaturized.return_value = False
            window.isZoomed.return_value = True
            self.assertEqual(native_window_mode(window, "normal"), "maximized")
            window.isZoomed.return_value = False
            self.assertEqual(native_window_mode(window, "fullscreen"), "normal")
        with patch("sys.platform", "win32"):
            window = SimpleNamespace(is_fullscreen=True, WindowState="Maximized")
            self.assertEqual(native_window_mode(window, "normal"), "fullscreen")
            window.is_fullscreen = False
            self.assertEqual(native_window_mode(window, "normal"), "maximized")
            window.WindowState = "Minimized"
            self.assertEqual(native_window_mode(window, "maximized"), "maximized")
            window.WindowState = "Normal"
            self.assertEqual(native_window_mode(window, "maximized"), "normal")

    @patch("sys.platform", "win32")
    @patch("dockshelf.engine.docker_path", return_value="docker.exe")
    @patch("dockshelf.engine.subprocess.run")
    def test_local_pipe_manifests_and_fallback(self, run, path):
        host = "npipe:////./pipe/docker_engine"
        entries = [{"Kind": "image", "Available": True,
                    "ImageData": {"Platform": {"os": "linux", "architecture": arch}}}
                   for arch in ("amd64", "arm64")]
        data = json.dumps([{"Id": ONE.id, "Manifests": entries}]).encode()
        run.return_value.stdout = b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n" + data
        self.assertEqual(local_manifests("npipe:////elsewhere/pipe/docker_engine"), {})
        run.assert_not_called()
        self.assertEqual(local_manifests(host), {ONE.id: ["linux/amd64", "linux/arm64"]})
        self.assertEqual(run.call_args.args[0], ["docker.exe", "--host", host, "system", "dial-stdio"])
        self.assertIn(b"manifests=true", run.call_args.kwargs["input"])
        run.side_effect = subprocess.TimeoutExpired("docker", 5)
        with patch.object(Docker, "run", return_value=json.dumps([ONE.id, "windows", "amd64", ""])):
            self.assertEqual(Docker(host, "local").platforms([ONE]), {ONE.id: ["windows/amd64"]})

    @patch("dockshelf.remote.machine.machine", return_value="AMD64")
    @patch("dockshelf.engine.execute")
    def test_engine_platform_precedes_host(self, execute, machine):
        docker = Docker("unix:///tmp/test.sock", "local")
        options = ["windows/amd64", "linux/amd64", "linux/arm64/v8"]
        execute.return_value = "linux/arm64"
        self.assertEqual(preferred_platform(options, docker.server_platform()), "linux/arm64/v8")
        execute.return_value = "windows/amd64"
        self.assertEqual(preferred_platform(options, docker.server_platform()), "windows/amd64")
        execute.side_effect = UserError("offline")
        self.assertEqual(preferred_platform(options, docker.server_platform()), "linux/amd64")

    def test_setting_is_optional_and_can_be_cleared(self):
        with tempfile.TemporaryDirectory() as tmp, patch("dockshelf.storage.settings_path",
                                                        return_value=Path(tmp)/"settings.json"):
            write_settings(tmp, "number", "windows/arm64")
            self.assertEqual(read_settings()["platform"], "windows/arm64")
            with self.assertRaises(UserError):
                write_settings(tmp, "number", "no-such-platform")
            write_settings(tmp, "number", "")
            self.assertNotIn("platform", read_settings())
