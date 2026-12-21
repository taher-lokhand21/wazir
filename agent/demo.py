"""Try the agent in Terminal before linking WhatsApp.

`PretendBridge` answers the same way the real WhatsApp bridge does (a SQLite
file plus a small local web API) but keeps every message on this computer.
The real router, approvals and Claude Code run on top of it. The tests use it too.
"""
from __future__ import annotations

import json
import shutil
import socket
import sqlite3
import sys
import tempfile
import threading
import time
from dataclasses import replace
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable

from .bridge import BridgeReader, BridgeSender
from .config import Config
from .state import State

DEMO_CHAT = "demo@example.invalid"          # not a real number, on purpose
SCHEMA = """CREATE TABLE messages (id TEXT, chat_jid TEXT, sender TEXT, content TEXT, timestamp TIMESTAMP,
 is_from_me BOOLEAN, media_type TEXT, filename TEXT, url TEXT, media_key BLOB, file_sha256 BLOB,
 file_enc_sha256 BLOB, file_length INTEGER, quoted_id TEXT, quoted_text TEXT, sender_device INTEGER,
 PRIMARY KEY (id, chat_jid))"""


class PretendBridge:
    def __init__(self, store: Path, on_message: Callable[[str], None] = lambda t: None,
                 on_react: Callable[[str], None] = lambda e: None):
        self.store = store
        self.sent: list[dict] = []
        self.reactions: list[dict] = []
        store.mkdir(parents=True, exist_ok=True)
        self.token = "pretend-token"
        (store / "api-token").write_text(self.token)
        self._db(SCHEMA)
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                status, reply = 200, {"success": True}
                if self.headers.get("Authorization") != f"Bearer {outer.token}":
                    status, reply = 401, {"success": False}
                elif self.path == "/api/send":
                    outer.sent.append(body)
                    on_message(body.get("message", "") + (f"\n[file: {body['media_path']}]" if body.get("media_path") else ""))
                elif self.path == "/api/react":
                    outer.reactions.append(body)
                    on_react(body.get("emoji", ""))
                else:
                    reply = {"success": False}
                data = json.dumps(reply).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def _db(self, sql: str, args: tuple = ()) -> None:
        conn = sqlite3.connect(self.store / "messages.db", timeout=10)
        try:
            with conn:
                conn.execute(sql, args)
        finally:
            conn.close()

    def type(self, text: str, device: int = 0) -> None:
        """What happens when you text yourself from your phone."""
        stamp = datetime.now().astimezone().isoformat(sep=" ", timespec="seconds")
        self._db("INSERT INTO messages(id,chat_jid,content,timestamp,is_from_me,sender_device) VALUES(?,?,?,?,1,?)",
                 (f"m{time.time_ns()}", DEMO_CHAT, text, stamp, device))

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def demo_config(cfg: Config, root: Path, port: int) -> Config:
    with socket.socket() as s:                    # the real agent may be using OpenCode's usual port
        s.bind(("127.0.0.1", 0))
        opencode_port = s.getsockname()[1]
    return replace(cfg, root=root, bridge_port=port, self_jids=frozenset({DEMO_CHAT}), reply_to=DEMO_CHAT,
                   prewarm=False, poll_interval_s=0.2, opencode_port=opencode_port)


def run(cfg: Config) -> int:
    """Terminal chat. Settings and notes are copied; nothing is written back."""
    from .router import build
    from .setup import write_runtime_files

    root = Path(tempfile.mkdtemp(prefix="wazir-demo-"))
    done = threading.Event()

    def show(text: str) -> None:
        print(f"\r{text}\n\n> ", end="", flush=True)

    bridge = PretendBridge(root / "bridge" / "store", on_message=show)
    router = None
    try:
        demo = demo_config(cfg, root, bridge.port)
        demo.paths.workspace.mkdir(parents=True, exist_ok=True)
        if cfg.paths.about_me.exists():
            shutil.copy(cfg.paths.about_me, demo.paths.about_me)
        if cfg.paths.skills.exists():
            shutil.copytree(cfg.paths.skills, demo.paths.skills)
        write_runtime_files(demo, whatsapp=False)
        router = build(demo, State(demo.paths.state_db), BridgeReader(demo.paths.messages_db),
                       BridgeSender(demo.bridge_url, demo.reply_to, token_file=demo.paths.token, react_chats=demo.self_jids))
        router.bootstrap()

        def loop() -> None:
            while not done.is_set():
                router.poll_once()
                time.sleep(demo.poll_interval_s)

        worker = threading.Thread(target=loop, daemon=True)
        worker.start()
        print("Wazir demo: this window stands in for WhatsApp. Type a message, or q to quit.\n"
              "Your connected apps are real, so a yes to a request really does it.\n")
        print("> ", end="", flush=True)
        for line in sys.stdin:
            if line.strip().lower() in ("q", "quit", "exit"):
                break
            if line.strip():
                bridge.type(line.strip())
        else:                                         # piped input: wait for the answers before leaving
            deadline = time.time() + (900 if demo.provider == "local" else 180)
            time.sleep(1)
            while time.time() < deadline and router.conv.pending:
                time.sleep(0.3)
            time.sleep(0.6)
        done.set()
        worker.join(timeout=3)
    finally:
        done.set()
        if router is not None:
            router.shutdown()
        bridge.close()
        shutil.rmtree(root, ignore_errors=True)
    print()
    return 0
