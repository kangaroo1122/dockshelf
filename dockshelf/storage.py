"""Persist preferences and stage each Docker export in the destination directory."""

import json
import os
import re
import sys
import tarfile
import tempfile
from pathlib import Path

from .engine import UserError

ARCHIVE_PATTERNS = ("*.tar", "*.tar.gz", "*.tgz", "*.tar.bz2", "*.tbz2",
                    "*.tar.xz", "*.txz", "*.tar.zst", "*.tar.zstd")


def archive_identity(path):
    if not path.is_absolute() or not path.is_file():
        raise UserError(f"找不到归档文件：{path}")
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


def archive_tags(path):
    """Peek at Docker save metadata without extracting layers or decompressing archives."""
    if path.suffix.lower() != ".tar":
        return []
    try:
        with tarfile.open(path, "r:") as archive:
            for member in archive:
                if member.name not in ("manifest.json", "./manifest.json"):
                    continue
                if not member.isfile() or not 0 < member.size <= 4 * 1024 * 1024:
                    return []
                with archive.extractfile(member) as source:
                    manifest = json.load(source)
                tags = []
                for image in manifest:
                    refs = image.get("RepoTags")
                    if isinstance(refs, list):
                        tags.extend(ref for ref in refs if isinstance(ref, str) and ref)
                return list(dict.fromkeys(tags))
    except (tarfile.TarError, OSError, ValueError, TypeError, AttributeError, RecursionError):
        pass  # Docker handles other archive formats and reports invalid inputs.
    return []


def settings_path():
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData/Roaming"))
    elif sys.platform == "darwin":
        base = Path.home() / "Library/Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "dockshelf/settings.json"


def directory(value):
    path = Path(value).expanduser()
    if not os.fspath(value).strip() or not path.is_absolute():
        raise UserError("请选择目录或输入完整的绝对路径。")
    if path.exists() and not path.is_dir():
        raise UserError("导出路径不是文件夹，请重新选择。")
    return path


DEFAULT_PLATFORMS = ("", "linux/amd64", "linux/arm64", "linux/arm/v7", "windows/amd64", "windows/arm64")


def preferences(folder, mode, platform=""):
    if mode not in ("overwrite", "number"):
        raise UserError("请选择重名处理方式。")
    if platform not in DEFAULT_PLATFORMS:
        raise UserError("请选择有效的默认平台。")
    data = {"folder": str(directory(folder)), "mode": mode}
    if platform:
        data["platform"] = platform
    return data


def read_settings():
    saved = {}
    try:
        saved = json.loads(settings_path().read_text(encoding="utf-8"))
        data = preferences(saved["folder"], saved["mode"], saved.get("platform",""))
    except (OSError, KeyError, ValueError, TypeError, UserError, RuntimeError):
        data = {"folder": str(Path.home()), "mode": "overwrite"}
    if isinstance(saved, dict) and saved.get("autoCheckUpdates") is False:
        data["autoCheckUpdates"] = False
    return data


def write_settings(folder, mode, platform="", auto_check=True):
    data = preferences(folder, mode, platform)
    if auto_check is False:
        data["autoCheckUpdates"] = False
    _write_json(settings_path(), data)
    return data


def _write_json(target, data):
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as file:
        tmp = Path(file.name)
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)


def read_window_state(default_size, min_size):
    try:
        data = json.loads(settings_path().with_name("window.json").read_text(encoding="utf-8"))
        mode = data["mode"]
        size = (data["width"], data["height"])
        if mode not in ("normal", "maximized", "fullscreen"):
            raise ValueError("Invalid window mode")
        if any(type(n) is not int or not minimum <= n <= 32768
               for n, minimum in zip(size, min_size)):
            raise ValueError("Invalid window size")
        return mode, size
    except (OSError, KeyError, ValueError, TypeError):
        return "normal", default_size


def write_window_state(mode, size):
    try:
        _write_json(settings_path().with_name("window.json"),
                    {"mode": mode, "width": size[0], "height": size[1]})
    except OSError as exc:
        # A read-only configuration directory should not prevent quitting.
        print(f"无法保存窗口状态：{exc}", file=sys.stderr)


def archive_stem(image):
    # Use only the last component of the repository, even for a registry with a port.
    stem = image.repo.rsplit("/", 1)[-1] or image.id.removeprefix("sha256:")[:12]
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", stem):
        raise UserError("镜像名称无法转换为安全的文件名。")
    if sys.platform == "win32" and re.match(r"^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", stem, re.I):
        stem = "_" + stem
    return stem


def export_plan(images, folder, mode):
    if mode not in ("overwrite", "number"):
        raise UserError("未知的重名处理方式。")
    target = directory(folder)
    planned = set()
    result = []
    for item in images:
        stem = archive_stem(item)
        number = 0
        while True:
            suffix = f" ({number})" if number else ""
            path = target / f"{stem}{suffix}.tar"
            exists = os.path.lexists(path)
            # Overwrite only a regular, unsuffixed file from a previous batch.
            # Never discard another selection from this batch or follow symlinks.
            replace = (mode == "overwrite" and not number and exists
                       and not path.is_symlink() and path.is_file())
            if path not in planned and (not exists or replace):
                break
            number += 1
        planned.add(path)
        result.append({"name": path.name, "replace": replace, "numbered": bool(number)})
    return result


def save_archive(docker, image, target, replace):
    target.parent.mkdir(parents=True, exist_ok=True)
    # docker save may take minutes. Keep the old file until the new tar is complete.
    with tempfile.TemporaryDirectory(prefix=".dockshelf-", dir=target.parent) as work:
        staging = Path(work) / "image.tar"
        docker.save(image, staging)
        if not staging.is_file() or not staging.stat().st_size:
            raise UserError("Docker 没有生成有效的归档。")
        if replace:
            if target.is_symlink() or not target.is_file():
                raise UserError("目标文件已变更，请重新导出。")
            staging.replace(target)
        else:
            # Exclusive creation also protects a file created while Docker was saving.
            with target.open("xb"):
                pass
            try:
                staging.replace(target)
            except OSError:
                target.unlink(missing_ok=True)
                raise
