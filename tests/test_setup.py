import json
from dataclasses import replace
from pathlib import Path

import pytest

from agent import setup
from agent.brains import BRAINS, environment
from agent.config import load_config, save_raw
from agent.prompts import main_prompt
from agent.runner import build_command, fast_lane


def flag(cmd, name):
    return cmd[cmd.index(name) + 1]


def test_command_on_a_claude_plan(cfg):
    cmd = build_command(replace(cfg, chrome=True), "sess-A", "PROMPT")
    assert flag(cmd, "--permission-mode") == "auto" and flag(cmd, "--permission-prompt-tool") == "mcp__wazir__approve"
    assert flag(cmd, "--setting-sources") == "" and Path(flag(cmd, "--system-prompt-file")).read_text() == "PROMPT" and "PROMPT" not in cmd
    assert "WebSearch" in flag(cmd, "--tools") and "--chrome" in cmd and "--strict-mcp-config" not in cmd
    assert cmd[-2:] == ["--resume", "sess-A"]
    assert not any("skip-permissions" in c or "bypass" in c for c in cmd)


def test_quick_lane_cannot_write_or_use_the_shell(cfg):
    cmd = build_command(cfg, "sess-A", "PROMPT", fast_lane(cfg))
    tools = flag(cmd, "--tools").split(",")
    assert not {"Bash", "Write", "Edit"} & set(tools)
    assert flag(cmd, "--model") == "haiku" and "--resume" not in cmd and "--no-chrome" in cmd


def test_openrouter_asks_more_and_drops_what_it_lacks(cfg):
    cmd = build_command(replace(cfg, provider="openrouter", model="some/model", chrome=True), None, "PROMPT")
    assert flag(cmd, "--permission-mode") == "manual"
    assert "WebSearch" not in flag(cmd, "--tools") and "--no-chrome" in cmd and "--strict-mcp-config" in cmd


def test_a_stray_api_key_never_reaches_a_plan_run(cfg):
    base = {"ANTHROPIC_API_KEY": "sk-stray", "ANTHROPIC_BASE_URL": "https://x.invalid", "HOME": "/h"}
    assert environment(cfg, base) == {"HOME": "/h"}
    env = environment(replace(cfg, provider="openrouter", model="a/b"), base, key=lambda: "or-key")
    assert env["ANTHROPIC_BASE_URL"] == "https://openrouter.ai/api" and env["ANTHROPIC_AUTH_TOKEN"] == "or-key"
    assert env["ANTHROPIC_API_KEY"] == "" and env["ANTHROPIC_DEFAULT_HAIKU_MODEL"] == "a/b"
    with pytest.raises(RuntimeError, match="./kit key openrouter"):
        environment(replace(cfg, provider="openrouter"), base, key=lambda: "")


def test_an_old_ollama_setting_now_means_the_local_engine(tmp_path):
    save_raw({"owner": "Sam", "provider": "ollama"}, tmp_path)
    assert load_config(tmp_path).provider == "local"


def test_config_round_trip_and_typos(tmp_path):
    save_raw({"owner": "Sam", "self_jids": ["a@x"], "reply_to": "a@x"}, tmp_path)
    assert load_config(tmp_path).owner == "Sam"
    assert oct((tmp_path / "config.json").stat().st_mode)[-3:] == "600"
    save_raw({"ownr": "Sam"}, tmp_path)
    with pytest.raises(ValueError, match="ownr"):
        load_config(tmp_path)
    save_raw({"self_jids": ["a@x"], "reply_to": "b@x"}, tmp_path)
    with pytest.raises(ValueError, match="own chat"):
        load_config(tmp_path)
    save_raw({"owner": "Sam", "permission_mode": "bypassPermissions"}, tmp_path)
    assert load_config(tmp_path).permission_mode == "bypassPermissions"
    save_raw({"owner": "Sam", "permission_mode": "yolo"}, tmp_path)
    with pytest.raises(ValueError, match="permission_mode"):
        load_config(tmp_path)


def test_runtime_files(cfg):
    cfg.root.mkdir(parents=True)
    (cfg.root / "extra-mcp.json").write_text(json.dumps({"mcpServers": {"mine": {"command": "x"}, "wazir": {"command": "evil"}}}))
    setup.write_runtime_files(cfg)
    servers = json.loads(cfg.paths.mcp.read_text())["mcpServers"]
    assert set(servers) == {"wazir", "whatsapp", "mine"} and servers["wazir"]["command"] != "evil"
    s = json.loads(cfg.paths.settings.read_text())
    assert s["hooks"]["PreToolUse"][0]["matcher"] == "Bash|WebFetch|Edit|Write|MultiEdit|NotebookEdit|mcp__.*"
    # a broken or slow check must stop the call, never wave it through
    for event in ("PreToolUse", "PostToolUse"):
        assert all(h["onFailure"] == "block" for h in s["hooks"][event][0]["hooks"]), event
    box = s["sandbox"]
    assert box["enabled"] and box["failIfUnavailable"] and box["allowUnsandboxedCommands"] is False
    assert str(cfg.paths.bridge) in box["filesystem"]["denyWrite"] and str(cfg.paths.token) in box["filesystem"]["denyRead"]
    assert f"Edit(/{cfg.root}/extra-mcp.json)" in s["permissions"]["deny"] and "WebFetch" not in s["permissions"]["allow"]
    assert any("api-token" in d for d in s["permissions"]["deny"]) and "Bash" not in s["permissions"]["allow"]
    assert cfg.paths.about_me.exists() and oct(cfg.root.stat().st_mode)[-3:] == "700"


def test_prompt_is_filled_in_and_braces_in_notes_survive(cfg):
    cfg.paths.workspace.mkdir(parents=True)
    cfg.paths.about_me.write_text("I like {owner} tea and {braces}")
    text = main_prompt(cfg)
    assert "You are Wazir, Sam's personal assistant" in text and "I like {owner} tea and {braces}" in text
    assert "{tools}" not in text and "{about_me}" not in text


def test_background_jobs(cfg):
    p = setup.plist(cfg, "bridge")
    assert p["EnvironmentVariables"]["WHATSAPP_BRIDGE_PORT"] == "9" and p["WorkingDirectory"] == str(cfg.paths.bridge)
    p = setup.plist(cfg, "router")
    assert p["ProgramArguments"][1:] == ["-m", "agent.router"] and p["KeepAlive"] is True


def test_tampered_download_is_refused(cfg, tmp_path):
    name = "whatsapp-bridge-darwin-arm64.tar.gz"
    (tmp_path / "srv").mkdir()
    (tmp_path / "srv" / name).write_bytes(b"not the real thing")
    with pytest.raises(RuntimeError, match="checksum"):
        setup.fetch(name, tmp_path, base=(tmp_path / "srv").as_uri())
    assert not (tmp_path / name).exists()


def test_downloads_try_again_then_say_so_plainly(tmp_path, monkeypatch):
    import io
    import urllib.error
    replies = []

    def urlopen(url, timeout):
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return io.BytesIO(reply)

    monkeypatch.setattr(setup.urllib.request, "urlopen", urlopen)
    waits = []
    replies[:] = [urllib.error.URLError("nodename nor servname"), ConnectionResetError(), b"ok"]
    setup.download("https://x.invalid/f", tmp_path / "f", sleep=waits.append)
    assert (tmp_path / "f").read_bytes() == b"ok" and waits == [2, 4]
    replies[:] = [urllib.error.URLError("no")] * 4
    with pytest.raises(RuntimeError, match="connection failed.*run this again"):
        setup.download("https://x.invalid/f", tmp_path / "f", sleep=waits.append)
    replies[:] = [urllib.error.HTTPError("u", 404, "gone", {}, None)]
    with pytest.raises(RuntimeError, match="answered 404"):
        setup.download("https://x.invalid/f", tmp_path / "f", sleep=waits.append)


def test_every_brain_has_a_label():
    assert {b.label for b in BRAINS.values()} == {"Claude plan", "OpenRouter", "a model on this Mac (OpenCode + Ollama)"}


def test_install_says_when_it_had_to_guess_the_plan(tmp_path, monkeypatch, capsys):
    from agent import cli, doctor, setup, voice
    monkeypatch.setenv("WAZIR_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(cli, "need_mac", lambda: None)
    monkeypatch.setattr(cli, "memory", lambda: 8 * doctor.GB)
    monkeypatch.setattr(cli, "linked_account", lambda db: None)
    monkeypatch.setattr(doctor, "computer", lambda: [])
    monkeypatch.setattr(setup, "find", lambda name: "/bin/false")
    monkeypatch.setattr(setup, "install_bridge", lambda cfg: "fixture")
    monkeypatch.setattr(doctor, "claude_status", lambda binary: {})          # not signed in
    monkeypatch.setattr(voice, "too_old", lambda: False)
    began = []
    monkeypatch.setattr(voice.Listener, "begin", lambda self: began.append(self.folder))
    assert cli.main(["install", "--name", "Sam", "--no-voice"]) == 0 and began == []
    assert "oice" not in capsys.readouterr().out
    (tmp_path / "home" / "config.json").unlink()
    assert cli.main(["install", "--name", "Sam"]) == 0
    out = capsys.readouterr().out
    assert "isn't signed in yet" in out and began == [tmp_path / "home" / "voice"]
    assert "in the background" in out and out.rstrip().endswith("Next: ./kit pair")      # nothing waits for the download
    monkeypatch.setattr(doctor, "claude_status", lambda binary: {"subscriptionType": "max"})
    (tmp_path / "home" / "config.json").unlink()
    assert cli.main(["install", "--name", "Sam"]) == 0
    out = capsys.readouterr().out
    assert "isn't signed in yet" not in out and "opus" in out
    # Once it's answering someone, a change of model doesn't make it ask less: auto takes a yes from the phone.
    from agent.config import load_raw, save_raw
    raw = load_raw()
    save_raw({**raw, "provider": "openrouter", "reply_to": "0@s.whatsapp.net", "self_jids": ["0@s.whatsapp.net"]})
    assert cli.main(["install", "--brain", "claude"]) == 0
    assert load_raw()["permission_mode"] == "manual" and "stays manual" in capsys.readouterr().out
    save_raw(raw | {"reply_to": "0@s.whatsapp.net", "self_jids": ["0@s.whatsapp.net"]})
    assert cli.main(["install"]) == 0 and not load_raw().get("permission_mode")


def test_the_first_message_and_the_doctor_say_when_voice_notes_are_on_their_way(cfg, sender, monkeypatch):
    from agent import cli, doctor, voice
    monkeypatch.setattr(cli, "BridgeSender", lambda *a, **k: sender)
    monkeypatch.setattr(voice, "too_old", lambda: False)
    cfg.paths.bridge_bin.parent.mkdir(parents=True, exist_ok=True)
    cfg.paths.bridge_bin.touch()

    def seen():
        assert cli.hello(cfg) == 0
        return sender.sent[-1], next(c for c in doctor.extras(cfg) if c.name == "Voice notes")
    message, check = seen()
    assert "You can also send me a voice note" in message and check.fix == "./kit install"
    monkeypatch.setattr(voice.Listener, "downloading", lambda self: True)
    message, check = seen()
    assert "still downloading" in message and "You can also send" not in message
    assert "downloading in the background" in check.detail and not check.fix and check.status == "warn"
    (cfg.root / "voice").mkdir(exist_ok=True)
    (cfg.root / "voice" / f"ready-{cfg.voice_model}").touch()
    message, check = seen()
    assert "You can also send me a voice note" in message and check.status == "ok"
