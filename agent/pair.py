"""Link WhatsApp: a page on this computer that shows the QR code and the steps,
refreshes the code when it expires, and says when the phone is linked."""
from __future__ import annotations

import json
import secrets
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote

from .config import REPO, Paths


def bare(jid: str) -> str:
    """'15551230000:12@s.whatsapp.net' (one linked device) -> '15551230000@s.whatsapp.net' (the account)."""
    user, _, server = jid.partition("@")
    return f"{user.split(':')[0].split('.')[0]}@{server}"


def linked_account(session_db: Path) -> dict | None:
    """The account the bridge is linked to, or None before pairing."""
    if not session_db.exists():
        return None
    try:
        conn = sqlite3.connect(f"file:{quote(str(session_db))}?mode=ro", uri=True, timeout=5)
        try:
            row = conn.execute("SELECT jid, COALESCE(lid, ''), COALESCE(push_name, '') FROM whatsmeow_device"
                               " WHERE jid IS NOT NULL AND jid != '' LIMIT 1").fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        return None                          # the bridge is still creating it
    if not row:
        return None
    phone = bare(row[0])
    chats = [phone] + ([bare(row[1] if "@" in row[1] else row[1] + "@lid")] if row[1] else [])
    return {"reply_to": phone, "self_jids": chats, "name": row[2]}


class Page:
    """Served on 127.0.0.1 under an unguessable path, so other sites can't load the code."""

    def __init__(self, paths: Paths):
        self.linked = ""                       # the number, once a phone has scanned the code
        secret = secrets.token_urlsafe(12)
        html = (REPO / "agent" / "pair.html").read_bytes()
        page = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                name = self.path.split("?")[0].removeprefix(f"/{secret}/")
                if name == self.path.split("?")[0]:
                    return self.reply(404, "text/plain", b"not found")
                if name == "":
                    return self.reply(200, "text/html; charset=utf-8", html)
                if name == "state":
                    return self.reply(200, "application/json",
                                      json.dumps({"linked": page.linked, "qr": paths.qr.exists()}).encode())
                if name == "qr.png" and paths.qr.exists():
                    return self.reply(200, "image/png", paths.qr.read_bytes())
                return self.reply(404, "text/plain", b"not found")

            def reply(self, status, kind, body):
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/{secret}/"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
