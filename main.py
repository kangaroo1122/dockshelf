#!/usr/bin/env python3
import sys

from dockshelf.desktop import main, page


def self_test():
    """Check frozen resources and GUI dependencies without opening a window."""
    html = page()
    for marker in ("function editProfile", "function refresh", "defaultPlatform"):
        if marker not in html:
            raise RuntimeError("Missing UI resource " + marker)
    if sys.platform in ("darwin", "win32"):
        import webview
        from dockshelf.connections import desktop_vault
        desktop_vault()
        if sys.platform == "win32":
            from webview.platforms import winforms
        else:
            from webview.platforms import cocoa
    else:
        import gi
        gi.require_version("Gtk", "3.0")
        gi.require_version("WebKit2", "4.1")
        from gi.repository import Gtk, WebKit2
    return 0


if __name__ == "__main__":
    raise SystemExit(self_test() if sys.argv[1:] == ["--self-test"] else main())
