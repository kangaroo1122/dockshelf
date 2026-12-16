"""OCI Distribution V2. All registry/network operations run in the desktop worker."""
import base64
import hashlib
import http.client
import json
import re
import ssl
from contextlib import contextmanager
from datetime import datetime
from urllib.parse import urlencode, urljoin, urlsplit

from .certificates import tls_context
from .connections import repository, tag_name
from .engine import UserError

DOCKER = "application/vnd.docker.distribution.manifest.v2+json"
OCI = "application/vnd.oci.image.manifest.v1+json"
ACCEPT = ", ".join((DOCKER, OCI, "application/vnd.oci.image.index.v1+json",
                    "application/vnd.docker.distribution.manifest.list.v2+json"))
LIMIT = 16 * 1024 * 1024


def digest(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


def checked_digest(value):
    if not isinstance(value, str) or not re.fullmatch(r"sha256:[a-f0-9]{64}", value):
        raise UserError("镜像摘要无效或不是 SHA-256。")
    return value


def timestamp(value):
    try:
        return max(0, int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()))
    except (OSError, OverflowError, ValueError, AttributeError):
        return 0


def read_metadata(response):
    raw = response.read(LIMIT+1)
    if len(raw) > LIMIT:
        raise UserError("仓库返回的元数据过大。")
    return raw


def as_object(raw):
    try:
        value = json.loads(raw)
        if isinstance(value, dict):
            return value
    except (ValueError, RecursionError):
        pass
    raise UserError("仓库未返回有效的 JSON 元数据，请检查仓库地址和类型。")


class Registry:
    def __init__(self, cfg, password=""):
        self.cfg = cfg
        self.base = cfg["url"]
        self.host = "docker.io" if cfg["kind"] == "hub" else urlsplit(self.base).netloc
        self.basic = ""
        if cfg["user"]:
            if not self.base.startswith("https://") and not (
                    self.base.startswith("http://") and cfg.get("httpAuthFor") == [self.base, cfg["user"]]):
                raise UserError("请在仓库管理中确认 HTTP 登录风险。")
            self.basic = "Basic " + base64.b64encode((cfg["user"]+":"+password).encode()).decode()
        self.tokens = {}
        self.hints = {}
        self.cancel = None
        self.tls = tls_context(cfg)
        # Token services and redirected blob stores never inherit the registry's exception.
        self.external_tls = self.tls if cfg.get("tls","system") == "system" else ssl.create_default_context()

    def writable(self, repo):
        project = self.cfg["project"]
        if not self.cfg["writable"]:
            raise UserError("目标仓库为只读，请在仓库管理中开启允许写入。")
        if self.cfg["kind"] == "hub" and "/" not in repo:
            raise UserError("推送到 Docker Hub 时请填写命名空间，例如 myteam/app。")
        if project and not repository(repo).startswith(project + "/"):
            raise UserError("目标镜像必须位于项目 " + project + " 下。")
        repository(repo)

    def ref(self, repo, tag):
        if self.host == "docker.io":
            return repo.removeprefix("library/") + ":" + tag
        return self.host + "/" + repo + ":" + tag

    @contextmanager
    def _send(self, url, method, headers, body=None):
        if self.cancel and self.cancel.is_set():
            raise UserError("已停止加载。")
        parsed = urlsplit(url)
        if parsed.username is not None or parsed.scheme not in ("https", "http") or not parsed.hostname:
            raise UserError("仓库返回了异常的连接地址。")
        origin = parsed.scheme + "://" + parsed.netloc.lower()
        if parsed.scheme == "https":
            context = self.tls if origin == self.base else self.external_tls
            conn = http.client.HTTPSConnection(parsed.hostname, parsed.port, timeout=45, context=context)
        else:
            conn = http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=45)
        try:
            if hasattr(body, "seek"):
                body.seek(0)
            path = parsed.path + ("?" + parsed.query if parsed.query else "")
            conn.request(method, path, body, headers)
            with conn.getresponse() as response:
                yield response
        except ssl.SSLCertVerificationError as exc:
            reason = {62:"证书中的域名与仓库地址不匹配", 64:"证书中的 IP 与仓库地址不匹配",
                      9:"证书尚未生效", 10:"证书已过期"}.get(getattr(exc, "verify_code", None))
            if not reason:
                reason = ("请检查此仓库的 CA 证书和证书链" if origin == self.base
                          else "外部服务的证书需要受系统信任")
            raise UserError(f"{parsed.hostname} 证书验证失败，{reason}。") from None
        except (http.client.HTTPException, OSError) as exc:
            raise UserError("仓库传输中断，请检查网络、地址和服务状态（" + type(exc).__name__ + "）。") from None
        finally:
            conn.close()

    def _token(self, challenge, scope):
        fields = dict(re.findall(r'(\w+)="([^"]*)"', challenge))
        realm = fields.get("realm", "")
        parsed = urlsplit(realm)
        allowed = {self.base}
        if self.cfg["kind"] == "hub":
            allowed.add("https://auth.docker.io")
        if parsed.scheme + "://" + parsed.netloc not in allowed:
            raise UserError("仓库要求向其他域名发送登录凭据，已停止。请检查身份验证地址。")
        params = {"service": fields.get("service", ""), "scope": scope or fields.get("scope","")}
        url = realm + ("&" if parsed.query else "?") + urlencode(params)
        with self._send(url, "GET", {"Authorization":self.basic} if self.basic else {}) as response:
            if response.status != 200:
                raise UserError("仓库授权失败，请检查账号、令牌和项目权限。")
            data = as_object(read_metadata(response))
        token = data.get("token") or data.get("access_token")
        if not token:
            raise UserError("仓库未返回有效的访问令牌。")
        return "Bearer " + token

    @contextmanager
    def request(self, path, method="GET", scope="", headers=None, body=None, missing=False):
        url = urljoin(self.base + "/", path)
        auth = self.tokens.get(scope, self.basic)
        retried = False
        for _ in range(6):
            parsed = urlsplit(url)
            same = parsed.scheme + "://" + parsed.netloc == self.base
            if not same and (method != "GET" or parsed.scheme != "https" or "/blobs/" not in path):
                raise UserError("仓库返回了不允许的重定向地址。")
            outgoing = {"User-Agent":"DockShelf", **(headers or {})}
            if same and auth:
                outgoing["Authorization"] = auth
            with self._send(url, method, outgoing, body) as response:
                status = response.status
                if status == 401 and same and not retried:
                    challenge = response.getheader("WWW-Authenticate", "")
                    if challenge.lower().startswith("bearer "):
                        auth = self._token(challenge, scope)
                        self.tokens[scope] = auth
                        retried = True
                        continue
                if status in (301,302,303,307,308) and method == "GET":
                    url = urljoin(url, response.getheader("Location", ""))
                    continue
                if status == 404 and missing:
                    yield None
                    return
                if not 200 <= status < 300:
                    reason = {401:"请检查用户名、令牌和镜像权限",403:"当前账号无权操作此仓库",
                              404:"找不到项目、镜像或接口", 409:"标签冲突或受保护", 412:"目标已更改",
                              429:"请求过于频繁，请稍后重试"}.get(status, "仓库请求失败")
                    raise UserError(f"{reason}（HTTP {status}）。")
                yield response
                return
        raise UserError("仓库重定向次数过多。")

    def pages(self, path, key, scope):
        result = []
        visited = set()
        while path:
            if path in visited or len(visited) >= 500:
                raise UserError("仓库分页异常或数据过多，请缩小镜像范围。")
            visited.add(path)
            with self.request(path, scope=scope) as response:
                result.extend(as_object(read_metadata(response)).get(key) or [])
                link = re.search(r'<([^>]+)>;\s*rel="?next', response.getheader("Link", ""))
                path = urljoin(path, link[1]) if link else None
        return result

    def harbor(self, path):
        result = []
        for page in range(1, 501):
            with self.request("/api/v2.0/" + path + f"?page={page}&page_size=100") as response:
                entries = json.loads(read_metadata(response))
                if not isinstance(entries, list):
                    raise UserError("无法读取 Harbor 项目。")
                result.extend(entries)
                if len(entries) < 100:
                    return result
        raise UserError("项目过大，请指定镜像路径。")

    def repositories(self):
        if self.cfg["paths"]:
            return self.cfg["paths"].split(", ")
        project = self.cfg["project"]
        if self.cfg["kind"] == "harbor":
            names = [v["name"] for v in self.harbor("projects/" + project + "/repositories")]
        else:
            try:
                names = self.pages("/v2/_catalog?n=100", "repositories", "registry:catalog:*")
            except UserError as exc:
                raise UserError(str(exc) + " 若仓库未开放目录，请在连接中指定镜像路径。") from None
        return sorted({repository(v) for v in names if not project or v.startswith(project + "/")})

    def hub_tags(self, repo):
        # The Hub API includes per-platform blob sizes in the tag list.
        # Only use it anonymously. Private Hub repositories use the V2 challenge.
        namespace, leaf = repo.split("/", 1)
        path = f"/v2/namespaces/{namespace}/repositories/{leaf}/tags?page_size=100"
        tags = {}
        for page in range(1,501):
            url = "https://hub.docker.com" + path + "&page=" + str(page)
            with self._send(url, "GET", {"User-Agent":"DockShelf"}) as response:
                if response.status != 200:
                    raise UserError("无法读取 Docker Hub 标签列表。")
                body = as_object(read_metadata(response))
            for entry in body["results"]:
                tag = tag_name(entry["name"])
                tags[tag] = timestamp(entry.get("tag_last_pushed"))
                self.hints[repo,tag] = (entry.get("digest"), {
                    p["digest"]:p["size"] for p in entry.get("images") or []
                    if isinstance(p.get("size"), int) and p.get("digest")})
            if not body.get("next"):
                return tags
        raise UserError("Docker Hub 标签过多。")

    def tags(self, repo):
        repository(repo)
        if self.cfg["kind"] == "harbor":
            project, _, leaf = repo.partition("/")
            path = "projects/" + project + "/repositories/" + leaf.replace("/", "%252F") + "/artifacts"
            return {tag_name(t["name"]):timestamp(t.get("push_time") or item.get("push_time"))
                    for item in self.harbor(path) for t in item.get("tags") or []}
        if self.cfg["kind"] == "hub" and not self.basic:
            try:
                return self.hub_tags(repo)
            except (UserError, KeyError, TypeError, ValueError):
                pass
        tags = self.pages("/v2/"+repo+"/tags/list?n=200", "tags", "repository:"+repo+":pull")
        return {tag_name(tag):0 for tag in tags}

    def manifest(self, repo, ref, missing=False):
        checked_digest(ref) if ":" in ref else tag_name(ref)
        with self.request(f"/v2/{repository(repo)}/manifests/{ref}", scope="repository:"+repo+":pull",
                          headers={"Accept":ACCEPT}, missing=missing) as response:
            if response is None:
                return None
            raw = read_metadata(response)
            kind = response.getheader("Content-Type", "").split(";")[0]
            expected = ref if ":" in ref else response.getheader("Docker-Content-Digest")
            if expected and digest(raw) != expected:
                raise UserError("仓库清单摘要不匹配。")
            doc = as_object(raw)
            if doc.get("schemaVersion") != 2 or not ("layers" in doc or "manifests" in doc):
                raise UserError("仅支持 Docker V2 和 OCI 镜像。")
            kind = doc.get("mediaType") or kind
            if kind not in ACCEPT.split(", "):
                raise UserError("不支持该镜像清单类型。")
            return doc, raw, kind

    def current(self, repo, tag):
        item = self.manifest(repo, tag, missing=True)
        return digest(item[1]) if item else ""

    def blob(self, repo, key, dest):
        checksum = hashlib.sha256()
        with self.request(f"/v2/{repository(repo)}/blobs/{checked_digest(key)}",
                          scope="repository:"+repo+":pull") as response:
            while chunk := response.read(1024*1024):
                checksum.update(chunk)
                dest.write(chunk)
        if "sha256:"+checksum.hexdigest() != key:
            raise UserError("镜像文件损坏，SHA-256 校验失败。")
        dest.seek(0)

    def config(self, repo, key):
        with self.request(f"/v2/{repository(repo)}/blobs/{checked_digest(key)}",
                          scope="repository:"+repo+":pull") as response:
            raw = read_metadata(response)
        if digest(raw) != key:
            raise UserError("镜像配置摘要不匹配。")
        return raw

    def exists(self, repo, key):
        with self.request(f"/v2/{repository(repo)}/blobs/{checked_digest(key)}", "HEAD",
                          "repository:"+repo+":pull,push", missing=True) as res:
            return res is not None

    def upload(self, repo, key, content, length):
        self.writable(repo)
        path = "/v2/" + repo + "/blobs/uploads/"
        scope = "repository:"+repo+":pull,push"
        with self.request(path, "POST", scope, body=b"") as response:
            location = response.getheader("Location")
            if not location or response.status != 202:
                raise UserError("仓库没有提供上传地址。")
        url = urljoin(self.base+path, location)
        url += ("&" if "?" in url else "?") + urlencode({"digest":checked_digest(key)})
        with self.request(url, "PUT", scope, {"Content-Type":"application/octet-stream",
                          "Content-Length":str(length)}, content) as response:
            if response.status != 201 or response.getheader("Docker-Content-Digest", key) != key:
                raise UserError("仓库未确认镜像层已写入。")

    def publish(self, repo, ref, raw, kind, expected=None):
        self.writable(repo)
        if expected is None:
            if checked_digest(ref) != digest(raw):
                raise UserError("子清单摘要发生变化。")
        elif self.current(repo, tag_name(ref)) != expected:
            raise UserError("目标标签在确认后已变化，请重新检查。")
        with self.request(f"/v2/{repo}/manifests/{ref}", "PUT", "repository:"+repo+":pull,push",
                          {"Content-Type":kind}, raw) as response:
            if response.status != 201:
                raise UserError("仓库未确认镜像已写入。")
