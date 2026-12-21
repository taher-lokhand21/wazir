"""The 🤖 reaction: every message the router takes as a command gets one, so
you can see from your phone that the agent is up and has it."""
from agent.bridge import BridgeSender, Msg
from tests.conftest import FIXTURE_LID, FIXTURE_RECIPIENT, NOW_STR
from tests.test_router import make

OTHER_CHAT = "999999999999999@lid"


def msg(chat=FIXTURE_LID, mid="ABC123"):
    return Msg(1, mid, chat, "hi", NOW_STR, True, "")


def test_react_posts_chat_message_id_and_robot():
    calls = []
    s = BridgeSender("http://127.0.0.1:9", FIXTURE_RECIPIENT, react_chats=frozenset({FIXTURE_LID}),
                     post=lambda url, payload: calls.append((url, payload)) or {"success": True})
    assert s.react(msg())
    assert calls == [("http://127.0.0.1:9/api/react",
                      {"chat_jid": FIXTURE_LID, "message_id": "ABC123", "emoji": "🤖"})]


def test_react_refuses_any_chat_but_the_self_chat():
    calls = []
    s = BridgeSender("http://127.0.0.1:9", FIXTURE_RECIPIENT, react_chats=frozenset({FIXTURE_LID}),
                     post=lambda url, payload: calls.append(payload) or {"success": True})
    assert s.react(msg(chat=OTHER_CHAT)) is False
    assert calls == []
    assert s.react(msg(chat=FIXTURE_RECIPIENT))       # the reply recipient is always allowed


def test_react_failure_is_reported_not_raised():
    def boom(url, payload):
        raise OSError("bridge down")
    s = BridgeSender("http://127.0.0.1:9", FIXTURE_RECIPIENT, post=boom)
    assert s.react(msg(chat=FIXTURE_RECIPIENT)) is False


def test_every_command_gets_a_robot_before_anything_else(cfg, state, reader, sender):
    r, spawned, _ = make(cfg, state, reader, sender)
    reader.add("what's on my calendar tomorrow?")
    r.poll_once()
    assert sender.reactions == [("m1", "🤖")]
    assert sender.order[:2] == ["react:m1", "send:On it."]
    reader.add("/status")
    reader.add("and thursday?")
    r.poll_once()
    assert sender.reactions == [("m1", "🤖"), ("m2", "🤖"), ("m3", "🤖")]


def test_media_message_is_reacted_to_before_the_download(cfg, state, reader, sender):
    seen = []
    sender.download = lambda m: seen.append(list(sender.reactions)) or "/fixture/media/x"
    r, _, _ = make(cfg, state, reader, sender)
    reader.add("", media="image")
    r.poll_once()
    assert seen == [[("m1", "🤖")]]


def test_ignored_messages_get_no_robot(cfg, state, reader, sender):
    r, spawned, _ = make(cfg, state, reader, sender)
    reader.add("🤖 a reply the agent sent")
    reader.add("from someone else", from_me=False)
    reader.add("not the self chat", chat=OTHER_CHAT)
    reader.add("typed on WhatsApp Web", device=55)
    reader.add("too old", ts="2026-11-26 01:00:00-08:00")
    r.poll_once()
    assert sender.reactions == []
    assert spawned == []


def test_a_failed_reaction_never_blocks_the_message(cfg, state, reader, sender):
    def broken(m, emoji="🤖"):
        raise OSError("bridge has no /api/react yet")
    sender.react = broken
    r, spawned, _ = make(cfg, state, reader, sender)
    reader.add("check me in for my flight")
    r.poll_once()
    assert len(spawned) == 1 and sender.sent == ["On it."]
