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
CREATE TABLE IF NOT EXISTS grants (
  id INTEGER PRIMARY KEY AUTOINCREMENT, tool TEXT NOT NULL, scope TEXT NOT NULL, added_at REAL, UNIQUE(tool, scope));
CREATE TABLE IF NOT EXISTS made (id TEXT PRIMARY KEY, at REAL);
CREATE TABLE IF NOT EXISTS schedules (
  id INTEGER PRIMARY KEY AUTOINCREMENT, rule TEXT NOT NULL, task TEXT NOT NULL, next_at REAL, created_at REAL, last_at REAL);
CREATE TABLE IF NOT EXISTS exchanges (id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL, said TEXT, replied TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS exchanges_fts USING fts5(said, replied, content='exchanges', content_rowid='id',
  tokenize="unicode61 remove_diacritics 2");
CREATE TRIGGER IF NOT EXISTS exchanges_added AFTER INSERT ON exchanges BEGIN
  INSERT INTO exchanges_fts(rowid, said, replied) VALUES (new.id, new.said, new.replied); END;
CREATE TRIGGER IF NOT EXISTS exchanges_removed AFTER DELETE ON exchanges BEGIN
  INSERT INTO exchanges_fts(exchanges_fts, rowid, said, replied) VALUES ('delete', old.id, old.said, old.replied); END;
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

    # "always" answers: one tool, and who it may reach. A call needs every person it reaches to be covered.
    # files the agent created in the owner's own account, so filling them in needs no question
    def add_made(self, ids: list[str]) -> None:
        with self._conn() as c:
            c.executemany("INSERT OR IGNORE INTO made(id, at) VALUES(?,?)", [(i, time.time()) for i in ids])

    def made(self) -> frozenset[str]:
        with self._conn() as c:
            return frozenset(r["id"] for r in c.execute("SELECT id FROM made ORDER BY at DESC LIMIT 2000"))

    def add_grant(self, tool: str, people: list[str]) -> None:
        with self._conn() as c:
            for person in people:
                c.execute("INSERT OR IGNORE INTO grants(tool, scope, added_at) VALUES(?,?,?)", (tool, person, time.time()))

    def granted(self, tool: str, people: list[str]) -> bool:
        if not people:
            return False
        with self._conn() as c:
            have = {r["scope"] for r in c.execute("SELECT scope FROM grants WHERE tool=?", (tool,))}
        return set(people) <= have

    def grants(self) -> list[sqlite3.Row]:
        with self._conn() as c:
            return c.execute("SELECT * FROM grants ORDER BY id").fetchall()

    def drop_grants(self, grant_id: int | None = None) -> int:
        with self._conn() as c:
            return c.execute("DELETE FROM grants" + (" WHERE id=?" if grant_id else ""), (grant_id,) if grant_id else ()).rowcount

    # schedules
    def add_schedule(self, rule: str, task: str, next_at: float) -> int:
        with self._conn() as c:
            return int(c.execute("INSERT INTO schedules(rule, task, next_at, created_at) VALUES(?,?,?,?)",
                                 (rule, task, next_at, time.time())).lastrowid)

    def schedules(self) -> list[sqlite3.Row]:
        with self._conn() as c:
            return c.execute("SELECT * FROM schedules ORDER BY next_at").fetchall()

    def move_schedule(self, schedule_id: int, next_at: float | None, last_at: float) -> None:
        with self._conn() as c:
            if next_at is None:
                c.execute("DELETE FROM schedules WHERE id=?", (schedule_id,))
            else:
                c.execute("UPDATE schedules SET next_at=?, last_at=? WHERE id=?", (next_at, last_at, schedule_id))

    def drop_schedule(self, schedule_id: int) -> bool:
        with self._conn() as c:
            return c.execute("DELETE FROM schedules WHERE id=?", (schedule_id,)).rowcount == 1

    # past conversations
    def remember(self, said: str, replied: str, at: float) -> None:
        with self._conn() as c:
            c.execute("INSERT INTO exchanges(at, said, replied) VALUES(?,?,?)", (at, said[:8000], replied[:8000]))

    def recall(self, query: str = "", limit: int = 8, since: float = 0) -> list[sqlite3.Row]:
        """Past exchanges: best matches for the words, or the latest ones without any."""
        words = [w for w in "".join(ch if ch.isalnum() else " " for ch in query).split() if len(w) > 1][:12]
        with self._conn() as c:
            if not words:
                return c.execute("SELECT * FROM exchanges WHERE at>=? ORDER BY at DESC LIMIT ?", (since, limit)).fetchall()
            match = " OR ".join(f'"{w}"*' for w in words)            # quoted, so nothing in it is FTS syntax
            return c.execute("SELECT e.* FROM exchanges_fts f JOIN exchanges e ON e.id=f.rowid WHERE exchanges_fts MATCH ? "
                             "AND e.at>=? ORDER BY bm25(exchanges_fts) LIMIT ?", (match, since, limit)).fetchall()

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
