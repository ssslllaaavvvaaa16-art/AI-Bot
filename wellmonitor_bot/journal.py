"""Durable message journal and cursor. One transaction per delivered batch."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import sqlite3
import time

def now_ms():
    return time.time_ns() // 1_000_000

def json_text(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)

def iso_ms(value):
    return (datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(milliseconds=value)).isoformat()

@contextmanager
def connect(path):
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    try:
        yield db
    finally:
        db.close()

class Journal:
    def __init__(self, path):
        self.path = path
        with connect(path) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS max_message(
                    chat_id INTEGER, mid TEXT, published INTEGER, changed INTEGER NOT NULL,
                    priority INTEGER NOT NULL, deleted INTEGER NOT NULL,
                    author TEXT, text TEXT, attachments TEXT, received INTEGER NOT NULL,
                    PRIMARY KEY(chat_id, mid));
                CREATE INDEX IF NOT EXISTS message_period ON max_message(chat_id, published);
                CREATE TABLE IF NOT EXISTS max_revision(
                    fingerprint TEXT PRIMARY KEY, chat_id INTEGER NOT NULL, mid TEXT NOT NULL,
                    event TEXT NOT NULL, received INTEGER NOT NULL, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS max_cursor(
                    bot_id INTEGER PRIMARY KEY, marker INTEGER);
                CREATE TABLE IF NOT EXISTS coverage(
                    chat_id INTEGER, start_ms INTEGER, end_ms INTEGER, status TEXT, checked INTEGER,
                    PRIMARY KEY(chat_id, start_ms, end_ms));
                CREATE TABLE IF NOT EXISTS releases(
                    key TEXT PRIMARY KEY, state TEXT NOT NULL, updated INTEGER NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0, detail TEXT NOT NULL DEFAULT '');
                CREATE TABLE IF NOT EXISTS runtime(
                    key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS release_log(
                    id INTEGER PRIMARY KEY, job TEXT NOT NULL, state TEXT NOT NULL,
                    occurred INTEGER NOT NULL, detail TEXT NOT NULL);
            """)

    def cursor(self, bot_id):
        with connect(self.path) as db:
            row = db.execute("SELECT marker FROM max_cursor WHERE bot_id=?", (bot_id,)).fetchone()
        return row[0] if row is not None else None

    def append(self, events, *, bot_id=None, previous=None, marker=None, issues=()):
        """Keep auditable revisions. Deletion wins ties and cannot be undone by history."""
        with connect(self.path) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if bot_id is not None:
                saved = db.execute("SELECT marker FROM max_cursor WHERE bot_id=?", (bot_id,)).fetchone()
                if (saved[0] if saved else None) != previous:
                    raise RuntimeError("STALE_MAX_CURSOR")
            inserted = 0
            for event in events:
                payload = json_text(event)
                fp = hashlib.sha256(payload.encode()).hexdigest()
                received = now_ms()
                chat, mid, kind = (event[k] for k in ("chat_id", "mid", "kind"))
                added = db.execute("INSERT OR IGNORE INTO max_revision VALUES(?,?,?,?,?,?)",
                                   (fp, chat, mid, kind, received, payload)).rowcount
                if not added:
                    continue
                inserted += 1
                db.execute("""
                    INSERT INTO max_message VALUES(?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(chat_id,mid) DO UPDATE SET
                        published=COALESCE(max_message.published,excluded.published),
                        changed=excluded.changed, priority=excluded.priority, deleted=excluded.deleted,
                        author=COALESCE(excluded.author,max_message.author),
                        text=COALESCE(excluded.text,max_message.text),
                        attachments=COALESCE(excluded.attachments,max_message.attachments),
                        received=excluded.received
                    WHERE (max_message.deleted=0
                       AND (excluded.deleted=1 OR excluded.changed>max_message.changed OR
                            (excluded.changed=max_message.changed AND excluded.priority>max_message.priority)))
                    """, (chat, mid, event["published"], event["changed"], event["priority"],
                          kind == "message_removed", event["author"], event["text"],
                          json_text(event["attachments"]) if event["attachments"] is not None else None, received))
                if event["published"] is not None:
                    db.execute("UPDATE max_message SET published=? WHERE chat_id=? AND mid=? AND published IS NULL",
                               (event["published"], chat, mid))
            if issues:
                db.execute("INSERT OR REPLACE INTO runtime VALUES('max_event_problem',?)",
                           (json_text({"codes": sorted(set(issues)), "count": len(issues), "at": now_ms()}),))
            if bot_id is not None and marker is not None:
                db.execute("INSERT OR REPLACE INTO max_cursor VALUES(?,?)", (bot_id, marker))
        return inserted

    def history_conflicts(self, events):
        """A history snapshot has no edit timestamp. Compare against the event head after ingest."""
        with connect(self.path) as db:
            for event in events:
                head = db.execute("SELECT text,attachments,deleted FROM max_message WHERE chat_id=? AND mid=?",
                                  (event["chat_id"], event["mid"])).fetchone()
                if head and not head["deleted"] and (head["text"] != event["text"]
                        or head["attachments"] != json_text(event["attachments"])):
                    return True
        return False

    def mark_coverage(self, chat, start, end, state):
        with connect(self.path) as db, db:
            db.execute("INSERT OR REPLACE INTO coverage VALUES(?,?,?,?,?)", (chat, start, end, state, now_ms()))

    def snapshot(self, chats, start, end):
        with connect(self.path) as db, db:
            db.execute("BEGIN")
            messages, coverage = {}, {}
            for chat in chats:
                messages[chat] = [dict(row) for row in db.execute(
                    "SELECT * FROM max_message WHERE chat_id=? AND published>=? AND published<? "
                    "AND deleted=0 ORDER BY published,mid", (chat, start, end))]
                coverage[chat] = [dict(row) for row in db.execute(
                    "SELECT start_ms,end_ms,status,checked FROM coverage WHERE chat_id=? AND start_ms<? AND end_ms>? "
                    "ORDER BY checked DESC,start_ms LIMIT 50", (chat, end, start))]
        return messages, coverage

    def set_runtime(self, key, value):
        with connect(self.path) as db, db:
            db.execute("INSERT OR REPLACE INTO runtime VALUES(?,?)", (key, json_text(value)))

    def backup(self, target):
        from pathlib import Path
        from tempfile import NamedTemporaryFile
        target = Path(target)
        if target.resolve() == Path(self.path).resolve():
            raise ValueError("Копия должна иметь отдельный путь")
        with NamedTemporaryFile(dir=target.parent, suffix=".sqlite.tmp", delete=False) as handle:
            staged = Path(handle.name)
        try:
            with connect(self.path) as source, connect(staged) as destination:
                source.backup(destination)
                if destination.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise RuntimeError("SQLITE_BACKUP_INVALID")
            staged.replace(target)
        finally:
            staged.unlink(missing_ok=True)
