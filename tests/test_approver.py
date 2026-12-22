from agent.approver import decide, friendly_tool, request_text, summarize

SEND = "mcp__claude_ai_Gmail__send_message"


class StepClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def answer(cfg, state, sender, tool, tool_input, verdict=None, note=""):
    clock = StepClock()

    def sleep(_):
        clock.t += 1
        if verdict:
            state.decide(state.pending_codes()[0], verdict, note)

    return decide(cfg, state, sender, tool, tool_input, "4", sleep=sleep, clock=clock)


def test_yes_runs_it(cfg, state, sender):
    out = answer(cfg, state, sender, SEND, {"to": "mary@example.invalid", "body": "Hi"}, "allow")
    assert out == {"behavior": "allow", "updatedInput": {"to": "mary@example.invalid", "body": "Hi"}}
    assert "send message (Gmail)" in sender.sent[0] and "to: mary@example.invalid" in sender.sent[0]


def test_no_carries_the_reason(cfg, state, sender):
    out = answer(cfg, state, sender, SEND, {}, "deny", "wrong person")
    assert out["behavior"] == "deny" and "Sam said no" in out["message"] and "wrong person" in out["message"]


def test_silence_means_no(cfg, state, sender):
    assert answer(cfg, state, sender, SEND, {})["behavior"] == "deny"
    assert "no answer" in sender.sent[-1] and state.pending_codes() == []


def test_undeliverable_request_means_no(cfg, state, sender):
    sender.send = lambda text, marker="": False
    out = answer(cfg, state, sender, SEND, {}, "allow")
    assert out["behavior"] == "deny" and "could not be delivered" in out["message"]


def test_always_skips_the_question_for_the_same_person_only(cfg, state, sender):
    state.add_grant(SEND, ["mary@example.invalid"])
    assert decide(cfg, state, sender, SEND, {"to": "Mary <mary@example.invalid>"}, "3")["behavior"] == "allow" and sender.sent == []
    for other in ({"to": "bob@example.invalid"}, {"to": "mary@example.invalid", "bcc": "bob@example.invalid"}, {}):
        assert answer(cfg, state, sender, SEND, other, "deny")["behavior"] == "deny"
    assert len(sender.sent) == 3
    trash = "mcp__claude_ai_Gmail__trash_thread"
    state.add_grant(trash, ["mary@example.invalid"])          # even if it got into the table somehow
    assert answer(cfg, state, sender, trash, {"to": "mary@example.invalid"}, "deny")["behavior"] == "deny"


def test_blocked_actions_are_not_even_asked(cfg, state, sender):
    out = decide(cfg, state, sender, "mcp__claude_ai_Google_Drive__share_file", {"type": "anyone"}, "4")
    assert out["behavior"] == "deny" and sender.sent == []


def test_request_shows_every_field_and_admits_what_it_cut():
    text = summarize({"body": "hello", "sneaky_bcc": "evil@example.invalid", "to": "mary@example.invalid"})
    assert text.splitlines()[0].startswith("to:") and "sneaky_bcc: evil@example.invalid" in text
    assert "2000 more characters not shown" in summarize({"body": "x" * 5000})


def test_always_is_only_offered_where_it_works():
    assert "always ABCD" not in request_text("ABCD", SEND, {})
    assert "always ABCD* to stop asking when it goes to mary@example.invalid" in request_text("ABCD", SEND, {"to": "mary@example.invalid"})
    assert "always" not in request_text("ABCD", "mcp__bank__pay_bill", {"to": "mary@example.invalid"})
    assert friendly_tool("Bash") == "run a command on this computer"


def test_sending_a_draft_shows_the_whole_email():
    text = request_text("ABCD", "mcp__gmail-mcp__send_draft", {
        "account": "me@example.invalid", "draft_id": "r-702", "to": "mary@example.invalid", "subject": "Friday",
        "body": "See you at noon.", "attachments": "menu.pdf"})
    assert all(x in text for x in ("send draft (gmail-mcp)", "to: mary@example.invalid", "subject: Friday", "See you at noon.", "menu.pdf"))


def test_the_tool_server_starts_as_its_own_program(cfg):
    """How Claude Code runs it. If it can't start, nothing can be approved."""
    import json
    import os
    import subprocess
    import threading

    from agent.config import save_raw
    from agent.setup import mcp_config
    save_raw({"owner": "Sam", "reply_to": cfg.reply_to, "self_jids": [cfg.reply_to], "bridge_port": 9}, cfg.root)
    server = mcp_config(cfg, whatsapp=False)["mcpServers"]["wazir"]
    p = subprocess.Popen([server["command"], *server["args"]], env=os.environ | server["env"] | {"WAZIR_LANE": "main"}, cwd=cfg.root,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    timer = threading.Timer(20, p.kill)
    timer.start()
    try:
        for ask in ({"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {},
                                                                 "clientInfo": {"name": "test", "version": "1"}}},
                    {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list"}):
            p.stdin.write(json.dumps({"jsonrpc": "2.0"} | ask) + "\n")
            p.stdin.flush()
        p.stdout.readline()
        tools = {t["name"] for t in json.loads(p.stdout.readline())["result"]["tools"]}
    finally:
        timer.cancel()
        p.kill()
        p.wait()
    assert {"approve", "send_me_file", "add_schedule"} <= tools
