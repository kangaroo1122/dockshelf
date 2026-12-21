"""Check public GitHub releases and download verified installers."""

import errno
import hashlib
import json
import os
import re
import ssl
import subprocess
import sys
import tarfile
import tempfile
import time
import webbrowser
from http.client import HTTPException
from pathlib import Path
from threading import Event
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from . import VERSION, storage
from .engine import UserError
from .installers import current_target, products

REPO = "kangaroo1122/dockshelf"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES = f"https://github.com/{REPO}/releases"
TAG = re.compile(r"v[0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}")
MAX_RESPONSE = 1024 * 1024
CHECK_INTERVAL = 24 * 60 * 60


def tls_context():
    context = ssl.create_default_context()
    if sys.platform == "darwin" and getattr(sys, "frozen", False):
        # The bundled Python cannot rely on the build machine's OpenSSL CA path.
        import certifi
        context.load_verify_locations(certifi.where())
    return context


def fetch_release():
    request = Request(LATEST, headers={"Accept": "application/vnd.github+json",
                                      "User-Agent": f"DockShelf/{VERSION}"})
    try:
        with urlopen(request, timeout=8, context=tls_context()) as response:
            raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise ValueError
        release = json.loads(raw)
        tag = release["tag_name"]
        if release["draft"] or release["prerelease"] or not TAG.fullmatch(tag):
            raise ValueError
        assets = {asset["name"]: {"size": asset.get("size"), "digest": asset.get("digest")}
                  for asset in release["assets"] if asset["state"] == "uploaded"}
        # Our release workflow puts build details after this marker.
        notes = (release.get("body") or "").split("<!-- dockshelf-installers -->")[0].strip()
        return {"tag": tag, "assets": assets, "notes": notes[:4000]}
    except HTTPError as error:
        if error.code in (403, 429):
            raise UserError("GitHub 暂时限制了请求，请稍后再试。") from error
        if error.code == 404:
            raise UserError("GitHub 上还没有正式版本。") from error
        raise UserError(f"检查更新失败，GitHub 返回 HTTP {error.code}。") from error
    except (OSError, HTTPException) as error:
        raise UserError("无法连接 GitHub，请检查网络后重试。") from error
    except (KeyError, ValueError, TypeError, AttributeError, RecursionError) as error:
        raise UserError("无法读取 GitHub 上的版本信息。") from error


def cached_release(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if (0 <= time.time() - data["checked"] < CHECK_INTERVAL and
                TAG.fullmatch(data["tag"]) and isinstance(data["assets"], dict) and
                isinstance(data["notes"], str)):
            return data
    except (OSError, KeyError, TypeError, ValueError, RecursionError, OverflowError):
        pass
    return None


def version_parts(version):
    return tuple(map(int, version.split(".")))


def installer_names(target):
    if not target:
        return []
    names = products(target)
    if not target.startswith("linux-"):
        return names
    # Preserve the installation type. A source checkout can choose either native build.
    executable = Path(sys.executable).resolve()
    if (executable.parent / ".installed-by-dockshelf").is_file():
        return [names[1]]
    if executable == Path("/opt/dockshelf/dockshelf"):
        return [names[0]]
    if Path(__file__).resolve().parent == Path("/usr/share/dockshelf/dockshelf"):
        return [names[2]]
    return names[:2]


def valid_asset(info):
    return (isinstance(info, dict) and type(info.get("size")) is int and 0 < info["size"] <= 2**31
            and isinstance(info.get("digest"), str) and re.fullmatch(r"sha256:[0-9a-f]{64}", info["digest"]) is not None)


def verified(path, info):
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size != info["size"]:
            return False
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(256 * 1024), b""):
                digest.update(chunk)
        return "sha256:" + digest.hexdigest() == info["digest"]
    except OSError:
        return False


def launch_installer(path):
    if sys.platform == "win32":
        os.startfile(str(path))
        return "exit"
    if sys.platform == "darwin":
        subprocess.run(["open", str(path)], check=True)
        return "opened"
    env = os.environ.copy()
    if getattr(sys, "frozen", False):
        # External programs must use the system libraries, not PyInstaller's.
        env.pop("LD_LIBRARY_PATH", None)
        if "LD_LIBRARY_PATH_ORIG" in env:
            env["LD_LIBRARY_PATH"] = env["LD_LIBRARY_PATH_ORIG"]
    if path.name.endswith(".deb"):
        subprocess.Popen(["xdg-open", str(path)], env=env)
        return "opened"
    with tempfile.TemporaryDirectory() as folder:
        with tarfile.open(path, "r:gz") as archive:
            archive.extractall(folder, filter="data")
        script = Path(folder) / path.name.removesuffix(".tar.gz") / "install-user.sh"
        subprocess.run(["/bin/sh", str(script)], env=env, check=True, capture_output=True)
    return "installed"


class Updater:
    def __init__(self):
        self.tag = None
        self.assets = {}
        self.ready = None
        self.stop = None
        self.cached = False
        self.folder = storage.settings_path().with_name("updates")

    def check(self, automatic=False):
        path = self.folder.with_name("updates.json")
        release = cached_release(path) if automatic else None
        cached = release is not None
        if not release:
            release = fetch_release()
            try:
                storage._write_json(path, dict(release, checked=time.time()))
            except OSError:
                pass  # An unwritable cache should not hide an available update.

        self.cached = cached
        self.tag = release["tag"]
        target = current_target()
        available = version_parts(self.tag[1:]) > version_parts(VERSION)
        names = installer_names(target) if available else []
        self.assets = {name: release["assets"][name] for name in names
                       if valid_asset(release["assets"].get(name))}
        self.ready = next((name for name, info in self.assets.items()
                           if verified(self.folder / name, info)), None)
        return {"latest": self.tag, "available": available, "target": target,
                "assets": list(self.assets), "notes": release["notes"], "ready": self.ready,
                "sizes": {name: info["size"] for name, info in self.assets.items()}}

    def open_release(self):
        url = f"{RELEASES}/tag/{self.tag}" if self.tag else f"{RELEASES}/latest"
        if not webbrowser.open_new_tab(url):
            raise UserError(f"无法打开浏览器，请手动访问 {url}")

    def _asset(self, name):
        if not isinstance(name, str) or name not in self.assets:
            raise UserError("找不到匹配的安装包，请重新检查更新。")
        if self.cached:
            # Disk cache is for display only. Never authorize an installer using a local digest.
            fresh = fetch_release()
            if fresh["tag"] != self.tag or any(fresh["assets"].get(n) != info
                                               for n, info in self.assets.items()):
                raise UserError("发布信息已变化，请重新检查更新。")
            self.cached = False
        return self.assets[name]

    @property
    def downloading(self):
        return self.stop is not None

    def cancel(self):
        stop = self.stop
        if stop:
            stop.set()

    def download(self, name, progress):
        self.stop = Event()
        try:
            info = self._asset(name)
            path = self.folder / name
            if self.folder.is_symlink():
                raise UserError("更新目录不能是符号链接。")
            if not verified(path, info):
                self.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(dir=self.folder) as folder:
                    pending = Path(folder) / "download.part"
                    if self.stop.is_set() or not self._transfer(name, pending, info, progress):
                        return False
                    if not verified(pending, info):
                        raise UserError("安装包大小或 SHA-256 校验失败，请重新下载。")
                    if self.stop.is_set():
                        return False
                    pending.replace(path)
            self.ready = name
            return True
        except (HTTPException, OSError) as error:
            if self.stop.is_set():
                return False
            if isinstance(error, HTTPError):
                raise UserError(f"下载失败，GitHub 返回 HTTP {error.code}。") from error
            if isinstance(error, OSError) and (error.filename or isinstance(error, PermissionError)
                                              or error.errno == errno.ENOSPC):
                raise UserError("无法保存安装包，请检查目录权限和剩余空间。") from error
            raise UserError("下载中断，请检查网络后重试。") from error
        finally:
            self.stop = None

    def _transfer(self, name, pending, info, progress):
        request = Request(f"{RELEASES}/download/{self.tag}/{name}",
                          headers={"User-Agent": f"DockShelf/{VERSION}", "Accept": "application/octet-stream"})
        total = info["size"]
        received = 0
        with urlopen(request, timeout=12, context=tls_context()) as response, pending.open("wb") as out:
            start = last = time.monotonic()
            while not self.stop.is_set():
                block = response.read1(128 * 1024)
                if not block:
                    return True
                received += len(block)
                if received > total:
                    raise UserError("安装包超过预期大小，请重新检查更新。")
                out.write(block)
                now = time.monotonic()
                if now - last >= 0.2 or received == total:
                    progress({"kind": "update", "received": received, "total": total,
                              "speed": round(received / max(now - start, 0.01))})
                    last = now
        return False

    def install(self):
        info = self._asset(self.ready)
        path = self.folder / self.ready
        if self.folder.is_symlink() or not verified(path, info):
            self.ready = None
            raise UserError("安装包已被移动或校验失败，请重新下载。")
        try:
            return launch_installer(path)
        except (OSError, subprocess.SubprocessError, tarfile.TarError) as error:
            raise UserError("安装失败，请打开所在目录手动安装。") from error
