"""Registry profiles contain no passwords. A session can also use Secret Service."""
import hashlib
import json
import sys
import re
import uuid
from urllib.parse import urlsplit

from .certificates import select_certificate
from .engine import UserError
from .storage import _write_json, settings_path


def repository(name):
    if (not isinstance(name, str) or len(name) > 255 or
            not all(re.fullmatch(r"[a-z0-9]+(?:(?:[._]|__|-+)[a-z0-9]+)*", part)
                    for part in name.split("/"))):
        raise UserError("请填写有效的镜像路径，例如 team/app。名称请使用小写字母。")
    return name


def tag_name(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,127}", value):
        raise UserError("标签格式不正确，请检查标签名。")
    return value


def normalize_url(value):
    value = value.strip().rstrip("/")
    if "://" not in value:
        value = "https://" + value
    try:
        url = urlsplit(value)
        if (url.scheme not in ("http", "https") or not url.hostname or url.path or
                url.query or url.fragment or url.username is not None or
                not re.fullmatch(r"[\w.\-:\[\]]+", url.netloc, re.ASCII) or
                url.netloc.endswith(":") or url.port == 0):
            raise ValueError
    except ValueError:
        raise UserError("仓库地址只需填写主机和端口，例如 https://harbor.example.com。") from None
    host = url.netloc.lower()
    if host in ("registry-1.docker.io", "index.docker.io", "docker.io", "hub.docker.com"):
        return "https://registry-1.docker.io"
    return url.scheme + "://" + host


def profile(fields, *, saved=False):
    name = fields.get("name", "").strip()
    if not name or len(name) > 60:
        raise UserError("请填写仓库名称，最多 60 个字符。")
    base = normalize_url(fields["url"])
    kind = fields.get("kind", "registry")
    if base == "https://registry-1.docker.io":
        kind = "hub"
    if kind not in ("registry", "harbor", "hub") or kind == "hub" and base != "https://registry-1.docker.io":
        raise UserError("请确认仓库类型和地址。")
    project = fields.get("project", "").strip().strip("/")
    if project:
        repository(project)
    if kind == "harbor" and (not project or "/" in project):
        raise UserError("使用 Harbor 项目浏览时请填写一个项目名。")
    paths = list(dict.fromkeys(repository(v) for v in re.split(r"[,，\s]+", fields.get("paths", "").strip()) if v))
    if kind == "hub":
        paths = [v if "/" in v else "library/" + v for v in paths]
        if not paths:
            raise UserError("Docker Hub 请指定镜像路径，例如 library/nginx 或 myteam/app。")
    if project and any(not p.startswith(project + "/") for p in paths):
        raise UserError("镜像路径需包含所填的项目名。")
    user = fields.get("user", "").strip()
    if ":" in user or "\n" in user or "\r" in user:
        raise UserError("用户名格式不正确。")
    tls = fields.get("tls", "system")
    if tls not in ("system", "custom", "insecure"):
        raise UserError("请选择证书验证方式。")
    if base.startswith("http://") and tls != "system":
        raise UserError("证书设置仅适用于 HTTPS 仓库。")
    cfg = dict(name=name, url=base, kind=kind, project=project, paths=", ".join(paths), tls=tls,
               user=user, writable=fields.get("writable") is True, remember=bool(user and fields.get("remember")))
    if user and base.startswith("http://"):
        # Bind saved consent to this origin and account, never to a TLS exception.
        confirmed = fields.get("httpAuthFor") == [base, user] if saved else fields.get("acceptHttpRisk") is True
        if not confirmed:
            raise UserError("HTTP 不加密传输，请先确认登录风险。")
        cfg["httpAuthFor"] = [base, user]
    return cfg


def desktop_vault():
    if sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring
        return WinVaultKeyring()
    from keyring.backends.macOS import Keyring
    return Keyring()


def credential_scope(cfg):
    return cfg["id"], cfg["url"], cfg["user"]


def secret(action, cfg, password=None):
    try:
        if sys.platform in ("win32", "darwin"):
            backend = desktop_vault()
            # Use a distinct target even when only the server or username changes.
            scope = json.dumps(credential_scope(cfg)).encode()
            target = "DockShelf/" + hashlib.sha256(scope).hexdigest()
            if action == "store":
                return backend.set_password(target, cfg["user"], password)
            saved = backend.get_password(target, cfg["user"])
            if action == "lookup":
                return saved
            if saved is not None:
                backend.delete_password(target, cfg["user"])
            return True

        import gi
        gi.require_version("Secret", "1")
        from gi.repository import Secret
        schema = Secret.Schema.new("io.dockshelf.Registry", Secret.SchemaFlags.NONE,
                                   {k: Secret.SchemaAttributeType.STRING for k in ("id", "url", "user")})
        attrs = {k: cfg[k] for k in ("id", "url", "user")}
        if action == "lookup":
            return Secret.password_lookup_sync(schema, attrs, None)
        if action == "clear":
            return Secret.password_clear_sync(schema, attrs, None)
        if not Secret.password_store_sync(schema, attrs, Secret.COLLECTION_DEFAULT,
                                          "镜仓 · " + cfg["name"], password, None):
            raise ValueError
    except Exception:
        raise UserError("无法访问系统凭据存储，请解锁后重试，或取消记住密码后重新输入。") from None


CERT_FIELDS = ("caPem", "caName", "caFingerprint", "caCount")


def public_profile(cfg):
    return {key:value for key,value in cfg.items() if key != "caPem"}


class Connections:
    def __init__(self):
        self.path = settings_path().with_name("registries.json")
        self.sessions = {}
        self.pending_ca = None
        self.entries = {}
        try:
            for entry in json.loads(self.path.read_text(encoding="utf-8")):
                key = uuid.UUID(entry["id"]).hex
                cfg = dict(profile(entry, saved=True), id=key)
                if cfg["tls"] == "custom":
                    cfg.update({k:entry.get(k) for k in CERT_FIELDS})
                self.entries[key] = cfg
        except FileNotFoundError:
            pass
        except (ValueError, KeyError, TypeError, OSError, AttributeError, UserError):
            self.invalid = True

        self.source_path = self.path.with_name("source.json")
        self.selected = ""
        try:
            key = json.loads(self.source_path.read_text(encoding="utf-8"))["id"]
            if key in self.entries:
                self.selected = key
        except (OSError, ValueError, KeyError, TypeError):
            pass  # No saved connection, or an unreadable selection: use local Docker.

    def select_source(self, key):
        if key == self.selected:
            return
        if key:
            self.get(key)
        try:
            _write_json(self.source_path, {"id": key})
        except OSError as exc:
            print(f"无法保存镜像来源：{exc}", file=sys.stderr)
        self.selected = key

    def profiles(self):
        return [public_profile(v) for v in self.entries.values()]

    def select_ca(self, path):
        cert = select_certificate(path)
        token = uuid.uuid4().hex
        self.pending_ca = token, cert
        return dict(public_profile(cert), caToken=token)

    def get(self, key):
        if key not in self.entries:
            raise UserError("仓库连接已变更，请重新选择。")
        return self.entries[key]

    def password(self, cfg):
        if not cfg["user"]:
            return ""
        scope = credential_scope(cfg)
        value = self.sessions.get(scope)
        if not value and cfg["remember"]:
            value = secret("lookup", cfg)
        if not value:
            raise UserError("请在仓库管理中为「" + cfg["name"] + "」输入密码或访问令牌。")
        self.sessions[scope] = value
        return value

    def draft(self, fields):
        old = self.get(fields["id"]) if fields.get("id") else None
        cfg = dict(profile(fields), id=old["id"] if old else uuid.uuid4().hex)
        if any(v["name"] == cfg["name"] and k != cfg["id"] for k,v in self.entries.items()):
            raise UserError("已存在同名连接，请更换仓库名称。")
        if cfg["tls"] == "custom":
            token = fields.get("caToken")
            if token and self.pending_ca and token == self.pending_ca[0]:
                cfg.update(self.pending_ca[1])
            elif not token and old and old.get("caPem"):
                cfg.update({k:old[k] for k in CERT_FIELDS})
            else:
                raise UserError("请先选择有效的 CA 证书。")
        if cfg["tls"] == "insecure" and fields.get("acceptRisk") is not True:
            raise UserError("跳过验证可能泄露凭据，请先确认风险。")
        password = fields.get("password", "") if cfg["user"] else ""
        if cfg["user"] and not password:
            if old and (old["user"], old["url"]) == (cfg["user"], cfg["url"]):
                password = self.password(old)
            else:
                raise UserError("请输入密码或访问令牌。修改地址或用户后需要重新输入。")
        return cfg, password

    def update(self, key, cfg=None, password=""):
        if getattr(self, "invalid", False):
            raise UserError("已有仓库配置无法读取，请检查 registries.json。为保护原文件，未覆盖配置。")
        entries = dict(self.entries)
        old = entries.pop(key, None)
        if cfg:
            if cfg["remember"]:
                secret("store", cfg, password)
            entries[key] = cfg
        _write_json(self.path, list(entries.values()))
        self.entries = entries
        if not cfg and self.selected == key:
            self.select_source("")
        if old:
            self.sessions.pop(credential_scope(old), None)
        if cfg and password:
            self.sessions[credential_scope(cfg)] = password
        if old and old["remember"] and (not cfg or not cfg["remember"] or
                                        any(cfg[k] != old[k] for k in ("user", "url"))):
            secret("clear", old)
        self.pending_ca = None
        return self.profiles()
