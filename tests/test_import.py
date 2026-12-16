import io
import json
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from dockshelf.engine import Docker, UserError
from dockshelf.service import Service
from dockshelf.storage import archive_tags


def make_archive(path, *tags):
    with tarfile.open(path, 'w') as archive:
        data = json.dumps([{"RepoTags": list(tags)}]).encode()
        entry = tarfile.TarInfo("manifest.json")
        entry.size = len(data)
        archive.addfile(entry, io.BytesIO(data))
    return path


class ImportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.first = make_archive(self.folder/"镜像 A.tar","demo/app:one","demo/app:two")
        self.second = make_archive(self.folder/"B.tar","demo/app:one")
        self.service = Service()
        self.service.docker = Docker("unix:///tmp/test.sock", "test")
        self.service.images = {"x": Mock(ref="demo/app:two")}
        current = patch.object(Docker, "current", return_value=self.service.docker)
        self.current = current.start()
        self.addCleanup(current.stop)

    def choose(self, files):
        choose = Mock(return_value=files)
        response = self.service.request("chooseArchives",{"folder":str(self.folder)},Mock(),choose)
        choose.assert_called_once_with(str(self.folder),archives=True)
        return response["value"]

    def test_preview_and_load_with_duplicate_tags(self):
        self.assertEqual(self.choose([self.first, self.first, self.second]), 2)
        first, second = self.service.handle("importPreview",{})
        self.assertEqual(first["tags"],["demo/app:one","demo/app:two"])
        self.assertEqual(first["conflicts"],["demo/app:two"])
        self.assertEqual(second["conflicts"],["demo/app:one"])
        progress = []
        with patch("dockshelf.engine.execute",side_effect=[
            "Loaded image: demo/app:one\nLoaded image: demo/app:two", "Loaded image ID: sha256:abc"
        ]) as execute:
            result = self.service.handle("import",{},progress.append)
            self.assertEqual(result[0]["loaded"],first["tags"])
            self.assertEqual(result[1]["loaded"],["sha256:abc"])
            self.assertEqual([x["index"] for x in progress],[1,2])
            self.assertEqual([call.args for call in execute.call_args_list],
                             [("--host","unix:///tmp/test.sock","image","load","--input",str(path))
                              for path in (self.first,self.second)])
            with self.assertRaises(UserError):
                self.service.handle("import",{})
            self.assertEqual(execute.call_count,2)

    @patch.object(Docker,"load")
    def test_cancel_and_unselected_path_cannot_load(self, load):
        self.choose([self.first])
        self.service.handle("importPreview",{})
        self.assertEqual(self.choose(None),0)
        with self.assertRaises(UserError):
            self.service.handle("import",{"path":str(self.first)})
        load.assert_not_called()

    @patch.object(Docker,"load",return_value=["demo/app:one"])
    def test_changed_file_does_not_block_other_files(self, load):
        self.choose([self.first,self.second])
        self.service.handle("importPreview",{})
        self.first.write_bytes(b"changed")
        first,second = self.service.handle("import",{})
        self.assertIn("error",first)
        self.assertEqual(second["loaded"],["demo/app:one"])
        load.assert_called_once_with(self.second)

    @patch.object(Docker,"load",side_effect=[UserError("invalid tar"),["demo/app:one"]])
    def test_bad_archive_and_compressed_archive(self, load):
        self.first.write_bytes(b"invalid")
        self.assertEqual(archive_tags(self.first),[])
        compressed = self.folder / "B.tar.gz"
        compressed.write_bytes(b"opaque data passed to docker")
        self.choose([self.first,compressed])
        preview = self.service.handle("importPreview",{})
        self.assertEqual(preview[1]["tags"],[])
        first,second = self.service.handle("import",{})
        self.assertEqual(first["error"],"invalid tar")
        self.assertIn("loaded",second)
        self.assertEqual(load.call_count,2)

    @patch.object(Docker,"load")
    def test_changed_context_blocks_import(self, load):
        self.choose([self.first])
        self.service.handle("importPreview",{})
        self.current.return_value = Docker("unix:///new.sock","other")
        with self.assertRaises(UserError):
            self.service.handle("import",{})
        load.assert_not_called()
