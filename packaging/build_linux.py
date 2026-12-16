"""Build stable Linux packages. Publish only after all selected builds succeed."""
import hashlib
import re
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from dockshelf import VERSION

OUT = ROOT / "dist"
OUT.mkdir(exist_ok=True)
APP = ROOT / "dockshelf"
PACK = ROOT / "packaging"
ENTRY = PACK / "io.dockshelf.Dockshelf.desktop"
ICON = APP / "ui/logo.svg"
FROZEN = ROOT / "build" / f"linux-{platform.machine()}" / "dockshelf"
ARCH = subprocess.check_output(["dpkg", "--print-architecture"], text=True).strip()
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo")
VERSION_DEB = VERSION + "-1"


def copy(src, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)
    dest.chmod(0o644)


def include_notices(dest):
    docs = Path("/usr/share/doc")
    for pkg in ["libglib2.0-0t64", "libgirepository-1.0-1", "libssl3t64", "liblzma5",
                "libbz2-1.0", "python3-gi", "libffi8", "zlib1g", "libexpat1",
                "libpcre2-8-0", "python3.12"]:
        if (docs/pkg/"copyright").exists():
            copy(docs/pkg/"copyright", dest / (pkg + ".txt"))
    for name in ["LGPL-2.1", "LGPL-2", "GPL-2", "Apache-2.0"]:
        copy(Path("/usr/share/common-licenses") / name, dest / (name + ".txt"))
    from importlib.metadata import distribution
    dist = distribution("pyinstaller")
    for path in dist.files:
        if str(path).endswith("COPYING.txt"):
            copy(dist.locate_file(path), dest / "PyInstaller.txt")
            break


def build_deb(dest, native):
    arch = ARCH if native else "all"
    target = dest / f"dockshelf_{arch}.deb"
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        stage.chmod(0o755)
        usr = stage / "usr"
        bin_path = usr / "bin/dockshelf"
        bin_path.parent.mkdir(parents=True)
        copy(ENTRY, usr / "share/applications" / ENTRY.name)
        copy(ICON, usr / "share/icons/hicolor/scalable/apps/io.dockshelf.Dockshelf.svg")
        copy(ROOT / "README.md", usr / "share/doc/dockshelf/README.md")
        depends = "gir1.2-gtk-3.0, gir1.2-webkit2-4.1 (>= 2.40), xdg-utils"
        if native:
            depends += ", libc6 (>= 2.39), libgirepository-1.0-1"
            shutil.copytree(FROZEN, stage / "opt/dockshelf", ignore=IGNORE)
            include_notices(usr / "share/doc/dockshelf/licenses")
            bin_path.symlink_to("../../opt/dockshelf/dockshelf")
        else:
            depends += ", python3 (>= 3.9), python3-gi"
            shutil.copytree(APP, usr / "share/dockshelf/dockshelf", ignore=IGNORE)
            copy(ROOT / "main.py", usr / "share/dockshelf/main.py")
            bin_path.write_text('#!/bin/sh\nexec /usr/bin/python3 -B /usr/share/dockshelf/main.py "$@"\n')
            bin_path.chmod(0o755)
        kb = sum(p.stat().st_size for p in stage.rglob("*") if p.is_file()) // 1024
        meta = stage / "DEBIAN"
        meta.mkdir()
        (meta / "control").write_text(f"""Package: dockshelf
Version: {VERSION_DEB}
Architecture: {arch}
Section: utils
Priority: optional
Maintainer: DockShelf <dockshelf@localhost>
Depends: {depends}
Recommends: gir1.2-secret-1
Suggests: docker-ce-cli | docker.io
Installed-Size: {kb}
Description: Local Docker image manager with a Chinese desktop interface
 Manage local Docker images and transfer archives directly between registries.
""")
        subprocess.run(["dpkg-deb", "--root-owner-group", "--build", str(stage), str(target)],check=True)


def portable(dest):
    base = f"dockshelf-linux-{ARCH}"
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / base
        stage.mkdir()
        shutil.copytree(FROZEN, stage / "dockshelf", ignore=IGNORE)
        include_notices(stage / "dockshelf/licenses")
        shutil.copy(PACK / "install-user.sh", stage)
        for file in (ICON, ENTRY, ROOT / "README.md"):
            copy(file, stage / file.name)
        with tarfile.open(dest / (base + ".tar.gz"), "w:gz", compresslevel=6) as archive:
            archive.add(stage, arcname=base)


def publish(stage, out):
    # Migrate only old filenames corresponding to freshly built packages.
    names = {file.name for file in stage.iterdir()}
    for name in sorted(names):
        (stage / name).replace(out / name)
    for old in out.iterdir():
        if not old.is_file() or old.is_symlink():
            continue
        deb = re.fullmatch(r"dockshelf_\d+\.\d+\.\d+-\d+_([a-z0-9-]+)\.deb", old.name)
        bundle = re.fullmatch(r"dockshelf-\d+\.\d+\.\d+-linux-([a-z0-9-]+)\.tar\.gz", old.name)
        if ((deb and f"dockshelf_{deb[1]}.deb" in names) or
                (bundle and f"dockshelf-linux-{bundle[1]}.tar.gz" in names)):
            old.unlink()
    checksums = []
    for file in sorted(out.iterdir()):
        if file.is_symlink() or not file.is_file():
            continue
        if re.fullmatch(r"dockshelf(?:_[a-z0-9-]+\.deb|-linux-[a-z0-9-]+\.tar\.gz)", file.name):
            digest = hashlib.sha256()
            with file.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(chunk)
            checksums.append(f"{digest.hexdigest()}  {file.name}\n")
    sums = stage / "SHA256SUMS"
    sums.write_text("".join(checksums), encoding="utf-8")
    sums.replace(out / sums.name)


if __name__ == "__main__":
    subprocess.run(["desktop-file-validate", str(ENTRY)],check=True)
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        stage = Path(tmp)
        build_deb(stage, False)
        if "--native" in sys.argv:
            subprocess.run([sys.executable, str(PACK / "freeze.py")], check=True)
            build_deb(stage, True)
            portable(stage)
        publish(stage, OUT)
