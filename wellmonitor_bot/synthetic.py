"""Synthetic MAX HTTP and SMTP servers for the RC walkthrough."""
from contextlib import contextmanager
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from socketserver import StreamRequestHandler, TCPServer
from threading import Thread
from urllib.parse import parse_qs, urlsplit

from .max_api import MaxError
from .release import App, window
from .management import status

def sample(chat, mid, stamp, text="Синтетическая сводка\nВторая строка  "):
    return {"recipient": {"chat_id": chat, "chat_type": "chat"},
            "sender": {"first_name": "Оператор", "last_name": "Демо"},
            "timestamp": stamp, "body": {"mid": mid, "text": text, "attachments": []}}

def created(message):
    return {"update_type": "message_created", "timestamp": message["timestamp"], "message": message}

@contextmanager
def serve(server):
    with server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            yield server.server_address[1]
        finally:
            server.shutdown()
            thread.join()

class MockMAX:
    def __init__(self, chats):
        self.chats = chats
        self.messages = []
        self.updates = []
        self.calls = []
        self.failures = []
        self.webhooks = []

    def server(self):
        mock = self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                path = urlsplit(self.path)
                query = {key: values[0] for key, values in parse_qs(path.query).items()}
                mock.calls.append((path.path, query, self.headers.get("Authorization")))
                if self.headers.get("Authorization") != "wellmonitor-demo":
                    self.reply(401, {})
                elif mock.failures:
                    self.reply(mock.failures.pop(0), {})
                elif path.path == "/me":
                    self.reply(200, {"user_id": 42, "first_name": "Demo", "is_bot": True})
                elif path.path == "/subscriptions":
                    self.reply(200, {"subscriptions": mock.webhooks})
                elif path.path == "/updates":
                    offset = int(query.get("marker", "0"))
                    events = mock.updates[offset:offset+100]
                    self.reply(200, {"marker": offset + len(events), "updates": events})
                elif path.path == "/messages":
                    chat = int(query["chat_id"])
                    rows = [row for row in mock.messages if row["recipient"]["chat_id"] == chat
                            and int(query.get("after", "-1")) < row["timestamp"] < int(query["before"])]
                    rows.sort(key=lambda row: row["timestamp"], reverse=True)
                    self.reply(200, {"messages": rows[:int(query["count"])]})
                elif path.path.startswith("/chats/"):
                    chat = int(path.path.split("/")[2])
                    if chat not in mock.chats:
                        self.reply(403, {})
                    elif path.path.endswith("/members/me"):
                        self.reply(200, {"user_id": 42, "is_admin": True, "permissions": ["read_all_messages"]})
                    elif path.path.endswith("/members/admins"):
                        self.reply(200, {"members": [{"user_id": 42, "permissions": ["read_all_messages"]}]})
                    else:
                        self.reply(200, {"chat_id": chat, "type": "chat", "title": mock.chats[chat]})
                else:
                    self.reply(404, {})

            def do_POST(self):
                if self.path != "/subscriptions" or self.headers.get("Authorization") != "wellmonitor-demo":
                    self.reply(403, {})
                    return
                data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                mock.webhooks.append({"url": data["url"]})
                self.reply(200, {"success": True})

            def reply(self, code, data):
                wire = json.dumps(data).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(wire)))
                self.end_headers()
                self.wfile.write(wire)

        return ThreadingHTTPServer(("127.0.0.1", 0), Handler)

class MockSMTP:
    def __init__(self):
        self.messages = []
        self.disconnect_after_data = False
        self.rcpt_status = 250

    def server(self):
        mock = self
        class Handler(StreamRequestHandler):
            def handle(self):
                self.connection.settimeout(5)
                self.wfile.write(b"220 loopback SMTP\r\n")
                while line := self.rfile.readline(65537):
                    command = line.split(maxsplit=1)[0].upper() if line.strip() else b""
                    if command == b"DATA":
                        self.wfile.write(b"354 enter message\r\n")
                        parts = []
                        while data := self.rfile.readline(65537):
                            if data == b".\r\n":
                                break
                            parts.append(data[1:] if data.startswith(b"..") else data)
                        else:
                            return
                        mock.messages.append(b"".join(parts))
                        if mock.disconnect_after_data:
                            return
                        self.wfile.write(b"250 accepted\r\n")
                    elif command == b"QUIT":
                        self.wfile.write(b"221 bye\r\n")
                        return
                    elif command == b"RCPT":
                        self.wfile.write(f"{mock.rcpt_status} recipient\r\n".encode())
                    else:
                        self.wfile.write(b"250 ok\r\n")
        return TCPServer(("127.0.0.1", 0), Handler)

def demo(app):
    from tempfile import TemporaryDirectory
    from pathlib import Path
    with TemporaryDirectory(prefix="rc-", dir=app.root) as tmp:
        conf = App(Path(tmp))
        max_mock, smtp = MockMAX(conf.sources), MockSMTP()
        day = date(2026, 12, 3)
        start, end = window(day, conf.config)
        rows = [sample(chat, f"sample-{n}", start + n) for n, chat in enumerate(conf.sources)]
        max_mock.messages.extend(rows)
        max_mock.updates.extend(map(created, rows))
        with serve(max_mock.server()) as max_port, serve(smtp.server()) as smtp_port:
            conf.config = conf.save({"mock_max": f"http://127.0.0.1:{max_port}", "smtp_port": smtp_port,
                                     "mail_mode": "MOCK"})
            conf.connect_max()
            first = conf.collector.poll(0)
            max_mock.updates.extend(map(created, rows))
            duplicates = conf.collector.poll(0)
            max_mock.failures.extend([503] * 3)
            try:
                conf.collector.poll(0)
            except MaxError as exc:
                if exc.status != 503:
                    raise
            else:
                raise RuntimeError("MOCK_OUTAGE_NOT_OBSERVED")
            max_mock.messages.append(sample(next(iter(conf.sources)), "recovered", end - 1))
            restarted = App(conf.root)
            restarted.reconcile(start, end)
            first_result = restarted.report(day, send=True)
            repeat_result = restarted.report(day, send=True)
            state = status(restarted)
            report = restarted.root / "reports" / "MOCK" / str(day)
            destination = app.root / "demo-rc"
            from .release import atomic_write
            destination.mkdir(exist_ok=True)
            ui_root = app.root / "demo-rc-ui"
            ui_reports = ui_root / "reports" / "MOCK" / str(day)
            ui_reports.mkdir(parents=True, exist_ok=True)
            restarted.journal.backup(ui_root / "wellmonitor.sqlite")
            atomic_write(ui_root / "settings.json", json.dumps({"mail_mode": "MOCK"}).encode())
            for artifact in report.iterdir():
                raw = artifact.read_bytes()
                atomic_write(destination / artifact.name, raw)
                atomic_write(ui_reports / artifact.name, raw)
            state.update(first_batch=first, duplicate_revisions=duplicates, sent=len(smtp.messages),
                         smtp_status=first_result, repeat_status=repeat_result, report=str(destination),
                         web_data=str(ui_root))
            return state
