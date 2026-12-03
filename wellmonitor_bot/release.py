"""Configuration and commands for the Release 1.0 collector."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
import hashlib
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import secrets
import sqlite3
from tempfile import NamedTemporaryFile
import threading
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .collector import Collector
from .delivery import Delivery, EmailProvider, MailFailure, address, make_archive, make_mail
from .journal import Journal, connect, now_ms
from .max_api import MaxAPI, MaxError, SECRET
from .secret_store import read_secret

PROFILES = ("DEMO", "TEST", "PRODUCTION")

DEFAULT = {
    "sources": {str(-100 - n): f"Фаза {n}" for n in range(1, 6)},
    "timezone": "Asia/Yekaterinburg", "cutoff": "02:00", "send_at": "07:00",
    "mode": "polling", "mock_max": "http://127.0.0.1:18765",
    "poll_seconds": 10, "reconcile_minutes": 15, "recovery_days": 7,
    "sender": "demo@example.invalid", "recipients": ["recipient@example.invalid"],
    "subject": "Оперативные сводки УНГКМ за {date}", "body": "", "formats": ["txt"],
    "max_attachment_mb": 16, "mail_mode": "DRY_RUN",
    "smtp_host": "127.0.0.1", "smtp_port": 18766, "smtp_tls": "mock", "smtp_username": "",
}

def settings(data, *, allow_empty=False):
    if type(data) is not dict or set(data) - set(DEFAULT):
        raise ValueError("Неизвестные ключи конфигурации")
    config = {**DEFAULT, **data}
    sources = config["sources"]
    if not isinstance(sources, dict) or not (0 if allow_empty else 1) <= len(sources) <= 100:
        raise ValueError("Задайте от 1 до 100 групп")
    names = set()
    for key, name in sources.items():
        if (not re.fullmatch(r"-?[0-9]{1,19}", key) or str(int(key)) != key
                or not -(2**63) <= int(key) < 2**63):
            raise ValueError("Неверный ID группы")
        if (not isinstance(name, str) or not re.fullmatch(r"[\w -]{1,80}", name)
                or name != name.strip() or name.casefold() in names
                or re.fullmatch(r"(?:CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])", name, re.I)):
            raise ValueError("Задайте уникальное имя файла для каждой группы")
        names.add(name.casefold())
    if not isinstance(config["timezone"], str):
        raise ValueError("Требуется имя часового пояса")
    tz(config)
    for field in ("cutoff", "send_at"):
        if not isinstance(config[field], str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", config[field], re.ASCII):
            raise ValueError("Время вводится в формате HH:MM")
    for key, lower, upper in (("poll_seconds", 1, 30), ("reconcile_minutes", 1, 1440),
                              ("recovery_days", 1, 30), ("max_attachment_mb", 1, 50), ("smtp_port", 1, 65535)):
        if type(config[key]) is not int or not lower <= config[key] <= upper:
            raise ValueError("Число вне диапазона")
    if config["mode"] not in ("polling", "webhook") or config["mail_mode"] not in ("DRY_RUN", "MOCK", "LIVE"):
        raise ValueError("Неизвестный режим")
    if config["mock_max"] is not None and not (
            isinstance(config["mock_max"], str) and re.fullmatch(r"http://127\.0\.0\.1:[0-9]{1,5}", config["mock_max"])
            and 1 <= int(config["mock_max"].split(":")[-1]) <= 65535):
        raise ValueError("Некорректный адрес Mock MAX")
    if config["smtp_tls"] not in ("mock", "starttls", "implicit"):
        raise ValueError("Неизвестный режим TLS")
    for field in ("subject", "smtp_host", "smtp_username", "body"):
        value = config[field]
        if not isinstance(value, str) or len(value) > (4000 if field == "body" else 256):
            raise ValueError("Некорректное текстовое поле")
    if any(ord(ch) < 32 for ch in config["subject"]):
        raise ValueError("Некорректная тема")
    address(config["sender"])
    if not isinstance(config["recipients"], list) or not 1 <= len(config["recipients"]) <= 50:
        raise ValueError("Задайте получателей")
    recipients = [address(value).casefold() for value in config["recipients"]]
    if len(recipients) != len(set(recipients)):
        raise ValueError("Есть повторяющиеся адреса")
    formats = config["formats"]
    if not isinstance(formats, list) or not formats or any(value not in ("txt", "json", "csv", "zip") for value in formats):
        raise ValueError("Выберите формат выгрузки")
    return config

def tz(config):
    name = config["timezone"]
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        # Windows Python may have no IANA database. This offset applies to present-day Yekaterinburg.
        if name == "Asia/Yekaterinburg":
            return timezone(timedelta(hours=5), name)
        if name == "UTC":
            return timezone.utc
        raise ValueError("Для выбранной зоны установите IANA tzdata") from None

def cut(day, config):
    return datetime.combine(day, time.fromisoformat(config["cutoff"]), tz(config))

def schedule(day, config):
    when = datetime.combine(day, time.fromisoformat(config["send_at"]), tz(config))
    return when + timedelta(days=1) if when < cut(day, config) else when

def due_day(now, config):
    today = now.astimezone(tz(config)).date()
    yesterday = today - timedelta(days=1)
    if now >= schedule(today, config):
        return today
    return yesterday if now >= schedule(yesterday, config) else yesterday - timedelta(days=1)

def window(day, config):
    return tuple(int(cut(value, config).timestamp() * 1000) for value in (day - timedelta(days=1), day))

def atomic_write(path, data):
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)

@contextmanager
def singleton(root):
    with (root / "instance.lock").open("a+b") as handle:
        handle.seek(0)
        if os.name == "nt":
            import msvcrt
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                raise RuntimeError("Уже работает экземпляр приложения") from None
        else:
            import fcntl
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                raise RuntimeError("Уже работает экземпляр приложения") from None
        yield

class App:
    def __init__(self, root, profile="DEMO"):
        if profile not in PROFILES:
            raise ValueError("Неизвестный профиль")
        self.profile = profile
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.config_path = self.root / "settings.json"
        self.journal = Journal(self.root / "wellmonitor.sqlite")
        self.config = self.load()
        scope = "MOCK_MAX" if profile == "DEMO" else profile
        with connect(self.journal.path) as db, db:
            db.execute("INSERT OR IGNORE INTO runtime VALUES('max_scope',?)", (json.dumps(scope),))
            saved = db.execute("SELECT value FROM runtime WHERE key='max_scope'").fetchone()[0]
            if json.loads(saved) != scope:
                raise ValueError("Для другого профиля нужен отдельный каталог данных")
        self.collector = None
        self.stop = threading.Event()
        self.paused = threading.Event()
        self.job_lock = threading.RLock()
        self.csrf = secrets.token_urlsafe(32)
        self.log = logging.getLogger("wellmonitor.release." + str(self.root))
        if not self.log.handlers:
            handler = RotatingFileHandler(self.root / "wellmonitor.log", maxBytes=1_000_000,
                                          backupCount=3, encoding="utf-8", delay=True)
            handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
            self.log.addHandler(handler)
            self.log.setLevel(logging.INFO)

    def close(self):
        for handler in list(self.log.handlers):
            self.log.removeHandler(handler)
            handler.close()

    def load(self):
        if not self.config_path.exists():
            data = {} if self.profile == "DEMO" else {
                "mock_max": None, "sources": {}, "formats": ["zip"],
                "smtp_tls": "starttls", "smtp_host": "", "smtp_port": 587,
                "mode": "webhook" if self.profile == "PRODUCTION" else "polling",
            }
        else:
            data = json.loads(self.config_path.read_text(encoding="utf-8-sig"))
        return self.profile_settings(data)

    def profile_settings(self, data):
        config = settings(data, allow_empty=self.profile != "DEMO")
        if self.profile == "DEMO":
            if config["mock_max"] is None or config["mail_mode"] == "LIVE":
                raise ValueError("В DEMO доступны только синтетические источники и почта")
        elif (config["mock_max"] is not None or config["mail_mode"] == "MOCK"
              or config["smtp_tls"] == "mock"):
            raise ValueError("Выбранный профиль требует официального MAX и SMTP с TLS")
        if self.profile == "TEST" and (len(config["sources"]) > 1 or len(config["recipients"]) != 1):
            raise ValueError("Для TEST укажите одну согласованную группу и одного адресата")
        if self.profile == "PRODUCTION" and config["mode"] != "webhook":
            raise ValueError("Для PRODUCTION выберите Webhook")
        return config

    def save(self, data):
        with self.job_lock:
            config = self.profile_settings(data)
            atomic_write(self.config_path, json.dumps(config, ensure_ascii=False, indent=2).encode("utf-8"))
        return config

    def webhook_secret(self):
        if self.config["mock_max"] is not None:
            return "wellmonitor-demo-webhook"
        value = self.secret("WEBHOOK_SECRET") or ""
        if not SECRET.fullmatch(value):
            raise ValueError("Отсутствует секрет webhook")
        return value

    @property
    def sources(self):
        return {int(chat): name for chat, name in self.config["sources"].items()}

    def secret(self, kind):
        return read_secret(self.root, kind) or os.getenv("WMB_" + kind)

    def api(self, config=None, *, probe=False):
        config = self.config if config is None else config
        mock = config["mock_max"]
        return MaxAPI("wellmonitor-demo" if mock else self.secret("MAX_TOKEN") or "",
                      [int(chat) for chat in config["sources"]],
                      mock_url=mock, live_approved=probe or os.getenv("WMB_APPROVE_MAX") == "1",
                      ca_file=os.getenv("WMB_MAX_CA_FILE"))

    def check_max(self):
        api = self.api()
        identity = api.identity()
        coverage = {}
        for chat in self.sources:
            try:
                coverage[chat] = api.check_chat(chat, identity["user_id"])
            except MaxError as exc:
                coverage[chat] = {"error": exc.code}
        return identity, coverage

    def connect_max(self):
        api = self.api()
        identity = api.identity()
        if self.profile != "DEMO":
            if not self.sources:
                raise MaxError("MAX_NO_SOURCES")
            for chat in self.sources:
                api.check_chat(chat, identity["user_id"])
        if self.config["mode"] == "polling" and api.subscriptions():
            raise MaxError("MAX_WEBHOOK_ALREADY_ACTIVE")
        if self.config["mode"] == "webhook":
            self.webhook_secret()
        self.collector = Collector(api, self.journal, identity["user_id"], self.config["mode"])

    def provider(self, config=None, *, probe=False):
        config = self.config if config is None else config
        mode = config["mail_mode"]
        if mode == "DRY_RUN" and not probe:
            return None
        if mode == "LIVE" and config["mock_max"] is not None:
            raise PermissionError("Реальная почта требует отдельного контура MAX")
        mock = self.profile == "DEMO"
        return EmailProvider(config["smtp_host"], config["smtp_port"], config["smtp_tls"],
                             username=config["smtp_username"], password=None if mock else self.secret("SMTP_PASSWORD"),
                             mock=mock, approved=probe or os.getenv("WMB_APPROVE_SMTP") == "1")

    def reconcile(self, start, end):
        with self.job_lock:
            if self.collector is None:
                self.connect_max()
            results = {}
            for chat in self.sources:
                try:
                    self.collector.api.check_chat(chat, self.collector.bot_id)
                    results[chat] = self.collector.reconcile(chat, start, end)
                except MaxError as exc:
                    self.journal.mark_coverage(chat, start, end, exc.code)
                    self.log.warning("MAX_HISTORY %s %s", chat, exc.code)
                    results[chat] = exc.code
            return results

    def report(self, day, *, send=False, refresh=False):
        with self.job_lock:
            config = self.config
            start, end = window(day, config)
            mode = config["mail_mode"]
            if send and mode == "LIVE":
                if self.load() != config:
                    raise RuntimeError("CONFIG_RESTART_REQUIRED")
                if not self.sources or end > now_ms():
                    raise RuntimeError("REPORT_WINDOW_NOT_READY")
                provider = self.provider()
            else:
                provider = None
            key = f"{'LIVE' if mode == 'LIVE' else mode}:{day}"
            folder = self.root / "reports" / mode / day.isoformat()
            folder.mkdir(parents=True, exist_ok=True)
            with connect(self.journal.path) as db:
                row = db.execute("SELECT state FROM releases WHERE key=?", (key,)).fetchone()
            eml = folder / "report.eml"
            if send and mode == "LIVE" and (row is None or row["state"] in ("RETRYABLE", "READY")):
                checks = self.reconcile(start, end)
                if set(checks.values()) != {"API_WINDOW_SCANNED"}:
                    raise RuntimeError("REPORT_HISTORY_UNVERIFIED")
            elif refresh:
                self.reconcile(start, end)
            binding = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
            if row:
                if send and row["state"] in ("RETRYABLE", "READY") and eml.exists():
                    stored = folder / "envelope.json"
                    envelope = json.loads(stored.read_text(encoding="utf-8"))
                    if mode == "LIVE" and envelope.get("config_sha256") != binding:
                        raise RuntimeError("REPORT_RETRY_CONFIG_CHANGED")
                    wire = eml.read_bytes()
                    if envelope["wire_sha256"] != hashlib.sha256(wire).hexdigest():
                        raise RuntimeError("REPORT_CHECKSUM_INVALID")
                    return Delivery(self.journal).deliver(key, mode, provider or self.provider(),
                                                            envelope["sender"], envelope["recipients"], wire)
                return row["state"]
            files, manifest = make_archive(self.journal, self.sources, start, end, config["formats"])
            wire = make_mail(key, day, config["sender"], config["recipients"], config["subject"],
                             files, manifest, config["formats"], config["max_attachment_mb"] * 1024**2, config["body"])
            if len(wire) > config["max_attachment_mb"] * 1024**2:
                raise MailFailure("REJECTED", "MAIL_EML_LIMIT")
            for name, data in files.items():
                atomic_write(folder / name, data)
            atomic_write(folder / "envelope.json", json.dumps({
                "sender": config["sender"], "recipients": config["recipients"],
                "wire_sha256": hashlib.sha256(wire).hexdigest(),
                "config_sha256": binding,
            }).encode())
            atomic_write(eml, wire)
            if not send:
                return "EML_READY"
            return Delivery(self.journal).deliver(key, mode, provider or self.provider(),
                                                  config["sender"], config["recipients"], wire)

    def run(self):
        import time as clock
        next_reconcile = 0.0
        next_schedule = 0.0
        next_backup = 0.0
        while not self.stop.is_set():
            if self.paused.is_set():
                self.journal.set_runtime("collector", "PAUSED")
                self.stop.wait(2)
                continue
            try:
                if self.collector is None:
                    self.connect_max()
                self.journal.set_runtime("collector", "CONNECTED")
                self.journal.set_runtime("heartbeat", now_ms())
                now = datetime.now(timezone.utc)
                current = due_day(now, self.config)
                if clock.monotonic() >= next_reconcile:
                    horizon = current - timedelta(days=self.config["recovery_days"] - 1)
                    self.reconcile(window(horizon, self.config)[0], int(now.timestamp() * 1000) + 1)
                    next_reconcile = clock.monotonic() + 60 * self.config["reconcile_minutes"]
                if clock.monotonic() >= next_schedule:
                    self.run_due(current)
                    next_schedule = clock.monotonic() + 30
                if clock.monotonic() >= next_backup:
                    self.journal.backup(self.root / "backup-auto.sqlite")
                    next_backup = clock.monotonic() + 86400
                if self.collector.mode == "polling":
                    self.collector.poll(self.config["poll_seconds"])
                else:
                    self.stop.wait(2)
            except (MaxError, OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
                code = getattr(exc, "code", type(exc).__name__)
                try:
                    self.journal.set_runtime("collector", code)
                except sqlite3.Error:
                    self.log.error("RUNTIME_WRITE_FAILED")
                self.log.warning("RUN %s", code)
                self.stop.wait(5)

    def run_due(self, latest):
        with connect(self.journal.path) as db:
            row = db.execute("SELECT value FROM runtime WHERE key='first_due'").fetchone()
        if row is None:
            self.journal.set_runtime("first_due", latest.isoformat())
        first = date.fromisoformat(json.loads(row[0])) if row else latest
        earliest = max(first, latest - timedelta(days=self.config["recovery_days"] - 1))
        for index in range((latest - earliest).days + 1):
            day = earliest + timedelta(days=index)
            key = f"{self.config['mail_mode']}:{day}"
            with connect(self.journal.path) as db:
                state = db.execute("SELECT state FROM releases WHERE key=?", (key,)).fetchone()
            try:
                self.report(day, send=True, refresh=state is None)
            except MailFailure as exc:
                with connect(self.journal.path) as db, db:
                    db.execute("INSERT OR IGNORE INTO releases(key,state,updated) VALUES(?,?,?)",
                               (key, exc.state, now_ms()))
                Delivery(self.journal).finish(key, exc.state, str(exc))
                self.log.warning("REPORT %s %s", day, str(exc))
            except (MaxError, PermissionError, RuntimeError) as exc:
                self.journal.set_runtime("report_problem", getattr(exc, "code", str(exc)))

def main():
    parser = argparse.ArgumentParser(description="WellMonitor Bot Release 1.0")
    parser.add_argument("--data", type=Path, default=Path("output-release"))
    parser.add_argument("--profile", choices=PROFILES, default="DEMO")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("init", "check-max", "check-mail", "status", "backup", "demo", "stop"):
        sub.add_parser(name)
    for name in ("collect", "report", "deliver"):
        child = sub.add_parser(name)
        child.add_argument("day", type=date.fromisoformat)
    for name in ("run", "web"):
        child = sub.add_parser(name)
        child.add_argument("--port", type=int, default=18767)
    subsc = sub.add_parser("subscribe")
    subsc.add_argument("url")
    subsc.add_argument("--approve", action="store_true")
    args = parser.parse_args()
    app = App(args.data, args.profile)
    try:
        if args.command == "status":
            from .management import status
            result = status(app)
        elif args.command == "stop":
            control = app.root / "server.control"
            if not control.exists():
                result = "NOT_RUNNING"
            else:
                atomic_write(app.root / "stop.request", control.read_bytes())
                result = "STOP_REQUESTED"
        elif args.command == "demo":
            if app.profile != "DEMO":
                raise ValueError("Демонстрация доступна только в DEMO")
            from .synthetic import demo
            result = demo(app)
        else:
            with singleton(app.root):
                result = command(app, args)
        if result is not None:
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, RuntimeError, ValueError) as exc:
        app.log.error("COMMAND %s %s", args.command, getattr(exc, "code", type(exc).__name__))
        parser.exit(1, f"Ошибка команды {args.command}. Код {getattr(exc, 'code', type(exc).__name__)}.\n")
    finally:
        app.close()

def command(app, args):
    if args.command == "init":
        if not app.config_path.exists():
            app.save(app.config)
        return str(app.config_path)
    if args.command == "check-max":
        return app.check_max()
    if args.command == "check-mail":
        provider = app.provider()
        if provider:
            provider.check()
        return "SMTP_OK" if provider else "DRY_RUN"
    if args.command == "backup":
        target = app.root / "backup.sqlite"
        app.journal.backup(target)
        return str(target)
    if args.command == "collect":
        app.reconcile(*window(args.day, app.config))
        return "RECONCILED"
    if args.command in ("report", "deliver"):
        return app.report(args.day, send=args.command == "deliver")
    if args.command == "subscribe":
        if app.config["mode"] != "webhook":
            raise ValueError("Выберите режим webhook")
        app.api().subscribe(args.url, app.webhook_secret(), approved=args.approve)
        return "SUBSCRIBED"
    from .management import serve
    try:
        serve(app, args.port, collect=args.command == "run")
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    main()
