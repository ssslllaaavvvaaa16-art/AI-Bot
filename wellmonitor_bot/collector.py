"""Normalize MAX group messages and reconcile accessible history conservatively."""
from __future__ import annotations

import hmac
import json

from .max_api import MaxError, SECRET

MAX_WEBHOOK_BYTES = 1024 * 1024
MAX_TIMESTAMP = 253402300799000

def stamp(value):
    if type(value) is not int or not 0 <= value <= MAX_TIMESTAMP:
        raise MaxError("MAX_INVALID_TIMESTAMP")
    return value

def message_id(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 512:
        raise MaxError("MAX_INVALID_MESSAGE_ID")
    return value

def normalize_message(message, allowed, *, kind="history", changed=None):
    if type(message) is not dict or type(message.get("recipient")) is not dict:
        raise MaxError("MAX_INVALID_MESSAGE")
    recipient = message["recipient"]
    chat = recipient.get("chat_id")
    if type(chat) is not int or chat not in allowed or recipient.get("chat_type") != "chat":
        return None
    body = message.get("body")
    if type(body) is not dict:
        raise MaxError("MAX_MISSING_BODY")
    published = stamp(message.get("timestamp"))
    changed = published if changed is None else stamp(changed)
    if changed < published:
        raise MaxError("MAX_INVALID_EVENT_TIME")
    value = body.get("text")
    attachments = body.get("attachments")
    if value is not None and not isinstance(value, str):
        raise MaxError("MAX_INVALID_TEXT")
    if attachments is not None and (not isinstance(attachments, list) or any(type(a) is not dict for a in attachments)):
        raise MaxError("MAX_INVALID_ATTACHMENTS")
    sender = message.get("sender") or {}
    if type(sender) is not dict:
        raise MaxError("MAX_INVALID_SENDER")
    names = [sender.get("first_name"), sender.get("last_name")]
    if any(name is not None and type(name) is not str for name in names):
        raise MaxError("MAX_INVALID_SENDER")
    author = " ".join(name for name in names if name) or sender.get("name") or sender.get("username") or "Автор неизвестен"
    if not isinstance(author, str):
        raise MaxError("MAX_INVALID_SENDER")
    # Keep attachment descriptors only. Links and download tokens never leave the provider response.
    metadata = [{"type": item["type"]} for item in attachments or [] if isinstance(item.get("type"), str)]
    return {"chat_id": chat, "mid": message_id(body.get("mid")), "kind": kind, "changed": changed,
            "priority": {"history": 0, "message_created": 1, "message_edited": 2}[kind],
            "published": published, "author": author, "text": value if value is not None else "",
            "attachments": metadata}

def normalize_update(update, allowed):
    kind = update.get("update_type")
    if not isinstance(kind, str):
        raise MaxError("MAX_INVALID_UPDATE")
    if kind in ("message_edited", "message_created"):
        return normalize_message(update.get("message"), allowed, kind=kind, changed=stamp(update.get("timestamp")))
    if kind == "message_removed":
        chat = update.get("chat_id")
        if type(chat) is int and chat in allowed:
            return dict(chat_id=chat, mid=message_id(update.get("message_id")),
                        kind=kind, changed=stamp(update.get("timestamp")), priority=3,
                        published=None, author=None, text=None, attachments=None)
    return None

class Collector:
    def __init__(self, api, journal, bot_id, mode):
        if mode not in ("polling", "webhook"):
            raise ValueError("Неизвестный режим сбора")
        self.api, self.journal, self.bot_id, self.mode = api, journal, bot_id, mode

    def poll(self, seconds=20):
        if self.mode != "polling":
            raise ValueError("Long Polling отключён")
        marker = self.journal.cursor(self.bot_id)
        rows, next_marker = self.api.updates(marker, seconds)
        events, issues = [], []
        for row in rows:
            try:
                event = normalize_update(row, self.api.chat_ids)
            except MaxError as exc:
                issues.append(exc.code)
                continue
            if event:
                events.append(event)
        return self.journal.append(events, bot_id=self.bot_id, previous=marker, marker=next_marker, issues=issues)

    def webhook(self, supplied, expected, raw):
        if self.mode != "webhook":
            return 404
        if not SECRET.fullmatch(expected) or not supplied.isascii() or not hmac.compare_digest(supplied, expected):
            return 403
        if len(raw) > MAX_WEBHOOK_BYTES:
            return 413
        try:
            update = json.loads(raw)
            if type(update) is not dict:
                return 400
            event = normalize_update(update, self.api.chat_ids)
        except (ValueError, MaxError, RecursionError):
            return 400
        if event:
            self.journal.append([event])
        return 200

    def reconcile(self, chat, start, end, *, count=100, page_budget=512):
        """Bisect saturated windows so equal timestamps can never be silently skipped."""
        stack = [(start, end)]
        queries = 0
        result = "API_WINDOW_SCANNED"
        try:
            while stack:
                lo, hi = stack.pop()
                if queries == page_budget:
                    result = "PAGE_BUDGET_EXHAUSTED"
                    break
                rows = self.api.history_page(chat, lo, hi, count)
                queries += 1
                events = []
                for row in rows:
                    try:
                        event = normalize_message(row, {chat})
                        if event is None or not lo <= event["published"] < hi:
                            raise MaxError("MAX_HISTORY_RANGE_MISMATCH")
                        events.append(event)
                    except MaxError as exc:
                        result = exc.code
                self.journal.append(events)
                if len(events) != len(rows):
                    # Preserve usable rows but never claim this page was verified.
                    continue
                if self.journal.history_conflicts(events) and result == "API_WINDOW_SCANNED":
                    result = "HISTORY_REVISION_UNVERIFIED"
                if len(rows) == count and hi - lo > 1:
                    stamps = [event["published"] for event in events]
                    if stamps != sorted(stamps, reverse=True):
                        result = "MAX_HISTORY_ORDER"
                        continue
                    oldest = stamps[-1]
                    if lo < oldest:
                        stack.append((lo, oldest))
                    stack.append((oldest, oldest + 1))
                    continue
                if len(rows) == count:
                    result = "SATURATED_TIMESTAMP"
        except MaxError as exc:
            self.journal.mark_coverage(chat, start, end, exc.code)
            raise
        self.journal.mark_coverage(chat, start, end, result)
        return result
