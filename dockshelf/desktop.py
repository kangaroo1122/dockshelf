"""Offline system WebView hosts for the same UI and Docker service."""

import json
import sys
import threading
from pathlib import Path

from .certificates import CERT_PATTERNS
from .instance import APP_ID, linux_activation_socket, mac_instance, windows_instance
from .service import Service
from .storage import ARCHIVE_PATTERNS, read_window_state, write_window_state

UI = Path(__file__).with_name("ui")
TITLE = "镜仓 · DockShelf"
SIZE = (1100, 720)
MIN_SIZE = (840, 540)


def page():
    html = (UI / "index.html").read_text(encoding="utf-8")
    for name in ("style.css", "app.js", "updates.js", "remote.js", "logo.svg", "harbor.svg"):
        html = html.replace("{{" + name + "}}", (UI / name).read_text(encoding="utf-8"))
    return html


def linux(application_id=APP_ID):
    import gi
    gi.require_version("Gdk", "3.0")
    gi.require_version("Gtk", "3.0")
    gi.require_version("WebKit2", "4.1")
    from gi.repository import Gdk, GLib, Gtk, WebKit2

    GLib.set_application_name(TITLE)
    GLib.set_prgname("dockshelf")
    application = Gtk.Application(application_id=application_id)
    channel = watch = None

    def activate(app):
        nonlocal channel, watch
        windows = app.get_windows()
        if windows:
            (app.get_active_window() or windows[0]).present()
            return
        if app.get_dbus_connection() is None:
            channel = linux_activation_socket(application_id)
            if channel is None:
                return

            def wake(*_):
                channel.recv(16)
                app.activate()
                return GLib.SOURCE_CONTINUE

            watch = GLib.io_add_watch(channel.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN, wake)
        service = Service()
        win = Gtk.ApplicationWindow(application=app, title=TITLE)
        mode, normal_size = read_window_state(SIZE, MIN_SIZE)
        display = win.get_display()
        monitor = display.get_primary_monitor() or display.get_monitor(0)
        if monitor:
            area = monitor.get_workarea()
            normal_size = (max(MIN_SIZE[0], min(area.width, normal_size[0])),
                           max(MIN_SIZE[1], min(area.height, normal_size[1])))
        win.set_default_size(*normal_size)
        win.set_size_request(*MIN_SIZE)
        win.set_icon_from_file(str(UI / "logo.svg"))
        win.set_position(Gtk.WindowPosition.CENTER)
        view = WebKit2.WebView()
        view.get_settings().set_javascript_can_access_clipboard(True)
        view.connect("context-menu", lambda *_: True)
        manager = view.get_user_content_manager()
        flags = Gdk.WindowState

        def remember_size(_window, _allocation):
            nonlocal normal_size
            if not win.get_mapped():
                return
            state = win.get_window().get_state()
            if not state & (flags.FULLSCREEN | flags.MAXIMIZED | flags.ICONIFIED | flags.TILED):
                # On Wayland the configure event can include shadows and title bars.
                normal_size = tuple(win.get_size())

        def toggle_fullscreen():
            if win.get_window().get_state() & flags.FULLSCREEN:
                win.unfullscreen()
            else:
                win.fullscreen()

        def emit(method, *args):
            params = ",".join(json.dumps(arg) for arg in args)
            view.evaluate_javascript(f"window.{method}({params})", -1, None, None, None)

        def choose(folder, archives=False, certificate=False):
            title = "选择镜像归档（可多选）" if archives else "选择导出目录"
            if certificate:
                title = "选择 CA 证书"
            action = Gtk.FileChooserAction.OPEN if archives or certificate else Gtk.FileChooserAction.SELECT_FOLDER
            dialog = Gtk.FileChooserNative.new(title, win, action, "选择", "取消")
            if archives or certificate:
                dialog.set_select_multiple(archives)
                filters = ("CA 证书", CERT_PATTERNS) if certificate else ("Docker 镜像归档", ARCHIVE_PATTERNS)
                for label, patterns in (filters, ("所有文件", ("*",))):
                    file_filter = Gtk.FileFilter()
                    file_filter.set_name(label)
                    for pattern in patterns:
                        file_filter.add_pattern(pattern)
                    dialog.add_filter(file_filter)
            if folder and Path(folder).expanduser().is_dir():
                dialog.set_current_folder(str(Path(folder).expanduser()))
            try:
                if dialog.run() != Gtk.ResponseType.ACCEPT:
                    return None
                return dialog.get_filenames() if archives else dialog.get_filename()
            finally:
                dialog.destroy()

        def message(_manager, result):
            token, action, data = json.loads(result.get_js_value().to_string())
            if action == "toggleFullscreen":
                toggle_fullscreen()
                emit("onResult", token, {"value": None})
                return

            def run():
                def update(progress):
                    GLib.idle_add(emit, "onProgress", progress)
                response = service.request(action, data, update, choose)
                GLib.idle_add(emit, "onResult", token, response)

            if action in ("choose", "chooseArchives", "chooseCertificate"):
                GLib.idle_add(run)
            else:
                threading.Thread(target=run, daemon=True).start()

        def close(*_):
            if service.lock.locked() or service.updater.downloading:
                emit("waitForTask")
                return True
            state = win.get_window().get_state()
            current = "normal"
            if state & flags.FULLSCREEN:
                current = "fullscreen"
            elif state & flags.MAXIMIZED:
                current = "maximized"
            write_window_state(current, normal_size)
            return False

        def allow_page(_view, decision, kind):
            if kind == WebKit2.PolicyDecisionType.NAVIGATION_ACTION:
                uri = decision.get_navigation_action().get_request().get_uri()
                if uri != "about:blank":
                    decision.ignore()
                    return True
            return False

        manager.connect("script-message-received::dockshelf", message)
        manager.register_script_message_handler("dockshelf")
        view.connect("decide-policy", allow_page)
        win.connect("size-allocate", remember_size)
        win.connect("delete-event", close)
        win.add(view)
        if mode != "normal":
            restore = win.fullscreen if mode == "fullscreen" else win.maximize
            if display.__gtype__.name == "GdkX11Display":
                # Wait for the X11 window manager to frame the normal window.
                def mapped(*_):
                    win.disconnect(map_id)
                    GLib.idle_add(restore)
                map_id = win.connect("map-event", mapped)
            else:
                restore()
        win.show_all()
        view.load_html(page(), None)

    application.connect("activate", activate)
    try:
        return application.run([sys.argv[0]])
    finally:
        if watch is not None:
            GLib.source_remove(watch)
        if channel is not None:
            channel.close()


def native_window_mode(native, previous):
    """Read the final native state after resize/fullscreen events settle."""
    if native is None:
        return previous
    if sys.platform == "darwin":
        # NSWindowStyleMaskFullScreen. Native traffic-light actions bypass the JS button.
        if int(native.styleMask()) & (1 << 14):
            return "fullscreen"
        if native.isMiniaturized():
            return previous
        return "maximized" if native.isZoomed() else "normal"
    if getattr(native, "is_fullscreen", False):
        return "fullscreen"
    state = str(getattr(native, "WindowState", ""))
    if state == "Maximized":
        return "maximized"
    if state == "Normal":
        return "normal"
    return previous


def load_webview():
    # Python.NET's default .NET Framework loader only ships x86/x64 DLLs.
    # Load native Windows Desktop before pywebview imports clr or WinForms.
    if sys.platform == "win32":
        import sysconfig
        if sysconfig.get_platform() == "win-arm64":
            import pythonnet
            options = {"runtime_config": str(Path(__file__).with_name("windows.runtimeconfig.json"))}
            if getattr(sys, "frozen", False):
                options["dotnet_root"] = str(Path(sys.executable).parent / "dotnet")
            pythonnet.load("coreclr", **options)
            import clr
            clr.AddReference("Microsoft.Win32.SystemEvents")
    import webview
    return webview


def portable():
    webview = load_webview()

    service = Service()
    mode, normal_size = read_window_state(SIZE, MIN_SIZE)

    def choose(folder, archives=False, certificate=False):
        if certificate:
            patterns = ";".join(CERT_PATTERNS)
            selected = window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=False,
                                                  file_types=(f"CA 证书 ({patterns})", "所有文件 (*.*)"))
            return selected[0] if selected else None
        if archives:
            patterns = ";".join(ARCHIVE_PATTERNS)
            return window.create_file_dialog(webview.FileDialog.OPEN, directory=folder or "",
                                             allow_multiple=True,
                                             file_types=(f"Docker 镜像归档 ({patterns})", "所有文件 (*.*)"))
        selected = window.create_file_dialog(webview.FileDialog.FOLDER, directory=folder or "")
        return selected[0] if selected else None

    def progress(value):
        window.evaluate_js("window.onProgress(" + json.dumps(value) + ")")

    class Api:
        def request(self, action, data):
            if action == "toggleFullscreen":
                window.toggle_fullscreen()
                return {"value": None}
            response = service.request(action, data, progress, choose)
            if action == "installUpdate" and response.get("value") == "exit":
                window.destroy()
            return response

    def maximized():
        nonlocal mode
        mode = "fullscreen" if sys.platform == "darwin" else "maximized"

    def restored():
        nonlocal mode
        mode = "normal"

    def resized(width, height):
        nonlocal normal_size
        if (mode == "normal" and native_window_mode(window.native, mode) == "normal"
                and width >= MIN_SIZE[0] and height >= MIN_SIZE[1]):
            normal_size = (int(width), int(height))

    def closing():
        if service.lock.locked() or service.updater.downloading:
            window.evaluate_js("window.waitForTask()")
            return False
        write_window_state(native_window_mode(window.native, mode), normal_size)
        return True

    window = webview.create_window(TITLE, html=page(), js_api=Api(), width=normal_size[0],
                                   height=normal_size[1], min_size=MIN_SIZE,
                                   maximized=mode == "maximized", fullscreen=mode == "fullscreen")
    window.events.maximized += maximized
    window.events.restored += restored
    window.events.resized += resized
    window.events.closing += closing
    webview.start()


def main():
    if sys.platform.startswith("linux"):
        return linux()
    guard = windows_instance(TITLE) if sys.platform == "win32" else mac_instance()
    with guard as primary:
        return portable() if primary else 0
