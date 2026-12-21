import sqlite3

import pytest

from agent.bridge import BridgeReader, BridgeSender, chunk_text
from tests.conftest import FIXTURE_RECIPIENT


def test_sender_requires_explicit_target():
    with pytest.raises(ValueError):
        BridgeSender("", FIXTURE_RECIPIENT)
    with pytest.raises(ValueError):
        BridgeSender("http://127.0.0.1:9", "")


def test_sender_always_uses_its_one_recipient_and_marks_messages():
    calls = []
    s = BridgeSender("http://127.0.0.1:9", FIXTURE_RECIPIENT,
                     post=lambda url, payload: calls.append((url, payload)) or {"success": True})
    assert s.send("hello")
    assert calls == [("http://127.0.0.1:9/api/send", {"recipient": FIXTURE_RECIPIENT, "message": "🤖 hello"})]


def test_long_replies_are_split_and_numbered():
    calls = []
    s = BridgeSender("http://127.0.0.1:9", FIXTURE_RECIPIENT,
                     post=lambda url, payload: calls.append(payload) or {"success": True})
    s.send("line\n" * 1500)
    assert len(calls) >= 2
    assert calls[0]["message"].startswith("🤖 (1/")
    assert all(c["recipient"] == FIXTURE_RECIPIENT for c in calls)


def test_send_failure_is_reported_not_raised():
    def boom(url, payload):
        raise OSError("bridge down")
    assert BridgeSender("http://127.0.0.1:9", FIXTURE_RECIPIENT, post=boom).send("x") is False


def test_chunk_text_keeps_everything():
    text = "a" * 9000
    assert "".join(chunk_text(text, 4000)) == text


def test_reader_reads_rows_after_cursor(tmp_path):
    db = tmp_path / "messages.db"
    with sqlite3.connect(db) as c:
        c.execute("CREATE TABLE messages (id TEXT, chat_jid TEXT, sender TEXT, content TEXT, timestamp TIMESTAMP,"
                  " is_from_me BOOLEAN, media_type TEXT, filename TEXT, url TEXT, media_key BLOB,"
                  " file_sha256 BLOB, file_enc_sha256 BLOB, file_length INTEGER, PRIMARY KEY (id, chat_jid))")
        c.execute("INSERT INTO messages(id,chat_jid,content,timestamp,is_from_me) VALUES('a',?, 'one', 't', 1)", (FIXTURE_RECIPIENT,))
        c.execute("INSERT INTO messages(id,chat_jid,content,timestamp,is_from_me,media_type) VALUES('b',?, NULL, 't', 0, 'image')", (FIXTURE_RECIPIENT,))
    r = BridgeReader(db)
    assert r.max_rowid() == 2
    rows = r.after(1)
    assert [(m.id, m.content, m.is_from_me, m.media_type) for m in rows] == [("b", "", False, "image")]


def test_send_file_goes_to_the_one_recipient_with_marked_caption():
    calls = []
    s = BridgeSender("http://127.0.0.1:9", FIXTURE_RECIPIENT,
                     post=lambda url, payload: calls.append(payload) or {"success": True})
    assert s.send_file("/tmp/shot.png", "Store login page")
    assert calls == [{"recipient": FIXTURE_RECIPIENT, "message": "🤖 Store login page", "media_path": "/tmp/shot.png"}]


def test_only_shareable_files_go_to_the_chat(cfg):
    from agent.approver import LANE_REFUSAL, send_file_checked
    from tests.conftest import FakeSender
    sent = []
    fake = FakeSender()
    fake.send_file = lambda path, caption: sent.append(caption) or True

    def put(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
        return str(path)

    assert send_file_checked(cfg, fake, str(cfg.root / "missing.png"), "x").startswith("No file")
    assert send_file_checked(cfg, fake, put(cfg.paths.workspace / "shot.png"), "mine") == "Sent."
    assert send_file_checked(cfg, fake, put(cfg.paths.store / "chat@x" / "photo.jpg"), "photo") == "Sent."
    for secret in (cfg.paths.token, cfg.paths.session_db, cfg.paths.config, cfg.paths.state_db):
        assert "private" in send_file_checked(cfg, fake, put(secret), "no")
    link = cfg.paths.workspace / "innocent.txt"
    link.symlink_to(cfg.paths.token)
    assert "private" in send_file_checked(cfg, fake, str(link), "no")
    assert send_file_checked(cfg, fake, str(cfg.paths.workspace / "shot.png"), "x", "fast") == LANE_REFUSAL
    assert sent == ["mine", "photo"]
