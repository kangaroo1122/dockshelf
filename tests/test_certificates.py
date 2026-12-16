import json
import os
import shutil
import ssl
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from dockshelf.certificates import MAX_BYTES, select_certificate, tls_context
from dockshelf.connections import Connections, profile
from dockshelf.engine import UserError
from dockshelf.registry import Registry
from dockshelf.service import Service
from tests.registry_live import certificate


class Modes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch("dockshelf.connections.settings_path",return_value=Path(tmp.name)/"settings.json")
        env.start()
        self.addCleanup(env.stop)
        self.fields = dict(name="local", url="https://registry.example.net")

    def test_old_profile_uses_system_default(self):
        c = Connections()
        cfg, password = c.draft(self.fields)
        del cfg["tls"]
        c.update(cfg["id"],cfg,password)
        saved = Connections().get(cfg["id"])
        self.assertEqual(saved["tls"],"system")
        ctx = tls_context(saved)
        self.assertTrue(ctx.check_hostname)
        self.assertEqual(ctx.verify_mode,ssl.CERT_REQUIRED)

    def test_invalid_modes(self):
        for fields in [dict(tls="other"), dict(tls="custom"), dict(tls="insecure"),
                       dict(url="http://localhost:5000",tls="custom")]:
            with self.assertRaises(UserError):
                Connections().draft({**self.fields,**fields})

    def test_skip_is_scoped(self):
        cfg,pw = Connections().draft(dict(self.fields,tls="insecure",acceptRisk=True))
        client = Registry(cfg,pw)
        self.assertFalse(client.tls.check_hostname)
        self.assertEqual(client.tls.verify_mode,ssl.CERT_NONE)
        self.assertEqual(client.external_tls.verify_mode,ssl.CERT_REQUIRED)
        self.assertTrue(client.external_tls.check_hostname)
        with patch("http.client.HTTPSConnection") as connect:
            for address,context in [(cfg["url"],client.tls),("https://cdn.example.net",client.external_tls)]:
                with client._send(address+"/v2/","GET",{}):
                    pass
                self.assertIs(connect.call_args.kwargs["context"],context)
        self.assertEqual(Registry(profile(self.fields)).tls.verify_mode,ssl.CERT_REQUIRED)

    def test_private_keys_invalid_files_and_size(self):
        path = self.root/"file.pem"
        for contents in (b"",b"not a certificate",b"-----BEGIN PRIVATE KEY-----",
                         b"x"*(MAX_BYTES+1),b"-----BEGIN CERTIFICATE-----\n?\n-----END CERTIFICATE-----"):
            path.write_bytes(contents)
            with self.assertRaises(UserError):
                select_certificate(path)

    def test_only_native_file_selection_is_accepted(self):
        service = Service()
        choose = Mock(return_value=None)
        reply = service.request("chooseCertificate",{"file":"untrusted-path"},None,choose)
        choose.assert_called_once_with(None,certificate=True)
        self.assertIsNone(reply["value"])
        with self.assertRaises(UserError):
            service.handle("saveRegistry",dict(self.fields,tls="custom",caToken="fake",caPem="fake"))

    @unittest.skipUnless(shutil.which("openssl"), "OpenSSL required for certificate generation")
    def test_pem_der_bundle_and_restart(self):
        cert,_ = certificate(self.root)
        other,_ = certificate(self.root,"other")
        der = self.root/"leaf.der"
        der.write_bytes(ssl.PEM_cert_to_DER_cert(cert.read_text()))
        self.assertEqual(select_certificate(der)["caFingerprint"], select_certificate(cert)["caFingerprint"])
        bundle = self.root/"bundle.pem"
        bundle.write_bytes(cert.read_bytes()+other.read_bytes())
        service = Service()
        result = service.request("chooseCertificate",{},None,Mock(return_value=str(bundle)))["value"]
        self.assertEqual(result["caCount"],2)
        self.assertNotIn("caPem",result)
        cfg, = service.handle("saveRegistry",dict(self.fields,tls="custom",caToken=result["caToken"]))
        self.assertNotIn("caPem",cfg)
        bundle.unlink()
        other.unlink()
        cert.unlink()
        restarted = Service()
        self.assertEqual(restarted.handle("registries",{}),[cfg])
        client = restarted.remote.client(cfg["id"])
        self.assertTrue(client.tls.check_hostname)
        self.assertEqual(client.tls.cert_store_stats()["x509"],2)
        restarted.handle("saveRegistry", dict(cfg,name="renamed"))
        restarted.handle("saveRegistry", dict(cfg,tls="system"))
        self.assertNotIn("caPem",json.loads(restarted.remote.connections.path.read_text())[0])
