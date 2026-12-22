import json
import sqlite3
import urllib.error
import urllib.request

import pytest

from agent.doctor import Check, as_json, claude_code, log_problem, version
from agent.pair import Page, bare, linked_account


def session(path, *rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE whatsmeow_device (jid TEXT, lid TEXT, push_name TEXT)")
    conn.executemany("INSERT INTO whatsmeow_device VALUES (?,?,?)", rows)
    conn.commit()
    conn.close()


def test_account_id_drops_the_device_number():
    assert bare("10000000000:12@s.whatsapp.net") == "10000000000@s.whatsapp.net"
    assert bare("10000000000.0:12@s.whatsapp.net") == "10000000000@s.whatsapp.net"


def test_linked_account(cfg):
    db = cfg.paths.session_db
    assert linked_account(db) is None
    session(db, ("10000000000:12@s.whatsapp.net", "000000000000000:12@lid", "Sam"))
    assert linked_account(db) == {"reply_to": "10000000000@s.whatsapp.net", "name": "Sam",
                                  "self_jids": ["10000000000@s.whatsapp.net", "000000000000000@lid"]}


def test_not_linked_yet_or_half_made_database(cfg):
    session(cfg.paths.session_db)
    assert linked_account(cfg.paths.session_db) is None
    cfg.paths.session_db.write_bytes(b"")
    assert linked_account(cfg.paths.session_db) is None


def test_pairing_page_needs_its_secret_path(cfg):
    cfg.paths.store.mkdir(parents=True)
    cfg.paths.qr.write_bytes(b"png")
    page = Page(cfg.paths)
    try:
        assert b"Link your WhatsApp" in urllib.request.urlopen(page.url).read()
        assert json.load(urllib.request.urlopen(page.url + "state")) == {"linked": "", "qr": True}
        assert urllib.request.urlopen(page.url + "qr.png").read() == b"png"
        root = page.url.rsplit("/", 2)[0]
        for path in ("/", "/qr.png", "/state"):
            with pytest.raises(urllib.error.HTTPError):
                urllib.request.urlopen(root + path)
    finally:
        page.close()


def test_only_the_latest_connection_message_counts():
    assert log_problem("Client outdated (405)\n✓ Connected to WhatsApp!") is None
    assert "newer bridge" in log_problem("✓ Connected to WhatsApp!\nClient outdated (405) connect failure")[0]
    assert log_problem("Connected to WhatsApp!\nDevice logged out, please scan")[1] == "./kit pair"
    assert log_problem("nothing yet") is None


def test_sign_in_checks(cfg, monkeypatch):
    monkeypatch.setattr("agent.setup.find", lambda name: "/fixture/claude")
    monkeypatch.setattr("agent.doctor._run", lambda *a, **k: "2.1.353 (Claude Code)")
    ok = claude_code(cfg, {"loggedIn": True, "authMethod": "claude.ai", "subscriptionType": "pro"})
    assert [c.status for c in ok] == ["ok", "ok"] and ok[1].detail == "pro plan"
    assert "API key" in claude_code(cfg, {"loggedIn": True, "authMethod": "api_key"})[1].detail
    soon = claude_code(cfg, {"loggedIn": True, "authMethod": "claude.ai", "loginExpiresAt": "2020-01-01T00:00:00Z"})
    assert soon[-1].status == "warn"
    monkeypatch.setattr("agent.doctor._run", lambda *a, **k: "2.0.1")
    assert claude_code(cfg, {"loggedIn": True})[0].fix == "claude update"


def test_json_and_versions():
    assert version("macOS 13.6.1") == (13, 6, 1) and version("") == ()
    out = json.loads(as_json([Check("a", "warn", "x"), Check("b", "bad", "y", "do z", "you")]))
    assert out["ready"] is False and out["checks"][1]["who"] == "you"


def test_gmail_mcp_folders_live_in_the_work_folder(cfg):
    from agent.cli import gmail_mcp_entry, save_tool
    cfg.root.mkdir(parents=True)
    save_tool(cfg, "gmail-mcp", gmail_mcp_entry(cfg, "/x/gmail-mcp"))
    saved = json.loads((cfg.root / "extra-mcp.json").read_text())["mcpServers"]["gmail-mcp"]
    assert saved["env"]["GMAIL_MCP_OUTBOX"] == str(cfg.paths.workspace / "to-send") and saved["command"] == "/x/gmail-mcp"
    assert oct((cfg.root / "extra-mcp.json").stat().st_mode)[-3:] == "600"


def test_doctor_reads_the_bridge(cfg, monkeypatch):
    from agent import doctor
    cfg.paths.bridge_bin.parent.mkdir(parents=True, exist_ok=True)
    cfg.paths.bridge_bin.write_text("")
    session(cfg.paths.session_db, ("10000000000:12@s.whatsapp.net", "000000000000000:12@lid", "Sam"))

    def bridge(code):
        monkeypatch.setattr(doctor, "api_status", lambda _c: code)
        return next(c for c in doctor.running(cfg) if c.name == "Bridge")
    assert bridge(400).status == "ok"                                       # nothing stored yet
    assert bridge(503).status == "bad" and "not connected to WhatsApp yet" in bridge(503).detail
    assert "another bridge" in bridge(401).detail and bridge(0).detail == "not answering"
    db = sqlite3.connect(cfg.paths.messages_db)
    db.execute("CREATE TABLE messages (id TEXT)")
    assert bridge(400).status == "warn" and "forward" in bridge(400).detail
    db.execute("ALTER TABLE messages ADD COLUMN forwarded INTEGER")
    assert bridge(400).status == "ok"
    db.close()
