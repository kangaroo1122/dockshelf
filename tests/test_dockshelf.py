import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from dockshelf.engine import Docker, Image, UserError, created_at, older_tags, size_bytes
from dockshelf.service import Service
from dockshelf.storage import export_plan, read_settings, save_archive, write_settings


def row(num=1, repo="seres-two/quality-statistics-job", tag="2.0.12"):
    return {"Repository": repo, "Tag": tag, "ID": "sha256:" + str(num)*64, "Size": "1.23GB",
            "CreatedAt": "2026-04-07 10:27:00 +0800 CST"}


ONE = Image.parse(row(), False)
TWO = Image.parse(row(2, "registry:5000/other/quality-statistics-job", "latest"), False)
LOOSE = Image.parse(row(3, "<none>", "<none>"), True)


class SettingsAndArchives(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.folder = Path(work.name)
        config = patch("dockshelf.storage.settings_path", return_value=self.folder / "settings.json")
        config.start()
        self.addCleanup(config.stop)

    def test_default_and_persistence(self):
        self.assertEqual(read_settings(), {"folder": str(Path.home()), "mode": "overwrite"})
        target = str(self.folder / "有 空格")
        write_settings(target, "number")
        self.assertEqual(read_settings(), {"folder": target, "mode": "number"})
        self.assertFalse(Path(target).exists())
        with self.assertRaises(UserError):
            write_settings("relative/path", "number")
        with self.assertRaises(UserError):
            write_settings(target, "invalid")

    def test_export_names(self):
        plan = export_plan([ONE,TWO,LOOSE], self.folder, "overwrite")
        self.assertEqual([item["name"] for item in plan],
                         ["quality-statistics-job.tar","quality-statistics-job (1).tar","333333333333.tar"])
        self.assertFalse(any(item["replace"] for item in plan))

    def test_number_and_overwrite(self):
        for name in ("quality-statistics-job.tar", "quality-statistics-job (1).tar"):
            (self.folder/name).write_text("old")
        numbered = export_plan([ONE,TWO], self.folder, "number")
        self.assertEqual([item["name"] for item in numbered],
                         ["quality-statistics-job (2).tar","quality-statistics-job (3).tar"])
        replace = export_plan([ONE,TWO], self.folder, "overwrite")
        self.assertTrue(replace[0]["replace"])
        self.assertEqual(replace[1]["name"],"quality-statistics-job (2).tar")

    def test_bad_destination_and_symlinks(self):
        target = self.folder / "secret"
        target.write_bytes(b"keep")
        try:
            (self.folder / "quality-statistics-job.tar").symlink_to(target)
        except OSError as exc:
            if getattr(exc, "winerror", None) == 1314:
                self.skipTest("Windows runner lacks symlink privilege")
            raise
        entry = export_plan([ONE], self.folder, "overwrite")[0]
        self.assertFalse(entry["replace"])
        self.assertTrue(entry["numbered"])
        with self.assertRaises(UserError):
            export_plan([ONE], target, "number")
        with self.assertRaises(UserError):
            export_plan([Image.parse(row(1,"../../.."),False)], self.folder, "number")

    def test_failed_export_does_not_modify_original(self):
        path = self.folder/"old.tar"
        path.write_bytes(b"old")
        docker = Mock()
        def fail(image, dest):
            dest.write_bytes(b"unfinished")
            raise UserError("disk full")
        docker.save.side_effect = fail
        with self.assertRaises(UserError):
            save_archive(docker, ONE, path, True)
        self.assertEqual(path.read_bytes(), b"old")
        self.assertEqual(list(self.folder.iterdir()), [path])

    def test_race_no_overwrite(self):
        path = self.folder/"new.tar"
        docker = Mock()
        def save(image, dest):
            dest.write_bytes(b"archive")
            path.write_bytes(b"created while saving")
        docker.save.side_effect = save
        with self.assertRaises(FileExistsError):
            save_archive(docker, ONE, path, False)
        self.assertEqual(path.read_bytes(), b"created while saving")

    def test_successful_replacement(self):
        path = self.folder/"old.tar"
        path.write_bytes(b"old")
        docker = Mock()
        docker.save.side_effect = lambda i,p: p.write_bytes(b"new")
        save_archive(docker, ONE, path, True)
        self.assertEqual(path.read_bytes(),b"new")
        self.assertEqual(list(self.folder.iterdir()), [path])


class Engine(unittest.TestCase):
    def setUp(self):
        self.docker = Docker("unix:///tmp/test.sock", "test")
        self.service = Service()
        self.service.docker = self.docker
        self.service.images = {i.key:i for i in (ONE,TWO,LOOSE)}
        current = patch.object(Docker, "current", return_value=self.docker)
        self.current = current.start()
        self.addCleanup(current.stop)

    def test_fields(self):
        self.assertEqual(ONE.ref,"seres-two/quality-statistics-job:2.0.12")
        self.assertEqual(TWO.ref,"registry:5000/other/quality-statistics-job:latest")
        self.assertEqual(LOOSE.ref, LOOSE.id)
        self.assertEqual(size_bytes("1.23GB"),1230000000)
        self.assertEqual(size_bytes("456kB"),456000)
        self.assertEqual(size_bytes("4B"),4)
        self.assertEqual(created_at(row()["CreatedAt"]), created_at("2026-04-07 02:27:00 +0000 UTC"))
        self.assertEqual(len(ONE.public()["created"]),19)
        digest = "sha256:"+"a"*64
        untagged = Image.parse(dict(row(tag="<none>"), Digest=digest),False)
        self.assertEqual(untagged.ref, untagged.repo+"@"+digest)

    @patch("dockshelf.engine.execute")
    def test_list_includes_and_deduplicates_dangling(self, cli):
        unused = json.dumps(row(3, "<none>", "<none>"))
        cli.side_effect = [json.dumps(row())+"\n"+unused,unused]
        images = self.docker.images()
        self.assertEqual(images,{ONE.key:ONE, LOOSE.key:LOOSE})
        self.assertIn("dangling=true",cli.call_args.args)

    @patch("dockshelf.engine.execute")
    def test_delete_continues_after_conflict(self, cli):
        cli.side_effect = [UserError("in use"), ""]
        with patch.object(Docker, "images",return_value=self.service.images):
            results = self.service.handle("remove", {"keys":[ONE.key,TWO.key]})
        self.assertIn("error",results[0])
        self.assertNotIn("error",results[1])
        self.assertEqual([x.args for x in cli.call_args_list],
                         [("--host",self.docker.host,"image","rm",i.ref) for i in (ONE,TWO)])

    @patch("dockshelf.engine.execute")
    def test_prune_does_not_pass_all_flag(self, cli):
        cli.return_value = "Deleted Images:\ndeleted: abc\nTotal reclaimed space: 32.5MB"
        with patch.object(Docker,"images",return_value=self.service.images):
            result = self.service.handle("prune", {})
        self.assertEqual(result,"32.5MB")
        self.assertEqual(cli.call_args.args,("--host",self.docker.host,"image","prune","-f"))

    @patch("dockshelf.engine.execute")
    def test_stale_or_unknown_images_are_rejected(self, cli):
        changed = Image.parse(row(4), False)
        with patch.object(Docker,"images",return_value={changed.key:changed}):
            for key in (ONE.key, "-f"):
                with self.assertRaises(UserError):
                    self.service.handle("remove", {"keys":[key]})
            with self.assertRaises(UserError):
                self.service.handle("prune", {})
        cli.assert_not_called()

    def test_rejects_new_context(self):
        self.current.return_value = Docker("unix:///other.sock","other")
        with self.assertRaises(UserError):
            self.service.handle("remove",{"keys":[ONE.key]})

    def test_batch_requires_matching_export_plan(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(Docker,"images",return_value=self.service.images):
            data = {"keys":[ONE.key],"folder":folder, "plan":[{"name":"../../danger","replace":True}]}
            with self.assertRaises(UserError):
                self.service.handle("export",data)



class OlderTags(unittest.TestCase):
    def tag(self, index, tag, seconds=0, repo=ONE.repo):
        return replace(Image.parse(row(index, repo, tag), False), timestamp=ONE.timestamp + seconds)

    def test_build_time_wins_over_version_tag_and_latest(self):
        items = [self.tag(2, "latest"), self.tag(3, "9.0", 1), self.tag(4, "dev", 2)]
        self.assertEqual(older_tags(items), {item.key: items[-1] for item in items[:-1]})
        self.assertEqual(older_tags(items), older_tags(reversed(items)))

    def test_aliases_and_tied_latest_times(self):
        newest = [self.tag(1, "latest"), self.tag(1, "stable"), self.tag(2, "main")]
        self.assertEqual(older_tags(newest), {})
        older = [self.tag(3, "prev", -1), self.tag(3, "1.2", -1)]
        self.assertEqual(set(older_tags(older+newest)), {i.key for i in older})

    def test_excludes_unknown_dangling_and_separate_repositories(self):
        items = [ONE, replace(TWO, timestamp=ONE.timestamp+4), LOOSE,
                 self.tag(4, "dev", 2, "other/quality-statistics-job"),
                 replace(self.tag(5, "unknown"), timestamp=0),
                 replace(self.tag(6, "none", 10), dangling=True),
                 replace(self.tag(7, "digest", 10), tag="")]
        self.assertEqual(older_tags(items), {})
        for missing in ("", None, "N/A", "1970-01-01 00:00:00 +0000 UTC"):
            self.assertEqual(created_at(missing), 0)

    def test_offset_and_seconds_are_preserved(self):
        self.assertGreater(ONE.timestamp, 0)
        same = Image.parse(dict(row(2, tag='same'),CreatedAt="2026-04-07 02:27:00 +0000 UTC"),False)
        early = Image.parse(dict(row(3, tag='early'),CreatedAt="2026-04-07 10:26:59 +0800 CST"),False)
        self.assertEqual(ONE.timestamp, same.timestamp)
        self.assertEqual(ONE.timestamp - early.timestamp, 1)
        self.assertEqual(set(older_tags([ONE,same,early])), {early.key})

    @patch.object(Docker, "remove")
    @patch.object(Docker, "images")
    @patch.object(Docker, "current", return_value=Docker("unix:///tmp/test.sock","test"))
    def test_list_and_delete_recheck(self, current, images, remove):
        service = Service()
        latest = self.tag(3,"release",1)
        images.return_value = {item.key:item for item in [ONE,latest]}
        with patch.object(Docker, "platforms", return_value={}):
            old,new = service.handle("list",{})["images"]
        self.assertEqual(old["newerTag"],latest.tag)
        self.assertEqual(old["newerCreated"],latest.created)
        self.assertNotIn("newerTag",new)
        images.return_value = {ONE.key: ONE}
        with self.assertRaisesRegex(UserError, "版本对比"):
            service.handle("remove", {"keys":[ONE.key]})
        remove.assert_not_called()

class LocalOnly(unittest.TestCase):
    def test_remote_blocked(self):
        with patch.dict(os.environ, DOCKER_HOST="tcp://localhost:2000",DOCKER_CONTEXT=""):
            with self.assertRaises(UserError):
                Docker.current()


if __name__ == "__main__":
    unittest.main()
