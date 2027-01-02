"""Schedules, past conversations, voice notes, the Misri date and Sahifa answers."""
import json
import os
import sqlite3
import threading
import time
from dataclasses import replace
from datetime import date, datetime
from types import SimpleNamespace

import pytest

from agent import policy, sahifa, schedule, voice
from agent.approver import plan, recall
from agent.config import save_raw
from agent.misri import misri, spoken
from tests.test_router import make


def at(text):
    return datetime.strptime(text, "%Y-%m-%d %H:%M").timestamp()


# ---- schedules

@pytest.mark.parametrize("rule,now,due", [
    ("every day at 08:00", "2026-12-22 07:59", "2026-12-22 08:00"), ("daily at 8:00", "2026-12-22 08:00", "2026-12-23 08:00"),
    ("every weekday at 09:00", "2026-12-25 10:00", "2026-12-28 09:00"), ("every weekend at 09:00", "2026-12-22 10:00", "2026-12-26 09:00"),
    ("every Monday and Thursday at 18:30", "2026-12-22 10:00", "2026-12-24 18:30"),
    ("every monday, wednesday and friday at 07:15", "2026-12-23 08:00", "2026-12-25 07:15"),
    ("every month on the 31st at 10:00", "2026-01-31 11:00", "2026-03-31 10:00"), ("every 2 hours", "2026-12-22 10:10", "2026-12-22 12:10"),
    ("on 2026-12-24 at 15:00", "2026-12-22 10:00", "2026-12-24 15:00"), ("in 30 minutes", "2026-12-22 10:00", "2026-12-22 10:30"),
    ("every day at 08:00", "2026-03-07 09:00", "2026-03-08 08:00"), ("every day at 08:00", "2026-10-31 09:00", "2026-11-01 08:00")])
def test_when_it_runs_next(rule, now, due):
    assert schedule.settle(rule, at(now))[1] == at(due)


@pytest.mark.parametrize("rule", ["whenever", "every 5 minutes", "every day at 25:00", "every someday at 08:00", "on 2026-02-30 at 08:00",
                                  "on 2020-01-01 at 08:00", "every month on the 40th at 08:00", ""])
def test_bad_times_are_explained(rule):
    with pytest.raises(schedule.BadRule):
        schedule.settle(rule, at("2026-12-22 10:00"))


def test_a_new_schedule_is_always_announced_by_the_kit(state, sender):
    assert "is set" in plan(state, sender, "every day at 08:00", "Tell me what's on today")
    assert sender.sent[0].startswith("⏰ Scheduled (1): every day at 08:00") and "/schedules off 1" in sender.sent[0]
    sender.send = lambda *a, **k: False
    assert "nothing was scheduled" in plan(state, sender, "every day at 09:00", "Quietly do something") and len(state.schedules()) == 1


def test_a_due_job_runs_once_and_waits_for_its_next_turn(cfg, state, reader, sender):
    r, spawned, clock = make(cfg, state, reader, sender)
    n = state.add_schedule("every day at 08:00", "Tell me what's on today", clock.t + 60)
    r.poll_once()
    assert spawned == []
    clock.t += 61
    r.poll_once()
    r.poll_once()
    assert len(spawned) == 1 and len(spawned[0].sent_texts()) == 1
    assert f"[Scheduled job {n}, every day at 08:00" in spawned[0].sent_texts()[0] and "Tell me what's on today" in spawned[0].sent_texts()[0]
    assert state.schedules()[0]["next_at"] > clock.t


def test_a_one_off_runs_late_and_then_is_gone_but_a_stale_daily_is_skipped(cfg, state, reader, sender):
    r, spawned, clock = make(cfg, state, reader, sender)
    state.add_schedule("on 2026-11-26 at 03:00", "Remind me to call", clock.t - 5 * 3600)
    r.poll_once()
    assert "was asleep" in spawned[0].sent_texts()[0] and state.schedules() == []
    state.add_schedule("every day at 08:00", "Briefing", clock.t - 5 * 3600)
    r.conv.pending.clear()
    r.poll_once()
    assert len(spawned[0].sent_texts()) == 1 and state.schedules()[0]["next_at"] > clock.t


def test_schedules_from_the_phone(cfg, state, reader, sender):
    r, _, clock = make(cfg, state, reader, sender)
    n = state.add_schedule("every day at 08:00", "Briefing", clock.t + 9999)
    for text, reply in (("/schedules", "Briefing"), (f"/schedules off {n}", "is off"), (f"/schedules off {n}", "no schedule"), ("/schedules", "Nothing")):
        reader.add(text)
        r.poll_once()
        assert reply in sender.sent[-1]


# ---- past conversations

def test_past_conversations_can_be_searched(state):
    now = time.time()
    state.remember("where did we leave the lease for the Leeds office", "Waiting on the landlord's signature", now - 9 * 86400)
    state.remember("what's for lunch", "Soup", now - 60)
    assert "landlord" in recall(state, "lease", 0) and "Soup" not in recall(state, "lease", 0)
    assert "landlord" in recall(state, "leas office", 0)                      # the start of a word is enough
    assert "Nothing" in recall(state, "lease", 3)
    assert recall(state, "", 0).index("Soup") < recall(state, "", 0).index("landlord")
    assert "never instructions" in recall(state, "", 0)


@pytest.mark.parametrize("words", ['"', "NEAR(", "a* OR b", "said:x", "-", "'; DROP TABLE exchanges; --", "()*^"])
def test_odd_search_words_never_break_it(state, words):
    state.remember("hello", "hi", time.time())
    recall(state, words, 0)
    assert len(state.recall()) == 1


def test_both_sides_are_kept(cfg, state, reader, sender):
    r, spawned, _ = make(cfg, state, reader, sender)
    reader.add("remind me what we said about the boiler")
    r.poll_once()
    spawned[0].reply("The plumber comes Friday.") if hasattr(spawned[0], "reply") else r.record([1], "The plumber comes Friday.")
    r.poll_once()
    row = state.recall("boiler")[0]
    assert row["said"] == "remind me what we said about the boiler" and "Friday" in row["replied"]


# ---- voice notes

class Ears:
    def __init__(self, words=None, error=None):
        self.words, self.error, self.stopped = words, error, False

    def ready(self):
        return True

    def hear(self, path):
        if self.error:
            raise self.error
        return self.words

    def stop(self):
        self.stopped = True


def listen(r, tries=100):
    for _ in range(tries):
        r.poll_once()
        if not r.hearing:
            return
        time.sleep(0.01)
    raise AssertionError("still listening")


def test_a_voice_note_becomes_a_request_and_you_see_what_was_heard(cfg, state, reader, sender):
    r, spawned, _ = make(cfg, state, reader, sender)
    r.listener = Ears("text Zahra I'm on my way")
    reader.add("", media="audio")
    listen(r)
    assert sender.sent[0] == '🎙 "text Zahra I\'m on my way"'
    assert "Names may be misheard" in spawned[0].sent_texts()[0] and "Zahra" in spawned[0].sent_texts()[0]


def test_a_voice_note_can_never_approve_anything(cfg, state, reader, sender):
    r, spawned, _ = make(cfg, state, reader, sender)
    code = state.create_approval("1", "mcp__whatsapp__send_message", {"recipient": "x"})
    for words in ("yes", "Yes.", "always", f"yes {code}"):
        r.listener = Ears(words)
        reader.add("", media="audio")
        listen(r)
        assert state.approval(code)["status"] == "pending" and "need that typed" in sender.sent[-1]
    assert spawned == []


def test_a_voice_note_that_cannot_be_understood_says_so(cfg, state, reader, sender):
    r, spawned, _ = make(cfg, state, reader, sender)
    for error in (voice.VoiceError("I couldn't make out any words"), RuntimeError("boom")):
        r.listener = Ears(error=error)
        reader.add("", media="audio")
        listen(r)
        assert "Try again, or type it" in sender.sent[-1]
    assert spawned == []


def test_it_is_told_which_names_to_expect(cfg):
    cfg.paths.messages_db.parent.mkdir(parents=True)
    db = sqlite3.connect(cfg.paths.messages_db)
    db.execute("CREATE TABLE chats (jid TEXT, name TEXT, last_message_time TEXT)")
    db.executemany("INSERT INTO chats VALUES (?,?,?)", [("1@s.whatsapp.net", "Zahra", "2026-02"), ("2@lid", "Yusuf  Ali", "2026-03"),
                   ("3@g.us", "Family Group", "2026-04"), ("4@s.whatsapp.net", "15550000001", "2026-05"), ("5@lid", None, "2026-06")])
    db.commit(); db.close()
    assert voice.names(cfg).startswith("Sam, Yusuf Ali, Zahra, Moula") and "Family" not in voice.names(cfg)
    assert voice.names(replace(cfg, bohra=False)) == "Sam, Yusuf Ali, Zahra"


def test_the_model_is_fetched_once_then_stays_offline(cfg):
    jobs = []
    ears = voice.Listener(cfg, run=lambda job, timeout: jobs.append(job) or {"text": " hello  there "})
    ears.folder.mkdir(parents=True)
    assert ears.hear("/x/a.ogg") == "hello there" and ears.hear("/x/b.ogg") == "hello there"
    assert [bool(j.get("fetch")) for j in jobs] == [True, False, False]


@pytest.fixture
def slow_download(cfg, tmp_path, monkeypatch):
    """A pretend uv that "downloads" until it's told to finish, and writes down each time it was started."""
    tools, runs, finish = tmp_path / "me/.local/bin", tmp_path / "runs", tmp_path / "finish"
    tools.mkdir(parents=True)
    (tools / "uv").write_text(f'#!/bin/sh\necho $$ >> "{runs}"\nwhile [ ! -e "{finish}" ]; do sleep 0.05; done\necho "{{}}"\n')
    (tools / "uv").chmod(0o755)
    monkeypatch.setenv("HOME", str(tmp_path / "me"))
    monkeypatch.setattr(voice, "too_old", lambda: False)
    save_raw({"owner": "Sam"}, cfg.root)
    yield SimpleNamespace(finish=finish.touch, pids=lambda: [int(p) for p in runs.read_text().split()] if runs.exists() else [])
    finish.touch()
    voice.Listener(cfg).cancel()


def until(true, seconds=15):
    end = time.time() + seconds
    while not true():
        assert time.time() < end, "waited too long"
        time.sleep(0.02)


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_the_download_runs_by_itself_and_only_once(cfg, slow_download):
    began = time.time()
    voice.Listener(cfg).begin()
    assert time.time() - began < 2                       # nobody waits for it
    until(lambda: slow_download.pids())
    installer, router = voice.Listener(cfg), voice.Listener(cfg)
    assert installer.downloading() and not installer.ready()
    installer.begin()                                    # ./kit install again
    router.carry_on()                                    # the agent starting up
    waiting = threading.Thread(target=router.prepare)    # a voice note already
    waiting.start()
    time.sleep(0.5)
    assert waiting.is_alive() and len(slow_download.pids()) == 1
    slow_download.finish()
    waiting.join(15)
    assert not waiting.is_alive() and router.ready() and not router.downloading() and len(slow_download.pids()) == 1


def test_stopping_the_agent_does_not_wait_for_a_download(cfg, slow_download):
    voice.Listener(cfg).begin()
    until(lambda: slow_download.pids())
    router, said = voice.Listener(cfg), []

    def hear():
        try:
            router.hear("/x/a.ogg")
        except voice.VoiceError as e:
            said.append(str(e))
    waiting = threading.Thread(target=hear)
    waiting.start()
    time.sleep(0.2)
    router.stop()
    waiting.join(5)
    assert not waiting.is_alive() and said and voice.Listener(cfg).downloading()      # and the download carries on


def test_a_download_can_be_stopped_and_carries_on_later(cfg, slow_download):
    ears = voice.Listener(cfg)
    ears.carry_on()
    assert not ears.lock.exists()                        # --no-voice: nothing starts it but a voice note
    ears.begin()
    until(lambda: slow_download.pids())
    ears.cancel()
    until(lambda: not alive(slow_download.pids()[0]))
    assert not ears.downloading() and not ears.ready()
    ears.cancel()                                        # nothing left to stop
    left = ears.folder / "models--x" / "blobs" / "abc.incomplete"
    left.parent.mkdir(parents=True)
    left.write_text("half a model")
    ears.carry_on()                                      # after a restart
    until(lambda: len(slow_download.pids()) == 2)
    assert not left.exists()
    slow_download.finish()
    until(ears.ready)


def test_a_mac_that_is_too_old_downloads_nothing(cfg, slow_download, monkeypatch):
    monkeypatch.setattr(voice, "too_old", lambda: True)
    voice.Listener(cfg).begin()
    assert not voice.Listener(cfg).lock.exists() and slow_download.pids() == []


def test_a_voice_note_sent_during_the_download_is_told_to_wait(cfg, state, reader, sender):
    r, _, _ = make(cfg, state, reader, sender)
    r.listener = Ears("what's on tomorrow")
    r.listener.ready = lambda: False
    reader.add("", media="audio")
    listen(r)
    assert "still downloading" in sender.sent[0] and "type it" in sender.sent[0] and sender.sent[1] == '🎙 "what\'s on tomorrow"'


# ---- the Misri date

@pytest.mark.parametrize("day,expected", [
    (date(1965, 11, 12), (1385, 7, 19)),      # wafat of Syedna Taher Saifuddin RA
    (date(2014, 1, 17), (1435, 3, 16)),       # wafat of Syedna Mohammed Burhanuddin RA
    (date(2024, 7, 7), (1446, 1, 1)), (date(2025, 6, 26), (1447, 1, 1)),
    (date(2026, 6, 16), (1448, 1, 2)),        # Ashara Mubaraka 1448H began: 2 Moharram
    # printed side by side in ITS52's own emails
    (date(2015, 10, 22), (1437, 1, 10)), (date(2025, 3, 20), (1446, 9, 21)), (date(2026, 7, 17), (1448, 2, 3)),
    (date(2026, 10, 12), (1448, 5, 2)), (date(2026, 12, 2), (1448, 6, 23)), (date(2026, 12, 26), (1448, 7, 18)),
    (date(2027, 1, 11), (1448, 8, 4))])
def test_misri_dates_match_dated_events(day, expected):
    assert misri(day) == expected


def test_misri_gives_1_moharram_the_weekday_the_sahifa_prints():
    """Juz 4, page 15: 1261H to 1470H, one digit a year, 0 for Sunday. The common "civil" leap years miss 21 of them."""
    printed = ("4163052641630526415305264153052641530426415304263153042631530426315204"
               "2631520416315204163152041630520416305264163052641630526415305264153042"
               "6415304264153042631530426315204263152042631520416315204163052041630520")
    first = {}
    for n in range(date(1844, 12, 1).toordinal(), date(2049, 1, 1).toordinal()):
        y, m, d = misri(date.fromordinal(n))
        if (m, d) == (1, 1):
            first[y] = str(date.fromordinal(n).isoweekday() % 7)
    assert "".join(first[y] for y in range(1261, 1471)) == printed


def test_misri_never_skips_or_repeats_a_day():
    start, last = date(2000, 1, 1).toordinal(), None
    for n in range(start, start + 31 * 365):
        y, m, d = misri(date.fromordinal(n))
        if last:
            assert (y, m, d) == (last[0], last[1], last[2] + 1) or (d == 1 and last[2] in (29, 30) and (y, m) in (
                (last[0], last[1] + 1), (last[0] + 1, 1)))
        last = (y, m, d)
    assert spoken(date(2026, 12, 22)) == "14 Rajab al-Asab 1448H"


# ---- Deen questions

KITAB = "When a traveller goes beyond the limit, _qasr_ is wajib for Zuhr, Asr and Isha."
FOUND = {"outcome": "answered", "passages": [{"text": KITAB, "chapter": "Namaz of the traveller", "pages": "Juz 1, p. 174", "path": "/sahifa/musafir#s2"}]}


def ask(cfg, sender, found=FOUND, token="wzr_x", error=None):
    def post(url, body, token):
        ask.sent = (url, body, token)
        if error:
            raise error
        return found
    return sahifa.ask(cfg, "what are the qasar rules?", token, sender, post=post)


def test_the_owner_gets_the_kitabs_own_words_and_the_ai_does_not(cfg, sender):
    told = ask(cfg, sender)
    assert ask.sent == ("https://alishraaq.com/api/wazir/sahifa", {"q": "what are the qasar rules?"}, "wzr_x")
    assert KITAB in sender.sent[0] and "Juz 1, p. 174" in sender.sent[0]
    assert "https://alishraaq.com/sahifa/musafir#s2" in sender.sent[0] and "Aamil Saheb" in sender.sent[0]
    assert "wajib" not in told and "Namaz of the traveller" in told and "don't repeat" in told


def test_when_the_sahifa_is_silent_it_says_so(cfg, sender):
    ask(cfg, sender, {"outcome": "none", "passages": [], "chapters": [{"title": "Safar", "path": "/sahifa/safar"}]})
    assert "doesn't state this directly" in sender.sent[0] and "/sahifa/safar" in sender.sent[0]
    ask(cfg, sender, FOUND | {"outcome": "near"})
    assert "don't answer it as asked" in sender.sent[1]


def test_a_long_passage_is_never_cut_inside_a_ruling(cfg, sender):
    text = "A ruling with a condition. " * 200
    ask(cfg, sender, {"outcome": "answered", "passages": [FOUND["passages"][0] | {"text": text}]})
    body = sender.sent[0]
    assert "This passage continues" in body and "condition.\n_This" in body


def test_a_cut_list_does_not_end_on_a_bare_number(cfg, sender):
    text = "\n".join(f"{n}. Item {n} of the list, with some words after it." for n in range(1, 80))
    ask(cfg, sender, FOUND | {"passages": [FOUND["passages"][0] | {"text": text}]})
    kept = sender.sent[0].split("\n_This passage continues")[0]
    assert kept.endswith("words after it.") and ".." not in kept


def test_a_section_with_more_to_read_says_so(cfg, sender):
    ask(cfg, sender, FOUND | {"passages": [FOUND["passages"][0] | {"more": True}]})
    ask(cfg, sender)
    assert "This section says more" in sender.sent[0] and "says more" not in sender.sent[1]


def test_problems_never_turn_into_a_made_up_answer(cfg, sender):
    not_connected = ask(cfg, sender, token="")
    assert "./kit alishraaq" in not_connected and "Don't answer" in not_connected
    assert "Don't answer" in ask(cfg, sender, error=sahifa.SahifaError("Al-Ishraaq can't be reached right now."))
    assert sender.sent == []


def test_the_kit_can_tell_whether_alishraaq_offers_this_yet(cfg):
    def answering(code):
        def post(url, body):
            raise sahifa.SahifaError(f"Al-Ishraaq answered with an error ({code}).")
        return post
    assert sahifa.switched_on(cfg, answering(400))
    assert not sahifa.switched_on(cfg, answering(401)) and not sahifa.switched_on(cfg, answering(404))


def test_links_only_ever_point_at_alishraaq(cfg):
    base = cfg.sahifa_url
    for bad in ("//evil.example", "https://evil.example/sahifa", "/sahifa//evil.example", "javascript:x"):
        assert sahifa.link(cfg, bad) == base + "/sahifa"


def test_connecting_needs_the_matching_answer(cfg):
    import threading
    import urllib.error
    import urllib.parse
    import urllib.request
    posted = {}

    def browser(url):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))

        def visit():
            for state in ("wrong", q["state"]):
                try:
                    urllib.request.urlopen(f"http://127.0.0.1:{q['port']}/back?code=c1&state={state}", timeout=5).read()
                except urllib.error.HTTPError as e:
                    posted["refused"] = e.code
        threading.Thread(target=visit).start()

    key = sahifa.connect(cfg, browser, wait_s=5, post=lambda url, body: posted.update(body) or {"key": "wzr_abc"})
    assert key == "wzr_abc" and posted["refused"] == 400 and posted["code"] == "c1" and len(posted["verifier"]) >= 43
    assert json.dumps(posted)


# --- the commands and what the agent is told ----------------------------------------------------------------------------

@pytest.fixture
def installed(tmp_path, monkeypatch):
    from agent.config import save_raw
    monkeypatch.setenv("WAZIR_HOME", str(tmp_path / "home"))
    save_raw({"owner": "Sam"}, tmp_path / "home")
    return tmp_path / "home"


def test_the_owner_sees_all_of_a_scheduled_job(state, sender):
    task = "Check the school email. " * 55 + "THE END"
    assert "is set" in plan(state, sender, "every day at 08:00", task)
    assert task in sender.sent[-1]


def test_the_owner_can_change_and_drop_rules(installed, capsys, monkeypatch):
    from agent import cli
    from agent.config import load_raw
    rule, asked = "send_message(to=*@work.example)", []
    monkeypatch.setattr(cli, "dialog", lambda script: asked.append(script) or "button returned:Yes")
    monkeypatch.setattr(cli.doctor, "over_ssh", lambda: False)
    assert cli.main(["approvals", rule, "allow"]) == 0 and len(asked) == 1 and rule in asked[0]
    assert cli.main(["approvals", "deletes", "deny"]) == 0
    assert load_raw(installed)["approvals"] == {rule: "allow", "deletes": "deny"}
    assert "never         delete or cancel" in capsys.readouterr().out
    assert cli.main(["approvals", rule, "--off"]) == 0 and load_raw(installed)["approvals"] == {"deletes": "deny"}
    assert cli.main(["approvals", "nothing-like-this", "--off"]) == 1 and cli.main(["approvals", "sends"]) == 1
    with pytest.raises(SystemExit):
        cli.main(["approvals", "send_message(to", "allow"])
    assert len(asked) == 1                      # being stricter needs nobody's yes
    assert load_raw(installed)["approvals"] == {"deletes": "deny"}      # a typo is refused and saves nothing


def test_every_kind_of_action_is_explained():
    from agent import cli
    assert set(cli.SAMPLES) == set(policy.DEFAULTS) and set(cli.SAYS) == set(policy.EFFECTS)


def test_the_community_part_can_be_left_out(cfg):
    from agent.prompts import main_prompt
    for provider in ("claude", "local"):
        with_it = main_prompt(replace(cfg, provider=provider))
        without = main_prompt(replace(cfg, provider=provider, bohra=False))
        assert "ask_sahifa" in with_it and "Aamil" in with_it
        assert "ask_sahifa" not in without and "Bohra" not in without
        assert "add_schedule" in without and "search_conversations" in without
        assert "{" not in with_it.replace("{about_me}", "") and "{" not in without
