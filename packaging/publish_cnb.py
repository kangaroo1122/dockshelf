"""Publish verified installers to the current CNB repository's OCI registry."""
import argparse
import hashlib
import io
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from build import OUT, current_target, products

# https://github.com/oras-project/oras/releases/download/v1.3.0/oras_1.3.0_checksums.txt
ORAS_VERSION = "1.3.0"
DIGESTS = {
    "darwin_amd64.tar.gz": "82c33f7da8430ea7fa7e7bdf7721be0a0d0481e5ccb2472ea438490d5e8641a9",
    "darwin_arm64.tar.gz": "e10c6552c02d5a7c7eaf7170d3b6f7f094b675a98a1e0edf4d4478a909447245",
    "linux_amd64.tar.gz": "6cdc692f929100feb08aa8de584d02f7bcc30ec7d88bc2adc2054d782db57c64",
    "linux_arm64.tar.gz": "7649738b48fde10542bcc8b0e9b460ba83936c75fb5be01ee6d4443764a14352",
    "windows_amd64.zip": "b050e93aa0dc7a79a61fa8e4074dfa302c41d4af01b634fe393c5dd687536aee",
}


def get_oras(target, folder):
    installed = shutil.which("oras")
    if installed:
        return installed
    windows = target.startswith("windows-")
    # Upstream supplies only the x64 Windows CLI. It can run under Windows 11 on ARM.
    suffix = ("windows_amd64.zip" if windows else
              target.replace("macos", "darwin").replace("-", "_") + ".tar.gz")
    url = f"https://github.com/oras-project/oras/releases/download/v{ORAS_VERSION}/oras_{ORAS_VERSION}_{suffix}"
    with urllib.request.urlopen(url, timeout=90) as response:
        data = response.read(32 * 1024 * 1024)
    if hashlib.sha256(data).hexdigest() != DIGESTS[suffix]:
        raise SystemExit("ORAS checksum mismatch")
    exe = folder / ("oras.exe" if windows else "oras")
    if windows:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            exe.write_bytes(archive.read(exe.name))
    else:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
            member = next(m for m in archive if m.isfile() and m.name in ("oras", "./oras"))
            exe.write_bytes(archive.extractfile(member).read())
        exe.chmod(0o700)
    return str(exe)


def verified_files(target, folder):
    files = products(target)
    rows = []
    for name in files:
        path = folder / name
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise SystemExit("Invalid product: " + name)
        with path.open("rb") as stream:
            rows.append(hashlib.file_digest(stream, "sha256").hexdigest() + "  " + name)
    checksums = folder / "SHA256SUMS"
    if checksums.is_symlink() or checksums.read_text(encoding="ascii").splitlines() != rows:
        raise SystemExit("Unexpected files or checksum mismatch in SHA256SUMS")
    return files + [checksums.name]


def publish(target, files):
    registry = os.environ["CNB_OCI_REGISTRY"].removeprefix("https://").rstrip("/")
    repo = os.environ["CNB_REPO_SLUG_LOWERCASE"]
    if registry != "oci.cnb.cool" or not re.fullmatch(r"[a-z0-9][a-z0-9._-]*(/[a-z0-9][a-z0-9._-]*)+", repo):
        raise SystemExit("Unexpected CNB registry or repository path")
    reference = f"{registry}/{repo}/dockshelf-{target}:latest"
    user = os.environ["CNB_TOKEN_USER_NAME"]
    env = os.environ.copy()
    token = env.pop("CNB_TOKEN")
    if not token or not user:
        raise SystemExit("Missing CNB build credentials")
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        oras = get_oras(target, folder)
        config = ["--registry-config", str(folder / "auth.json")]
        subprocess.run([oras, "login", registry, *config, "--username", user, "--password-stdin"],
                       check=True, input=token.encode(), env=env, cwd=OUT)
        subprocess.run([oras, "push", *config, reference, *files], check=True, env=env, cwd=OUT)
    print("oras pull " + reference)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", choices=[current_target()])
    parser.add_argument("--dry-run", action="store_true", help="Check products locally without login or upload")
    args = parser.parse_args()
    files = verified_files(args.target, OUT)
    print(f"dockshelf-{args.target}:latest", *files, flush=True)
    if not args.dry_run:
        publish(args.target, files)


if __name__ == "__main__":
    main()
