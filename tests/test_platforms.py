import json
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from dockshelf.engine import Docker, UserError, manifest_platforms, platform_name
from dockshelf.service import Service
from tests.test_dockshelf import ONE, TWO, LOOSE


class PlatformTests(unittest.TestCase):
    def setUp(self):
        self.docker = Docker("unix:///tmp/test.sock", "local")

    def test_format(self):
        self.assertEqual(platform_name("linux", "amd64"), "linux/amd64")
        self.assertEqual(platform_name("linux", "arm", "v7"), "linux/arm/v7")
        self.assertEqual(platform_name("windows", "arm64", ""), "windows/arm64")
        self.assertEqual(platform_name("linux", "arm64", "v8.1"), "linux/arm64/v8.1")

    def test_unknown_or_invalid(self):
        for os_name, arch in [(None,"amd64"), ("linux",""), ("unknown","unknown"),
                              ("linux","unknown"), ("linux","<bad>"), ("linux", {})]:
            self.assertEqual(platform_name(os_name, arch), "")

    def test_manifests_include_only_available_images(self):
        def entry(arch, kind="image", available=True):
            return {"Kind":kind, "Available":available,
                    "ImageData":{"Platform":{"os":"linux","architecture":arch}}}

        result = manifest_platforms([
            {"Id":ONE.id, "Manifests":[entry("arm64"), entry("amd64"), entry("arm64"),
                                       entry("riscv64", available=False), entry("unknown"),
                                       entry("arm", kind="attestation"), None]},
            {"Id":TWO.id, "Manifests":[entry("amd64", available=False)]},
            {"Id":LOOSE.id}
        ])
        self.assertEqual(result, {ONE.id: ["linux/amd64","linux/arm64"]})

    @patch("dockshelf.engine.local_manifests")
    @patch("dockshelf.engine.execute")
    def test_deduplicate_and_combine(self, cli, manifests):
        manifests.return_value = {ONE.id: ["linux/amd64","linux/arm64"]}
        cli.return_value = "\n".join([
            json.dumps([LOOSE.id,"linux","arm","v7"]),
            "invalid", "null", json.dumps(["other","linux","amd64",None]),
            json.dumps([TWO.id,"windows","amd64",None])
        ])
        result = self.docker.platforms([ONE, TWO, LOOSE, replace(TWO, tag="other")])
        self.assertEqual(result, {ONE.id:["linux/amd64","linux/arm64"],
                                  TWO.id:["windows/amd64"], LOOSE.id:["linux/arm/v7"]})
        self.assertEqual(cli.call_count, 1)
        self.assertEqual(cli.call_args.args[6:], (TWO.id,LOOSE.id))

    @patch("dockshelf.engine.local_manifests", side_effect=OSError())
    @patch("dockshelf.engine.execute", side_effect=UserError("inspect failed"))
    def test_metadata_failure_preserves_list(self, cli, manifests):
        with patch.object(Docker, "current", return_value=self.docker), \
             patch.object(Docker, "images", return_value={ONE.key: ONE}):
            row, = Service().handle("list", {})["images"]
        self.assertEqual(row["platforms"], [])
        self.assertEqual(row["ref"], ONE.ref)
        self.assertEqual(cli.call_count, 1)

    @patch("dockshelf.engine.local_manifests")
    @patch("dockshelf.engine.execute")
    def test_empty_and_complete(self, cli, manifests):
        self.assertEqual(self.docker.platforms([]), {})
        manifests.assert_not_called()
        manifests.return_value = {ONE.id: ["linux/arm64"]}
        self.assertEqual(self.docker.platforms([ONE]), manifests.return_value)
        cli.assert_not_called()

    @patch("dockshelf.engine.local_manifests",return_value={})
    @patch("dockshelf.engine.execute", return_value="")
    def test_named_pipe_uses_cli_in_batches(self, cli, manifests):
        docker = Docker("npipe:////./pipe/docker_engine", "test")
        images = [SimpleNamespace(id=f"sha256:{i:064x}") for i in range(130)]
        self.assertEqual(docker.platforms(images), {})
        self.assertEqual([len(call.args[6:]) for call in cli.call_args_list], [64,64,2])
