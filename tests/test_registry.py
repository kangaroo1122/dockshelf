import io
import json
import os
import tarfile
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import Mock, patch

from dockshelf.connections import Connections, profile, repository, tag_name
from dockshelf.engine import Image, UserError
from dockshelf.registry import Registry, checked_digest, digest
from dockshelf.remote import compare, target_default
from dockshelf.service import Service
from dockshelf.transfer import add_bytes, archive_images, unpack_layer
from tests.registry_live import sample


class Profiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch("dockshelf.connections.settings_path",return_value=Path(tmp.name)/"settings.json")
        env.start()
        self.addCleanup(env.stop)
        self.fields = dict(name="Test",url="registry.example.org:5443",user="tester",password="dummy-secret")

    def test_desktop_source_survives_restart_and_offline_switches(self):
        svc = Service()
        self.assertEqual(svc.handle("settings", {})["source"], "")
        cfg, = svc.handle("saveRegistry", self.fields)
        with patch.object(Registry, "repositories", side_effect=UserError("offline")):
            result = svc.request("remoteList", {"id":cfg["id"]}, None, None)
        self.assertEqual(result["error"], "offline")
        saved = svc.remote.connections.source_path
        self.assertEqual(json.loads(saved.read_text()), {"id":cfg["id"]})

        restarted = Service()
        self.assertEqual(restarted.handle("settings", {})["source"], cfg["id"])
        with patch("dockshelf.connections._write_json") as write:
            result = restarted.request("remoteList", {"id":cfg["id"]}, None, None)
            self.assertIn("密码", result["error"])
            write.assert_not_called()
        with patch("dockshelf.service.Docker.current", side_effect=UserError("offline")):
            result = restarted.request("list", {}, None, None)
        self.assertEqual(result["error"], "offline")
        self.assertEqual(Service().handle("settings", {})["source"], "")

    def test_selected_registry_rename_and_removal(self):
        c = Connections()
        first, password = c.draft(self.fields)
        c.update(first["id"], first, password)
        c.select_source(first["id"])
        other, _ = c.draft(dict(name="Other", url="other.example.org"))
        c.update(other["id"], other)
        c.update(first["id"], dict(first, name="Renamed"), password)
        self.assertEqual(Connections().selected, first["id"])
        c.update(other["id"])
        self.assertEqual(Connections().selected, first["id"])
        c.update(first["id"])
        self.assertEqual(c.selected, "")
        self.assertEqual(Connections().selected, "")

    def test_invalid_or_unwritable_source_does_not_block_browsing(self):
        c = Connections()
        cfg, password = c.draft(self.fields)
        c.update(cfg["id"], cfg, password)
        for invalid in ("broken", "null", "{}", '{"id":[]}', '{"id":"removed"}'):
            c.source_path.write_text(invalid)
            self.assertEqual(Connections().selected, "")
        with patch("dockshelf.connections._write_json", side_effect=PermissionError), patch("sys.stderr"):
            c.select_source(cfg["id"])
        self.assertEqual(c.selected, cfg["id"])
        self.assertEqual(Connections().profiles(), [cfg])


    def test_session_only_and_read_only_default(self):
        c = Connections()
        data, password = c.draft(self.fields)
        c.update(data["id"],data,password)
        self.assertFalse(data["writable"])
        self.assertEqual(data["url"],"https://registry.example.org:5443")
        self.assertNotIn(password,c.path.read_text())
        self.assertEqual(c.password(data),password)
        with self.assertRaises(UserError):
            Connections().password(data)

    @patch("dockshelf.connections.secret")
    def test_keyring_and_forget(self, secret):
        c = Connections()
        data, password = c.draft(dict(self.fields,remember=True))
        c.update(data["id"],data,password)
        secret.assert_called_once_with("store",data,password)
        secret.return_value=password
        self.assertEqual(Connections().password(data),password)
        c.update(data["id"])
        secret.assert_called_with("clear",data)
        self.assertFalse(Connections().entries)

    def test_no_reuse_for_other_hosts(self):
        c = Connections()
        data, password = c.draft(self.fields)
        c.update(data["id"],data,password)
        with self.assertRaises(UserError):
            c.draft(dict(data,url="https://new-registry.example.org"))
        with self.assertRaises(UserError):
            c.draft(dict(data,user="other"))

    def test_http_login_requires_explicit_consent(self):
        fields = dict(self.fields, url="http://registry.example.org:5443")
        anonymous = profile(dict(fields, user=""))
        self.assertEqual(Registry(anonymous).basic, "")
        self.assertNotIn("httpAuthFor", anonymous)
        svc = Service()
        with patch.object(Registry, "_send") as send:
            for action in ("testRegistry", "saveRegistry"):
                for extra in ({}, dict(acceptRisk=True), dict(acceptHttpRisk="true"),
                              dict(httpAuthFor=[fields["url"], fields["user"]])):
                    with self.subTest(action=action, extra=extra), self.assertRaisesRegex(UserError, "登录风险"):
                        svc.handle(action, dict(fields, **extra))
            with self.assertRaisesRegex(UserError, "登录风险"):
                Registry(dict(anonymous, user=fields["user"]), fields["password"])
            send.assert_not_called()
        self.assertEqual(svc.handle("registries", {}), [])

    def test_http_consent_and_password_scope(self):
        c = Connections()
        cfg, password = c.draft(dict(self.fields, url="http://REGISTRY.example.org:5443/", acceptHttpRisk=True))
        c.update(cfg["id"], cfg, password)
        self.assertNotIn(password, c.path.read_text())
        saved = Connections().get(cfg["id"])
        self.assertEqual(saved["httpAuthFor"], ["http://registry.example.org:5443", "tester"])
        self.assertEqual(c.draft(dict(saved, acceptHttpRisk=True))[1], password)
        with self.assertRaisesRegex(UserError, "登录风险"):
            c.draft(dict(saved, acceptHttpRisk=False))
        for change in (dict(url="http://other.example.org:5443"), dict(url="http://registry.example.org:5000"),
                       dict(user="other")):
            changed = dict(saved, **change)
            with self.subTest(change=change):
                with self.assertRaisesRegex(UserError, "登录风险"):
                    Registry(changed, password)
                with self.assertRaisesRegex(UserError, "重新输入"):
                    c.draft(dict(changed, acceptHttpRisk=True))
                with self.assertRaises(UserError):
                    c.password(changed)
        https = dict(saved, url=self.fields["url"])
        with self.assertRaisesRegex(UserError, "重新输入"):
            c.draft(https)
        self.assertNotIn("httpAuthFor", profile(https))

    def test_http_token_exchange_and_blob_redirect(self):
        base = "http://registry.example.org:5000"
        client = Registry(profile(dict(self.fields, url=base, acceptHttpRisk=True)), self.fields["password"])
        challenge = Mock(status=401)
        challenge.getheader.return_value = f'Bearer realm="{base}/auth",service="registry"'
        token = Mock(status=200)
        token.read.return_value = b'{"token":"test-token"}'
        redirect = Mock(status=307)
        redirect.getheader.return_value = "https://cdn.example.org/data"
        responses = [nullcontext(r) for r in (challenge, token, redirect, Mock(status=200))]
        with patch.object(client, "_send", side_effect=responses) as send:
            with client.request("/v2/demo/blobs/data", scope="repository:demo:pull"):
                pass
            initial, exchange, retry, external = send.call_args_list
            self.assertTrue(initial.args[2]["Authorization"].startswith("Basic "))
            self.assertEqual(exchange.args[2]["Authorization"], client.basic)
            self.assertEqual(retry.args[2]["Authorization"], "Bearer test-token")
            self.assertNotIn("Authorization", external.args[2])
        with patch.object(client, "_send") as send:
            with self.assertRaises(UserError):
                client._token('Bearer realm="http://registry.example.org:5001/auth"', "")
            send.assert_not_called()

    def test_https_cannot_redirect_to_http(self):
        client = Registry(profile(self.fields), self.fields["password"])
        redirect = Mock(status=307)
        redirect.getheader.return_value = "http://registry.example.org:5443/v2/demo/blobs/data"
        with patch.object(client, "_send", return_value=nullcontext(redirect)) as send:
            with self.assertRaisesRegex(UserError, "重定向"):
                with client.request("/v2/demo/blobs/data"):
                    pass
            send.assert_called_once()

    def test_host_validation(self):
        for url in ["https://abc@invalid", "file:///tmp/example",
                    "https://host.invalid:bad", "host.invalid/v2/"]:
            with self.subTest(url=url), self.assertRaises(UserError):
                profile(dict(self.fields,url=url))

    def test_names(self):
        self.assertEqual(repository("team/xyz-12/job__name.v1"),"team/xyz-12/job__name.v1")
        for name in ["../path", "a//b", "-foo", "foo#bar", "foo:tag", "foo?bar"]:
            with self.assertRaises(UserError):
                repository(name)
        for tag in ("-name","foo/bar","foo:bar",""):
            with self.assertRaises(UserError):
                tag_name(tag)
        with self.assertRaises(UserError):
            checked_digest("sha256:a")
        self.assertEqual(target_default("host:5443/demo/app:v1",""),("demo/app","v1"))

    def test_hub_paths(self):
        cfg = profile(dict(name="Hub",url="docker.io",paths="python, demo/app"))
        self.assertEqual(cfg["kind"],"hub")
        self.assertEqual(Registry(cfg).repositories(),["library/python","demo/app"])

    def test_harbor_artifacts(self):
        client = Registry(profile(dict(self.fields,kind="harbor",project="team")))
        with patch.object(client,"harbor",return_value=[dict(tags=[dict(name="tag",push_time="2026-01-01T12:00:00Z")])]) as api:
            self.assertGreater(client.tags("team/demo/app")["tag"],0)
            api.assert_called_with("projects/team/repositories/demo%252Fapp/artifacts")

    def test_no_cross_host_credentials(self):
        client = Registry(profile(self.fields),"example")
        with patch.object(client,"_send") as send:
            with self.assertRaises(UserError):
                client._token('Bearer realm="https://different.example.org/auth"',"")
            with self.assertRaises(UserError):
                with client.request("https://different.example.org/v2/token","PUT"):
                    pass
            send.assert_not_called()

    def test_write_checks_before_network(self):
        for fields in (self.fields, dict(self.fields,project="other",writable=True)):
            c = Registry(profile(fields))
            with patch.object(c,"request") as request:
                with self.assertRaises(UserError):
                    c.upload("team/app",digest(b"abc"),b"abc",3)
                with self.assertRaises(UserError):
                    c.publish("team/app","v1",b"abc","",expected="")
                request.assert_not_called()


class RecentRemoteTags(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        settings = patch("dockshelf.connections.settings_path", return_value=Path(tmp.name)/"settings.json")
        offline = patch("dockshelf.remote.local_snapshot", side_effect=UserError("offline"))
        for item in (settings, offline):
            item.start()
            self.addCleanup(item.stop)
        self.service = Service()
        self.client = Registry(dict(profile(dict(name="Test", url="registry.example.org")), id="test"))
        self.service.remote.client = Mock(return_value=self.client)
        self.pushed, self.configs, self.manifests = {}, {}, {}
        self.client.repositories = lambda: list(self.pushed)
        self.client.tags = self.pushed.__getitem__
        self.client.manifest = Mock(side_effect=lambda repo, tag: self.manifests[repo, tag])
        self.client.config = Mock(side_effect=lambda repo, key: self.configs[key])

    def add(self, repo, tag, day, pushed=0):
        self.pushed.setdefault(repo, {})[tag] = pushed
        created = f"2025-01-{day:02d}T00:00:00Z" if day else None
        config = json.dumps(dict(created=created, os="linux", architecture="amd64", rootfs={})).encode()
        self.configs[digest(config)] = config
        doc = dict(config=dict(digest=digest(config), size=len(config)), layers=[])
        self.manifests[repo, tag] = doc, json.dumps(doc).encode(), ""

    def browse(self, query="", more=False):
        return self.service.handle("remoteMore" if more else "remoteList", dict(id="test", query=query))

    @patch("dockshelf.remote.BATCH", 3)
    def test_push_times_limit_manifest_requests_per_path(self):
        for repo in ("one/api", "two/api"):
            for day, tag in enumerate(("v99", "dev", "stable", "release", "v1"), 1):
                self.add(repo, tag, day, pushed=100-day)
        first = self.browse()
        self.assertTrue(first["more"])
        self.assertEqual(first["tagLimit"], 3)
        self.assertEqual(self.client.manifest.call_count, 3)
        second = self.browse(more=True)
        self.assertFalse(second["more"])
        expected = {(repo, tag) for repo in self.pushed for tag in ("v99", "dev", "stable")}
        self.assertEqual({(row["repo"], row["tag"]) for row in second["images"]}, expected)
        self.assertCountEqual([c.args for c in self.client.manifest.call_args_list], expected)

    @patch("dockshelf.remote.BATCH", 2)
    def test_creation_time_spans_batches_and_refresh_checks_moved_tags(self):
        for day, tag in enumerate(("latest", "v99", "stable", "release", "v1")):
            self.add("team/api", tag, day)
        first = self.browse()
        self.assertFalse(first["more"])
        self.assertEqual([row["tag"] for row in first["images"]], ["v1", "release", "stable"])
        self.assertEqual(self.client.config.call_count, 5)
        self.add("team/api", "v99", 10)
        self.assertEqual([row["tag"] for row in self.browse()["images"]], ["v99", "v1", "release"])
        self.assertEqual(self.client.config.call_count, 6)

    @patch("dockshelf.remote.BATCH", 3)
    def test_history_search_pages_and_reset(self):
        for day in range(1, 6):
            self.add("team/api", f"tag-{day}", day, pushed=day)
        self.add("team/worker", "other", 1)
        self.client.tags = Mock(side_effect=self.pushed.__getitem__)
        first = self.browse("TEAM/API:")
        self.client.tags.assert_called_once_with("team/api")
        self.assertEqual(first["tagLimit"], 0)
        self.assertTrue(first["more"])
        self.assertEqual(len(self.browse("TEAM/API:", more=True)["images"]), 5)
        self.client.manifest.reset_mock()
        historical, = self.browse(":tag-1")["images"]
        self.client.manifest.assert_called_once_with("team/api", "tag-1")
        self.assertEqual(historical["tag"], "tag-1")
        default = self.browse()
        self.assertEqual(len(default["images"]), 3)
        self.assertTrue(default["more"])
        with self.assertRaises(UserError):
            self.service.remote.selection([historical["key"]])



class Transfers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/"image.tar"

    def test_preview_does_not_extract(self):
        sample(self.path)
        entry, = archive_images(self.path)
        self.assertEqual(entry["platform"],"linux/arm64")
        self.assertEqual(list(self.path.parent.iterdir()),[self.path])

    def test_layer_checksum(self):
        with self.assertRaises(UserError):
            unpack_layer(io.BytesIO(b"different"),io.BytesIO(),digest(b"original"))

    def test_malformed_manifest_and_links(self):
        with tarfile.open(self.path,"w") as tar:
            entry = tarfile.TarInfo("manifest.json")
            entry.type = tarfile.SYMTYPE
            entry.linkname = "/dev/null"
            tar.addfile(entry)
        with self.assertRaises(UserError):
            archive_images(self.path)
        with tarfile.open(self.path,"w") as tar:
            add_bytes(tar,"manifest.json",b"{}")
        with self.assertRaises(UserError):
            archive_images(self.path)

    def test_registered_files_and_plan_are_one_shot(self):
        svc = Service()
        sample(self.path)
        svc.request("chooseArchives",{},None,lambda *args,**kwargs:[self.path])
        entries = svc.handle("transferStart",{"kind":"import"})
        self.assertEqual(entries[0]["repo"],"demo/quality-job")
        with self.assertRaises(UserError):
            svc.handle("transferStart",{"kind":"import"})
        with self.assertRaises(UserError):
            svc.handle("transferRun",{})

    def test_compare_config_instead_of_tag(self):
        image = Image(digest(b"manifest"),"demo/app","latest","demo/app:latest",0,0,False)
        other = Image(digest(b"config"),"demo/app","latest","demo/app:latest",0,0,False)
        variants = {"linux/amd64":dict(key=image.id,config=other.id)}
        local = {image.ref:other}
        self.assertEqual(compare(image,variants,None,{}),"无法对比")
        self.assertEqual(compare(image,variants,{},{}),"未拉取")
        self.assertEqual(compare(image,variants,local,{}),"已同步")
        variants["linux/amd64"]["config"] = digest(b"changed")
        self.assertEqual(compare(image,variants,local,{}),"内容不同")
        self.assertEqual(compare(image,variants,local,{other.id:["linux/arm64"]}),"架构不同")
