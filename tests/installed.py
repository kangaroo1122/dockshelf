"""Smoke test a freshly installed binary under X11. Capture its own window only."""
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

os.environ['GDK_BACKEND'] = 'x11'
import gi
gi.require_version('Gdk', '3.0')
gi.require_version('GdkX11', '3.0')
from gi.repository import Gdk, GdkX11

target = Path(sys.argv[1]).absolute()
with TemporaryDirectory() as work:
    env = dict(os.environ, XDG_CONFIG_HOME=work, WEBKIT_DISABLE_DMABUF_RENDERER='1')
    config = Path(work)/"dockshelf"
    config.mkdir()
    (config/"settings.json").write_text('{"folder": "~", "mode": "overwrite", "autoCheckUpdates": false}')
    if '--fullscreen' in sys.argv:
        (config/"window.json").write_text('{"mode":"fullscreen","width":934,"height":604}')
    if '--isolated' in sys.argv:
        env['PYTHONHOME'] = env['PYTHONPATH'] = '/nonexistent'
        os.symlink(shutil.which("docker"), Path(work) / "docker")
        env['PATH'] = work
        assert not shutil.which("python3", path=work)
    proc = subprocess.Popen([str(target)], env=env)
    try:
        for _ in range(100):
            time.sleep(.12)
            if proc.poll() is not None:
                raise SystemExit(f"early exit {proc.returncode}")
            tree = subprocess.check_output(['xwininfo', '-root', '-tree'], text=True)
            matches = re.findall(r'(0x[0-9a-f]+) "镜仓 · DockShelf": .*"dockshelf".*? (\d+)x(\d+)\+', tree)
            if not matches:
                continue
            xid, w, h = max(matches, key=lambda m: int(m[1]))
            if int(w) < 800:
                continue
            props = subprocess.check_output(['xprop','-id',xid,'_NET_WM_PID'],text=True)
            if str(proc.pid) not in props:
                continue
            time.sleep(2)
            if '--fullscreen' in sys.argv:
                state = subprocess.check_output(['xprop','-id',xid,'_NET_WM_STATE'],text=True)
                assert '_NET_WM_STATE_FULLSCREEN' in state, state
                print("Fullscreen restored", state.strip())
            win = GdkX11.X11Window.foreign_new_for_display(Gdk.Display.get_default(),int(xid,16))
            shot = Gdk.pixbuf_get_from_window(win,0,0,int(w),int(h))
            shot.savev(sys.argv[2], 'png', [], [])
            print(target, 'OK', w, h)
            break
        else:
            raise SystemExit('no application window')
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=5)
