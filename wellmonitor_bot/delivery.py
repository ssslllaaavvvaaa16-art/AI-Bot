"""Build daily archives, construct EML, and persist SMTP delivery decisions."""
from __future__ import annotations

import csv
from datetime import datetime, timezone
from email import policy
from email.message import EmailMessage
from email.utils import parseaddr
import hashlib
import io
import json
from pathlib import Path
import smtplib
import ssl
import zipfile

from .journal import connect, iso_ms, now_ms

class MailFailure(RuntimeError):
    def __init__(self, state, code):
        super().__init__(code)
        self.state = state

def address(value):
    if (not isinstance(value, str) or not value.isascii() or any(char.isspace() for char in value)
            or parseaddr(value)[1] != value or value.count("@") != 1
            or not all(value.split("@"))):
        raise ValueError("Укажите почтовый адрес без имени и пробелов")
    return value

def csv_cell(value):
    """Prevent spreadsheet evaluation while preserving exact originals in TXT and JSON."""
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) or value.startswith(("\t", "\r", "\n")) else value

class EmailProvider:
    def __init__(self, host, port, tls, *, username=None, password=None, mock=False, approved=False):
        if mock and (host != "127.0.0.1" or tls != "mock" or username or password):
            raise ValueError("Небезопасный адрес Mock SMTP")
        if not mock and (not approved or tls not in ("starttls", "implicit")):
            raise PermissionError("Требуются согласованный SMTP и TLS")
        if not host or (username and not password):
            raise ValueError("Укажите SMTP-сервер и пароль для заданного логина")
        self.host, self.port, self.tls = host, port, tls
        self.username, self.password = username, password

    def _open(self):
        context = ssl.create_default_context()
        smtp = smtplib.SMTP_SSL(self.host, self.port, timeout=15, context=context) if self.tls == "implicit" else (
            smtplib.SMTP(self.host, self.port, timeout=15))
        try:
            smtp.ehlo_or_helo_if_needed()
            if self.tls == "starttls":
                smtp.starttls(context=context)
                smtp.ehlo()
            if self.username:
                smtp.login(self.username, self.password)
        except BaseException:
            smtp.close()
            raise
        return smtp

    def check(self):
        with self._open() as smtp:
            code, _ = smtp.noop()
            if code != 250:
                raise RuntimeError("SMTP_CHECK_REJECTED")

    @staticmethod
    def _require(code, success, operation):
        if code not in success:
            state = "RETRYABLE" if 400 <= code < 500 else "REJECTED"
            raise MailFailure(state, f"SMTP_{operation}_{code}")

    def send(self, sender, recipients, wire):
        stage = "BEFORE_DATA"
        smtp = None
        try:
            smtp = self._open()
            code, _ = smtp.mail(sender)
            self._require(code, {250}, "MAIL")
            for recipient in recipients:
                code, _ = smtp.rcpt(recipient)
                self._require(code, {250, 251}, "RCPT")
            stage = "DATA"
            try:
                code, _ = smtp.data(wire)
            except smtplib.SMTPDataError as exc:
                self._require(exc.smtp_code, {250}, "DATA")
                raise
            self._require(code, {250}, "DATA")
        except MailFailure:
            raise
        except smtplib.SMTPResponseException as exc:
            if stage != "DATA":
                self._require(exc.smtp_code, set(), "SESSION")
            raise MailFailure("UNKNOWN", "SMTP_DATA_UNCONFIRMED") from None
        except (OSError, smtplib.SMTPException):
            raise MailFailure("UNKNOWN" if stage == "DATA" else "RETRYABLE", "SMTP_" + stage) from None
        finally:
            if smtp:
                smtp.close()

def make_archive(journal, sources, start, end, formats):
    snapshot, coverage = journal.snapshot(sources, start, end)
    files, manifest_sources = {}, []
    for chat, name in sources.items():
        rows = snapshot[chat]
        for row in rows:
            row["attachments"] = json.loads(row["attachments"])
        stem = name
        if "txt" in formats or "zip" in formats:
            parts = [f"[{iso_ms(row['published'])}] {row['author']}\n{row['text']}\n" for row in rows]
            files[stem + ".txt"] = "\n".join(parts).encode("utf-8")
        if "json" in formats:
            files[stem + ".json"] = json.dumps(rows, ensure_ascii=False, indent=2).encode("utf-8")
        if "csv" in formats:
            output = io.StringIO(newline="")
            writer = csv.writer(output)
            writer.writerow(("mid", "published_utc", "author", "text"))
            writer.writerows((csv_cell(row["mid"]), iso_ms(row["published"]), csv_cell(row["author"]),
                              csv_cell(row["text"])) for row in rows)
            files[stem + ".csv"] = output.getvalue().encode("utf-8")
        manifest_sources.append({"chat_id": chat, "name": name, "count": len(rows),
                                 "coverage": "UNVERIFIED", "history_checks": coverage[chat]})
    manifest = {"start_utc": iso_ms(start), "end_utc": iso_ms(end), "generated_utc": iso_ms(now_ms()),
                "coverage": "UNVERIFIED", "sources": manifest_sources, "total": sum(map(len, snapshot.values())),
                "sha256": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()}}
    files["manifest.json"] = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    if "zip" in formats:
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as bundle:
            for name, data in files.items():
                bundle.writestr(name, data)
        files["archive.zip"] = output.getvalue()
    return files, manifest

def make_mail(key, day, sender, recipients, subject, files, manifest, formats, limit, custom_body=""):
    attachments = {"archive.zip": files["archive.zip"]} if "zip" in formats else {
        name: data for name, data in files.items() if not name == "manifest.json"}
    if sum(map(len, attachments.values())) > limit:
        raise MailFailure("REJECTED", "MAIL_ATTACHMENT_LIMIT")
    email = EmailMessage(policy=policy.SMTP)
    email["From"], email["To"] = address(sender), ", ".join(map(address, recipients))
    email["Subject"] = subject.replace("{date}", day.strftime("%d.%m.%Y"))
    email["Date"] = datetime.now(timezone.utc)
    email["Message-ID"] = f"<wellmonitor-{hashlib.sha256(key.encode()).hexdigest()}@{sender.split('@')[1]}>"
    body = (f"Период (UTC) {manifest['start_utc']} — {manifest['end_utc']}\n"
            f"Источников: {len(manifest['sources'])}. Сообщений: {manifest['total']}.\n"
            "Полнота истории MAX не подтверждена.\n")
    for item in manifest["sources"]:
        states = ", ".join(sorted({check["status"] for check in item["history_checks"]})) or "сверки нет"
        body += f"{item['name']}: {item['count']} ({states})\n"
    if custom_body:
        body = custom_body + "\n\n" + body
    email.set_content(body)
    media_types = {".txt": ("text", "plain"), ".csv": ("text", "csv"),
                   ".json": ("application", "json"), ".zip": ("application", "zip")}
    for name, data in attachments.items():
        main, sub = media_types[Path(name).suffix]
        kwargs = {"params": {"charset": "utf-8"}} if main == "text" else {}
        email.add_attachment(data, maintype=main, subtype=sub, filename=name, **kwargs)
    return email.as_bytes()

class Delivery:
    def __init__(self, journal):
        self.journal = journal

    def _state(self, db, key, state, detail):
        when = now_ms()
        db.execute("UPDATE releases SET state=?,updated=?,detail=? WHERE key=?", (state, when, detail, key))
        db.execute("INSERT INTO release_log(job,state,occurred,detail) VALUES(?,?,?,?)", (key, state, when, detail))

    def prepare(self, key, mode):
        with connect(self.journal.path) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT state,updated,attempts FROM releases WHERE key=?", (key,)).fetchone()
            if row:
                if row["state"] in ("DRY_RUN", "SENT", "UNKNOWN", "SENDING", "REJECTED"):
                    return row["state"]
                if row["attempts"] >= 3:
                    return "RETRY_LIMIT"
                if row["state"] == "RETRYABLE" and now_ms() < row["updated"] + 60000 * 2**(row["attempts"]-1):
                    return "WAIT_RETRY"
            else:
                db.execute("INSERT INTO releases(key,state,updated) VALUES(?,?,?)", (key, "READY", now_ms()))
            if mode != "DRY_RUN":
                db.execute("UPDATE releases SET attempts=attempts+1 WHERE key=?", (key,))
                self._state(db, key, "SENDING", "")
        return "READY"

    def finish(self, key, state, detail=""):
        with connect(self.journal.path) as db, db:
            self._state(db, key, state, detail)

    def deliver(self, key, mode, provider, sender, recipients, wire):
        state = self.prepare(key, mode)
        if state != "READY":
            return state
        if mode == "DRY_RUN":
            self.finish(key, "DRY_RUN")
            return "DRY_RUN"
        try:
            provider.send(sender, recipients, wire)
        except MailFailure as exc:
            self.finish(key, exc.state, str(exc))
            return exc.state
        self.finish(key, "SENT")
        return "SENT"
