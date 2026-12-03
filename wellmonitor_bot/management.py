"""Loopback management console with a separately authenticated MAX webhook path."""
from datetime import datetime, timedelta, timezone
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
from urllib.parse import parse_qs

from .collector import MAX_WEBHOOK_BYTES
from .journal import connect, iso_ms, now_ms
from .release import due_day, schedule

FIELDS = {
    "mock_max": "Адрес Mock MAX (пусто для официального API)", "poll_seconds": "Long Polling, секунд",
    "reconcile_minutes": "Период сверки, минут", "recovery_days": "Глубина восстановления, дней",
    "timezone": "Часовой пояс", "cutoff": "Граница суток", "send_at": "Время отправки",
    "sender": "Отправитель", "recipients": "Получатели через запятую", "subject": "Тема",
    "body": "Дополнительный текст письма", "formats": "Форматы через запятую (txt, zip, json, csv)",
    "smtp_host": "SMTP-сервер", "smtp_port": "Порт SMTP", "smtp_username": "Имя пользователя SMTP",
    "max_attachment_mb": "Лимит письма, МБ",
}
CHOICES = {"mode": ("Сбор событий", ("polling", "webhook")),
           "mail_mode": ("Режим почты", ("DRY_RUN", "MOCK", "LIVE")),
           "smtp_tls": ("TLS", ("mock", "starttls", "implicit"))}

def settings_fields(config, profile="DEMO"):
    sources = escape("\n".join(f"{key}={value}" for key, value in config["sources"].items()))
    fields = [f'<label>Источники (по строке ID=Название)<textarea name="sources">{sources}</textarea></label>']
    for key, label in FIELDS.items():
        value = config[key]
        if isinstance(value, list):
            value = ", ".join(value)
        if key == "body":
            fields.append(f'<label>{label}<textarea name="body">{escape(value)}</textarea></label>')
        else:
            field_type = "number" if type(value) is int else "text"
            fields.append(f'<label>{label}<input type="{field_type}" name="{key}" value="{escape(str(value if value is not None else ""), quote=True)}"></label>')
    for key, (label, choices) in CHOICES.items():
        if key == "mail_mode":
            choices = ("DRY_RUN", "MOCK") if profile == "DEMO" else ("DRY_RUN", "LIVE")
        elif key == "smtp_tls":
            choices = ("mock",) if profile == "DEMO" else ("starttls", "implicit")
        elif key == "mode" and profile == "PRODUCTION":
            choices = ("webhook",)
        options = "".join(f'<option{" selected" if value == config[key] else ""}>{value}</option>' for value in choices)
        fields.append(f'<label>{label}<select name="{key}">{options}</select></label>')
    return '<div class="settings">' + "".join(fields) + "</div>"

def read_settings(fields, current):
    expected = {*FIELDS, *CHOICES, "sources"}
    if set(fields) != expected or any(len(values) != 1 for values in fields.values()):
        raise ValueError("Invalid settings fields")
    data = {key: values[0] for key, values in fields.items()}
    sources = {}
    for line in data["sources"].splitlines():
        key, name = (part.strip() for part in line.split("=", 1))
        if key in sources:
            raise ValueError("Duplicate chat ID")
        sources[key] = name
    data["sources"] = sources
    data["mock_max"] = data["mock_max"].strip() or None
    for key, value in current.items():
        if type(value) is int:
            data[key] = int(data[key])
        elif isinstance(value, list):
            data[key] = [item.strip() for item in data[key].split(",") if item.strip()]
    return data

def status(app):
    with connect(app.journal.path) as db:
        runtime = {row["key"]: json.loads(row["value"]) for row in db.execute("SELECT * FROM runtime")}
        sources = []
        for chat, name in app.sources.items():
            row = db.execute("SELECT count(*),max(published) FROM max_message WHERE chat_id=? AND deleted=0", (chat,)).fetchone()
            sources.append({"chat_id": chat, "name": name, "messages": row[0],
                            "last_message": iso_ms(row[1]) if row[1] is not None else None,
                            "coverage": "UNVERIFIED"})
        history = [dict(row) for row in db.execute("SELECT * FROM release_log ORDER BY id DESC LIMIT 50")]
        artifacts = [{"mode": eml.parent.parent.name, "day": eml.parent.name}
                     for eml in sorted((app.root / "reports").glob("*/*/report.eml"), reverse=True)[:50]]
    now = datetime.now(timezone.utc)
    if "heartbeat" in runtime:
        runtime["heartbeat_age_seconds"] = max(0, (now_ms() - runtime["heartbeat"]) // 1000)
    runtime["worker_active"] = bool(getattr(app, "worker", None) and app.worker.is_alive())
    next_report = schedule(due_day(now, app.config) + timedelta(days=1), app.config)
    return {"runtime": runtime, "sources": sources, "total": sum(source["messages"] for source in sources),
            "mail": app.config["mail_mode"], "next_report": next_report.isoformat(), "history": history,
            "artifacts": artifacts, "pending_config": app.load() != app.config, "profile": app.profile}

def form(token, action, label, fields=""):
    return (f'<form method="post" action="/{action}"><input type="hidden" name="csrf" value="{token}">'
            f'{fields}<button>{label}</button></form>')

def page(app):
    from .setup_wizard import wizard_page
    current = status(app)
    runtime = current["runtime"]
    rows = "".join(
        f"<tr><td>{escape(item['name'])}</td><td>{item['chat_id']}</td><td>{item['messages']}</td>"
        f"<td>{escape(item['last_message'] or '—')}</td><td>Не подтверждена</td></tr>" for item in current["sources"])
    history = "".join(
        f"<tr><td>{escape(row['job'])}</td><td>{escape(row['state'])}</td>"
        f"<td>{iso_ms(row['occurred'])}</td><td>{escape(row['detail'])}</td></tr>" for row in current["history"])
    artifacts = "".join(f"<li>{escape(item['mode'])} · {escape(item['day'])} · report.eml</li>"
                        for item in current["artifacts"])
    saved = settings_fields(app.load(), app.profile)
    t = app.csrf
    pieces = [
        "<!doctype html><html lang='ru'><meta charset='utf-8'><meta name='viewport' content='width=device-width'>"
        "<title>WellMonitor Bot</title><style>body{font:16px system-ui;max-width:62rem;margin:2rem auto;padding:0 1rem}"
        "nav,form{display:flex;gap:.8rem;margin:.5rem 0}textarea{width:100%;min-height:20rem}"
        "table{border-collapse:collapse;width:100%}td,th{padding:.45rem;border-bottom:1px solid #ccc;text-align:left}"
        "section{margin:2rem 0}button,input,textarea,select{font:inherit}"
        ".settings{display:grid;grid-template-columns:repeat(auto-fit,minmax(15rem,1fr));gap:.8rem;flex:1}"
        ".settings label{display:grid;gap:.3rem;align-content:start}.settings textarea{min-height:6rem}</style><h1>WellMonitor Bot</h1>",
        "<nav><a href='#setup'>Мастер подключения</a><a href='#sources'>Источники</a><a href='#mail'>Почта</a><a href='#schedule'>Расписание</a>"
        "<a href='#history'>История</a><a href='#system'>Система</a></nav>",
        f"<p>Сборщик: {escape(str(runtime.get('collector', 'Запускается') if runtime['worker_active'] else 'Остановлен'))} · "
        f"Сообщений: {current['total']} · Почта: {current['mail']}</p>",
        f"<p>Следующий отчёт: {escape(current['next_report'])}</p>",
        f"<p>Последняя отметка сборщика, секунд назад: {runtime.get('heartbeat_age_seconds', '—')}</p>",
        wizard_page(app, form),
        f"<section id='sources'><h2>Источники</h2><table><tr><th>Источник</th><th>ID</th><th>Сообщения</th>"
        f"<th>Последнее сообщение (UTC)</th><th>Полнота</th></tr>{rows}</table>",
        form(t, "check-max", "Проверить MAX"), "</section>",
        "<section id='mail'><h2>Почта</h2>",
        form(t, "check-mail", "Проверить подключение"), "</section>",
        "<section id='schedule'><h2>Расписание</h2>",
        f"<p>{escape(app.config['timezone'])}, граница {app.config['cutoff']}, отправка {app.config['send_at']}</p>",
        form(t, "report", "Сформировать отчёт", '<input aria-label="Дата окончания" name="day" type="date" required>'),
        "</section>",
        f"<section id='history'><h2>История</h2><ul>{artifacts}</ul><table><tr><th>Задание</th>"
        f"<th>Статус</th><th>UTC</th><th>Подробности</th></tr>{history}</table></section>",
        "<section id='system'><h2>Система</h2>",
        form(t, "pause", "Приостановить сбор"), form(t, "resume", "Возобновить сбор"),
        form(t, "backup", "Создать резервную копию"), "<h3>Настройки</h3>",
        "<p>Для применения настроек перезапустите приложение. Токены и пароли задаются отдельно.</p>",
        form(t, "settings", "Сохранить", saved),
        "</section></html>",
    ]
    return "".join(pieces)

def handler_for(app, port):
    host = f"127.0.0.1:{port}"

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(8)
            super().setup()

        def log_message(self, *_):
            pass

        def respond(self, code, body="", content="text/plain"):
            output = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", content + "; charset=utf-8")
            self.send_header("Content-Length", str(len(output)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'")
            self.end_headers()
            self.wfile.write(output)

        def read_body(self, limit):
            if self.headers.get("Transfer-Encoding"):
                raise ValueError("Unsupported transfer encoding")
            count = int(self.headers.get("Content-Length", "-1"))
            if not 0 <= count <= limit:
                raise ValueError("Invalid content length")
            raw = self.rfile.read(count)
            if len(raw) != count:
                raise ValueError("Incomplete body")
            return raw

        def local(self):
            return self.headers.get_all("Host") == [host]

        def do_GET(self):
            if not self.local():
                self.respond(403)
            elif self.path == "/":
                self.respond(200, page(app), "text/html")
            elif self.path == "/status":
                self.respond(200, json.dumps(status(app), ensure_ascii=False), "application/json")
            elif self.path == "/setup-preview.eml":
                try:
                    wire = (app.root / "setup-preview.eml").read_bytes()
                except FileNotFoundError:
                    self.respond(404)
                    return
                self.respond(200, wire, "application/octet-stream")
            else:
                self.respond(404)

        def do_POST(self):
            if self.path == "/max/webhook":
                if self.headers.get_content_type() != "application/json":
                    self.respond(415)
                    return
                if app.config["mode"] != "webhook":
                    self.respond(404)
                    return
                if app.paused.is_set():
                    self.respond(503)
                    return
                try:
                    raw = self.read_body(MAX_WEBHOOK_BYTES)
                    collector = app.collector
                    if collector is None:
                        self.respond(503)
                        return
                    code = collector.webhook(self.headers.get("X-Max-Bot-Api-Secret", ""), app.webhook_secret(), raw)
                except ValueError:
                    code = 400
                except Exception:
                    app.log.error("WEBHOOK_STORE_FAILED")
                    code = 503
                self.respond(code)
                return
            if (not self.local() or self.headers.get("Origin") not in (None, "http://" + host)
                    or self.headers.get_content_type() != "application/x-www-form-urlencoded"):
                self.respond(403)
                return
            try:
                fields = parse_qs(self.read_body(65536).decode(), max_num_fields=32, strict_parsing=True,
                                  keep_blank_values=True)
                supplied = fields.pop("csrf", [""])[0]
                if not supplied.isascii() or not hmac.compare_digest(supplied, app.csrf):
                    self.respond(403)
                    return
                result = self.action(fields)
            except (ValueError, KeyError, OSError, RuntimeError) as exc:
                code = getattr(exc, "code", type(exc).__name__)
                app.log.warning("WEB_ACTION %s", code)
                if self.path.startswith("/setup/"):
                    detail = getattr(exc, "code", "Ошибка локальной настройки или подключения")
                    self.respond(400, f'<p>{escape(detail)}</p><a href="/#setup">Вернуться к мастеру</a>', "text/html")
                    return
                self.respond(400, "Операция завершилась ошибкой. Код " + code)
                return
            if self.path.startswith("/setup/"):
                self.respond(200, f'<p>{escape(result)}</p><a href="/#setup">Вернуться к мастеру</a>', "text/html")
                return
            self.respond(200, json.dumps(result, ensure_ascii=False), "application/json")

        def action(self, fields):
            from datetime import date
            if self.path.startswith("/setup/"):
                from .setup_wizard import action
                return action(app, self.path.removeprefix("/setup/"), fields)
            if self.path == "/check-max":
                return app.check_max()
            if self.path == "/check-mail":
                provider = app.provider()
                if provider:
                    provider.check()
                return "SMTP_OK" if provider else "DRY_RUN"
            if self.path == "/settings":
                app.save(read_settings(fields, app.load()))
                return "Настройки сохранены. Перезапустите приложение."
            if self.path == "/report":
                return app.report(date.fromisoformat(fields["day"][0]))
            if self.path == "/pause":
                app.paused.set()
                return "Сбор приостановлен"
            if self.path == "/resume":
                app.paused.clear()
                return "Сбор включён"
            if self.path == "/backup":
                app.journal.backup(app.root / "backup.sqlite")
                return "Копия SQLite создана"
            raise ValueError("Unknown action")

    return Handler

def serve(app, port, *, collect=False):
    import threading
    from .release import atomic_write

    if not 1 <= port <= 65535:
        raise ValueError("Некорректный порт")
    control = app.root / "server.control"
    stop_file = app.root / "stop.request"

    class LocalServer(ThreadingHTTPServer):
        def service_actions(self):
            try:
                requested = stop_file.read_bytes()
            except FileNotFoundError:
                return
            stop_file.unlink(missing_ok=True)
            if hmac.compare_digest(requested, app.csrf.encode()):
                app.stop.set()
                threading.Thread(target=self.shutdown, daemon=True).start()

    with LocalServer(("127.0.0.1", port), handler_for(app, port)) as http:
        atomic_write(control, app.csrf.encode())
        print(f"http://127.0.0.1:{port}", flush=True)
        if collect:
            def work():
                try:
                    app.run()
                finally:
                    http.shutdown()
            app.worker = threading.Thread(target=work, daemon=True)
            app.worker.start()
        try:
            http.serve_forever()
            if collect and not app.stop.is_set():
                raise RuntimeError("COLLECTOR_STOPPED")
        finally:
            app.stop.set()
            control.unlink(missing_ok=True)
            if collect:
                app.worker.join(10)
