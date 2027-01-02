"""Read new messages from the WhatsApp bridge's SQLite store and send replies
through its local REST API. The sender is locked to one recipient (your own
chat); the agent reaches anyone else only through the whatsapp tools, which
wait for your approval."""
from __future__ import annotations

import json
import logging
import sqlite3
import urllib.request
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.parse import quote

from .config import MARKER

CHUNK = 3500


@dataclass(frozen=True)
class Msg:
    rowid: int
    id: str
    chat_jid: str
    content: str
    timestamp: str
    is_from_me: bool
    media_type: str
    quoted_text: str = ""
    sender_device: int | None = None
    forwarded: bool = False        # somebody else wrote it, and the owner passed it on

    def epoch(self) -> float | None:
        """The bridge stores Go time strings like '2026-11-09 15:46:25-08:00'."""
        from datetime import datetime
        raw = self.timestamp.strip()
        for candidate in (raw, raw.split(" m=")[0], raw[:25]):
            try:
                dt = datetime.fromisoformat(candidate)
            except ValueError:
                continue
            if dt.tzinfo is None:
                return None
            return dt.timestamp()
        return None


class BridgeReader:
    def __init__(self, db_path: Path):
        self.uri = f"file:{quote(str(db_path))}?mode=ro"
        self._extra: bool | None = None
        self._forwards = False                 # bridges before v0.1.2 don't say

    @property
    def has_device_info(self) -> bool:
        return bool(self._extra)

    def _has_reply_columns(self, conn) -> bool:
        if self._extra is None:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(messages)")}
            self._extra = {"quoted_text", "sender_device"} <= cols
            self._forwards = "forwarded" in cols
        return self._extra

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.uri, uri=True, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def max_rowid(self) -> int:
        with self._connect() as conn:
            return int(conn.execute("SELECT COALESCE(MAX(rowid), 0) FROM messages").fetchone()[0])

    def after(self, rowid: int, chats: frozenset[str], limit: int = 200) -> list[Msg]:
        with self._connect() as conn:
            extra = (", COALESCE(quoted_text,'') AS quoted_text, sender_device"
                     if self._has_reply_columns(conn) else ", '' AS quoted_text, NULL AS sender_device")
            extra += ", COALESCE(forwarded, 0) AS forwarded" if self._forwards else ", 0 AS forwarded"
            rows = conn.execute(
                "SELECT rowid, id, chat_jid, COALESCE(content,'') AS content, timestamp,"
                " is_from_me, COALESCE(media_type,'') AS media_type" + extra +
                f" FROM messages WHERE rowid > ? AND chat_jid IN ({','.join('?' * len(chats))}) ORDER BY rowid LIMIT ?",
                (rowid, *chats, limit),
            ).fetchall()
        return [
            Msg(r["rowid"], r["id"], r["chat_jid"], r["content"], str(r["timestamp"]),
                bool(r["is_from_me"]), r["media_type"], r["quoted_text"], r["sender_device"], bool(r["forwarded"]))
            for r in rows
        ]


def chunk_text(text: str, size: int = CHUNK) -> list[str]:
    text = text.strip() or "(empty reply)"
    parts: list[str] = []
    while len(text) > size:
        cut = text.rfind("\n", 0, size)
        if cut < size // 2:
            cut = size
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    parts.append(text)
    return parts


def _http_post(url: str, payload: dict, timeout: float = 30, token: str | None = None) -> dict:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read() or b"{}")


class BridgeSender:
    """Sends marker-prefixed messages to exactly one recipient."""

    def __init__(self, url: str, recipient: str, post: Callable[[str, dict], dict] | None = None,
                 token_file: Path | None = None, react_chats: frozenset[str] = frozenset()):
        if not url or not recipient:
            raise ValueError("BridgeSender needs an explicit url and recipient")
        self.url = url.rstrip("/")
        self.recipient = recipient
        self.react_chats = frozenset(react_chats) | {recipient}   # your own chat, by phone JID or LID
        self.token_file = token_file
        self._post = post or self._authed_post

    def _authed_post(self, url: str, payload: dict) -> dict:
        token = None
        if self.token_file is not None:
            try:
                token = self.token_file.read_text().strip()   # re-read: the bridge may rotate it
            except OSError:
                token = None
        return _http_post(url, payload, token=token)

    def send(self, text: str, marker: str = MARKER) -> bool:
        parts = chunk_text(text)
        ok = True
        for i, part in enumerate(parts):
            label = f"{marker} " if len(parts) == 1 else f"{marker} ({i + 1}/{len(parts)}) "
            try:
                resp = self._post(f"{self.url}/api/send", {"recipient": self.recipient, "message": label + part})
                ok = ok and bool(resp.get("success", False))
            except Exception as exc:
                logging.getLogger("agent.bridge").warning("WhatsApp send failed: %r", exc)
                ok = False
        return ok

    def react(self, msg: Msg, emoji: str = MARKER) -> bool:
        """React to one of the owner's messages in their own chat. The 🤖 says the
        router and the bridge are up and have picked the message up."""
        if msg.chat_jid not in self.react_chats:
            return False
        try:
            resp = self._post(f"{self.url}/api/react",
                              {"chat_jid": msg.chat_jid, "message_id": msg.id, "emoji": emoji})
        except Exception as exc:
            logging.getLogger("agent.bridge").warning("WhatsApp reaction failed: %r", exc)
            return False
        return bool(resp.get("success", False))

    def send_file(self, path: str, caption: str = "") -> bool:
        """Image, PDF or other file to the same single recipient, caption marked."""
        try:
            resp = self._post(f"{self.url}/api/send", {"recipient": self.recipient,
                                                       "message": f"{MARKER} {caption}".strip(),
                                                       "media_path": path})
        except Exception:
            return False
        return bool(resp.get("success", False))

    def download(self, msg: Msg) -> str | None:
        try:
            resp = self._post(f"{self.url}/api/download", {"message_id": msg.id, "chat_jid": msg.chat_jid})
        except Exception:
            return None
        return resp.get("path") if resp.get("success") else None
