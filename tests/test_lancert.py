"""The certificate the phone console serves: made here, its key sealed, trusted by its file alone."""
import json
import shutil
import socket
import ssl
import tempfile
import threading
import time
import unittest
from pathlib import Path

from klim import lancert


def handshake(identity) -> str:
    """A real TLS handshake, with the context the console itself builds."""
    server = lancert.context(identity)
    listener = socket.socket()
    try:
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        failure = []

        def serve():
            try:
                conn, _ = listener.accept()
                with server.wrap_socket(conn, server_side=True) as tls:
                    tls.recv(1)
            except ssl.SSLError as e:       # a bad certificate shows up here
                failure.append(e)
            except OSError:
                pass                        # the client hung up first: not the certificate's fault

        worker = threading.Thread(target=serve, daemon=True)
        worker.start()
        client = ssl.create_default_context(cafile=str(identity.cert))
        with client.wrap_socket(socket.create_connection(listener.getsockname(), timeout=10),
                                server_hostname="127.0.0.1") as tls:
            tls.send(b"x")
            version = tls.version()
        worker.join(10)
        assert not failure, failure
        return version
    finally:
        listener.close()


class CertTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="klim-cert-test-"))
        self.addCleanup(shutil.rmtree, self.dir, True)

    def test_a_client_that_trusts_only_this_file_accepts_it(self):
        self.assertIn(handshake(lancert.ensure(self.dir)), ("TLSv1.2", "TLSv1.3"))

    def test_it_covers_the_names_a_phone_types(self):
        identity = lancert.ensure(self.dir)
        decoded = ssl._ssl._test_decode_cert(str(identity.cert))
        names = decoded["subjectAltName"]
        self.assertIn(("DNS", "localhost"), names)
        self.assertIn(("IP Address", "127.0.0.1"), names)
        der = ssl.PEM_cert_to_DER_cert(identity.pem.decode())
        self.assertIn(lancert._oid("2.5.29.19"), der, "no basicConstraints: a phone will not take it as an authority")
        self.assertGreater(identity.not_after, time.time() + 3000 * 86400)

    def test_the_cached_certificate_is_reused(self):
        first = lancert.ensure(self.dir)
        second = lancert.ensure(self.dir)
        self.assertEqual(first.pem, second.pem)
        self.assertEqual(first.pem, (self.dir / lancert.CERT_NAME).read_bytes())

    def test_a_new_address_makes_a_new_certificate(self):
        first = lancert.ensure(self.dir)
        second = lancert.ensure(self.dir, ips=["10.11.12.13"])
        self.assertNotEqual(first.pem, second.pem)
        self.assertIn("10.11.12.13", second.ips)
        self.assertIn(("IP Address", "10.11.12.13"),
                      ssl._ssl._test_decode_cert(str(second.cert))["subjectAltName"])

    def test_a_certificate_near_expiry_is_remade(self):
        first = lancert.ensure(self.dir)
        meta = json.loads((self.dir / lancert.META_NAME).read_text("utf-8"))
        meta["not_after"] = time.time() + 3600          # lapses tomorrow
        (self.dir / lancert.META_NAME).write_text(json.dumps(meta), "utf-8")
        second = lancert.ensure(self.dir)
        self.assertNotEqual(first.pem, second.pem)
        self.assertGreater(second.not_after, time.time() + 3000 * 86400)

    def test_a_sealed_key_that_cannot_be_opened_gets_a_new_certificate(self):
        identity = lancert.ensure(self.dir)
        identity.sealed.write_bytes(b"not a sealed key")
        fresh = lancert.ensure(self.dir)
        self.assertNotEqual(fresh.pem, identity.pem)
        self.assertIn(handshake(fresh), ("TLSv1.2", "TLSv1.3"))

    def test_bad_addresses_never_reach_the_certificate(self):
        identity = lancert.ensure(self.dir, ips=["not an ip", "", "10.0.0.1"])
        self.assertIn("10.0.0.1", identity.ips)
        self.assertNotIn("not an ip", identity.ips)


class SealedKeyTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="klim-cert-sealed-"))
        self.addCleanup(shutil.rmtree, self.dir, True)

    def names(self):
        return sorted(p.name for p in self.dir.iterdir())

    def test_the_key_on_disk_is_sealed_not_a_plain_pem(self):
        identity = lancert.ensure(self.dir)
        raw = identity.sealed.read_bytes()
        self.assertTrue(raw.startswith(lancert.KEY_TAG), "the key is not tagged as a DPAPI blob")
        self.assertNotIn(b"PRIVATE KEY", raw, "a private key is readable in the clear")
        self.assertNotIn(lancert.KEY_NAME, self.names(), "an old plain key file was left behind")

    def test_serving_leaves_no_plain_key_behind(self):
        identity = lancert.ensure(self.dir)
        lancert.context(identity)                       # what the server does on start
        self.assertEqual(sorted({lancert.CERT_NAME, lancert.SEALED_NAME, lancert.META_NAME}),
                         self.names(), "the unsealed copy outlived the context")

    def test_a_restart_keeps_the_certificate_and_still_serves(self):
        first = lancert.ensure(self.dir)
        second = lancert.ensure(self.dir)               # a restart: same folder, new process view
        self.assertEqual(first.pem, second.pem, "the phone would have to accept a new certificate")
        self.assertEqual(first.sealed.read_bytes(), second.sealed.read_bytes())
        self.assertIn(handshake(second), ("TLSv1.2", "TLSv1.3"))

    def test_a_plain_key_from_an_older_build_is_sealed_in_place(self):
        identity = lancert.ensure(self.dir)
        plain = lancert._unseal(identity.sealed)
        (self.dir / lancert.KEY_NAME).write_bytes(plain)   # the old layout
        identity.sealed.unlink()                           # ... with no sealed copy yet
        migrated = lancert.ensure(self.dir)
        self.assertEqual(identity.pem, migrated.pem, "the upgrade replaced the certificate")
        self.assertNotIn(lancert.KEY_NAME, self.names(), "the plain key file survived the upgrade")
        self.assertTrue(migrated.sealed.read_bytes().startswith(lancert.KEY_TAG))
        self.assertIn(handshake(migrated), ("TLSv1.2", "TLSv1.3"))


if __name__ == "__main__":
    unittest.main()
