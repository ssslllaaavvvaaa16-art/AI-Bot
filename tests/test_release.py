from copy import deepcopy
from datetime import date, timedelta
from email import policy
from email.parser import BytesParser
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from urllib.parse import urlencode
import zipfile

from wellmonitor_bot.collector import normalize_update
from wellmonitor_bot.delivery import Delivery
from wellmonitor_bot.journal import connect
from wellmonitor_bot.management import handler_for, status
from wellmonitor_bot.release import App, DEFAULT, due_day, schedule, singleton, window
from wellmonitor_bot.synthetic import MockMAX, MockSMTP, created, demo, sample, serve


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        scratch = Path("output-test")
        scratch.mkdir(exist_ok=True)
        root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=scratch)))
        self.app = App(root)
        self.addCleanup(self.app.close)
        self.day = date(2026, 12, 3)
        self.start, self.end = window(self.day, self.app.config)

    def test_full_path_and_unchanged_text(self):
        result = demo(self.app)
        self.assertEqual((result["first_batch"], result["duplicate_revisions"], result["total"], result["sent"]),
                         (5, 0, 6, 1))
        self.assertEqual(result["history"][0]["state"], "SENT")
        archive = Path(result["report"])
        self.assertEqual(len(list(archive.glob("*.txt"))), 5)
        self.assertIn("Вторая строка  \n".encode(), (archive / "Фаза 1.txt").read_bytes())
        manifest = json.loads((archive / "manifest.json").read_bytes())
        self.assertEqual(manifest["total"], 6)
        self.assertEqual(sum(row["count"] for row in manifest["sources"]), 6)
        email = BytesParser(policy=policy.default).parsebytes((archive / "report.eml").read_bytes())
        self.assertEqual({part.get_filename() for part in email.iter_attachments()},
                         {f"Фаза {number}.txt" for number in range(1, 6)})
        self.assertIn("Полнота истории MAX не подтверждена", email.get_body().get_content())
        ui = App(Path(result["web_data"]))
        self.addCleanup(ui.close)
        self.assertEqual(status(ui)["history"][0]["state"], "SENT")

    def test_archive_formats_and_end_exclusion(self):
        self.app.config = self.app.save({"formats": ["zip", "csv", "json"]})
        messages = [sample(-101, "before", self.end - 1, 'Текст, "кавычки"\nновая строка'),
                    sample(-101, "excluded", self.end, "Вне окна")]
        self.app.journal.append([normalize_update(created(row), {-101}) for row in messages])
        self.assertEqual(self.app.report(self.day), "EML_READY")
        directory = self.app.root / "reports" / "DRY_RUN" / str(self.day)
        with zipfile.ZipFile(directory / "archive.zip") as bundle:
            self.assertIsNone(bundle.testzip())
            self.assertEqual(json.loads(bundle.read("manifest.json"))["total"], 1)
            self.assertEqual(json.loads(bundle.read("Фаза 1.json"))[0]["text"], messages[0]["body"]["text"])
            self.assertIn('"Текст, ""кавычки""', bundle.read("Фаза 1.csv").decode())
            self.assertNotIn("Вне окна", bundle.read("Фаза 1.txt").decode())
            self.assertEqual(bundle.read("Фаза 2.txt"), b"")

    def test_interrupted_transaction_keeps_acknowledged_data(self):
        record = normalize_update(created(sample(-101, "acknowledged", self.start)), {-101})
        self.app.journal.append([record], bot_id=42, marker=10)
        worker = (
            "import os,sqlite3,sys; db=sqlite3.connect(sys.argv[1]); db.execute('BEGIN IMMEDIATE'); "
            "db.execute('DELETE FROM max_message'); db.execute('UPDATE max_cursor SET marker=99'); os._exit(73)"
        )
        attempt = subprocess.run([sys.executable, "-c", worker, str(self.app.journal.path)], timeout=10)
        self.assertEqual(attempt.returncode, 73)
        recovered = App(self.app.root)
        self.addCleanup(recovered.close)
        self.assertEqual(recovered.journal.cursor(42), 10)
        messages, _ = recovered.journal.snapshot({-101}, self.start, self.end)
        self.assertEqual([row["mid"] for row in messages[-101]], ["acknowledged"])

    def test_unavailable_and_malformed_history_have_explicit_coverage(self):
        mock = MockMAX({-101: "Разрешённый"})
        bad = sample(-101, "bad", self.start)
        bad["body"] = None
        mock.messages.append(bad)
        port = self.enterContext(serve(mock.server()))
        self.app.config = self.app.save({"mock_max": f"http://127.0.0.1:{port}"})
        self.app.reconcile(self.start, self.end)
        messages, checks = self.app.journal.snapshot(self.app.sources, self.start, self.end)
        self.assertEqual(checks[-101][0]["status"], "MAX_MISSING_BODY")
        self.assertEqual(checks[-102][0]["status"], "MAX_HTTP_403")
        self.assertFalse(any(messages.values()))

    def test_cursor_rollback_dedup_edit_delete_and_backup(self):
        message = sample(-101, "id", self.start, "before")
        accepted = normalize_update(created(message), {-101})
        broken = {"bad": "event"}
        with self.assertRaises(KeyError):
            self.app.journal.append([accepted, broken], bot_id=10, marker=10)
        self.assertIsNone(self.app.journal.cursor(10))
        self.assertFalse(self.app.journal.snapshot({-101}, self.start, self.end)[0][-101])
        self.assertEqual(self.app.journal.append([accepted], bot_id=10, marker=10), 1)
        self.assertEqual(self.app.journal.append([accepted], bot_id=10, previous=10, marker=11), 0)
        edited = deepcopy(message)
        edited["body"]["text"] = "after"
        update = dict(created(edited), update_type="message_edited", timestamp=self.start + 1)
        self.app.journal.append([normalize_update(update, {-101})])
        self.assertEqual(self.app.journal.snapshot({-101}, self.start, self.end)[0][-101][0]["text"], "after")
        remove = {"update_type": "message_removed", "timestamp": self.start + 2, "message_id": "id", "chat_id": -101}
        self.app.journal.append([normalize_update(remove, {-101})])
        self.assertFalse(self.app.journal.snapshot({-101}, self.start, self.end)[0][-101])
        target = self.app.root / "backup.sqlite"
        self.app.journal.backup(target)
        with connect(target) as db:
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(db.execute("SELECT text,deleted FROM max_message").fetchone()[:], ("after", 1))

    def test_history_boundaries_and_same_millisecond(self):
        mock = MockMAX(self.app.sources)
        mock.messages = [sample(-101, f"m{n}", self.start + t) for n, t in enumerate((-1, 0, 2, 2, 2, 4))]
        port = self.enterContext(serve(mock.server()))
        self.app.config = self.app.save({"mock_max": f"http://127.0.0.1:{port}"})
        self.app.connect_max()
        state = self.app.collector.reconcile(-101, self.start, self.start + 4, count=2)
        self.assertEqual(state, "SATURATED_TIMESTAMP")
        rows, _ = self.app.journal.snapshot({-101}, self.start, self.start + 4)
        self.assertEqual({row["mid"] for row in rows[-101]}, {"m1", "m2", "m3"})

    def test_smtp_uncertain_prevents_automatic_duplicate(self):
        mock = MockSMTP()
        mock.disconnect_after_data = True
        port = self.enterContext(serve(mock.server()))
        self.app.config = self.app.save({"mail_mode": "MOCK", "smtp_port": port})
        self.assertEqual(self.app.report(self.day, send=True), "UNKNOWN")
        self.assertEqual(self.app.report(self.day, send=True), "UNKNOWN")
        self.assertEqual(len(mock.messages), 1)

    def test_smtp_retryable_before_data_and_crash_claim(self):
        mock = MockSMTP()
        mock.rcpt_status = 450
        port = self.enterContext(serve(mock.server()))
        self.app.config = self.app.save({"mail_mode": "MOCK", "smtp_port": port})
        self.assertEqual(self.app.report(self.day, send=True), "RETRYABLE")
        self.assertEqual(self.app.report(self.day, send=True), "WAIT_RETRY")
        self.assertEqual(mock.messages, [])
        mock.rcpt_status = 250
        with connect(self.app.journal.path) as db, db:
            db.execute("UPDATE releases SET updated=0")
        self.assertEqual(self.app.report(self.day, send=True), "SENT")
        self.assertEqual(len(mock.messages), 1)
        delivery = Delivery(self.app.journal)
        self.assertEqual(delivery.prepare("other-job", "MOCK"), "READY")
        self.assertEqual(delivery.prepare("other-job", "MOCK"), "SENDING")

    def test_webhook_and_browser_boundaries(self):
        mock = MockMAX(self.app.sources)
        max_port = self.enterContext(serve(mock.server()))
        self.app.config = self.app.save({"mock_max": f"http://127.0.0.1:{max_port}", "mode": "webhook"})
        self.app.connect_max()
        server = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
        port = server.server_address[1]
        server.RequestHandlerClass = handler_for(self.app, port)
        self.enterContext(serve(server))
        request = HTTPConnection("127.0.0.1", port, timeout=5)
        self.addCleanup(request.close)
        request.request("GET", "/", headers={"Host": "other.invalid"})
        response = request.getresponse()
        self.assertEqual(response.status, 403)
        response.read()
        request.request("POST", "/pause", "csrf=invalid", {"Content-Type": "application/x-www-form-urlencoded"})
        response = request.getresponse()
        self.assertEqual(response.status, 403)
        response.read()
        message = json.dumps(created(sample(-101, "webhook", self.start)))
        for secret, expected in (("bad", 403), (self.app.webhook_secret(), 200), (self.app.webhook_secret(), 200)):
            request.request("POST", "/max/webhook", message,
                            {"Content-Type": "application/json", "X-Max-Bot-Api-Secret": secret})
            response = request.getresponse()
            self.assertEqual(response.status, expected)
            response.read()
        request.request("GET", "/")
        self.assertIn("История", request.getresponse().read().decode())
        config = {**self.app.config, "csrf": self.app.csrf, "send_at": "08:10"}
        config["sources"] = "\n".join(f"{key}={value}" for key, value in config["sources"].items())
        for key in ("recipients", "formats"):
            config[key] = ",".join(config[key])
        request.request("POST", "/settings", urlencode(config),
                        {"Content-Type": "application/x-www-form-urlencoded", "Origin": f"http://127.0.0.1:{port}"})
        response = request.getresponse()
        self.assertEqual(response.status, 200)
        response.read()
        self.assertEqual(self.app.load()["send_at"], "08:10")
        rows, _ = self.app.journal.snapshot({-101}, self.start, self.end)
        self.assertEqual(len(rows[-101]), 1)

    def test_schedule_and_single_instance(self):
        self.assertEqual(self.end - self.start, 86400000)
        when = schedule(self.day, DEFAULT)
        self.assertEqual(due_day(when, DEFAULT), self.day)
        self.assertEqual(due_day(when - timedelta(seconds=1), DEFAULT), self.day - timedelta(days=1))
        self.assertEqual(schedule(self.day, dict(DEFAULT, cutoff="10:00")).date(), self.day + timedelta(days=1))
        mock = MockMAX(self.app.sources)
        port = self.enterContext(serve(mock.server()))
        self.app.config = self.app.save({"mock_max": f"http://127.0.0.1:{port}"})
        self.app.run_due(self.day)
        self.app.run_due(self.day + timedelta(days=2))
        with connect(self.app.journal.path) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM release_log WHERE state='DRY_RUN'").fetchone()[0], 3)
        with singleton(self.app.root), self.assertRaises(RuntimeError), singleton(self.app.root):
            self.fail("Second lock was granted")

    def test_release_cli_dispatch(self):
        base = [sys.executable, "-X", "utf8", "-m", "wellmonitor_bot.release", "--data", str(self.app.root)]
        initialized = subprocess.run([*base, "init"], check=True, capture_output=True, encoding="utf-8", timeout=10)
        self.assertEqual(Path(json.loads(initialized.stdout)), self.app.config_path)
        result = subprocess.run([*base, "report", str(self.day)], check=True, capture_output=True,
                                encoding="utf-8", timeout=10)
        self.assertEqual(json.loads(result.stdout), "EML_READY")
