"""The phone console serves the book over Wi-Fi: read-only, PIN-gated, no face data."""
import json
import os
import socket
import ssl
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import klim.attendance as attendance_module
import klim.lanserver as lanserver_module
from klim import lancert
from klim.attendance import Attendance
from klim.lanserver import LanServer
from klim.memory.store import MemoryStore

PIN = "4821"

# One certificate for the whole module: making an RSA key per test would add half a
# second each for nothing. The tests talk TLS to the console exactly as a phone does.
TLS = lancert.ensure(tempfile.mkdtemp(prefix="klim-lan-tls-"))
# the servers these tests start have to serve the certificate the tests trust
os.environ["KLIM_LAN_CERT_DIR"] = str(TLS.cert.parent)

# The fixtures run on a fixed Monday morning so the punch below falls inside the
# Mon-Fri shift no matter which day the suite runs on. The book and the timesheet
# read the clock through klim.attendance.time; the console reads it through
# klim.lanserver.time (to pick the day's log window). Both are pinned below.
SHIFT_DAY = "2026-03-02"  # a Monday
NOW = time.mktime(time.strptime(SHIFT_DAY + " 10:00:00", "%Y-%m-%d %H:%M:%S"))
MONTH = SHIFT_DAY[:7]


class FrozenClock:
    """Stands in for `time` inside klim.attendance: the clock is pinned, the rest passes through."""

    def __init__(self, at):
        self.at = at

    def time(self):
        return self.at

    def __getattr__(self, name):
        return getattr(time, name)


def add_face(mem, label="", now=NOW):
    pid = mem.db.execute("INSERT INTO persons(label, created, first_seen, last_seen) VALUES(?,?,?,?)",
                         (label, now, now, now)).lastrowid
    mem.db.execute("INSERT INTO exemplars(person_id, emb, yaw, quality, created) VALUES(?,?,?,?,?)",
                   (pid, b"SECRET-DESCRIPTOR-BYTES", 0.0, 1.0, now))
    return pid


class LanServerTest(unittest.TestCase):
    def setUp(self):
        for module in (attendance_module, lanserver_module):
            self.addCleanup(setattr, module, "time", module.time)
            module.time = FrozenClock(NOW)
        self.dir = tempfile.TemporaryDirectory()
        self.mem = MemoryStore(Path(self.dir.name))
        self.att = Attendance(self.mem)
        self.ann = add_face(self.mem, "Ann Lee")
        self.bob = add_face(self.mem, "Bob Ray")
        self.att.enrol(self.ann, "Ann Lee", "EMP-001", "Floor")
        self.att.enrol(self.bob, "Bob Ray", "EMP-002", "Desk")
        self.att.save_settings("08:30", "16:45", 5, [0, 1, 2, 3, 4], 4)
        self.att.set_role(3, "in")
        self.att.set_role(4, "out")
        self.att.observe(3, "in", [(self.ann, 0.94)], NOW - 3 * 3600)
        self.server = LanServer(self.att, host="127.0.0.1", port=0, pin=PIN)
        self.base = self.server.start().rstrip("/")
        self.context = ssl.create_default_context(cafile=str(TLS.cert))
        self.addCleanup(self.stop)
        self.token = self.login()[1]["token"]

    def stop(self):
        self.server.stop()
        try:
            self.mem.db.close()
        finally:
            self.dir.cleanup()

    def post(self, path, payload, method="POST"):
        request = urllib.request.Request(self.base + path, data=json.dumps(payload).encode(),
                                         method=method, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=5, context=self.context) as response:
                return response.status, json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def login(self, pin=PIN):
        """The one place the PIN is sent: exchange it for a token."""
        return self.post("/api/session", {"pin": pin})

    def get(self, path, token="current", method="GET"):
        request = urllib.request.Request(self.base + path, method=method)
        if token == "current":
            token = self.token
        if token is not None:
            request.add_header("X-Klim-Token", token)
        try:
            with urllib.request.urlopen(request, timeout=5, context=self.context) as response:
                return response.status, response.headers.get("Content-Type", ""), response.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Content-Type", ""), e.read()

    def json(self, path, token="current"):
        code, _mime, raw = self.get(path, token)
        return code, json.loads(raw or b"{}")

    def test_health_is_open_and_needs_no_token(self):
        code, payload = self.json("/api/health", token=None)
        self.assertEqual(code, 200)
        self.assertTrue(payload["ok"])

    def test_the_book_needs_a_token(self):
        code, payload = self.json("/api/overview", token=None)
        self.assertEqual(code, 401)
        self.assertEqual(payload["need"], "token")
        code, payload = self.json("/api/overview", token="0000")
        self.assertEqual(code, 401)

    def test_the_pin_cannot_ride_in_the_url(self):
        for path in ("/api/overview?pin=" + PIN, "/api/month?month=2026-03&pin=" + PIN):
            code, _mime, _raw = self.get(path, token=None)
            self.assertEqual(code, 401, path)

    def test_the_pin_header_is_not_a_way_in_any_more(self):
        request = urllib.request.Request(self.base + "/api/overview")
        request.add_header("X-Klim-PIN", PIN)
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(request, timeout=5, context=self.context)
        self.assertEqual(caught.exception.code, 401)

    def test_the_pin_only_works_at_the_session_endpoint(self):
        code, body = self.login()
        self.assertEqual(code, 200)
        self.assertTrue(body["token"])
        self.assertGreaterEqual(body["ttl"], 3600)
        self.assertNotIn("pin", json.dumps(body).lower().replace("\"pin\"", ""))

    def test_a_token_is_tied_to_the_address_it_was_issued_to(self):
        self.assertTrue(self.server.authorised("127.0.0.1", self.token))
        self.assertFalse(self.server.authorised("10.9.8.7", self.token))

    def test_a_token_expires_on_its_own(self):
        with self.server._lock:
            # the server runs on the pinned clock, so expire the token on that one
            self.server._sessions[self.token]["expires"] = lanserver_module.time.time() - 1
        code, payload = self.json("/api/overview")
        self.assertEqual(code, 401)
        self.assertEqual(payload["need"], "token")

    def raw_post(self, headers: dict, body: bytes = b""):
        """Send bytes with a hand-written Content-Length, for malformed requests."""
        import http.client
        port = urllib.parse.urlsplit(self.base).port
        conn = http.client.HTTPSConnection("127.0.0.1", port, context=self.context, timeout=5)
        try:
            conn.putrequest("POST", "/api/session")
            for key, value in headers.items():
                conn.putheader(key, value)
            conn.endheaders()
            if body:
                conn.send(body)
            response = conn.getresponse()
            payload = json.loads(response.read() or b"{}")
            return response.status, payload
        finally:
            conn.close()

    def test_a_negative_content_length_is_refused_before_reading(self):
        code, body = self.raw_post({"Content-Length": "-5"})
        self.assertEqual(code, 413, body)
        self.assertFalse(body.get("ok"))

    def test_an_oversized_content_length_is_refused_before_reading(self):
        code, body = self.raw_post({"Content-Length": "100000"})
        self.assertEqual(code, 413, body)
        self.assertIn("4096", body["error"])
        # the server is still alive and the book still answers
        code, _payload = self.json("/api/overview")
        self.assertEqual(code, 200)

    def test_a_non_numeric_content_length_is_refused(self):
        code, body = self.raw_post({"Content-Length": "lots"})
        self.assertEqual(code, 413, body)

    def test_a_body_at_the_limit_is_still_read_as_json(self):
        body = json.dumps({"pin": PIN}).encode()
        padded = body + b" " * (4096 - len(body))
        code, payload = self.raw_post({"Content-Length": str(len(padded))}, padded)
        self.assertEqual(code, 200, payload)
        self.assertTrue(payload.get("token"))

    def test_a_session_call_without_a_pin_is_a_clean_400(self):
        code, body = self.post("/api/session", {})
        self.assertEqual(code, 400)
        self.assertTrue(body["error"])

    def test_five_wrong_pins_lock_the_address_out(self):
        codes = []
        for i in range(5):
            code, _body = self.login("00%02d" % i)
            codes.append(code)
        self.assertEqual(codes[:4], [401] * 4, "a wrong PIN was not refused: %r" % codes)
        self.assertEqual(codes[4], 429, "the fifth wrong PIN did not trip the lock: %r" % codes)
        code, body = self.login(PIN)
        self.assertEqual(code, 429, "the lockout let the right PIN through")
        self.assertGreater(body["retry"], 0)
        # the lock bars trying the PIN; a shift already signed in keeps working
        code, _payload = self.json("/api/overview")
        self.assertEqual(code, 200)

    def test_overview_matches_the_console(self):
        code, payload = self.json("/api/overview")
        self.assertEqual(code, 200)
        state = self.att.state()
        self.assertEqual(payload["day"], state["day"])
        self.assertEqual(payload["day"], SHIFT_DAY, "the fixtures are not running on the pinned Monday")
        self.assertEqual(payload["counts"]["on_site"], state["on_site"])
        self.assertEqual([p["code"] for p in payload["people"]], ["EMP-001", "EMP-002"])
        ann = next(p for p in payload["people"] if p["code"] == "EMP-001")
        self.assertTrue(ann["on_site"])
        self.assertEqual(ann["status"], "present")
        self.assertTrue(ann["in"])
        self.assertGreater(ann["hours"], 2.9)
        self.assertEqual([e["kind"] for e in payload["log"]], ["in"])
        self.assertEqual(payload["shift"]["start"], "08:30")

    def test_the_phone_payload_carries_no_face_data(self):
        code, _mime, raw = self.get("/api/overview")
        self.assertEqual(code, 200)
        text = raw.decode()
        self.assertNotIn("SECRET-DESCRIPTOR-BYTES", text)
        for blob in ("thumb", "emb", "mesh", "exemplar", "person_id"):
            self.assertNotIn(f'"{blob}"', text)

    def test_month_is_the_timesheet_in_hours(self):
        code, payload = self.json("/api/month?month=" + MONTH)
        self.assertEqual(code, 200)
        self.assertEqual(payload["month"], MONTH)
        self.assertEqual(len(payload["rows"]), 2)
        ann = next(r for r in payload["rows"] if r["code"] == "EMP-001")
        self.assertEqual(ann["present"], 1)
        self.assertIsInstance(ann["hours"], float)
        self.assertIn("hours", payload["totals"])
        self.assertNotIn("worked", payload["totals"])

    def test_a_bad_month_is_a_clean_400(self):
        code, payload = self.json("/api/month?month=soon")
        self.assertEqual(code, 400)
        self.assertTrue(payload["error"])

    def test_the_page_and_its_assets_are_served(self):
        code, mime, raw = self.get("/")
        self.assertEqual(code, 200)
        self.assertIn("text/html", mime)
        self.assertIn("Klim", raw.decode())
        code, mime, _raw = self.get("/app.js")
        self.assertEqual(code, 200)
        self.assertIn("javascript", mime)
        code, mime, _raw = self.get("/manifest.webmanifest")
        self.assertEqual(code, 200)
        self.assertIn("manifest", mime)
        code, mime, _raw = self.get("/fonts/bricolage-grotesque-var.woff2")
        self.assertEqual(code, 200)
        self.assertEqual(mime, "font/woff2")
        code, _mime, _raw = self.get("/icons/icon-192.png")
        self.assertEqual(code, 200)

    def test_nothing_outside_the_mobile_folder_is_reachable(self):
        for path in ("/../attendance.js", "/%2e%2e/attendance.js", "/..%5capp.js", "/api/../app.js"):
            code, _mime, _raw = self.get(path, token=None)
            self.assertIn(code, (400, 404), path)

    def test_writes_are_refused(self):
        code, _mime, _raw = self.get("/api/overview", method="POST")
        self.assertEqual(code, 405)

    def test_the_door_address_is_loopback_when_there_is_no_network(self):
        status = self.server.status()
        self.assertTrue(status["running"])
        self.assertEqual(status["pin"], PIN)
        self.assertIn("127.0.0.1:", status["url"])
        self.assertTrue(self.server.url.endswith("/"))

    def test_the_pin_is_made_once_and_kept(self):
        first = LanServer(self.att, host="127.0.0.1", port=0)
        second = LanServer(self.att, host="127.0.0.1", port=0)
        self.assertRegex(first.pin, r"^\d{4}$")
        self.assertEqual(first.pin, second.pin, "a restart made a new PIN")
        stored = self.mem.db.execute("SELECT value FROM meta WHERE key='lan_pin'").fetchone()[0]
        self.assertIsInstance(stored, bytes, "the PIN sits in the database as clear text")
        self.assertTrue(stored.startswith(b"klim-pin-v1:"))
        self.assertNotIn(first.pin.encode(), stored)

    def test_a_plain_text_pin_is_encrypted_on_the_next_start(self):
        self.mem.db.execute("INSERT OR REPLACE INTO meta(key, value) VALUES('lan_pin', '4821')")
        server = LanServer(self.att, host="127.0.0.1", port=0)
        self.assertEqual(server.pin, "4821")
        stored = self.mem.db.execute("SELECT value FROM meta WHERE key='lan_pin'").fetchone()[0]
        self.assertTrue(bytes(stored).startswith(b"klim-pin-v1:"))

    def test_the_console_speaks_https_only(self):
        self.assertTrue(self.base.startswith("https://"), self.base)
        self.assertTrue(self.server.status()["tls"])
        port = int(self.base.rsplit(":", 1)[1])
        with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
            raw.sendall(b"GET /api/health HTTP/1.1\r\nHost: phone\r\n\r\n")
            raw.settimeout(5)
            try:
                answer = raw.recv(64)
            except OSError:
                answer = b""
        self.assertEqual(answer, b"", "plain HTTP was answered on the TLS port")

    def test_the_certificate_itself_can_be_fetched_to_install(self):
        code, mime, raw = self.get("/klim-lan.pem", token=None)
        self.assertEqual(code, 200)
        self.assertEqual(mime, "application/x-pem-file")
        self.assertTrue(raw.startswith(b"-----BEGIN CERTIFICATE-----"))
        self.assertEqual(raw, self.server.cert.pem, "the console offered a different certificate")

    def test_pages_refuse_framing_and_device_apis(self):
        with urllib.request.urlopen(urllib.request.Request(self.base + "/"), context=self.context) as r:
            self.assertEqual(r.headers["X-Frame-Options"], "DENY")
            self.assertIn("frame-ancestors 'none'", r.headers["Content-Security-Policy"])
            self.assertIn("camera=()", r.headers["Permissions-Policy"])


if __name__ == "__main__":
    unittest.main()
