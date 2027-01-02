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
    rows = r.after(1, {FIXTURE_RECIPIENT})
    assert [(m.id, m.content, m.is_from_me, m.media_type) for m in rows] == [("b", "", False, "image")]


def test_send_file_goes_to_the_one_recipient_with_marked_caption():
    calls = []
    s = BridgeSender("http://127.0.0.1:9", FIXTURE_RECIPIENT,
                     post=lambda url, payload: calls.append(payload) or {"success": True})
    assert s.send_file("/tmp/shot.png", "Store login page")
    assert calls == [{"recipient": FIXTURE_RECIPIENT, "message": "🤖 Store login page", "media_path": "/tmp/shot.png"}]


def test_only_shareable_files_go_to_the_chat(cfg, tmp_path, monkeypatch):
    from pathlib import Path

    from agent.approver import LANE_REFUSAL, send_file_checked
    from tests.conftest import FakeSender
    person = tmp_path / "person"
    monkeypatch.setattr(Path, "home", lambda: person)
    monkeypatch.setattr("tempfile.gettempdir", lambda: str(person / "temp"))
    sent = []
    fake = FakeSender()
    fake.send_file = lambda path, caption: sent.append((Path(path).name, Path(path).read_bytes())) or True

    def put(path, data=b"x"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return str(path)

    def send(path):
        return send_file_checked(cfg, fake, path, "caption")

    assert send(str(cfg.root / "missing.png")).startswith("No file") and send(str(tmp_path)).startswith("No file")
    assert send(put(cfg.paths.workspace / "shot.png", b"mine")) == "Sent."
    assert send(put(cfg.paths.store / "chat@x" / "photo.jpg")) == "Sent."
    assert send(put(person / "Downloads" / "ticket.pdf")) == "Sent."
    key = put(person / ".ssh" / "id_rsa")
    secrets = [key, put(person / ".npmrc"), *(put(p) for p in (cfg.paths.token, cfg.paths.session_db, cfg.paths.config, cfg.paths.state_db))]
    if (person / ".SSH").exists():                        # a Mac disk: same folder, other spelling
        secrets += [str(person / ".SSH" / "id_rsa"), str(cfg.root.parent / cfg.root.name.upper() / "CONFIG.JSON")]
    for i, secret in enumerate(secrets):
        link = cfg.paths.workspace / f"innocent-{i}.txt"
        link.symlink_to(secret)
        for path in (secret, str(link)):
            assert "may send from" in send(path), path
    assert send_file_checked(cfg, fake, str(cfg.paths.workspace / "shot.png"), "x", "fast") == LANE_REFUSAL
    assert sent == [("shot.png", b"mine"), ("photo.jpg", b"x"), ("ticket.pdf", b"x")]
    assert list((cfg.root / "outbox").iterdir()) == []    # copies are cleaned up
