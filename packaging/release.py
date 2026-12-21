"""Publish successful native builds to the GitHub Release for the app version."""
import hashlib
import json
import os
import re
import subprocess
import uuid
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from github_actions import RUNNERS, ROOT, products, verified_files, version_at
from dockshelf import VERSION

TAG = f"v{VERSION}"
MARKER = "<!-- dockshelf-installers -->"
INSTALLERS = {name for target in RUNNERS for name in products(target)}


def collect(folder):
    # Prefer the AMD64 job's universal DEB when both Linux jobs succeeded.
    files = {}
    for target in RUNNERS:
        source = folder / f"dockshelf-{target}"
        if source.is_dir():
            for name, digest in verified_files(target, source).items():
                files.setdefault(name, (source / name, digest))
    if not files:
        raise ValueError("No successful builds to publish")
    return files


def api(path, method="GET", *, fields=None, payload=None, optional=False):
    host = "uploads.github.com" if payload is not None else "api.github.com"
    url = f"https://{host}/repos/{os.environ['GITHUB_REPOSITORY']}/{path}"
    headers = {"Authorization": "Bearer " + os.environ["GH_TOKEN"],
               "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if fields is not None:
        headers["Content-Type"] = "application/json"
        payload = json.dumps(fields).encode()
    elif payload is not None:
        headers["Content-Type"] = "application/octet-stream"
    try:
        with urlopen(Request(url, data=payload, headers=headers, method=method), timeout=120) as r:
            return json.loads(r.read()) if r.status != 204 else None
    except HTTPError as exc:
        if optional and exc.code == 404:
            return None
        detail = exc.read(1024).decode(errors="replace")
        raise RuntimeError(f"{method} {path} failed (HTTP {exc.code}): {detail}") from None


def put_asset(release_id, old, name, data, digest):
    expected = "sha256:" + digest
    if old and old["state"] == "uploaded" and old.get("digest") == expected:
        return
    # Verify the replacement on GitHub before changing the previous download.
    suffix = uuid.uuid4().hex
    incoming = f"incoming-{suffix}-{name}" if old else name
    new = api(f"releases/{release_id}/assets?name={incoming}", "POST", payload=data)
    new_path = f"releases/assets/{new['id']}"
    if new["state"] != "uploaded" or new.get("digest") != expected:
        api(new_path, "DELETE")
        raise ValueError("GitHub upload verification failed: " + name)
    if old:
        old_path = f"releases/assets/{old['id']}"
        api(old_path, "PATCH", fields={"name": f"previous-{suffix}-{name}"})
        try:
            api(new_path, "PATCH", fields={"name": name})
        except Exception:
            api(old_path, "PATCH", fields={"name": name})
            api(new_path, "DELETE")
            raise
        api(old_path, "DELETE")
    print("Published", name, digest)


def get_release(sha):
    release = api("releases/tags/" + TAG, optional=True)
    if not release:
        # Resume a draft left by an interrupted initial upload.
        release = next((r for r in api("releases?per_page=100") if r["tag_name"] == TAG), None)
    if release:
        if MARKER not in (release.get("body") or "") or release.get("immutable"):
            raise RuntimeError(f"Release {TAG} is unmanaged or immutable. No files changed.")
        return release
    tag = api("git/ref/tags/" + TAG, optional=True)
    if tag and tag["object"]["sha"] != sha:
        raise RuntimeError(f"Existing tag {TAG} points to a different commit")
    return api("releases", "POST", fields={"tag_name": TAG, "target_commitish": sha,
               "draft": True, "name": f"DockShelf {TAG}", "body": MARKER})


def can_publish(sha):
    head = api("git/ref/heads/main")["object"]["sha"]
    if head == sha:
        return True
    # A later tests-only push must not suppress the initial release. Never
    # let an older run overwrite a published release or follow a force push.
    if os.getenv("GITHUB_EVENT_NAME") != "push" or api("releases/tags/" + TAG, optional=True):
        return False
    ancestor = subprocess.run(["git", "merge-base", "--is-ancestor", sha, head], cwd=ROOT)
    if ancestor.returncode == 1:
        return False
    ancestor.check_returncode()
    return version_at(head) == VERSION


def release_notes(tag, previous_body):
    path = ROOT / "CHANGELOG.md"
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    matches = []
    for section in re.split(r"(?m)^##[ \t]+", text)[1:]:
        heading, _, body = section.partition("\n")
        if heading.strip() == tag:
            matches.append(body.strip())
    if len(matches) == 1 and matches[0]:
        return matches[0]

    print(f"::warning file=CHANGELOG.md::Expected one non-empty section headed '## {tag}'. "
          "Keeping any existing release notes.")
    return previous_body.partition(MARKER)[0].strip()


def publish(files, sha):
    if not re.fullmatch(r"v\d+\.\d+\.\d+", TAG):
        raise ValueError("Expected a numeric major.minor.patch app version")
    if not can_publish(sha):
        print("Skipping superseded release.")
        return
    release = get_release(sha)
    changes = release_notes(TAG, release["body"])
    rid = release["id"]
    assets = {a["name"]: a for a in release["assets"]}
    sums = {}
    for name in INSTALLERS.difference(files):
        if name in assets:
            digest = assets[name].get("digest") or ""
            if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
                raise RuntimeError("Missing SHA-256 for previous file: " + name)
            sums[name] = digest.split(":")[1]
    for name, (file, digest) in files.items():
        put_asset(rid, assets.get(name), name, file.read_bytes(), digest)
        sums[name] = digest
    manifest = "".join(f"{sums[n]}  {n}\n" for n in sorted(sums)).encode("ascii")
    put_asset(rid, assets.get("SHA256SUMS"), "SHA256SUMS", manifest, hashlib.sha256(manifest).hexdigest())

    updated = "\n".join(f"- {name}" for name in sorted(files))
    notes = (f"{MARKER}\n镜仓 {TAG} · 最近构建提交 {sha[:12]}\n\n"
             f"本次构建的安装包\n\n{updated}\n\n其他平台保留该版本上次成功的安装包。"
             "可用 SHA256SUMS 校验下方的安装文件。")
    if changes:
        notes = changes + "\n\n" + notes
    fields = {"draft": False, "make_latest": "legacy", "name": f"DockShelf {TAG}", "body": notes}
    if release["draft"]:
        fields.update(tag_name=TAG, target_commitish=sha)
    result = api(f"releases/{rid}", "PATCH", fields=fields)
    print(result["html_url"])
    if "GITHUB_STEP_SUMMARY" in os.environ:
        with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
            summary.write(f"### [下载 DockShelf {TAG}]({result['html_url']})\n\n{updated}\n")


if __name__ == "__main__":
    if os.getenv("GITHUB_ACTIONS") != "true" or os.getenv("GITHUB_REF") != "refs/heads/main":
        raise SystemExit("Only the main branch workflow may update a release")
    publish(collect(ROOT / "build/incoming"), os.environ["GITHUB_SHA"])
