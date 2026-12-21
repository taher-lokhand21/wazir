"""SQLite state shared by the router and the approval tool (separate processes)."""
from __future__ import annotations

import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS approvals (
  code TEXT PRIMARY KEY, task_id TEXT, tool TEXT, input_json TEXT,
  status TEXT NOT NULL DEFAULT 'pending', note TEXT DEFAULT '',
  created_at REAL, decided_at REAL);
CREATE TABLE IF NOT EXISTS always_allow (tool TEXT PRIMARY KEY, added_at REAL);
CREATE TABLE IF NOT EXISTS tasks (
  id INTEGER PRIMARY KEY AUTOINCREMENT, prompt TEXT, status TEXT,
  parent_session TEXT, session_id TEXT, pid INTEGER,
  created_at REAL, started_at REAL, finished_at REAL, result_preview TEXT);
"""


class State:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with self._conn() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        """Commit on success, roll back on error, and always close. A bare
        `with sqlite3.connect()` only commits and leaks the file handle."""
        conn = sqlite3.connect(self.path, timeout=15)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    # key/value
    def get(self, key: str) -> str | None:
        with self._conn() as c:
            row = c.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        return row["value"] if row else None

    def set(self, key: str, value: str | None) -> None:
        with self._conn() as c:
            if value is None:
                c.execute("DELETE FROM kv WHERE key=?", (key,))
            else:
                c.execute("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                          (key, value))

    def cursor(self) -> int | None:
        v = self.get("cursor")
        return int(v) if v is not None else None

    def set_cursor(self, rowid: int) -> None:
        self.set("cursor", str(rowid))

    # approvals
    def create_approval(self, task_id: str, tool: str, tool_input: dict) -> str:
        with self._conn() as c:
            for _ in range(50):
                code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(4))
                try:
                    c.execute("INSERT INTO approvals(code,task_id,tool,input_json,created_at) VALUES(?,?,?,?,?)",
                              (code, task_id, tool, json.dumps(tool_input), time.time()))
                    return code
                except sqlite3.IntegrityError:
                    continue
        raise RuntimeError("could not allocate an approval code")

    def approval(self, code: str) -> sqlite3.Row | None:
        with self._conn() as c:
            return c.execute("SELECT * FROM approvals WHERE code=?", (code.upper(),)).fetchone()

    def pending_codes(self) -> list[str]:
        with self._conn() as c:
            return [r["code"] for r in c.execute(
                "SELECT code FROM approvals WHERE status='pending' ORDER BY created_at")]

    def pending(self) -> list[sqlite3.Row]:
        with self._conn() as c:
            return c.execute("SELECT * FROM approvals WHERE status='pending' ORDER BY created_at").fetchall()

    def decide(self, code: str, status: str, note: str = "") -> bool:
        with self._conn() as c:
            cur = c.execute("UPDATE approvals SET status=?, note=?, decided_at=? WHERE code=? AND status='pending'",
                            (status, note, time.time(), code.upper()))
            return cur.rowcount == 1

    def expire_for_task(self, task_id: str) -> None:
        with self._conn() as c:
            c.execute("UPDATE approvals SET status='expired', decided_at=? WHERE task_id=? AND status='pending'",
                      (time.time(), task_id))

    def add_always(self, tool: str) -> None:
        with self._conn() as c:
            c.execute("INSERT OR IGNORE INTO always_allow(tool, added_at) VALUES(?,?)", (tool, time.time()))

    def is_always(self, tool: str) -> bool:
        with self._conn() as c:
            return c.execute("SELECT 1 FROM always_allow WHERE tool=?", (tool,)).fetchone() is not None

    # tasks
    def new_task(self, prompt: str) -> int:
        with self._conn() as c:
            cur = c.execute("INSERT INTO tasks(prompt,status,created_at) VALUES(?, 'queued', ?)", (prompt, time.time()))
            return int(cur.lastrowid)

    def update_task(self, task_id: int, **fields) -> None:
        if not fields:
            return
        cols = ", ".join(f"{k}=?" for k in fields)
        with self._conn() as c:
            c.execute(f"UPDATE tasks SET {cols} WHERE id=?", (*fields.values(), task_id))

    def task(self, task_id: int) -> sqlite3.Row | None:
        with self._conn() as c:
            return c.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()

    def tasks_with_status(self, *statuses: str) -> list[sqlite3.Row]:
        marks = ",".join("?" * len(statuses))
        with self._conn() as c:
            return c.execute(f"SELECT * FROM tasks WHERE status IN ({marks}) ORDER BY id", statuses).fetchall()
