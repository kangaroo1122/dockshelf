"""Application actions shared by the desktop backends."""

import os
import subprocess
import sys
from pathlib import Path
from threading import Lock

from . import VERSION
from .remote import Remote
from .engine import Docker, UserError, older_tags
from .groups import group_labels
from .updates import Updater
from .storage import (DEFAULT_PLATFORMS, archive_identity, archive_tags, directory, export_plan, read_settings,
                      save_archive, write_settings)


def show_folder(path):
    if not path.is_dir():
        raise UserError("目录不存在。")
    if sys.platform == "win32":
        os.startfile(str(path))
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(path)],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Service:
    def __init__(self):
        self.remote = Remote(self)
        self.docker = None
        self.images = {}
        self.lock = Lock()
        self.updater = Updater()
        self.update_lock = Lock()
        self.last_folder = None
        self.archives = []
        self.pending_import = {}

    def selection(self, keys):
        if not keys or len(set(keys)) != len(keys) or any(k not in self.images for k in keys):
            raise UserError("选择已失效，请刷新后重新选择。")
        return [self.images[k] for k in keys]

    def check_connection(self):
        if not self.docker or self.docker != Docker.current():
            raise UserError("Docker 连接已改变，请刷新镜像列表。")

    def verify(self, items, prune=False):
        self.check_connection()
        current = self.docker.images()
        if prune:
            expected = {k for k, item in self.images.items() if item.dangling}
            if not expected or expected != {k for k, item in current.items() if item.dangling}:
                raise UserError("悬空镜像已变更，请刷新后重新确认。")
        for item in items:
            if item.key not in current or current[item.key].dangling != item.dangling:
                raise UserError("镜像或标签已发生变化，请刷新后重新选择。")
        return current

    def batch(self, action, data, progress):
        items = self.selection(data["keys"])
        current = self.verify(items)
        if action == "remove":
            before = older_tags(self.images.values())
            after = older_tags(current.values())
            for item in items:
                if item.key in before and (item.key not in after or
                                           before[item.key].key != after[item.key].key):
                    raise UserError(f"{item.ref} 的版本对比已变化，请刷新后重新确认。")
        if action == "export":
            folder = directory(data["folder"])
            plan = export_plan(items, str(folder), read_settings()["mode"])
            if plan != data["plan"]:
                raise UserError("导出文件名或重名设置已变化，请重新打开导出窗口确认。")
        results = []
        for index, item in enumerate(items):
            progress({"index": index + 1, "count": len(items), "ref": item.ref})
            record = {"ref": item.ref}
            try:
                if action == "export":
                    entry = plan[index]
                    record["name"] = entry["name"]
                    save_archive(self.docker, item, folder / entry["name"], entry["replace"])
                    self.last_folder = folder
                else:
                    self.docker.remove(item)
            except (UserError, OSError) as exc:
                record["error"] = str(exc)
            results.append(record)
        return results

    def preview_import(self):
        paths, self.archives = self.archives, []
        self.pending_import = {}
        self.check_connection()
        entries = []
        known = {item.ref for item in self.images.values()}
        identities = {}
        for path in paths:
            identity = archive_identity(path)
            tags = archive_tags(path)
            entries.append({"path": str(path), "name": path.name, "size": identity[2],
                            "tags": tags, "conflicts": [ref for ref in tags if ref in known]})
            known.update(tags)
            identities[path] = identity
        self.pending_import = identities
        return entries

    def import_images(self, progress):
        # Accept only the last native file selection, once, in preview order.
        plan, self.pending_import = self.pending_import, {}
        if not plan:
            raise UserError("请重新选择要导入的镜像归档。")
        self.check_connection()
        results = []
        for index, (path, identity) in enumerate(plan.items(), 1):
            progress({"index": index, "count": len(plan), "ref": path.name})
            record = {"name": path.name}
            try:
                if archive_identity(path) != identity:
                    raise UserError("文件在确认前已发生变化，请重新选择。")
                record["loaded"] = self.docker.load(path)
            except (UserError, OSError) as exc:
                record["error"] = str(exc)
            results.append(record)
        return results

    def handle(self, action, data, progress=lambda value: None):
        if action == "settings":
            return {"prefs": read_settings(), "home": str(Path.home()), "version": VERSION,
                    "platforms": DEFAULT_PLATFORMS, "source": self.remote.connections.selected}
        if action == "saveSettings":
            return write_settings(data["folder"], data["mode"], data.get("platform",""),
                                  data.get("autoCheckUpdates", True))
        if action == "checkUpdate":
            return self.updater.check(automatic=data.get("automatic") is True)
        if action == "openRelease":
            return self.updater.open_release()
        if action == "downloadUpdate":
            return self.updater.download(data.get("asset"), progress)
        if action == "openUpdateFolder" and not self.updater.folder.is_symlink():
            return show_folder(self.updater.folder)
        if action == "installUpdate":
            if not self.lock.acquire(blocking=False):
                raise UserError("请等待镜像操作完成后再安装。")
            try:
                return self.updater.install()
            finally:
                self.lock.release()
        if action == "openFolder" and self.last_folder:
            return show_folder(self.last_folder)
        if action in ("registries", "saveRegistry", "testRegistry", "forgetRegistry",
                      "remoteList", "remoteMore", "remotePreview", "remoteExport",
                      "transferStart", "transferCheck", "transferRun"):
            return self.remote.handle(action, data, progress)
        if action == "list":
            self.remote.reset()
            self.pending_import = {}
            self.docker = Docker.current()
            self.images = self.docker.images()
            newer = older_tags(self.images.values())
            groups = group_labels(self.images.values())
            platforms = self.docker.platforms(self.images.values())
            rows = []
            for image in self.images.values():
                row = image.public()
                row["platforms"] = platforms.get(image.id, [])
                row["groups"] = groups.get(image.repo, {}) if not image.dangling else {}
                if image.key in newer:
                    top = newer[image.key]
                    row.update(newerTag=top.tag, newerCreated=top.created)
                rows.append(row)
            return {"images": rows,
                    "context": self.docker.context, "host": self.docker.host}
        if action == "preview":
            return export_plan(self.selection(data["keys"]), data["folder"], read_settings()["mode"])
        if action == "importPreview":
            return self.preview_import()
        if action == "import":
            return self.import_images(progress)
        if action in ("export", "remove"):
            return self.batch(action, data, progress)
        if action == "prune":
            self.verify([], prune=True)
            return self.docker.prune()
        raise UserError("无法执行此操作。")

    def request(self, action, data, progress, choose):
        if action == "cancelBrowse":
            self.remote.cancel.set()
            return {"value":None}
        if action == "cancelUpdate":
            self.updater.cancel()
            return {"value": None}
        # GitHub requests may run alongside Docker tasks. Installation needs both locks.
        updating = action in ("checkUpdate", "downloadUpdate", "installUpdate", "openUpdateFolder")
        lock = self.update_lock if updating else self.lock
        if not lock.acquire(blocking=False):
            return {"error": "请等待当前操作完成。"}
        try:
            # Remember the desktop selection before connecting, even when the source is offline.
            if action in ("list", "remoteList"):
                self.remote.connections.select_source(data["id"] if action == "remoteList" else "")
            if action == "chooseArchives":
                self.remote.sources, self.remote.plan = [], []
                self.archives = []
                self.pending_import = {}
                files = choose(data.get("folder"), archives=True)
                self.archives = list(dict.fromkeys(Path(filename) for filename in files or []))
                value = len(self.archives)
            elif action == "chooseCertificate":
                path = choose(None, certificate=True)
                value = self.remote.connections.select_ca(path) if path else None
            elif action == "choose":
                value = choose(data.get("folder"))
            else:
                value = self.handle(action, data, progress)
            return {"value": value}
        except Exception as exc:
            return {"error": str(exc) or "操作失败，请重试。"}
        finally:
            lock.release()
