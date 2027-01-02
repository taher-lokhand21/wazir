"""The router polls every 1.5 s for weeks; any per-call file-handle leak
eventually kills it with 'Too many open files'."""
import os
import sqlite3

from agent.bridge import BridgeReader
from agent.state import State


def open_fds() -> int:
    return len(os.listdir("/dev/fd"))


def test_state_calls_do_not_leak_file_handles(tmp_path):
    s = State(tmp_path / "agent.db")
    before = open_fds()
    for i in range(500):
        s.set_cursor(i)
        s.cursor()
        s.pending_codes()
    assert open_fds() - before < 5


def test_reader_calls_do_not_leak_file_handles(tmp_path):
    db = tmp_path / "messages.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE messages (id TEXT, chat_jid TEXT, content TEXT, timestamp TEXT,"
                 " is_from_me BOOLEAN, media_type TEXT)")
    conn.commit()
    conn.close()
    r = BridgeReader(db)
    before = open_fds()
    for _ in range(500):
        r.max_rowid()
        r.after(0, {"0@s.whatsapp.net"})
    assert open_fds() - before < 5
