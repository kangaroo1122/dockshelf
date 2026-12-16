"""Exercise the installed Docker CLI against an ephemeral Unix socket with fake data."""
import json
import os
import socketserver
import tempfile
import threading
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote, urlsplit

from dockshelf.engine import Docker
from dockshelf.service import Service
from tests.test_import import make_archive

calls = []
images = []
for index, tag in enumerate(["example/a:one", "example/a:two", "example/a:current", ""]):
    images.append(dict(Id="sha256:" + str(index+1)*64, RepoTags=[tag] if tag else [],
                       RepoDigests=[], Size=123400, Created=1730000000+index, Containers=0))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, value=None, code=200):
        payload = json.dumps(value).encode() if value is not None else b""
        self.send_response(code)
        self.send_header("API-Version", "1.52")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        if payload:
            self.wfile.write(payload)

    def do_HEAD(self):
        self.send()

    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        if not path.endswith("/images/json"):
            key = path.split("/images/")[-1].removesuffix("/json")
            if key == "sha256:"+"2"*64:
                return self.send({"Id":key, "Os":"linux", "Architecture":"arm", "Variant":"v7"})
            if key == "sha256:"+"4"*64:
                return self.send({"Id":key, "Os":"linux", "Architecture":"amd64"})
            return self.send({"message":"not found"},404)
        if "manifests=true" in self.path:
            manifests = [
                {"Kind":kind, "Available":local, "ImageData":{"Platform":{"os":"linux", "architecture":arch}}}
                for kind,local,arch in [("image",True,"arm64"), ("image",True,"amd64"),
                                        ("image",False,"riscv64"), ("attestation",True,"arm"),
                                        ("image",True,"amd64")]
            ]
            return self.send([dict(img, Manifests=manifests if img["Id"].endswith("1") else [])
                              for img in images])
        self.send([img for img in images if not img["RepoTags"]] if "dangling" in self.path else images)

    def do_DELETE(self):
        ref = unquote(urlsplit(self.path).path.split("/images/")[-1])
        calls.append(("DELETE",ref))
        image = next(img for img in images if ref in img["RepoTags"])
        images.remove(image)
        self.send([{"Untagged":ref},{"Deleted":image["Id"]}])

    def do_POST(self):
        if urlsplit(self.path).path.endswith("/images/load"):
            if self.headers.get("Transfer-Encoding") == "chunked":
                body = bytearray()
                while True:
                    length = int(self.rfile.readline().strip(),16)
                    body.extend(self.rfile.read(length))
                    self.rfile.read(2)
                    if not length:
                        break
            else:
                body = self.rfile.read(int(self.headers["Content-Length"]))
            assert body == archive.read_bytes()
            calls.append(("LOAD", "example/restored:1"))
            images.append(dict(Id="sha256:"+"a"*64, RepoTags=["example/restored:1"],
                               RepoDigests=[], Size=100, Created=1730000005, Containers=0))
            return self.send({"stream":"Loaded image: example/restored:1\n"})
        assert urlsplit(self.path).path.endswith("/images/prune")
        calls.append(("PRUNE",unquote(self.path)))
        image = next(img for img in images if not img["RepoTags"])
        images.remove(image)
        self.send({"ImagesDeleted":[{"Deleted":image["Id"]}],"SpaceReclaimed":image["Size"]})


with tempfile.TemporaryDirectory() as folder:
    socket = str(Path(folder) / "fake-docker.sock")
    address = "unix://" + socket
    with socketserver.UnixStreamServer(socket, Handler) as server:
        thread = threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            with patch.dict(os.environ, DOCKER_HOST=address, DOCKER_CONTEXT="", DOCKER_CONFIG=folder):
                service = Service()
                assert Docker.current().host == address
                rows = service.handle("list", {})["images"]
                assert len(rows) == 4 and sum(i["dangling"] for i in rows) == 1
                assert {i["tag"]:i["platforms"] for i in rows} == {
                    "one":["linux/amd64","linux/arm64"], "two":["linux/arm/v7"],
                    "current":[], "":["linux/amd64"]
                }, rows
                keys = [i["key"] for i in rows if i.get("newerTag") == "current"]
                assert len(keys) == 2, rows
                result = service.handle("remove",{"keys":keys})
                assert len(result)==2 and not any("error" in r for r in result), result
                assert len(service.handle("list", {})["images"]) == 2
                space = service.handle("prune",{})
                remaining = service.handle("list", {})["images"]
                assert [row["ref"] for row in remaining] == ["example/a:current"]
                assert len(calls)==3 and calls[-1][0]=="PRUNE"
                archive = make_archive(Path(folder) / "测试 导入.tar", "example/restored:1")
                service.request("chooseArchives", {}, None, lambda *a, **kw: [archive])
                preview = service.handle("importPreview", {})
                assert preview[0]["tags"] == ["example/restored:1"]
                result = service.handle("import", {})
                assert result[0]["loaded"] == ["example/restored:1"], result
                rows = service.handle("list", {})["images"]
                assert {row["ref"] for row in rows} == {"example/restored:1","example/a:current"}
                print("Isolated Docker CLI test passed", calls, space)
        finally:
            server.shutdown()
            thread.join()
