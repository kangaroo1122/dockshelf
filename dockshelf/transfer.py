"""Stream Docker save archives and OCI blobs without a Docker daemon."""
import gzip
import hashlib
import io
import json
import tarfile
import tempfile
from contextlib import contextmanager
from pathlib import Path

from .engine import UserError, platform_name
from .registry import DOCKER, LIMIT, as_object, checked_digest, digest

CONFIG = "application/vnd.docker.container.image.v1+json"
LAYER = "application/vnd.docker.image.rootfs.diff.tar.gzip"


def platform(config):
    return platform_name(config.get("os"), config.get("architecture"), config.get("variant"))


def add_file(archive, name, source, length):
    info = tarfile.TarInfo(name)
    info.size = length
    info.mode = 0o644
    archive.addfile(info, source)


def add_bytes(archive, name, raw):
    add_file(archive, name, io.BytesIO(raw), len(raw))


def layer_stream(source):
    magic = source.read(4)
    source.seek(0)
    if magic == b"\x28\xb5\x2f\xfd":
        raise UserError("该镜像层使用 zstd 压缩。请使用普通 TAR 或 gzip 镜像层。")
    return gzip.GzipFile(fileobj=source) if magic.startswith(b"\x1f\x8b") else source


def unpack_layer(source, writer, expected):
    checked_digest(expected)
    checksum = hashlib.sha256()
    with layer_stream(source) as stream:
        while chunk := stream.read(1024*1024):
            writer.write(chunk)
            checksum.update(chunk)
    if expected != "sha256:" + checksum.hexdigest():
        raise UserError("镜像层与配置中记录的内容不一致，已停止传输。")


def export_tar(client, repo, ref, key, path, report):
    doc, _, _ = client.manifest(repo, key)
    config = client.config(repo, doc["config"]["digest"])
    ids = as_object(config)["rootfs"]["diff_ids"]
    if len(ids) != len(doc["layers"]):
        raise UserError("镜像层数与配置不一致。")
    name = digest(config)[7:] + ".json"
    files = []
    with tarfile.open(path, "w") as archive:
        add_bytes(archive, name, config)
        for i, layer in enumerate(doc["layers"]):
            report(f"下载第 {i+1}/{len(ids)} 层")
            with tempfile.TemporaryFile(dir=path.parent) as packed, tempfile.TemporaryFile(dir=path.parent) as raw:
                client.blob(repo, layer["digest"], packed)
                unpack_layer(packed, raw, ids[i])
                length = raw.tell()
                raw.seek(0)
                member = f"layers/{i}/layer.tar"
                add_file(archive, member, raw, length)
                files.append(member)
        add_bytes(archive, "manifest.json", json.dumps([{"Config":name, "RepoTags":[ref],
                                                          "Layers":files}]).encode())


class Download:
    """Adapter for the existing atomic local export and collision handling."""
    def __init__(self, client, key, report):
        self.client, self.key, self.report = client, key, report

    def save(self, item, path):
        export_tar(self.client, item.repo, item.ref, self.key, path, self.report)


def clean_member(name):
    return name.removeprefix("./")


@contextmanager
def read_tar(path):
    try:
        with tarfile.open(path, "r:*") as archive:
            members = {}
            for member in archive:
                name = clean_member(member.name)
                if not member.isfile():
                    continue
                if name in members:
                    raise UserError("归档存在重复文件名。")
                members[name] = member
            yield archive, members
    except (tarfile.TarError, EOFError, ValueError, KeyError, IndexError, AttributeError, TypeError):
        raise UserError(f"{path.name} 不是可识别的 Docker 保存归档，请检查文件格式。") from None


def member_file(archive, members, name, metadata=False):
    entry = members.get(clean_member(name))
    if not entry or metadata and entry.size > LIMIT:
        raise UserError("归档缺少镜像文件或元数据过大。")
    # Only regular file objects are read. No archive paths are extracted.
    return archive.extractfile(entry)


def read_entry(archive, members, name):
    with member_file(archive, members, name, True) as source:
        return source.read()


def archive_images(path):
    with read_tar(path) as (archive, members):
        manifest = json.loads(read_entry(archive, members, "manifest.json"))
        if not isinstance(manifest, list) or not manifest:
            raise UserError("归档没有可导入的镜像。请使用 docker save 生成的 TAR。")
        result = []
        for row in manifest:
            raw = read_entry(archive, members, row["Config"])
            cfg = as_object(raw)
            layers = row["Layers"] or []
            if len(layers) != len(cfg["rootfs"]["diff_ids"]):
                raise UserError("归档中的镜像层与配置不一致。")
            for layer in layers:
                if clean_member(layer) not in members:
                    raise UserError("归档缺少需要的镜像层。")
            for ref in row.get("RepoTags") or [""]:
                if not isinstance(ref, str):
                    raise UserError("归档标签无效。")
                result.append(dict(ref=ref, platform=platform(cfg), config=row["Config"],
                                   layers=layers, id=digest(raw)))
        return result


class HashedFile:
    def __init__(self, file):
        self.file = file
        self.sha = hashlib.sha256()

    def write(self, data):
        self.sha.update(data)
        return self.file.write(data)

    def flush(self):
        self.file.flush()


def import_tar(path, image, client, repo, tag, expected, report):
    client.writable(repo)
    with read_tar(path) as (archive, members):
        cfg = read_entry(archive, members, image["config"])
        if digest(cfg) != image["id"]:
            raise UserError("镜像配置已变化，请重新选择。")
        ids = as_object(cfg)["rootfs"]["diff_ids"]
        if not client.exists(repo, image["id"]):
            client.upload(repo, image["id"], cfg, len(cfg))
        layers = []
        for index, name in enumerate(image["layers"]):
            report(f"校验并上传第 {index+1}/{len(ids)} 层")
            with member_file(archive, members, name) as source, tempfile.TemporaryFile() as buffer:
                hashed = HashedFile(buffer)
                with gzip.GzipFile(mode="wb", fileobj=hashed, mtime=0, compresslevel=3) as out:
                    unpack_layer(source, out, ids[index])
                key = "sha256:" + hashed.sha.hexdigest()
                length = buffer.tell()
                if not client.exists(repo, key):
                    client.upload(repo, key, buffer, length)
                layers.append(dict(mediaType=LAYER, digest=key, size=length))
        content = json.dumps(dict(schemaVersion=2, mediaType=DOCKER, layers=layers,
                                  config=dict(mediaType=CONFIG, size=len(cfg), digest=image["id"])),
                             separators=(",",":")).encode()
        client.publish(repo, tag, content, DOCKER, expected)


def copy_image(source, src_repo, key, target, repo, tag, expected, report):
    """Retain the original bytes and digest, including all platforms in an index."""
    target.writable(repo)
    seen = set()

    def copy_manifest(name, depth):
        if name in seen:
            return
        if depth > 5 or len(seen) > 1000:
            raise UserError("镜像索引过大或嵌套过深。")
        seen.add(name)
        doc, raw, kind = source.manifest(src_repo, name)
        if "manifests" in doc:
            for item in doc["manifests"]:
                copy_manifest(checked_digest(item["digest"]), depth+1)
        else:
            blobs = [doc["config"], *doc["layers"]]
            for index, item in enumerate(blobs):
                blob = checked_digest(item["digest"])
                if target.exists(repo, blob):
                    continue
                report(f"传输文件 {index+1}/{len(blobs)}")
                with tempfile.TemporaryFile() as file:
                    source.blob(src_repo, blob, file)
                    target.upload(repo, blob, file, file.seek(0, 2))
        if depth:
            target.publish(repo, name, raw, kind)
        else:
            target.publish(repo, tag, raw, kind, expected)
    copy_manifest(checked_digest(key), 0)
