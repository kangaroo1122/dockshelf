"""Keep a single DockShelf window in the current desktop session."""

import ctypes
import errno
import os
import socket
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path

APP_ID = "io.dockshelf.Dockshelf"


def _show_windows_window(title):
    user = ctypes.WinDLL("user32.dll")
    user.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
    user.FindWindowW.restype = wintypes.HWND
    user.IsIconic.argtypes = (wintypes.HWND,)
    user.ShowWindowAsync.argtypes = (wintypes.HWND, ctypes.c_int)
    user.SetForegroundWindow.argtypes = (wintypes.HWND,)
    hwnd = user.FindWindowW(None, title)
    if hwnd:
        if user.IsIconic(hwnd):
            user.ShowWindowAsync(hwnd, 9)  # SW_RESTORE
        user.SetForegroundWindow(hwnd)


@contextmanager
def windows_instance(title, app_id=APP_ID):
    kernel = ctypes.WinDLL("kernel32.dll", use_last_error=True)
    kernel.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    # Only existence matters. Keep the handle open for the lifetime of the GUI.
    ctypes.set_last_error(0)
    handle = kernel.CreateMutexW(None, False, "Local\\" + app_id)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            _show_windows_window(title)
            yield False
        else:
            yield True
    finally:
        kernel.CloseHandle(handle)


def _show_mac_app(pid):
    from AppKit import (NSApplicationActivateAllWindows, NSApplicationActivateIgnoringOtherApps,
                        NSRunningApplication)

    app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
    if app is not None:
        app.activateWithOptions_(NSApplicationActivateAllWindows | NSApplicationActivateIgnoringOtherApps)


@contextmanager
def mac_instance(folder=None):
    import fcntl

    if folder is None:
        folder = Path.home() / "Library/Caches" / APP_ID
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Keep a stable inode across launches. Only the kernel lock determines ownership.
    with (folder / "instance.lock").open("a+b") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            file.seek(0)
            pid = file.read(16)
            if pid.isdigit() and 0 < int(pid) < 2**31:
                _show_mac_app(int(pid))
            yield False
        else:
            file.truncate(0)
            file.write(str(os.getpid()).encode("ascii"))
            file.flush()
            yield True


def linux_activation_socket(app_id):
    """Fallback for GTK desktops without a D-Bus session bus."""
    # Linux abstract sockets disappear when their last descriptor closes.
    address = f"\0{app_id}.{os.getuid()}"
    channel = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    channel.setblocking(False)
    try:
        channel.bind(address)
    except OSError as error:
        with channel:
            if error.errno != errno.EADDRINUSE:
                raise
            try:
                channel.sendto(b"show", address)
            except (BlockingIOError, ConnectionRefusedError):
                pass  # A wakeup is already queued, or the primary is exiting.
        return None
    return channel
