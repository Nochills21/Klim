"""The cloud copy carries the book, never the biometrics, and never breaks the console."""
import json
import os
import sqlite3
import tempfile
import threading
import time
import unittest
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from klim.attendance import Attendance
from klim.cloud import CloudBackup, Writer
from klim.memory.store import MemoryStore

MARKER = "SECRET-DESCRIPTOR-BYTES"
HEADERS = ("KLIM_CLOUDFLARE_TOKEN", "CLOUDFLARE_API_TOKEN", "KLIM_CLOUDFLARE_ACCOUNT", "CLOUDFLARE_ACCOUNT_ID")


def add_face(mem, label=""):
    now = time.time()
    pid = mem.db.execute("INSERT INTO persons(label, created, first_seen, last_seen) VALUES(?,?,?,?)",
                         (label, now, now, now)).lastrowid
    mem.db.execute("INSERT INTO exemplars(person_id, emb, yaw, quality, created) VALUES(?,?,?,?,?)",
                   (pid, MARKER.encode(), 0.0, 1.0, now))
    mem.db.execute("UPDATE persons SET thumb=?, thumb_q=1.0, mesh=?, mesh_q=1.0 WHERE id=?",
                   (MARKER.encode(), MARKER.encode(), pid))
    return pid


class FakeD1:
    """A tiny stand-in for the Cloudflare API that runs the SQL in real SQLite."""

    def __init__(self, token="test-token", account="acct"):
        self.token = token
        self.account = account
        self.databases = {}
        self.names = []
        self.calls = []
        self.executed = []
        self.fail = 0
        self.message = "Authentication error"
        self.lock = threading.Lock()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}/client/v4"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def rows(self, sql, name="klim-test"):
        with self.lock:
            uid = next(k for k, db in self.databases.items() if db["name"] == name)
            return self.databases[uid]["db"].execute(sql).fetchall()

    def _handler(self):
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def _reply(self, code, payload):
                data = json.dumps(payload).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _run(self, method):
                fake.calls.append((method, self.path))
                if fake.fail:
                    self._reply(fake.fail, {"success": False,
                                            "errors": [{"code": 10000, "message": fake.message}]})
                    return
                if self.headers.get("Authorization") != f"Bearer {fake.token}":
                    self._reply(403, {"success": False,
                                      "errors": [{"code": 9109, "message": "Invalid access token"}]})
                    return
                split = urllib.parse.urlsplit(self.path)
                prefix = f"/client/v4/accounts/{fake.account}/d1/database"
                if not split.path.startswith(prefix):
                    self._reply(404, {"success": False, "errors": [{"code": 7000, "message": "No route"}]})
                    return
                rest = split.path[len(prefix):].strip("/")
                if not rest:
                    if method == "GET":
                        wanted = (urllib.parse.parse_qs(split.query).get("name") or [""])[0]
                        found = [{"uuid": db["uuid"], "name": db["name"]}
                                 for db in fake.databases.values() if not wanted or db["name"] == wanted]
                        self._reply(200, {"success": True, "result": found, "errors": []})
                        return
                    body = self._body()
                    name = str(body.get("name") or "")
                    uid = uuid.uuid4().hex
                    fake.names.append(name)
                    fake.databases[uid] = {"uuid": uid, "name": name,
                                           "db": sqlite3.connect(":memory:", check_same_thread=False)}
                    self._reply(200, {"success": True, "result": {"uuid": uid, "name": name}, "errors": []})
                    return
                uid, _, action = rest.partition("/")
                if action != "query" or uid not in fake.databases:
                    self._reply(404, {"success": False, "errors": [{"code": 7400, "message": "No database"}]})
                    return
                body = self._body()
                statements = body.get("batch") or [body]
                results = []
                conn = fake.databases[uid]["db"]
                with fake.lock:
                    for statement in statements:
                        fake.executed.append(statement["sql"])
                        cursor = conn.execute(statement["sql"], statement.get("params") or [])
                        columns = [c[0] for c in cursor.description] if cursor.description else []
                        results.append({"success": True, "results": [dict(zip(columns, row))
                                                                     for row in cursor.fetchall()]})
                    conn.commit()
                self._reply(200, {"success": True, "result": results, "errors": []})

            def _body(self):
                length = int(self.headers.get("Content-Length") or 0)
                return json.loads(self.rfile.read(length) or b"{}") if length else {}

            def do_GET(self):
                self._run("GET")

            def do_POST(self):
                self._run("POST")

        return Handler


class FlakyWriter:
    """Wraps the real client and drops the link when told to."""

    def __init__(self, writer):
        self.writer = writer
        self.fail = False

    def ping(self):
        self.writer.ping()

    def replace_snapshot(self, doc):
        self.writer.replace_snapshot(doc)

    def upsert_events(self, docs):
        if self.fail:
            raise OSError("connection dropped")
        return self.writer.upsert_events(docs)

    def close(self):
        self.writer.close()


class CloudBackupTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.mem = MemoryStore(Path(self.dir.name))
        self.att = Attendance(self.mem)
        self.pid = add_face(self.mem, "Ann Lee")
        self.att.enrol(self.pid, "Ann Lee", "EMP-001", "Floor")
        self.server = FakeD1()
        self.addCleanup(self.server.close)
        self.writer = self.new_writer()
        self.cloud = CloudBackup(self.mem, writer=self.writer)

    def tearDown(self):
        try:
            self.mem.db.close()
        finally:
            self.dir.cleanup()

    def new_writer(self, **kwargs):
        return Writer(self.server.token, self.server.account, "klim-test", timeout_ms=3000,
                      base=self.server.url, **kwargs)

    def punch(self, kind="in", when=None):
        self.att.set_role(3, "in" if kind == "in" else "out")
        return self.att.observe(3, kind, [(self.pid, 0.93)], time.time() if when is None else when)

    def test_snapshot_carries_the_book_and_never_the_biometrics(self):
        self.punch("in")
        self.att.save_settings("08:30", "16:45", 5, [0, 1, 2, 3], 2)
        self.att.set_holiday("2026-12-25", "Christmas")
        self.att.set_day(self.pid, "2026-11-24", "09:10", "17:40", "forgot to tap out", "leave")

        snap = self.cloud.snapshot()

        self.assertEqual([p["code"] for p in snap["people"]], ["EMP-001"])
        self.assertEqual(snap["people"][0]["name"], "Ann Lee")
        self.assertEqual(snap["people"][0]["department"], "Floor")
        self.assertEqual(snap["people"][0]["views"], 1)
        self.assertEqual(snap["settings"]["start"], 8 * 60 + 30)
        self.assertEqual(snap["settings"]["end"], 16 * 60 + 45)
        self.assertEqual(snap["roles"], {"3": "in"})
        self.assertEqual(snap["holidays"], {"2026-12-25": "Christmas"})
        self.assertEqual(snap["corrections"][0]["code"], "EMP-001")
        self.assertEqual(snap["corrections"][0]["leave"], "leave")
        self.assertEqual(snap["counts"]["events"], 1)
        self.assertEqual(snap["schema"], 1)

        text = json.dumps(snap, default=str)
        self.assertNotIn(MARKER, text)
        for blob in ("emb", "thumb", "mesh", "exemplars"):
            self.assertNotIn(f'"{blob}"', text)

    def test_punches_are_uploaded_once_and_only_once(self):
        self.punch("in")
        first = self.cloud.sync(now=1000.0)
        self.assertTrue(first["ok"], first.get("error"))
        self.assertEqual(first["pushed"], 1)
        rows = self.server.rows("SELECT id, kind, code, person, auto, at FROM events")
        self.assertEqual(len(rows), 1)
        key, kind, code, person, auto, at = rows[0]
        self.assertTrue(key.startswith(self.cloud.device() + ":"))
        self.assertEqual((kind, code, person, auto), ("in", "EMP-001", self.pid, 0))
        self.assertTrue(at.startswith("20"))
        self.assertGreater(len(self.server.rows("SELECT device FROM snapshots")), 0)
        self.assertNotIn(MARKER, json.dumps(self.server.rows("SELECT doc FROM snapshots")))

        again = self.cloud.sync(now=1001.0)
        self.assertTrue(again["ok"], again.get("error"))
        self.assertEqual(again["pushed"], 0)
        self.assertEqual(len(self.server.rows("SELECT id FROM events")), 1, "an unchanged book was uploaded twice")
        self.assertEqual(len(self.server.rows("SELECT device FROM snapshots")), 1, "the snapshot was appended")

        self.punch("out")
        third = self.cloud.sync(now=1002.0)
        self.assertEqual(third["pushed"], 1)
        kinds = [r[0] for r in self.server.rows("SELECT kind FROM events ORDER BY event")]
        self.assertEqual(kinds, ["in", "out"])
        self.assertEqual(self.cloud.pending(), 0)

    def test_the_database_is_created_by_name_once_and_then_found(self):
        self.assertTrue(self.cloud.sync(now=1.0)["ok"])
        self.assertEqual(self.server.names, ["klim-test"])
        restarted = CloudBackup(self.mem, writer=self.new_writer())
        self.assertTrue(restarted.sync(now=2.0)["ok"], restarted.status()["last_error"])
        self.assertEqual(self.server.names, ["klim-test"], "a second database was created")
        self.assertEqual(len(self.server.databases), 1)

    def test_the_tables_are_created_once_per_client(self):
        self.punch("in")
        self.cloud.sync(now=1.0)
        self.cloud.sync(now=2.0)
        creates = [sql for sql in self.server.executed if sql.lstrip().upper().startswith("CREATE TABLE")]
        self.assertEqual(len(creates), 2, "the schema was re-sent on a later sync")
        indexes = [sql for sql in self.server.executed if sql.lstrip().upper().startswith("CREATE INDEX")]
        self.assertEqual(len(indexes), 1)

    def test_a_bad_token_is_reported_not_raised(self):
        self.server.token = "some-other-token"
        result = self.cloud.sync()
        self.assertFalse(result["ok"])
        self.assertIn("D1 Edit", result["error"])
        self.assertIn("D1 Edit", self.cloud.status()["last_error"])
        self.assertEqual(len(self.att.employees()), 1)

    def test_a_dropped_link_resends_the_same_punches(self):
        self.punch("in")
        flaky = FlakyWriter(self.writer)
        cloud = CloudBackup(self.mem, writer=flaky)
        flaky.fail = True
        failed = cloud.sync(now=1.0)
        self.assertFalse(failed["ok"])
        self.assertIn("connection dropped", failed["error"])
        self.assertEqual(cloud.pending(), 1)

        flaky.fail = False
        retried = cloud.sync(now=2.0)
        self.assertTrue(retried["ok"], retried.get("error"))
        self.assertEqual(retried["pushed"], 1)
        self.assertEqual(len(self.server.rows("SELECT id FROM events")), 1)

    def test_an_unreachable_endpoint_never_breaks_the_app(self):
        cloud = CloudBackup(self.mem, writer=Writer("token", "acct", "klim-test", 500,
                                                    "http://127.0.0.1:1/client/v4"))
        result = cloud.sync()
        self.assertFalse(result["ok"])
        self.assertIn("Cloudflare", result["error"])
        self.assertTrue(cloud.status()["last_error"])
        self.assertEqual(len(self.att.employees()), 1)
        self.punch("in")
        self.assertEqual([e["kind"] for e in self.att.events()], ["in"])

    def test_the_installation_keeps_one_device_identity(self):
        other = CloudBackup(self.mem, writer=self.new_writer())
        self.assertEqual(self.cloud.device(), other.device())
        self.assertEqual(len(self.cloud.device()), 12)
        row = self.mem.db.execute("SELECT value FROM meta WHERE key='device_id'").fetchone()
        self.assertEqual(row[0], self.cloud.device())

    def test_without_a_token_nothing_is_sent(self):
        with mock.patch.dict(os.environ, {name: "" for name in HEADERS}):
            cloud = CloudBackup(self.mem)
        self.assertFalse(cloud.configured)
        result = cloud.sync()
        self.assertFalse(result["ok"])
        self.assertIn("KLIM_CLOUDFLARE_TOKEN", result["error"])
        self.assertEqual(cloud.status()["pending"], 0)
        self.assertEqual(cloud.status()["label"], "never")
        self.assertEqual(self.server.calls, [])

    def test_status_reports_the_last_backup_and_what_waits(self):
        self.assertEqual(self.cloud.status()["label"], "never")
        now = time.time()
        self.assertTrue(self.cloud.sync(now=now)["ok"])
        self.punch("in")
        status = self.cloud.status()
        self.assertEqual(status["last_ok"], now)
        self.assertEqual(status["people"], 1)
        self.assertEqual(status["pending"], 1)
        self.assertEqual(status["label"], "just now")
        self.assertEqual(status["last_error"], "")


if __name__ == "__main__":
    unittest.main()
