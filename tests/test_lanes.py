"""Quick lane, prewarming and starting fresh. Fake Claude processes and a fixture recipient only."""
import json
from dataclasses import replace

from agent.approver import LANE_REFUSAL, decide
from agent.config import FAST_MARKER, MARKER
from agent.router import Router, strip_marker
from agent.runner import Conversation, fast_lane
from tests.test_router import Clock, FakeClaude, settle

LATER = "2026-11-26 05:00:30-08:00"     # 2 h after NOW_STR


def lanes_cfg(cfg, **over):
    return replace(cfg, prewarm=True, quick_lane=True, **over)


def make(cfg, state, reader, sender, monkeypatch=None, **over):
    cfg = lanes_cfg(cfg, **over)
    clock = Clock()
    spawned = {"main": [], "fast": []}

    def spawner(name):
        def spawn(cmd):
            spawned[name].append(FakeClaude(cmd))
            return spawned[name][-1]
        return spawn

    conv = Conversation(cfg, state, spawn=spawner("main"), clock=clock)
    fast = Conversation(cfg, state, spawn=spawner("fast"), clock=clock, lane=fast_lane(cfg), prompt=lambda: "PROMPT+FAST")
    r = Router(cfg, state, reader, sender, conv, clock=clock, fast=fast)
    r.bootstrap()
    return r, spawned, clock


def answer(proc, text, session="sess-A", ctx=None):
    if ctx:
        proc.emit({"type": "assistant", "message": {"content": [{"type": "text", "text": text}],
                                                    "usage": {"input_tokens": 10, "cache_read_input_tokens": ctx - 10}}})
    proc.result(text, session=session)


def test_approver_refuses_everything_in_the_fast_lane(cfg, state, sender):
    out = decide(cfg, state, sender, "mcp__whatsapp__send_message", {"recipient": "x"}, "7", lane_name="fast")
    assert out == {"behavior": "deny", "message": LANE_REFUSAL} and "ESCALATE" in LANE_REFUSAL
    assert sender.sent == [] and state.pending_codes() == []


# prewarm

def test_both_lanes_are_warm_before_the_first_message(cfg, state, reader, sender):
    r, spawned, _ = make(cfg, state, reader, sender)
    r.poll_once()
    assert len(spawned["main"]) == 1 and len(spawned["fast"]) == 1
    assert spawned["main"][0].stdin.lines == [] and sender.sent == []
    reader.add("send Mary the deck")
    r.poll_once()
    assert spawned["main"][0].sent_texts() == ["send Mary the deck"]
    assert sender.sent == []                      # warm: no "On it."
    assert len(spawned["main"]) == 1


def test_warm_process_that_dies_unused_backs_off(cfg, state, reader, sender):
    r, spawned, clock = make(cfg, state, reader, sender)
    r.poll_once()
    spawned["main"][0].exit(1)
    settle(r, lambda: r.conv.failures == 1)
    r.poll_once()
    assert len(spawned["main"]) == 1              # not straight back up
    clock.t += 61
    r.poll_once()
    assert len(spawned["main"]) == 2


def test_unused_warm_process_is_refreshed_after_max_age(cfg, state, reader, sender):
    r, spawned, clock = make(cfg, state, reader, sender)
    r.poll_once()
    clock.t += cfg.prewarm_max_age_s + 1
    r.poll_once()
    assert spawned["main"][0].code == -15 and len(spawned["main"]) == 2


# routing

def test_quick_question_goes_to_the_fast_lane(cfg, state, reader, sender):
    r, spawned, _ = make(cfg, state, reader, sender)
    r.poll_once()
    reader.add("what's on my calendar tomorrow?")
    r.poll_once()
    fast = spawned["fast"][0]
    assert fast.sent_texts() == ["what's on my calendar tomorrow?"]
    assert spawned["main"][0].stdin.lines == []
    answer(fast, "• 10am HVAC repair\n• 1pm design review")
    assert settle(r, lambda: sender.sent)
    assert sender.sent == ["• 10am HVAC repair\n• 1pm design review"] and sender.markers == [FAST_MARKER]
    assert state.task(1)["status"] == "done" and state.task(1)["prompt"].startswith("[fast] ")


def test_escalate_hands_the_original_message_to_main(cfg, state, reader, sender):
    r, spawned, _ = make(cfg, state, reader, sender)
    r.poll_once()
    reader.add("is the noodle place open tonight?")
    r.poll_once()
    answer(spawned["fast"][0], "ESCALATE")
    assert settle(r, lambda: spawned["main"][0].stdin.lines)
    assert spawned["main"][0].sent_texts() == ["is the noodle place open tonight?"]
    assert state.task(1)["status"] == "escalated" and state.task(2)["status"] == "running"
    assert sender.sent == []                      # The owner never sees ESCALATE
    answer(spawned["main"][0], "Yes, until 10pm.")
    assert settle(r, lambda: sender.sent == ["Yes, until 10pm."]) and sender.markers == [MARKER]


def test_fast_lane_crash_or_timeout_goes_to_main(cfg, state, reader, sender):
    r, spawned, clock = make(cfg, state, reader, sender)
    r.poll_once()
    reader.add("any new emails from Priya?")
    r.poll_once()
    clock.t += cfg.quick_timeout_s + 1
    r.poll_once()
    assert spawned["fast"][0].code == -15
    assert spawned["main"][0].sent_texts() == ["any new emails from Priya?"]
    assert state.task(1)["status"] == "escalated"
    reader.add("did Omar reply?")
    r.poll_once()
    fast = spawned["fast"][-1]
    assert fast.sent_texts() == ["did Omar reply?"]
    fast.exit(1)
    assert settle(r, lambda: len(spawned["main"][0].stdin.lines) == 2)
    assert "did Omar reply?" in spawned["main"][0].sent_texts()[-1]


def test_follow_up_right_after_a_main_reply_stays_with_main(cfg, state, reader, sender):
    r, spawned, clock = make(cfg, state, reader, sender)
    r.poll_once()
    reader.add("research flights to Lisbon in March")
    r.poll_once()
    answer(spawned["main"][0], "TAP $1,240 nonstop.")
    settle(r, lambda: sender.sent)
    reader.add("what time does it land?")
    r.poll_once()
    assert spawned["main"][0].sent_texts()[-1] == "what time does it land?"
    assert spawned["fast"][0].stdin.lines == []
    answer(spawned["main"][0], "9:40pm.")
    settle(r, lambda: len(sender.sent) == 2)
    clock.t += cfg.followup_s + 1
    reader.add("what's the weather in Lisbon?")
    r.poll_once()
    assert spawned["fast"][0].sent_texts() == ["what's the weather in Lisbon?"]


def test_quick_question_while_main_is_busy_goes_to_fast(cfg, state, reader, sender):
    r, spawned, _ = make(cfg, state, reader, sender)
    r.poll_once()
    reader.add("order the headphones")
    r.poll_once()
    reader.add("when is my flight tomorrow?")
    reader.add("actually make it two pairs")
    r.poll_once()
    assert spawned["fast"][0].sent_texts() == ["when is my flight tomorrow?"]
    assert spawned["main"][0].sent_texts() == ["order the headphones", "actually make it two pairs"]
    assert sender.sent == ["Got it, adding that to what I'm working on."]


def test_prefixes_force_a_lane(cfg, state, reader, sender):
    r, spawned, _ = make(cfg, state, reader, sender)
    r.poll_once()
    reader.add("fast: summarize my unread email")
    reader.add("deep: what's on my calendar tomorrow?")
    r.poll_once()
    assert spawned["fast"][0].sent_texts() == ["summarize my unread email"]
    assert spawned["main"][0].sent_texts() == ["what's on my calendar tomorrow?"]


def test_reply_to_a_quick_answer_goes_to_main_with_the_quote(cfg, state, reader, sender):
    r, spawned, _ = make(cfg, state, reader, sender)
    r.poll_once()
    reader.add("what's on my calendar tomorrow?", quoted=f"{FAST_MARKER} • 1pm design review")
    r.poll_once()
    sent = spawned["main"][0].sent_texts()[0]
    assert sent.endswith("what's on my calendar tomorrow?")
    assert '[Router note: Sam is replying to this earlier message: "• 1pm design review"]' in sent


def test_main_hears_about_the_quick_exchange_once(cfg, state, reader, sender):
    r, spawned, _ = make(cfg, state, reader, sender)
    r.poll_once()
    reader.add("when is my flight tomorrow?")
    r.poll_once()
    answer(spawned["fast"][0], "UA 1234, 8:05am from gate 4.")
    settle(r, lambda: sender.sent)
    reader.add("book me a car to the airport")
    r.poll_once()
    first = spawned["main"][0].sent_texts()[0]
    assert '"when is my flight tomorrow?"' in first and "UA 1234, 8:05am from gate 4." in first
    assert first.endswith("book me a car to the airport")
    reader.add("make it an XL")
    r.poll_once()
    assert spawned["main"][0].sent_texts()[1] == "make it an XL"


def test_fast_lane_recycles_after_its_turn_budget(cfg, state, reader, sender):
    r, spawned, clock = make(cfg, state, reader, sender, quick_turns=2)
    r.poll_once()
    for i, q in enumerate(["what's on my cal today?", "weather in Austin?"]):
        reader.add(q)
        r.poll_once()
        answer(spawned["fast"][0], f"answer {i}")
        settle(r, lambda: len(sender.sent) == i + 1)
        clock.t += cfg.followup_s + 1
    r.poll_once()
    assert spawned["fast"][0].code == -15 and len(spawned["fast"]) == 2
    assert spawned["fast"][1].stdin.lines == []


# rotation

def test_main_rotates_after_two_quiet_hours_and_points_at_the_old_transcript(cfg, state, reader, sender):
    r, spawned, clock = make(cfg, state, reader, sender)
    r.poll_once()
    reader.add("draft the launch memo")
    r.poll_once()
    answer(spawned["main"][0], "Drafted.", session="sess-A")
    settle(r, lambda: sender.sent)
    assert state.get("main_session") == "sess-A"
    clock.t += cfg.rotate_idle_s + 1
    r.poll_once()
    assert spawned["main"][0].code == -15 and len(spawned["main"]) == 2
    assert "--resume" not in spawned["main"][1].cmd and state.get("main_session") is None
    reader.add("send it to Priya", ts=LATER)
    r.poll_once()
    first = spawned["main"][1].sent_texts()[0]
    assert "fresh conversation" in first and "sess-A.jsonl" in first
    assert 'The last message there' in first and '"draft the launch memo"' in first
    assert "Drafted." not in first                 # only the owner's own words are carried over
    assert first.endswith("send it to Priya")
    reader.add("thanks", ts=LATER)
    r.poll_once()
    assert spawned["main"][1].sent_texts()[1] == "thanks"


def test_main_rotates_when_big_and_quiet_but_not_mid_conversation(cfg, state, reader, sender):
    r, spawned, clock = make(cfg, state, reader, sender)
    r.poll_once()
    reader.add("go through the photo library")
    r.poll_once()
    answer(spawned["main"][0], "Done.", ctx=130_000)
    settle(r, lambda: sender.sent)
    assert state.get("main_ctx") == "130000"
    clock.t += 5 * 60
    r.poll_once()
    assert len(spawned["main"]) == 1               # big, but he may still be mid-thread
    clock.t += cfg.rotate_ctx_idle_s
    r.poll_once()
    assert len(spawned["main"]) == 2 and state.get("main_ctx") is None


def test_no_rotation_while_main_is_working(cfg, state, reader, sender):
    r, spawned, clock = make(cfg, state, reader, sender)
    state.set("main_session", "sess-A")
    state.set("main_ctx", "400000")
    r._remember("main", user="find the receipt")          # active just now
    r.poll_once()
    reader.add("order the headphones")
    r.poll_once()
    clock.t += 10 * 60
    r.poll_once()
    assert spawned["main"][-1].code is None and state.get("main_session") == "sess-A"


def test_old_session_without_a_measurement_rotates_by_file_size(cfg, state, reader, sender, monkeypatch, tmp_path):
    big = tmp_path / "sess-OLD.jsonl"
    big.write_bytes(b"x" * (Router.BIG_TRANSCRIPT_BYTES + 1))
    monkeypatch.setattr("agent.runner.session_file", lambda cfg, sid: tmp_path / f"{sid}.jsonl")
    state.set("main_session", "sess-OLD")
    r, spawned, clock = make(cfg, state, reader, sender)
    r._remember("main", user="R u online")
    clock.t += 61
    r.poll_once()
    assert state.get("main_session") is None
    assert "--resume" not in spawned["main"][-1].cmd


def test_small_recent_session_is_resumed_warm(cfg, state, reader, sender):
    state.set("main_session", "sess-A")
    r, spawned, clock = make(cfg, state, reader, sender)
    r._remember("main", user="hi")
    r.poll_once()
    cmd = spawned["main"][0].cmd
    assert cmd[cmd.index("--resume") + 1] == "sess-A"


# control

def test_status_and_stop_cover_both_lanes(cfg, state, reader, sender):
    r, spawned, _ = make(cfg, state, reader, sender)
    r.poll_once()
    reader.add("/status")
    r.poll_once()
    assert sender.sent[-1] == "Running on Claude plan, sonnet"
    reader.add("what's on my calendar tomorrow?")
    reader.add("send Mary the deck")
    r.poll_once()
    reader.add("/stop")
    r.poll_once()
    assert spawned["fast"][0].code == -15 and spawned["main"][0].code == -15
    assert state.task(1)["status"] == state.task(2)["status"] == "stopped"
    assert r.fast_pending == {}


def test_new_clears_carry_over_and_context(cfg, state, reader, sender):
    r, spawned, _ = make(cfg, state, reader, sender)
    state.set("main_session", "sess-A")
    state.set("main_ctx", "200000")
    state.set("carry_over", json.dumps({"session": "sess-0", "user": "x", "at": 1}))
    reader.add("/new")
    r.poll_once()
    assert all(state.get(k) is None for k in ("main_session", "main_ctx", "carry_over"))


def test_reply_markers_are_not_doubled():
    assert strip_marker(f"{MARKER} Done.") == "Done."
    assert strip_marker(f"{FAST_MARKER} 3 meetings") == "3 meetings"
    assert strip_marker("plain") == "plain"


def test_a_bare_sent_goes_nowhere_only_when_passages_just_went_out(cfg, state, reader, sender):
    r, spawned, clock = make(cfg, state, reader, sender)
    r.say("SENT", FAST_MARKER)
    assert "ask again" in sender.sent.pop()       # nothing was sent, so silence would leave the owner waiting
    state.set("passages_at", str(clock()))
    r.say("*SENT*")
    assert sender.sent == []
    r.say("Sent it to Priya.")
    assert sender.sent == ["Sent it to Priya."]
