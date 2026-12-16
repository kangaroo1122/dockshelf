"""End-to-end registry tests. Requires docker-registry on PATH or REGISTRY_BIN."""
import io
import json
import os
import socket
import subprocess
import tarfile
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from dockshelf.engine import Docker, Image, UserError
from dockshelf.registry import digest
from dockshelf.service import Service
from dockshelf.transfer import add_bytes, archive_images


def certificate(root, name="registry"):
    cert = root/(name+".crt")
    key = root/(name+".key")
    config = root/(name+".cnf")
    config.write_text("[req]\ndistinguished_name = dn\nx509_extensions = ext\n"
                      "[dn]\nCN = localhost\n[ext]\nsubjectAltName = IP:127.0.0.1\n"
                      "basicConstraints = critical,CA:TRUE\n", encoding="ascii")
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-subj","/CN=localhost",
                    "-config",str(config),"-days","1","-keyout",str(key),"-out",str(cert)],
                   check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    return cert,key


@contextmanager
def registry(root, name, tls=None):
    with socket.socket() as check:
        check.bind(("127.0.0.1",0))
        port = check.getsockname()[1]
    host = f"127.0.0.1:{port}"
    config = root / (name+".yml")
    config.write_text(f"""version: 0.1
log:
  level: error
storage:
  filesystem:
    rootdirectory: {root/name}
http:
  addr: {host}
  secret: temporary-integration-test
""")
    if tls:
        with config.open("a") as file:
            file.write(f"  tls:\n    certificate: {tls[0]}\n    key: {tls[1]}\n")
    proc = subprocess.Popen([os.environ.get("REGISTRY_BIN","docker-registry"),"serve",str(config)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                with socket.create_connection(("127.0.0.1",port),timeout=.1):
                    break
            except OSError:
                time.sleep(.05)
        else:
            raise RuntimeError("Registry did not start")
        yield dict(name=name, url=("https://" if tls else "http://")+host, writable=True, kind="registry", project="demo")
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def sample(path, ref="demo/quality-job:stable", arch="arm64", day="08"):
    layer = io.BytesIO()
    with tarfile.open(fileobj=layer,mode="w") as tar:
        add_bytes(tar,"example.txt",b"DockShelf test content")
    raw = layer.getvalue()
    config = json.dumps(dict(architecture=arch, os="linux", created=f"2026-04-{day}T09:00:00Z",
                             config={},rootfs=dict(type="layers",diff_ids=[digest(raw)]))).encode()
    with tarfile.open(path,"w") as tar:
        add_bytes(tar,"config.json",config)
        add_bytes(tar,"layer.tar",raw)
        add_bytes(tar,"manifest.json",json.dumps([dict(Config="config.json",RepoTags=[ref],Layers=["layer.tar"])]).encode())
    return path


def prepare(service, kind, key, targets, files=None, items=None):
    if files:
        service.request("chooseArchives", {}, None, lambda *args, **kw: files)
    entries = service.handle("transferStart",dict(kind=kind, keys=items))
    assert len(entries) == len(targets)
    return service.handle("transferCheck",dict(id=key,targets=[dict(repo="demo/"+name,tag=tag,
                           platform="linux/arm64",selected=True) for name,tag in targets]))


def run(service, overwrite=None):
    results = service.handle("transferRun", {"overwrite":overwrite or []})
    assert not any(r.get("error") for r in results), results
    return results


def exercise(root, first, second):
    service = Service()
    for cfg in (first,second):
        assert service.handle("testRegistry",cfg)==0
        service.handle("saveRegistry",cfg)
    a,b = service.handle("registries",{})
    client, mirror = service.remote.client(a["id"]), service.remote.client(b["id"])
    files = [sample(root/"app.tar"), sample(root/"old.tar","demo/quality-job:old","amd64","06")]
    targets = [("quality-job","stable"),("quality-job","old")]
    preview = prepare(service,"import",a["id"],targets,files)
    assert not any(e["exists"] for e in preview)
    run(service)
    assert all(e["exists"] for e in prepare(service,"import",a["id"],targets,files))
    assert all(r["skipped"] for r in run(service))
    rows = service.handle("remoteList",{"id":a["id"]})["images"]
    assert len(rows)==2 and next(i for i in rows if i["tag"]=="old")["newerTag"]=="stable"
    stable = next(i for i in rows if i["tag"]=="stable")
    assert stable["platforms"] == ["linux/arm64"] and stable["status"]=="无法对比"
    data = dict(folder=str(root/"exports"),keys=[stable["key"]],platforms=["linux/arm64"])
    data["plan"] = service.handle("remotePreview",data)
    assert service.handle("remoteExport",data) == [{"name":"quality-job.tar"}]
    output = root/"exports"/"quality-job.tar"
    assert archive_images(output)[0]["id"] == archive_images(files[0])[0]["id"]
    prepare(service,"copy",b["id"],[("copy","latest")],items=[stable["key"]])
    run(service)
    assert mirror.current("demo/copy","latest")==stable["id"]
    # A multi-platform manifest list must survive cross-registry copy byte for byte.
    children = []
    for row in rows:
        _,raw,kind = client.manifest("demo/quality-job",row["id"])
        arch = row["platforms"][0].split("/")[1]
        children.append(dict(mediaType=kind,digest=digest(raw),size=len(raw),
                             platform=dict(os="linux",architecture=arch)))
    kind = "application/vnd.docker.distribution.manifest.list.v2+json"
    index = json.dumps(dict(schemaVersion=2,mediaType=kind,manifests=children)).encode()
    client.publish("demo/quality-job","multi",index,kind,"")
    multi, = service.handle("remoteList",{"id":a["id"],"query":":multi"})["images"]
    assert set(multi["platforms"]) == {"linux/amd64","linux/arm64"}
    prepare(service,"copy",b["id"],[("copy","multi")],items=[multi["key"]])
    run(service)
    assert mirror.current("demo/copy","multi")==digest(index)
    data.update(keys=[multi["key"]], platforms=["linux/amd64"])
    data["plan"] = service.handle("remotePreview",data)
    assert service.handle("remoteExport",data) == [{"name":"quality-job.tar"}]
    assert archive_images(output)[0]["platform"] == "linux/amd64"
    service.handle("remoteList",{"id":a["id"]})
    # Simulate only the local Docker boundary. Both registries remain real.
    docker = Docker("unix:///test","fixture")
    loaded = []
    local = Image(archive_images(files[0])[0]["id"],"demo/quality-job","stable",
                  "demo/quality-job:stable",100,10000,False)
    with patch.object(Docker,"current",return_value=docker), patch.object(Docker,"images",return_value={local.key:local}), \
         patch.object(Docker,"load",lambda d,path: loaded.extend(archive_images(path))), \
         patch.object(Docker,"server_platform",return_value="linux/arm64"), \
         patch.object(Docker,"platforms",return_value={local.id:["linux/arm64"]}), \
         patch.object(Docker,"save",lambda d,i,path: sample(path)):
        prepare(service,"pull",None,[("ignored","stable")],items=[stable["key"]])
        run(service)
        assert loaded[0]["ref"]==stable["ref"]
        service.handle("list",{})
        prepare(service,"push",b["id"],[("push","stable")],items=[local.key])
        run(service)
        assert mirror.current("demo/push","stable") == stable["id"]
    # Race a tag change between preview and publish on another service instance.
    conflicts = prepare(service,"import",b["id"],[("copy","latest")],[files[1]])
    other = Service()
    changed = sample(root/"new.tar",day="09")
    prepare(other,"import",b["id"],[("copy","latest")],[changed])
    run(other,[conflicts[0]["ref"]])
    result = service.handle("transferRun",{"overwrite":[conflicts[0]["ref"]]})
    assert "已变化" in result[0]["error"],result
    assert client.current("demo/quality-job","stable")==stable["id"]
    # Standard V2 returns names in lexical order, including aliases and old tags.
    prepare(service, "import", a["id"], [("quality-job", "dev")], [changed])
    run(service)
    latest = service.handle("remoteList", {"id":a["id"]})
    assert {i["tag"] for i in latest["images"]} == {"dev", "multi", "stable"} and not latest["more"]
    history = service.handle("remoteList", {"id":a["id"], "query":"quality-job:"})
    assert {i["tag"] for i in history["images"]} == {"dev", "multi", "stable", "old"}
    print("TAR import, conflict skip/overwrite, browse, compare, export, copy, pull, push and race checks passed.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work, patch("dockshelf.connections.settings_path", return_value=Path(work)/"settings.json"), \
         patch.object(Docker,"current",side_effect=UserError("offline")), \
         registry(Path(work),"one") as a, registry(Path(work),"two") as b:
        exercise(Path(work),a,b)
