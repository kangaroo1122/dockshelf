"""Local Docker adapter. No shell, HTTP server, or arbitrary command bridge."""

import http.client
import io
import json
import os
import re
import shutil
import socket
import subprocess
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path


class UserError(Exception):
    """An error that can be displayed directly in the application."""


def docker_path():
    path = shutil.which("docker")
    if path:
        return path
    # A macOS Finder launch does not inherit the shell's PATH.
    for path in ("/usr/local/bin/docker", "/opt/homebrew/bin/docker",
                 "/Applications/Docker.app/Contents/Resources/bin/docker",
                 str(Path.home() / ".docker/bin/docker")):
        if sys.platform == "darwin" and os.access(path, os.X_OK):
            return path
    raise UserError("没有找到 Docker 命令。请安装 Docker 并确认 docker 在 PATH 中。")


def execute(*args, timeout=30, allow_partial=False):
    try:
        result = subprocess.run(
            [docker_path(), *args], stdin=subprocess.DEVNULL, capture_output=True,
            timeout=timeout, encoding="utf-8", errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        raise UserError("Docker 响应超时，请检查服务状态并刷新。") from None
    if result.returncode and not (allow_partial and result.stdout.strip()):
        message = (result.stderr.strip() or result.stdout.strip())[-1400:]
        if "permission denied" in message.lower() and "sock" in message.lower():
            raise UserError("当前用户无权访问 Docker。请检查 Docker 套接字权限，重新登录后再试。")
        if any(s in message.lower() for s in ("cannot connect", "failed to connect", "is the docker daemon running")):
            raise UserError("无法连接本机 Docker，请启动 Docker 服务后刷新。")
        raise UserError(message or f"Docker 执行失败（{result.returncode}）")
    return result.stdout.strip()


def size_bytes(value):
    match = re.fullmatch(r"([0-9.]+)\s*([KMGTPE]?)B", value.upper())
    if match:
        return round(float(match[1]) * 1000 ** (" KMGTPE".index(match[2] or " ")))
    return 0


def created_at(value):
    """Docker image ls includes an offset and reports whole seconds."""
    try:
        date = datetime.strptime((value or "")[:25], "%Y-%m-%d %H:%M:%S %z")
        return max(0, int(date.timestamp()))
    except (ValueError, OverflowError, OSError):
        return 0


@dataclass(frozen=True)
class Image:
    id: str
    repo: str
    tag: str
    ref: str
    size: int
    timestamp: int
    dangling: bool

    @property
    def key(self):
        return f"{self.id}|{self.ref}"

    @property
    def created(self):
        if not self.timestamp:
            return "未知"
        return datetime.fromtimestamp(self.timestamp).strftime("%Y-%m-%d %H:%M:%S")

    def public(self):
        return dict(asdict(self), key=self.key, created=self.created)

    @classmethod
    def parse(cls, row, dangling):
        def field(key):
            value = row.get(key, "")
            return "" if value == "<none>" else value

        image_id = row["ID"]
        repo, tag, digest = field("Repository"), field("Tag"), field("Digest")
        if repo and tag:
            ref = f"{repo}:{tag}"
        elif repo and digest:
            ref = f"{repo}@{digest}"
        else:
            ref = image_id
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", image_id) or ref.startswith("-"):
            raise UserError("Docker 返回了无法识别的镜像引用，请刷新。")
        return cls(image_id, repo, tag, ref, size_bytes(row["Size"]),
                   created_at(row.get("CreatedAt")), dangling)


def older_tags(images):
    """Find strictly older tags against the complete local inventory, before filtering."""
    tagged = [item for item in images
              if item.repo and item.tag and item.timestamp and not item.dangling]
    newest = {}
    for item in tagged:
        top = newest.get(item.repo)
        # The tag is only a stable tie-breaker for the example shown in the UI.
        if top is None or (item.timestamp, item.tag) > (top.timestamp, top.tag):
            newest[item.repo] = item
    return {item.key: newest[item.repo] for item in tagged
            if item.timestamp < newest[item.repo].timestamp and item.id != newest[item.repo].id}


def platform_name(system, architecture, variant=None):
    """Format only platform data supplied by Docker, never the desktop's CPU."""
    parts = [system, architecture]
    if variant and variant != "unknown":
        parts.append(variant)
    if any(not isinstance(value, str) or value == "unknown" or
           not re.fullmatch(r"[A-Za-z0-9_.-]+", value) for value in parts):
        return ""
    return "/".join(parts)


class _PipeReply:
    def __init__(self, data):
        self.data = data

    def makefile(self, mode):
        return io.BytesIO(self.data)


def pipe_manifests(host):
    """Let the Docker CLI open its local named pipe, with a bounded wait."""
    query = (b"GET /v1.48/images/json?manifests=true HTTP/1.1\r\n"
             b"Host: localhost\r\nConnection: close\r\n\r\n")
    reply = subprocess.run([docker_path(), "--host", host, "system", "dial-stdio"],
                           input=query, capture_output=True, timeout=5,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    with http.client.HTTPResponse(_PipeReply(reply.stdout)) as response:
        response.begin()
        return manifest_platforms(json.load(response)) if response.status == 200 else {}


def local_manifests(host):
    """Read platform summaries from the selected local endpoint only."""
    if sys.platform == "win32" and host.startswith("npipe:////./pipe/"):
        return pipe_manifests(host)
    if not host.startswith("unix://"):
        return {}
    # Docker CLI's formatted 'image ls' omits manifest details. Stay on the
    # same socket and fall back to 'image inspect' for older/classic stores.
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(4)
        sock.connect(host[len("unix://"):])
        client = http.client.HTTPConnection("localhost")
        client.auto_open = False  # Never open a TCP connection.
        client.sock = sock
        client.request("GET", "/v1.48/images/json?manifests=true")
        with client.getresponse() as response:
            if response.status != 200:
                return {}
            summaries = json.load(response)
    return manifest_platforms(summaries)


def manifest_platforms(summaries):
    platforms = {}
    if not isinstance(summaries, list):
        return platforms
    for row in summaries:
        if not isinstance(row, dict) or not isinstance(row.get("Id"), str):
            continue
        names = set()
        for entry in row.get("Manifests") or []:
            if not isinstance(entry, dict) or entry.get("Kind") != "image" or entry.get("Available") is not True:
                continue
            data = entry.get("ImageData")
            if not isinstance(data, dict) or not isinstance(data.get("Platform"), dict):
                continue
            spec = data["Platform"]
            name = platform_name(spec.get("os"), spec.get("architecture"), spec.get("variant"))
            if name:
                names.add(name)
        if names:
            platforms[row["Id"]] = sorted(names)
    return platforms


# "index" reads optional properties without failing on a missing Variant.
# Only these fields are needed. Keep image environment variables out of stdout.
PLATFORM_FORMAT = ('[{{json .Id}},{{json (index . "Os")}},'
                   '{{json (index . "Architecture")}},{{json (index . "Variant")}}]')


@dataclass(frozen=True)
class Docker:
    host: str
    context: str

    @classmethod
    def current(cls):
        host = os.environ.get("DOCKER_HOST")
        if not host or os.environ.get("DOCKER_CONTEXT"):
            endpoint = execute("context", "inspect", "--format",
                               "{{.Name}}|{{.Endpoints.docker.Host}}")
            context, host = endpoint.split("|", 1)
        else:
            context = "DOCKER_HOST"
        if not host.startswith(("unix://", "npipe:////./pipe/")):
            raise UserError("当前 Docker 连接不是本机套接字。请切换到本地 Docker 上下文后刷新。")
        return cls(host, context)

    def run(self, *args, timeout=30, allow_partial=False):
        return execute("--host", self.host, "image", *args, timeout=timeout, allow_partial=allow_partial)

    def server_platform(self):
        try:
            value = execute("--host", self.host, "version", "--format",
                            "{{.Server.Os}}/{{.Server.Arch}}", timeout=5)
            parts = value.strip().lower().split("/")
            return platform_name(*parts) if len(parts) == 2 else ""
        except (OSError, UserError):
            return ""

    def images(self):
        # Recent Docker releases omit dangling images from the default list.
        images = {}
        for dangling in (False, True):
            filters = ("--filter", "dangling=true") if dangling else ()
            output = self.run("ls", "--no-trunc", "--digests", *filters, "--format", "{{json .}}")
            for line in output.splitlines():
                item = Image.parse(json.loads(line), dangling)
                images[item.key] = item
        return images

    def platforms(self, images):
        ids = list(dict.fromkeys(image.id for image in images))
        if not ids:
            return {}
        try:
            result = local_manifests(self.host)
        except (OSError, http.client.HTTPException, ValueError, TypeError, subprocess.TimeoutExpired, UserError):
            result = {}
        missing = [key for key in ids if key not in result]
        for start in range(0, len(missing), 64):
            batch = missing[start:start+64]
            # A deleted image makes inspect exit nonzero, even if the other
            # IDs succeeded. Match each output by ID, never by its position.
            try:
                output = self.run("inspect", "--format", PLATFORM_FORMAT, *batch, allow_partial=True)
            except UserError:
                continue
            for line in output.splitlines():
                try:
                    fields = json.loads(line)
                except ValueError:
                    continue
                if isinstance(fields, list) and len(fields) == 4 and fields[0] in batch:
                    name = platform_name(*fields[1:])
                    if name:
                        result[fields[0]] = [name]
        return result

    def remove(self, image):
        self.run("rm", image.ref, timeout=120)

    def prune(self):
        output = self.run("prune", "-f", timeout=600)
        match = re.search(r"Total reclaimed space:\s*(.+)", output)
        return match[1] if match else ""

    def save(self, image, path):
        self.run("save", "--output", str(path), image.ref, timeout=None)

    def load(self, path):
        output = self.run("load", "--input", str(path), timeout=None)
        return re.findall(r"^Loaded image(?: ID)?: (.+)$", output, re.MULTILINE)
