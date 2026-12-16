"""Native build entry point for CNB and local runners. Does not publish anything."""
import argparse
import hashlib
import os
import platform
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "packaging"
OUT = ROOT / "dist"
sys.path.insert(0, str(ROOT))
from dockshelf import VERSION


def current_target():
    system = {"win32":"windows", "darwin":"macos", "linux":"linux"}.get(sys.platform)
    cpu = platform.machine().lower()
    if sys.platform == "win32":
        # platform.machine() may report the host under x64 emulation.
        cpu = sysconfig.get_platform().removeprefix("win-").lower()
    arch = {"amd64":"amd64", "x86_64":"amd64", "aarch64":"arm64", "arm64":"arm64"}.get(cpu)
    if not system or not arch or sys.maxsize < 2**32:
        raise SystemExit(f"Unsupported native target {sys.platform} {cpu}")
    return system + "-" + arch


def products(target):
    system, arch = target.split("-")
    if system == "linux":
        return [f"dockshelf_{arch}.deb", f"dockshelf-linux-{arch}.tar.gz", "dockshelf_all.deb"]
    return [f"DockShelf-{target}." + {"windows":"exe","macos":"dmg"}[system]]


def run(*args, **kwargs):
    subprocess.run([str(x) for x in args], cwd=ROOT, check=True, **kwargs)


def windows_compiler():
    compiler = os.environ.get("ISCC") or shutil.which("ISCC.exe")
    if not compiler:
        for env, suffix in [("ProgramFiles(x86)", "Inno Setup 6"), ("LOCALAPPDATA", "Programs/Inno Setup 6")]:
            path = Path(os.environ.get(env, "")) / suffix / "ISCC.exe"
            if path.is_file():
                return str(path)
        raise SystemExit("Install Inno Setup 6.3+ or set ISCC to the full path of ISCC.exe.")
    return compiler


def desktop_package(python, target, stage):
    windows = sys.platform == "win32"
    file = products(target)[0]
    folder = ROOT / "build" / f"{sys.platform}-{platform.machine()}"
    compiler = windows_compiler() if windows else None
    run(python, PACK / "freeze.py")
    if windows:
        app = folder / "DockShelf"
        run(app / "DockShelf.exe", "--self-test", timeout=120)
        arch = "x64compatible" if target.endswith("amd64") else "arm64"
        run(compiler, "/Qp", f"/DVersion={VERSION}", f"/DArch={arch}",
            f"/DOutput={stage}", f"/DInstaller={Path(file).stem}", f"/DAppFiles={app}", PACK / "windows.iss")
    else:
        app = folder / "DockShelf.app"
        exe = app / "Contents/MacOS/DockShelf"
        run("lipo", "-verify_arch", platform.machine(), exe)
        run(exe, "--self-test", timeout=120)
        source = stage / "volume"
        source.mkdir()
        run("ditto", app, source / app.name)
        (source / "Applications").symlink_to("/Applications")
        run("hdiutil", "create", "-volname", "DockShelf", "-srcfolder", source,
            "-format", "UDZO", stage / file)
        run("hdiutil", "verify", stage / file)
    if not (stage / file).stat().st_size:
        raise SystemExit(f"Empty package: {file}")
    (stage / file).replace(OUT / file)


def verify(target):
    rows = []
    for name in products(target):
        artifact = OUT / name
        if not artifact.is_file() or artifact.is_symlink() or artifact.stat().st_size == 0:
            raise SystemExit("Missing build output: " + name)
        if name.endswith(".deb"):
            arch = subprocess.check_output(["dpkg-deb","-f",str(artifact),"Architecture"],text=True).strip()
            if name != f"dockshelf_{arch}.deb":
                raise SystemExit("Unexpected Debian package architecture: " + arch)
        with artifact.open("rb") as f:
            checksum = hashlib.file_digest(f,"sha256").hexdigest()
        rows.append(checksum+"  "+name+"\n")
    (OUT / "SHA256SUMS").write_text("".join(rows),encoding="ascii", newline="\n")
    print("".join(rows),end="")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", nargs="?", default=current_target())
    parser.add_argument("--prepared", action="store_true", help="Use dependencies already installed in this Python")
    args = parser.parse_args()
    target = current_target()
    if args.target != target:
        raise SystemExit(f"Runner Python targets {target}, requested {args.target}. Check Python and runner tags.")
    if sys.version_info[:2] != (3,12):
        raise SystemExit("Use Python 3.12 for the native release build.")
    print(f"DockShelf {VERSION} {target} · Python {sys.version.split()[0]}", flush=True)
    os.environ["PYTHONUTF8"] = "1"
    OUT.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as work, tempfile.TemporaryDirectory(dir=OUT) as stage:
        python = Path(sys.executable)
        if not args.prepared:
            env = Path(work)/"venv"
            venv.EnvBuilder(with_pip=True,system_site_packages=sys.platform=="linux").create(env)
            python = env / ("Scripts/python.exe" if sys.platform=="win32" else "bin/python3")
            run(python,"-m","pip","install","--disable-pip-version-check","-r",PACK/"requirements-build.txt")
        run(python, "-m","unittest","discover","-s","tests","-t",".")
        if sys.platform=="linux":
            run(python, PACK/"build_linux.py","--native")
            run(ROOT/"build"/f"linux-{platform.machine()}"/"dockshelf"/"dockshelf","--self-test",timeout=120)
        else:
            desktop_package(python,target,Path(stage))
        verify(target)


if __name__ == "__main__":
    main()
