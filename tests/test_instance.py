import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

from dockshelf import desktop, instance


def guard(folder):
    if sys.platform == "win32":
        return instance.windows_instance("DockShelf test window", "io.dockshelf.test." + folder.name)
    return instance.mac_instance(folder)


class InstanceTests(unittest.TestCase):
    def test_process_lock_and_recovery_after_crash(self):
        # Exercise the actual Windows mutex on Windows and the macOS flock on POSIX.
        child = """
import os, sys
from pathlib import Path
from tests.test_instance import guard
with guard(Path(sys.argv[1])) as primary:
    print(os.getpid() if primary else 0, flush=True)
    sys.stdin.read()
    os._exit(23)  # Bypass the guard's cleanup to simulate a crash.
"""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with subprocess.Popen([sys.executable, "-c", child, folder],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  cwd=Path(__file__).resolve().parents[1], text=True) as owner:
                pid = int(owner.stdout.readline())
                self.assertGreater(pid, 0)
                with patch.object(instance, "_show_mac_app") as mac, \
                        patch.object(instance, "_show_windows_window") as win, \
                        guard(root) as primary:
                    self.assertFalse(primary)
                    if sys.platform == "win32":
                        win.assert_called_once_with("DockShelf test window")
                    else:
                        mac.assert_called_once_with(pid)
                # A Windows venv may launch the lock holder through a separate
                # redirector. Let the holder exit and wait for its exit code.
                owner.stdin.close()
                self.assertEqual(owner.wait(timeout=10), 23)
            for _ in range(2):
                with guard(root) as primary:
                    self.assertTrue(primary)

    def test_duplicate_exits_before_loading_webview(self):
        for system, name in [("win32", "windows_instance"), ("darwin", "mac_instance")]:
            with self.subTest(system=system), patch("sys.platform", system), \
                    patch.object(desktop, name, return_value=nullcontext(False)), \
                    patch.object(desktop, "portable") as launch:
                self.assertEqual(desktop.main(), 0)
                launch.assert_not_called()

    def test_windows_releases_mutex_when_startup_fails(self):
        kernel = Mock()
        with patch.object(instance.ctypes, "WinDLL", return_value=kernel, create=True), \
                patch.object(instance.ctypes, "set_last_error", create=True), \
                patch.object(instance.ctypes, "get_last_error", return_value=0, create=True), \
                patch("sys.platform", "win32"), \
                patch.object(desktop, "portable", side_effect=RuntimeError("failed to open")):
            with self.assertRaisesRegex(RuntimeError, "failed to open"):
                desktop.main()
            kernel.CloseHandle.assert_called_once_with(kernel.CreateMutexW.return_value)

    def test_windows_only_restores_minimized_windows(self):
        user = Mock()
        hwnd = 2**32 + 123
        user.FindWindowW.return_value = hwnd
        with patch.object(instance.ctypes, "WinDLL", return_value=user, create=True):
            user.IsIconic.return_value = False
            instance._show_windows_window(desktop.TITLE)
            user.ShowWindowAsync.assert_not_called()
            user.SetForegroundWindow.assert_called_once_with(hwnd)
            user.IsIconic.return_value = True
            instance._show_windows_window(desktop.TITLE)
            user.ShowWindowAsync.assert_called_once_with(hwnd, 9)
            self.assertEqual(user.SetForegroundWindow.call_count, 2)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux abstract sockets")
    def test_linux_without_session_bus_wakes_existing_window(self):
        name = "io.dockshelf.Test" + str(os.getpid())
        try:
            channel = instance.linux_activation_socket(name)
        except PermissionError:
            self.skipTest("Sandbox disallows binding local sockets")
        with channel:
            self.assertIsNone(instance.linux_activation_socket(name))
            self.assertEqual(channel.recv(16), b"show")
        with instance.linux_activation_socket(name) as reopened:
            self.assertIsNotNone(reopened)
