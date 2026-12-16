"""Build on the target OS and CPU. Linux uses the system GTK and WebKit libraries."""

import platform
import sys
from pathlib import Path

from PyInstaller.__main__ import run

root = Path(__file__).resolve().parent.parent
linux = sys.platform.startswith("linux")
name = "dockshelf" if linux else "DockShelf"
output = root / "build" / f"{sys.platform}-{platform.machine()}"
flags = [
    "--noconfirm", "--clean", "--windowed", "--name", name, "--log-level", "WARN",
    "--workpath", str(output / "work"), "--distpath", str(output), "--specpath", str(output),
    "--add-data", f"{root / 'dockshelf/ui'}:dockshelf/ui",
]
if linux:
    import gi
    # Include PyGObject itself, but let the host supply matching typelibs, GTK,
    # WebKit and their helper processes. No Python packages needed on the host.
    flags += [
        "--exclude-module", "gi", "--add-data", f"{Path(gi.__file__).parent}:gi",
        "--hidden-import", "inspect", "--hidden-import", "ctypes", "--hidden-import", "socket",
        "--hidden-import", "asyncio", "--hidden-import", "optparse", "--hidden-import", "xml.dom.minidom",
        "--hidden-import", "numbers", "--hidden-import", "warnings", "--hidden-import", "pkgutil",
        "--hidden-import", "pydoc", "--hidden-import", "logging", "--hidden-import", "contextlib",
    ]
else:
    flags += ["--collect-all", "webview"]
    if sys.platform == "win32":
        flags += ["--onefile"]
    else:
        flags += ["--osx-bundle-identifier", "io.dockshelf.Dockshelf"]
run(flags + [str(root / "main.py")])
