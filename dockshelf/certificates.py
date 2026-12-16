"""Public trust certificates for one registry origin. No global SSL changes."""
import base64
import hashlib
import re
import ssl
from pathlib import Path

from .engine import UserError


CERT_PATTERNS = ("*.crt", "*.pem", "*.cer", "*.der", "*.CRT", "*.PEM", "*.CER", "*.DER")
MAX_BYTES = 1024 * 1024
BLOCK = re.compile(rb"-----BEGIN CERTIFICATE-----\s*(.*?)\s*-----END CERTIFICATE-----", re.S)


def select_certificate(filename):
    """Return only normalized public X.509 blocks, never save arbitrary input files."""
    path = Path(filename)
    if not path.is_file():
        raise UserError("请选择证书文件。")
    with path.open("rb") as file:
        raw = file.read(MAX_BYTES + 1)
    if not raw or len(raw) > MAX_BYTES:
        raise UserError("请选择非空、大小不超过 1 MB 的证书文件。")
    if b"PRIVATE KEY" in raw:
        raise UserError("文件包含私钥，请仅选择公开证书，勿上传私钥。")
    try:
        if b"-----BEGIN" in raw:
            blocks = BLOCK.findall(raw)
            if not blocks or len(blocks) != raw.count(b"-----BEGIN"):
                raise ValueError
            certs = [base64.b64decode(b"".join(block.split()), validate=True) for block in blocks]
        else:
            certs = [raw]
        # Check each block separately. OpenSSL can accept a bundle with a malformed tail.
        pem = []
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        for der in certs:
            if not der:
                raise ValueError
            context.load_verify_locations(cadata=der)
            pem.append(ssl.DER_cert_to_PEM_cert(der))
    except (ssl.SSLError, ValueError):
        raise UserError("无法解析证书，请使用 PEM 或 DER 格式的 X.509 证书。") from None
    return {"caPem":"".join(pem), "caName":path.name,
            "caFingerprint":hashlib.sha256(certs[0]).hexdigest().upper(), "caCount":len(certs)}


def tls_context(cfg):
    mode = cfg.get("tls", "system")
    if mode == "system":
        return ssl.create_default_context()
    if mode == "custom":
        if not cfg.get("caPem"):
            raise UserError("请先选择 CA 证书。")
        try:
            return ssl.create_default_context(cadata=cfg["caPem"])
        except (ssl.SSLError, TypeError, ValueError):
            raise UserError("保存的 CA 证书无效，请重新选择证书。") from None
    if mode == "insecure":
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
        return context
    raise UserError("不支持该证书验证方式。")
