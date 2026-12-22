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
    assert "2006 more characters not shown" in summarize({"body": "x" * 5000})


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
