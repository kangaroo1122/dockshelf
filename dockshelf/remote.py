"""Registry browsing, comparison and one-shot, previewed transfers."""
import platform as machine
import tempfile
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from heapq import nlargest
from itertools import groupby
from pathlib import Path
from threading import Event

from .connections import Connections, repository, tag_name
from .engine import Docker, Image, UserError, older_tags
from .groups import group_labels, split_repository
from .registry import Registry, as_object, checked_digest, digest, timestamp
from .storage import archive_identity, directory, export_plan, read_settings, save_archive
from .transfer import Download, archive_images, copy_image, export_tar, import_tar, platform

BATCH = 36
RECENT_TAGS = 3
MAX_CACHED_IMAGES = 2048


def native_platform():
    arch = machine.machine().lower()
    # Docker Desktop often runs Linux containers even on Windows and macOS.
    return "linux/" + {"aarch64":"arm64","x86_64":"amd64"}.get(arch, arch)


def preferred_platform(choices, engine):
    for candidate in (engine, native_platform()):
        if candidate in choices:
            return candidate
        for name in choices:
            if name.split("/")[:2] == candidate.split("/")[:2]:
                return name
    return choices[0]


def description(client, job, cached):
    repo, tag, pushed = job
    doc, raw, _ = client.manifest(repo, tag)
    key = digest(raw)
    # A tag can move. Only reuse verified platform data after checking its manifest.
    variants = cached.get((repo, key))
    hint_key, sizes = client.hints.get((repo,tag), (None,{}))
    if hint_key != key:
        sizes = {}
        if hint_key:
            pushed = 0

    def collect(item, item_key, hint, depth):
        if depth > 4:
            raise UserError("镜像索引嵌套过深。")
        if "manifests" in item:
            for child in item["manifests"]:
                spec = child.get("platform") or {}
                if spec.get("os") == "unknown" or child.get("artifactType"):
                    continue
                child_key = checked_digest(child["digest"])
                name = platform(spec)
                if name and child_key in sizes:
                    created = (child.get("annotations") or {}).get("org.opencontainers.image.created")
                    variants.setdefault(name, dict(key=child_key, config=None, size=sizes[child_key],
                                                    created=timestamp(created)))
                    continue
                sub, _, _ = client.manifest(repo, child_key)
                collect(sub, child_key, spec, depth+1)
            return
        config_id = checked_digest(item["config"]["digest"])
        config = as_object(client.config(repo, config_id))
        name = platform(hint) or platform(config)
        if not name or not isinstance(config.get("rootfs"), dict):
            return
        size = sum(int(entry["size"]) for entry in [item["config"], *item["layers"]])
        variants.setdefault(name, dict(key=item_key, config=config_id, size=size,
                                       created=timestamp(config.get("created"))))
    if variants is None:
        variants = {}
        collect(doc, key, {}, 0)
        if not variants:
            raise UserError("没有可用的容器镜像平台。")
    created = [v["created"] for v in variants.values()]
    item = Image(key, repo, tag, client.ref(repo, tag), sum(v["size"] for v in variants.values()),
                 max(created) if all(created) else 0, False)
    return item, variants, pushed


def canonical(ref):
    return ref.removeprefix("docker.io/").removeprefix("library/")


def local_snapshot():
    docker = Docker.current()
    local = {canonical(i.ref):i for i in docker.images().values() if i.tag}
    return docker, local


def compare(item, variants, local, platforms):
    if local is None:
        return "无法对比"
    match = local.get(canonical(item.ref))
    if not match:
        return "未拉取"
    if match.id == item.id:
        known = platforms.get(match.id, [])
        if known and any(p not in known for p in variants):
            return "部分平台"
        return "已同步"
    if match.id in {v[k] for v in variants.values() for k in ("config", "key")}:
        return "部分平台" if len(variants)>1 else "已同步"
    families = {tuple(p.split("/")[:2]) for p in variants}
    if match.id in platforms and not any(tuple(p.split("/")[:2]) in families for p in platforms[match.id]):
        return "架构不同"
    return "待核对" if len(variants)>1 or any(not v["config"] for v in variants.values()) else "内容不同"


def target_default(ref, project):
    name, colon, tag = ref.rpartition(":")
    if not colon or name == "sha256":
        return "", "latest"
    _, ns, leaf = split_repository(name)
    path = "/".join(v for v in (project or ns, leaf) if v)
    return path, tag


class Remote:
    def __init__(self, owner):
        self.owner = owner
        self.connections = Connections()
        self.cancel = Event()
        self.reset()

    def reset(self, source=None):
        if source is None or self.source is None or self.source.cfg != source.cfg:
            self.cached_variants = OrderedDict()
        self.source = source
        self.items = {}
        self.metadata = {}
        self.pending = []
        self.sources = []
        self.plan = []
        self.errors = []

    def client(self, key):
        cfg = self.connections.get(key)
        return Registry(cfg, self.connections.password(cfg))

    def handle(self, action, data, progress):
        if action == "registries":
            return self.connections.profiles()
        if action in ("saveRegistry", "testRegistry"):
            cfg, password = self.connections.draft(data)
            if action == "testRegistry":
                client = Registry(cfg, password)
                names = client.repositories()
                if cfg["paths"]:
                    client.tags(names[0])
                return len(names)
            self.plan, self.sources = [], []
            return self.connections.update(cfg["id"], cfg, password)
        if action == "forgetRegistry":
            self.connections.get(data["id"])
            self.plan, self.sources = [], []
            return self.connections.update(data["id"])
        if action in ("remoteList","remoteMore"):
            self.cancel.clear()
            try:
                return self.browse(data, progress, action == "remoteMore")
            finally:
                if self.source:
                    self.source.cancel = None
        if action == "remotePreview":
            items = self.selection(data["keys"])
            return export_plan(items, data["folder"], read_settings()["mode"])
        if action == "remoteExport":
            return self.export(data, progress)
        if action == "transferStart":
            return self.prepare(data)
        if action == "transferCheck":
            return self.check(data)
        if action == "transferRun":
            return self.execute(data, progress)
        raise UserError("未知仓库操作。")

    def tag_jobs(self):
        scanned = 0
        while len(self.pending) < BATCH and self.unread and scanned < 60:
            if self.cancel.is_set():
                raise UserError("已停止加载。")
            repo = self.unread.pop(0)
            scanned += 1
            try:
                tags = self.source.tags(repo)
            except UserError as exc:
                self.errors.append(repo + " · " + str(exc))
                continue
            if self.query:
                names = (tag for tag in tags if self.query in (repo+":"+tag).lower())
            elif all(tags.values()):
                # Harbor and Hub can rank tags before requesting any manifests.
                names = nlargest(RECENT_TAGS, tags, key=tags.get)
            else:
                # Registry V2 lists names, not dates. Never infer age from the tag.
                names = tags
            self.pending.extend((repo, tag, tags[tag]) for tag in names)

        # A default page must finish each path to find its newest builds. Searches
        # can split matching tags across pages because they have no per-path limit.
        limit = BATCH if self.query else len(self.pending)
        jobs, self.pending = self.pending[:limit], self.pending[limit:]
        return jobs

    def inspect_tags(self, jobs, progress):
        def inspect(job):
            try:
                return description(self.source, job, self.cached_variants)
            except (UserError, OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
                return f"{job[0]}:{job[1]} · {exc}"

        with ThreadPoolExecutor(max_workers=4) as pool:
            for start in range(0, len(jobs), BATCH):
                batch = jobs[start:start+BATCH]
                for i, entry in enumerate(pool.map(inspect, batch), start+1):
                    if self.cancel.is_set():
                        raise UserError("已停止加载。")
                    progress(dict(index=i,count=len(jobs),ref=jobs[i-1][0]))
                    if isinstance(entry, str):
                        self.errors.append(entry)
                        continue
                    image, variants, _ = entry
                    if all(v["config"] for v in variants.values()):
                        self.cached_variants[image.repo, image.id] = variants
                        if len(self.cached_variants) > MAX_CACHED_IMAGES:
                            self.cached_variants.popitem(last=False)
                    yield entry

    def browse(self, data, progress, more):
        if not more:
            self.reset(self.client(data["id"]))
            self.owner.images = {}
            self.owner.docker = None
            self.source.cancel = self.cancel
            self.query = data.get("query","").strip().lower()
            # A path before the colon must match the end of the repository name.
            suffix = self.query.rpartition(":")[0]
            self.unread = [repo for repo in self.source.repositories() if repo.lower().endswith(suffix)]
            self.repository_count = len(self.unread)
        elif not self.source or self.source.cfg["id"] != data["id"]:
            raise UserError("仓库已切换，请刷新。")
        self.source.cancel = self.cancel
        entries = self.inspect_tags(self.tag_jobs(), progress)
        for _, group in groupby(entries, key=lambda entry: entry[0].repo):
            if not self.query:
                group = nlargest(RECENT_TAGS, group, key=lambda entry: entry[0].timestamp)
            for image, variants, pushed in group:
                self.items[image.key] = image
                self.metadata[image.key] = variants, pushed
        if self.cancel.is_set():
            raise UserError("已停止加载。")
        if self.errors and not self.items and not self.pending and not self.unread:
            raise UserError(self.errors[0])
        local, platforms, engine = None, {}, ""
        try:
            docker, local = local_snapshot()
            matches = [local[canonical(i.ref)] for i in self.items.values() if canonical(i.ref) in local]
            platforms = docker.platforms(matches)
            if any(len(v[0])>1 for v in self.metadata.values()):
                engine = docker.server_platform()
        except (UserError, OSError, ValueError):
            pass  # Reading the registry remains available when Docker is stopped.
        groups = group_labels(self.items.values())
        newer = older_tags(self.items.values())
        rows = []
        for image in self.items.values():
            variants, pushed = self.metadata[image.key]
            choices = list(variants)
            match = local.get(canonical(image.ref)) if local else None
            if match and match.id != image.id:
                for name, variant in variants.items():
                    if not variant["config"] and name in platforms.get(match.id, []):
                        try:
                            doc, _, _ = self.source.manifest(image.repo, variant["key"])
                            variant["config"] = doc["config"]["digest"]
                        except (UserError, KeyError):
                            pass
            preferred = preferred_platform(choices, engine)
            row = dict(image.public(), platforms=choices, preferred=preferred,
                       groups=groups[image.repo], status=compare(image, variants, local, platforms),
                       pushed=datetime.fromtimestamp(pushed).strftime("%Y-%m-%d %H:%M:%S") if pushed else "")
            row["groups"]["registry"] = self.source.host
            if image.key in newer:
                top = newer[image.key]
                row.update(newerTag=top.tag, newerCreated=top.created)
            rows.append(row)
        return dict(images=rows, host=self.source.host, context=self.source.cfg["name"],
                    more=bool(self.unread or self.pending), errors=self.errors[:5],
                    repositories=self.repository_count, tagLimit=0 if self.query else RECENT_TAGS)

    def selection(self, keys):
        if not self.source or not keys or len(set(keys)) != len(keys) or any(k not in self.items for k in keys):
            raise UserError("远程镜像列表已变化，请刷新重试。")
        return [self.items[k] for k in keys]

    def variant(self, item, name):
        variants = self.metadata[item.key][0]
        if name not in variants:
            raise UserError("请选择此镜像支持的平台。")
        return variants[name]["key"]

    def export(self, data, progress):
        items = self.selection(data["keys"])
        folder = directory(data["folder"])
        plan = export_plan(items, str(folder), read_settings()["mode"])
        if plan != data["plan"]:
            raise UserError("导出文件名或重名设置已变化，请重新确认。")
        results = []
        for index, (image, entry) in enumerate(zip(items,plan),1):
            def report(step):
                progress(dict(index=index,count=len(items),ref=image.ref+" · "+step))
            record = {"name":entry["name"]}
            try:
                report("检查清单")
                key = self.variant(image, data["platforms"][index-1])
                save_archive(Download(self.source, key, report), image, folder/entry["name"], entry["replace"])
                self.owner.last_folder = folder
            except (UserError, OSError, EOFError, KeyError, ValueError, TypeError) as exc:
                record["error"] = str(exc)
            results.append(record)
        return results

    def prepare(self, data):
        self.sources, self.plan = [], []
        kind = data["kind"]
        sources = []
        if kind == "import":
            files, self.owner.archives = self.owner.archives, []
            for path in files:
                identity = archive_identity(path)
                for image in archive_images(path):
                    sources.append(dict(ref=image["ref"], label=path.name, platform=image["platform"],
                                        file=path, identity=identity, image=image))
        elif kind == "push":
            for item in self.owner.selection(data["keys"]):
                sources.append(dict(ref=item.ref, label="", item=item))
        elif kind in ("copy", "pull"):
            for item in self.selection(data["keys"]):
                sources.append(dict(ref=item.ref, label="", item=item))
        if not sources:
            raise UserError("请选择需要传输的镜像或归档。")
        self.kind, self.sources = kind, sources
        result = []
        for src in sources:
            repo, tag = target_default(src["ref"], "")
            result.append(dict(ref=src["ref"], label=src["label"], platform=src.get("platform",""),
                               repo=repo, tag=tag))
        return result

    def check(self, data):
        self.plan = []
        if not self.sources or len(data["targets"]) != len(self.sources):
            raise UserError("传输选择已失效，请重新打开。")
        pull = self.kind == "pull"
        if pull:
            self.local, local = local_snapshot()
        else:
            self.target = self.client(data["id"])
        result, plan, unique = [], [], set()
        for src, dest in zip(self.sources, data["targets"]):
            if not dest.get("selected"):
                continue
            if pull:
                ref = src["ref"]
                key = self.variant(src["item"], dest["platform"])
                match = local.get(canonical(ref))
                expected = match.id if match else ""
                entry = dict(key=key, platform=dest["platform"])
            else:
                repo, tag = repository(dest["repo"].strip()), tag_name(dest["tag"].strip())
                self.target.writable(repo)
                ref = self.target.ref(repo, tag)
                if self.kind == "copy" and self.source.base == self.target.base and ref == src["ref"]:
                    raise UserError("复制目标与源镜像相同，请调整目标名称或标签。")
                expected = self.target.current(repo, tag)
                entry = dict(repo=repo, tag=tag)
            if ref in unique:
                raise UserError(f"同一批次存在相同的目标 {ref}，请修改标签或取消勾选。")
            unique.add(ref)
            plan.append(dict(entry, source=src, ref=ref, expected=expected))
            result.append(dict(ref=ref, source=src["ref"] or src["label"], exists=bool(expected),
                               platform=entry.get("platform",src.get("platform",""))))
        if not plan:
            raise UserError("请至少勾选一项。")
        self.plan = plan
        return result

    def transfer(self, entry, report):
        src, expected = entry["source"], entry["expected"]
        if self.kind == "pull":
            item = src["item"]
            with tempfile.TemporaryDirectory() as work:
                path = Path(work)/"pull.tar"
                export_tar(self.source, item.repo, item.ref, entry["key"], path, report)
                docker, local = local_snapshot()
                match = local.get(canonical(item.ref))
                if self.local != docker or (match.id if match else "") != expected:
                    raise UserError("本地标签或 Docker 连接已变化，请重新确认。")
                report("载入本地 Docker")
                docker.load(path)
            return
        target, repo, tag = self.target, entry["repo"], entry["tag"]
        if self.kind == "copy":
            item = src["item"]
            copy_image(self.source, item.repo, item.id, target, repo, tag, expected, report)
        elif self.kind == "push":
            item = src["item"]
            self.owner.verify([item])
            with tempfile.TemporaryDirectory() as work:
                path = Path(work)/"push.tar"
                report("读取本地 Docker")
                self.owner.docker.save(item,path)
                candidates = archive_images(path)
                matches = [i for i in candidates if canonical(i["ref"]) == canonical(item.ref)]
                if len(matches or candidates) != 1:
                    raise UserError("本地归档含多个平台，请先导出 TAR 后逐项选择上传。")
                self.owner.verify([item])
                import_tar(path, (matches or candidates)[0], target, repo, tag, expected, report)
        elif self.kind == "import":
            if archive_identity(src["file"]) != src["identity"]:
                raise UserError("归档文件已发生变化，请重新选择。")
            import_tar(src["file"], src["image"], target, repo, tag, expected, report)

    def execute(self, data, progress):
        plan, self.plan, self.sources = self.plan, [], []
        if not plan:
            raise UserError("请先检查目标标签。")
        results = []
        for index, entry in enumerate(plan,1):
            ref = entry["ref"]
            record = dict(ref=ref)
            def report(step):
                progress(dict(index=index,count=len(plan),ref=ref+" · "+step))
            if entry["expected"] and ref not in data.get("overwrite",[]):
                record["skipped"] = True
            else:
                try:
                    report("开始传输")
                    self.transfer(entry, report)
                except Exception as exc:
                    record["error"] = str(exc) or "传输失败"
            results.append(record)
        return results
