import io
import json
import os
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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

    def test_host_validation(self):
        for url in ["https://abc@invalid", "http://example.org", "file:///tmp/example",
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
