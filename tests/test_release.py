"""Exercise GitHub Release creation and replacement against an in-memory API."""
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from dockshelf import VERSION, updates

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1] / "packaging"), *sys.path]):
    import release


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.releases = {}
        self.files = {}
        self.seq = 0
        self.head = "a" * 40
        self.bad_upload = False
        self.fail_rename = False
        for context in [patch.object(release, "api", side_effect=self.api), patch("builtins.print"),
                        patch.dict(os.environ, GITHUB_STEP_SUMMARY=str(self.root / "summary"))]:
            context.start()
            self.addCleanup(context.stop)

    def api(self, path, method="GET", *, fields=None, payload=None, optional=False):
        if method == "GET":
            if path == "git/ref/heads/main":
                return {"object": {"sha": self.head}}
            if path == "releases?per_page=100":
                return list(self.releases.values())
            if path.startswith("releases/tags/") and optional:
                return self.releases.get(path.split("/")[-1])
            if path.startswith("git/ref/tags/") and optional:
                return None
        if method == "POST" and path == "releases":
            tag = fields["tag_name"]
            self.assertNotIn(tag, self.releases)
            self.assertTrue(fields["draft"])
            self.releases[tag] = dict(fields, id=len(self.releases)+1, assets=[], html_url="https://example.test")
            return self.releases[tag]
        current = self.releases[release.TAG]
        if method == "PATCH" and path == f"releases/{current['id']}":
            current.update(fields)
            return current
        if method == "POST" and path.startswith(f"releases/{current['id']}/assets?name="):
            name = path.split("=")[1]
            self.seq += 1
            self.files[self.seq] = payload
            digest = hashlib.sha256(payload).hexdigest() if not self.bad_upload else "invalid"
            asset = dict(id=self.seq, name=name, state="uploaded", digest="sha256:" + digest)
            current["assets"].append(asset)
            return asset
        self.assertTrue(path.startswith("releases/assets/"))
        asset = next(a for a in current["assets"] if a["id"] == int(path.split("/")[-1]))
        if method == "PATCH":
            if self.fail_rename and asset["name"].startswith("incoming-"):
                raise RuntimeError("rename failed")
            self.assertNotIn(fields["name"], self.payloads())
            asset.update(fields)
        else:
            self.assertEqual(method, "DELETE")
            current["assets"].remove(asset)
            del self.files[asset["id"]]

    def payloads(self, tag=None):
        return {a["name"]: self.files[a["id"]] for a in self.releases[tag or release.TAG]["assets"]}

    def upload(self, **items):
        files = {}
        for target, data in items.items():
            name = release.products(target.replace("_", "-"))[0]
            path = self.root / name
            path.write_bytes(data)
            files[name] = path, hashlib.sha256(data).hexdigest()
        release.publish(files, self.head)

    def test_versions_are_separate_and_partial_rebuild_keeps_other_platforms(self):
        tag = "v" + VERSION
        self.assertEqual(release.TAG, tag)
        self.upload(windows_arm64=b"original", macos_amd64=b"unchanged")
        self.assertFalse(self.releases[tag]["draft"])
        self.assertEqual(self.releases[tag]["name"], "DockShelf " + tag)
        self.upload(windows_arm64=b"replacement")
        first = self.payloads()
        sums = first.pop("SHA256SUMS")
        self.assertEqual(first, {"DockShelf-windows-arm64.exe": b"replacement",
                                 "DockShelf-macos-amd64.dmg": b"unchanged"})
        expected = "".join(hashlib.sha256(first[n]).hexdigest() + "  " + n + "\n" for n in sorted(first))
        self.assertEqual(sums, expected.encode())
        previous = self.payloads()
        with patch.object(release, "TAG", "v99.1.0"):
            self.upload(macos_arm64=b"new version")
            self.assertEqual(set(self.payloads()), {"DockShelf-macos-arm64.dmg", "SHA256SUMS"})
        self.assertEqual(self.payloads(tag), previous)
        self.assertEqual(len(self.releases), 2)

    def test_changelog_section_reaches_the_release_and_update_dialog(self):
        with patch.object(release, "ROOT", self.root), patch.object(release, "TAG", "v1.2.3"):
            path = self.root / "CHANGELOG.md"
            path.write_text("# 更新日志\n\n## v1.2.30\n- 其他版本\n\n## v1.2.3\n\n"
                            "- 支持下载\n- 修复导出\n\n## v1.2.2\n- 旧版\n", encoding="utf-8")
            self.upload(windows_arm64=b"original")
            published = self.releases[release.TAG]
            expected = "- 支持下载\n- 修复导出"
            self.assertEqual(published["body"].partition(release.MARKER)[0].strip(), expected)
            self.assertIn("DockShelf-windows-arm64.exe", published["body"])
            response = json.dumps(dict(published, prerelease=False)).encode()
            with patch.object(updates, "urlopen", return_value=io.BytesIO(response)):
                self.assertEqual(updates.fetch_release()["notes"], expected)

            path.write_text("## v1.2.3\n\n- 补充说明\n", encoding="utf-8")
            self.upload(windows_arm64=b"rebuild")
            self.assertEqual(published["body"].partition(release.MARKER)[0].strip(), "- 补充说明")
            self.assertEqual(published["body"].count(release.MARKER), 1)

    def test_missing_empty_or_duplicate_notes_do_not_mix_versions_or_erase_notes(self):
        with patch.object(release, "ROOT", self.root), patch.object(release, "TAG", "v1.2.3"):
            self.upload(windows_arm64=b"original")
            published = self.releases[release.TAG]
            self.assertTrue(published["body"].startswith(release.MARKER))
            published["body"] = "- 原有说明\n\n" + published["body"]
            for text in ("## v1.2.30\n- 其他版本", "## v1.2.3\n\n## v1.2.2\n- 旧版",
                         "## v1.2.3\n- 第一段\n## v1.2.3\n- 第二段"):
                with self.subTest(text=text), patch("builtins.print") as log:
                    (self.root / "CHANGELOG.md").write_text(text, encoding="utf-8")
                    self.upload(windows_arm64=b"rebuild")
                    self.assertTrue(any(str(c.args[0]).startswith("::warning file=CHANGELOG.md::")
                                        for c in log.call_args_list))
                    self.assertEqual(published["body"].partition(release.MARKER)[0].strip(), "- 原有说明")
                    self.assertEqual(published["body"].count(release.MARKER), 1)

    def test_failed_upload_or_rename_preserves_previous_installer(self):
        self.upload(windows_amd64=b"first")
        previous = self.payloads()
        self.bad_upload = True
        with self.assertRaises(ValueError):
            self.upload(windows_amd64=b"second")
        self.assertEqual(self.payloads(), previous)
        self.bad_upload = False
        self.fail_rename = True
        with self.assertRaises(RuntimeError):
            self.upload(windows_amd64=b"second")
        self.assertEqual(self.payloads(), previous)

    @patch.dict(os.environ, GITHUB_EVENT_NAME="push")
    def test_follow_up_push_does_not_cancel_initial_publication(self):
        sha = "b" * 40
        with patch.object(release.subprocess, "run") as git, \
                patch.object(release, "version_at", return_value=VERSION) as version:
            git.return_value.returncode = 0
            self.assertTrue(release.can_publish(sha))
            git.assert_called_once_with(["git", "merge-base", "--is-ancestor", sha, self.head],
                                        cwd=release.ROOT)
            version.assert_called_once_with(self.head)
            version.return_value = "99.1.0"
            self.assertFalse(release.can_publish(sha))
            version.return_value = VERSION
            git.return_value.returncode = 1
            self.assertFalse(release.can_publish(sha))
            git.return_value.returncode = 0
            self.upload(windows_amd64=b"newer")
            self.assertFalse(release.can_publish(sha))

    @patch.dict(os.environ, GITHUB_EVENT_NAME="workflow_dispatch")
    def test_stale_run_and_manual_releases_are_protected(self):
        release.publish({}, "b" * 40)
        self.assertFalse(self.releases)
        self.releases[release.TAG] = dict(body="manual notes", assets=[])
        with self.assertRaises(RuntimeError):
            self.upload(windows_amd64=b"first")
        self.assertFalse(self.files)
