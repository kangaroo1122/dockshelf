"""Read a local image and check two real tar exports. Never remove, tag or prune."""
import json
import os
import tarfile
import tempfile
from pathlib import Path

from dockshelf.service import Service
from dockshelf.storage import archive_tags

with tempfile.TemporaryDirectory() as work:
    os.environ["XDG_CONFIG_HOME"] = work
    service = Service()
    item = next(row for row in service.handle("list", {})["images"] if row["tag"])
    folder = Path(work) / '导出 测试'
    folder.mkdir()
    target = folder / (item["repo"].split("/")[-1] + ".tar")
    target.write_text("old", encoding="utf-8")
    for mode in ["overwrite", "number"]:
        service.handle("saveSettings", {"folder": str(folder), "mode": mode})
        data = {"keys": [item["key"]], "folder": str(folder)}
        data["plan"] = service.handle("preview", data)
        assert data["plan"][0]["replace"] == (mode == "overwrite")
        result = service.handle("export", data)
        assert "error" not in result[0], result
        path = folder / result[0]["name"]
        assert item["ref"] in archive_tags(path)
        with tarfile.open(path) as tar:
            manifest = json.load(tar.extractfile("manifest.json"))[0]
            assert item["ref"] in manifest["RepoTags"], manifest
            assert manifest["Layers"]
            for name in [*manifest["Layers"],manifest["Config"]]:
                assert tar.getmember(name).size > 0
            print(mode, path.name, path.stat().st_size, manifest["RepoTags"], len(manifest["Layers"]), "layers")
    assert len(list(folder.glob("*.tar"))) == 2
