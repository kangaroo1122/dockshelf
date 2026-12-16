"""Reopen real GTK windows using temporary preferences and no Docker connection."""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch


def exercise(start, end):
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import Gdk, GLib, Gtk, WebKit2

    from dockshelf import desktop
    from dockshelf.engine import Docker
    from dockshelf.storage import read_window_state

    Docker.current = staticmethod(lambda: Docker("unix:///unused", "test"))
    Docker.images = lambda self: {}
    # Give the test a separate application id even if the release build is running.
    sizes = {"initial": desktop.SIZE, "normal": (934, 604)}
    steps = ["wait", "change", "check", "close"]
    failure = []
    deadline = time.monotonic()+10
    last = None

    def advance():
        nonlocal last
        windows = [w for w in Gtk.Window.list_toplevels() if isinstance(w, Gtk.ApplicationWindow)]
        if time.monotonic() > deadline:
            failure.append("timed out " + str(steps))
            if windows:
                windows[0].destroy()
            return False
        if not windows:
            return True
        win = windows[0]
        view = win.get_child()
        state = win.get_window().get_state()
        mode = ("fullscreen" if state & Gdk.WindowState.FULLSCREEN else
                "maximized" if state & Gdk.WindowState.MAXIMIZED else "normal")
        snapshot = mode, tuple(win.get_size()), view.is_loading(), view.get_uri()
        if snapshot != last:
            print("Observed", snapshot, flush=True)
            last = snapshot
        if view.is_loading() or not view.get_uri():
            return True
        step = steps[0]
        if step == "wait":
            wanted = "normal" if start == "initial" else start
            if mode != wanted or (start in sizes and tuple(win.get_size()) != sizes[start]):
                return True
        elif step == "change":
            if end == "normal" and start == "initial":
                win.resize(*sizes["normal"])
            elif end == "maximized":
                win.maximize()
            elif start == "maximized":
                win.unmaximize()
            else:
                script = ("$('fullscreen').click()" if end == "fullscreen" else
                          "document.dispatchEvent(new KeyboardEvent('keydown', {key:'F11'}))")
                view.evaluate_javascript(script, -1, None, None, None)
        elif step == "check":
            if mode != end:
                return True
            if mode == "normal" and tuple(win.get_size()) != sizes["normal"]:
                return True
        else:
            win.close()
        print(step, mode, tuple(win.get_size()), flush=True)
        steps.pop(0)
        return bool(steps)

    GLib.timeout_add(350, advance)
    with patch("dockshelf.updates.Updater.check", return_value=None):
        desktop.linux("io.dockshelf.WindowTest")
    assert not failure and not steps, (failure,steps)
    actual = read_window_state(desktop.SIZE, desktop.MIN_SIZE)
    assert actual == (end, sizes["normal"]), actual
    print("Saved", actual, flush=True)


if __name__ == "__main__":
    if len(sys.argv) == 3:
        exercise(*sys.argv[1:])
    else:
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, XDG_CONFIG_HOME=tmp)
            modes = ["initial", "normal", "maximized", "normal", "fullscreen", "normal"]
            for start, end in zip(modes, modes[1:]):
                print("Testing", start, "->", end, flush=True)
                subprocess.run([sys.executable,"-m","tests.window_smoke",start,end],
                               env=env,check=True,timeout=20)
            assert not (Path(tmp)/"dockshelf/settings.json").exists()
