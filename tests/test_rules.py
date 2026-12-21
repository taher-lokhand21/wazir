from agent.bridge import Msg
from agent.rules import is_command, parse, route
from tests.conftest import FIXTURE_LID, FIXTURE_RECIPIENT

SELF = frozenset({FIXTURE_RECIPIENT, FIXTURE_LID})


def msg(content, chat=FIXTURE_RECIPIENT, from_me=True, media=""):
    return Msg(1, "m1", chat, content, "t", from_me, media)


def test_plain_self_message_is_command():
    assert is_command(msg("move my 3pm by 30 min"), SELF)
    assert is_command(msg("move my 3pm by 30 min", chat=FIXTURE_LID), SELF)


def test_other_chats_and_inbound_are_ignored():
    assert not is_command(msg("hi", chat="someone@example.invalid"), SELF)
    assert not is_command(msg("hi", from_me=False), SELF)


def test_agent_own_replies_are_ignored():
    assert not is_command(msg("🤖 done"), SELF)
    assert not is_command(msg("  🤖 (1/2) long reply"), SELF)


def test_empty_text_without_media_is_ignored_but_media_counts():
    assert not is_command(msg("   "), SELF)
    assert is_command(msg("", media="image"), SELF)


def test_control_commands():
    i = parse("/stop 12", [])
    assert (i.kind, i.command) == ("control", "/stop")
    assert parse("/STATUS", []).command == "/status"


def test_yes_without_pending_approval_goes_to_claude():
    i = parse("yes", [])
    assert i.kind == "task" and i.text == "yes"


def test_bare_yes_answers_single_pending():
    i = parse("Yes!", ["K7Q2"])
    assert (i.kind, i.code, i.decision) == ("approval", "K7Q2", "allow")


def test_bare_yes_with_several_pending_is_ambiguous():
    assert parse("y", ["K7Q2", "ABCD"]).kind == "ambiguous_approval"


def test_code_with_reason():
    i = parse("n k7q2 wrong recipient, use Mary", ["K7Q2", "ABCD"])
    assert (i.kind, i.code, i.decision, i.text) == ("approval", "K7Q2", "deny", "wrong recipient, use Mary")


def test_always():
    i = parse("always K7Q2", ["K7Q2"])
    assert i.decision == "always"


def test_sentence_starting_with_no_is_a_task_not_a_denial():
    i = parse("no worries, move it to Friday instead", ["K7Q2"])
    assert i.kind == "task"


def test_unknown_code_is_a_task():
    assert parse("y ZZZZ", ["K7Q2", "ABCD"]).kind == "task"



def test_prefixes_pick_a_lane():
    assert route("fast: weather?") == ("fast", "weather?", True)
    assert route("deep: is my flight on time?") == ("main", "is my flight on time?", True)
    assert route("Fast food near me") == ("main", "Fast food near me", False)


def test_replying_to_the_agent_goes_to_main():
    assert route("and the cheaper one?", "🤖 Found 3 flights") == ("main", "and the cheaper one?", True)
    assert route("plain message", "") == ("main", "plain message", False)
