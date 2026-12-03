"""Read-only MAX Bot API and explicit webhook subscription management."""
from __future__ import annotations

import json
from http.client import HTTPException
import re
import ssl
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import (
    HTTPSHandler, HTTPRedirectHandler, ProxyHandler, Request, build_opener,
)

BASE = "https://platform-api2.max.ru"
EVENTS = ("message_created", "message_edited", "message_removed")
SECRET = re.compile(r"[A-Za-z0-9_-]{5,256}\Z")
MAX_RESPONSE = 16 * 1024 * 1024

class MaxError(RuntimeError):
    def __init__(self, code: str, status: int | None = None):
        super().__init__(code)
        self.code, self.status = code, status

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def object_list(data, key, limit):
    rows = data.get(key)
    if not isinstance(rows, list) or len(rows) > limit or any(type(row) is not dict for row in rows):
        raise MaxError("INVALID_" + key.upper())
    return rows

class MaxAPI:
    def __init__(self, token, chat_ids, *, mock_url=None, ca_file=None, live_approved=False,
                 attempts=3, sleep=time.sleep):
        if not isinstance(token, str) or not re.fullmatch(r"[!-~]{1,2048}", token):
            raise ValueError("Некорректный формат токена")
        if mock_url is None and not live_approved:
            raise PermissionError("Реальный MAX требует отдельного согласования")
        if mock_url is not None:
            url = urlsplit(mock_url)
            if (url.scheme != "http" or url.hostname != "127.0.0.1" or not url.port
                    or url.username or url.password or url.path or url.query or url.fragment):
                raise ValueError("Mock MAX должен быть на http://127.0.0.1:порт")
        if not 1 <= attempts <= 5 or any(type(chat) is not int or not -(2**63) <= chat < 2**63 for chat in chat_ids):
            raise ValueError("Некорректные лимиты MAX или ID чатов")
        self.base = mock_url or BASE
        self.chat_ids = frozenset(chat_ids)
        self._token, self._attempts, self._sleep = token, attempts, sleep
        self._next_request = 0.0
        self._lock = threading.Lock()
        context = ssl.create_default_context()
        if ca_file:
            context.load_verify_locations(cafile=ca_file)
        self._opener = build_opener(ProxyHandler({}), NoRedirect(), HTTPSHandler(context=context))

    def _request(self, path, *, query=None, body=None, timeout=12):
        url = self.base + path + ("?" + urlencode(query) if query else "")
        headers = {"Authorization": self._token, "Accept": "application/json"}
        payload = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            payload = json.dumps(body).encode()
        attempts = 1 if body is not None else self._attempts
        for attempt in range(attempts):
            with self._lock:
                remaining = self._next_request - time.monotonic()
                if remaining > 0:
                    self._sleep(remaining)
                self._next_request = time.monotonic() + (0.32 if path == "/updates" else 0.05)
            retry_after = 0
            try:
                request = Request(url, payload, headers)
                with self._opener.open(request, timeout=timeout) as response:
                    raw = response.read(MAX_RESPONSE + 1)
                if len(raw) > MAX_RESPONSE:
                    raise MaxError("MAX_RESPONSE_LIMIT")
                data = json.loads(raw)
                if type(data) is not dict or data.get("success") is False:
                    raise MaxError("MAX_REJECTED_RESPONSE")
                return data
            except HTTPError as exc:
                status = exc.code
                value = (exc.headers.get("Retry-After") or "").strip()
                exc.close()
                if status not in (429, 500, 502, 503, 504) or attempt + 1 == attempts:
                    raise MaxError("MAX_HTTP_" + str(status), status) from None
                if value.isascii() and value.isdigit():
                    retry_after = int(value[:9])
                    if retry_after > 90:
                        raise MaxError("MAX_RETRY_LATER", status) from None
            except (URLError, TimeoutError, OSError, HTTPException) as exc:
                if isinstance(exc, ssl.SSLError) or isinstance(getattr(exc, "reason", None), ssl.SSLError):
                    raise MaxError("MAX_TLS") from None
                if attempt + 1 == attempts:
                    raise MaxError("MAX_NETWORK") from None
            except (ValueError, UnicodeError):
                raise MaxError("MAX_INVALID_JSON") from None
            self._sleep(max(retry_after, 0.25 * 2**attempt))

    def _allowed(self, chat_id):
        if type(chat_id) is not int or chat_id not in self.chat_ids:
            raise PermissionError("Чат отсутствует в списке источников")

    def identity(self):
        data = self._request("/me")
        if type(data.get("user_id")) is not int or data.get("is_bot") is not True:
            raise MaxError("MAX_INVALID_BOT")
        return {"user_id": data["user_id"], "name": data.get("name") or data.get("first_name")}

    def check_chat(self, chat_id, bot_id):
        self._allowed(chat_id)
        chat = self._request(f"/chats/{chat_id}")
        if chat.get("chat_id") != chat_id or chat.get("type") != "chat":
            raise MaxError("MAX_EXPECTED_GROUP")
        members = object_list(self._request(f"/chats/{chat_id}/members/admins"), "members", 10000)
        for member in members:
            permissions = member.get("permissions") or []
            if member.get("user_id") == bot_id and isinstance(permissions, list) and "read_all_messages" in permissions:
                return {"chat_id": chat_id, "title": chat.get("title"), "read_all_messages": True}
        raise MaxError("MAX_READ_PERMISSION")

    def history_page(self, chat_id, start, end, count=100):
        """Query [start,end) using the official before/after API."""
        self._allowed(chat_id)
        if not 0 <= start < end or not 1 <= count <= 100:
            raise ValueError("Некорректный диапазон истории")
        query = {"chat_id": chat_id, "before": end, "count": count}
        if start:
            query["after"] = start - 1
        return object_list(self._request("/messages", query=query), "messages", count)

    def updates(self, marker, seconds=20):
        if not 0 <= seconds <= 90 or (marker is not None and type(marker) is not int):
            raise ValueError("Некорректный параметр long polling")
        query = {"limit": 100, "timeout": seconds, "types": ",".join(EVENTS)}
        if marker is not None:
            query["marker"] = marker
        data = self._request("/updates", query=query, timeout=seconds + 8)
        next_marker = data.get("marker")
        rows = object_list(data, "updates", 100)
        if (next_marker is not None and type(next_marker) is not int
                or rows and (next_marker is None or next_marker == marker)):
            raise MaxError("MAX_INVALID_MARKER")
        return rows, next_marker

    def subscriptions(self):
        rows = object_list(self._request("/subscriptions"), "subscriptions", 1000)
        return [{"url": row.get("url")} for row in rows]

    def subscribe(self, url, secret, *, approved=False):
        if not approved:
            raise PermissionError("Подписка требует отдельного согласования")
        target = urlsplit(url)
        if (target.scheme != "https" or not target.hostname or target.port not in (None, 443)
                or target.username or target.password or target.query or target.fragment or not SECRET.fullmatch(secret)):
            raise ValueError("Требуются HTTPS на порту 443 и валидный секрет webhook")
        response = self._request("/subscriptions", body={"url": url, "secret": secret, "update_types": list(EVENTS)})
        if response.get("success") is not True:
            raise MaxError("MAX_SUBSCRIPTION_UNCONFIRMED")
