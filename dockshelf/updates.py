"""Check the public GitHub release, leaving downloads and installation to the user."""

import json
import re
import ssl
import sys
import time
import webbrowser
from http.client import HTTPException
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


def fetch_release():
    request = Request(LATEST, headers={"Accept": "application/vnd.github+json",
                                      "User-Agent": f"DockShelf/{VERSION}"})
    try:
        context = ssl.create_default_context()
        if sys.platform == "darwin" and getattr(sys, "frozen", False):
            # The bundled Python cannot rely on the build machine's OpenSSL CA path.
            import certifi
            context.load_verify_locations(certifi.where())
        with urlopen(request, timeout=8, context=context) as response:
            raw = response.read(MAX_RESPONSE + 1)
        if len(raw) > MAX_RESPONSE:
            raise ValueError
        release = json.loads(raw)
        tag = release["tag_name"]
        if release["draft"] or release["prerelease"] or not TAG.fullmatch(tag):
            raise ValueError
        names = [asset["name"] for asset in release["assets"] if asset["state"] == "uploaded"]
        return tag, names
    except HTTPError as error:
        if error.code in (403, 429):
            raise UserError("GitHub 暂时限制了请求，请稍后再试。") from error
        if error.code == 404:
            raise UserError("GitHub 上还没有正式版本。") from error
        raise UserError(f"检查更新失败，GitHub 返回 HTTP {error.code}。") from error
    except (OSError, HTTPException) as error:
        raise UserError("无法连接 GitHub，请检查网络后重试。") from error
    except (KeyError, ValueError, TypeError, RecursionError) as error:
        raise UserError("无法读取 GitHub 上的版本信息。") from error


def cached_release(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if (0 <= time.time() - data["checked"] < CHECK_INTERVAL and
                TAG.fullmatch(data["tag"]) and isinstance(data["names"], list)):
            return data["tag"], data["names"]
    except (OSError, KeyError, TypeError, ValueError, RecursionError, OverflowError):
        pass
    return None


def version_parts(version):
    return tuple(map(int, version.split(".")))


class Updater:
    def __init__(self):
        self.tag = None
        self.assets = []

    def check(self, automatic=False):
        path = storage.settings_path().with_name("updates.json")
        cached = cached_release(path) if automatic else None
        if cached:
            tag, names = cached
        else:
            tag, names = fetch_release()
            try:
                storage._write_json(path, {"checked": time.time(), "tag": tag, "names": names})
            except OSError:
                pass  # An unwritable cache should not hide an available update.

        target = current_target()
        available = version_parts(tag[1:]) > version_parts(VERSION)
        self.tag = tag
        self.assets = []
        if available and target:
            self.assets = [name for name in products(target)
                           if name != "dockshelf_all.deb" and name in names]
        return {"latest": tag, "available": available, "target": target, "assets": self.assets}

    def open_release(self, asset=None):
        # Only locally known installer names and validated tags can enter a URL.
        if asset is not None:
            if asset not in self.assets:
                raise UserError("找不到匹配的安装包，请重新检查更新。")
            url = f"{RELEASES}/download/{self.tag}/{asset}"
        else:
            url = f"{RELEASES}/tag/{self.tag}" if self.tag else f"{RELEASES}/latest"
        if not webbrowser.open_new_tab(url):
            raise UserError(f"无法打开浏览器，请手动访问 {url}")
