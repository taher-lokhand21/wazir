"""Shared fixtures. Tests inject the sender and the message reader and use a
recipient that can't exist, so nothing here can reach a real bridge or phone."""
from pathlib import Path

import pytest

from agent.bridge import Msg
from agent.config import Config
from agent.state import State

FIXTURE_RECIPIENT = "fixture@example.invalid"
FIXTURE_LID = "000000000000000@lid"
NOW_STR = "2026-11-26 03:00:00-08:00"          # bridge's Go time format
NOW_EPOCH = 1795690800.0                         # same instant


class FakeSender:
    def __init__(self):
        self.sent: list[str] = []
        self.markers: list[str] = []
        self.reactions: list[tuple[str, str]] = []     # (message id, emoji)
        self.order: list[str] = []                     # "react:<id>" / "send:<text>", in call order
        self.recipient = FIXTURE_RECIPIENT

    def send(self, text: str, marker: str = "🤖") -> bool:
        self.sent.append(text)
        self.markers.append(marker)
        self.order.append(f"send:{text}")
        return True

    def react(self, msg, emoji: str = "🤖") -> bool:
        self.reactions.append((msg.id, emoji))
        self.order.append(f"react:{msg.id}")
        return True

    def download(self, msg):
        return f"/fixture/media/{msg.id}"


class FakeReader:
    has_device_info = True

    def __init__(self):
        self.rows: list[Msg] = []

    def add(self, content, chat=FIXTURE_RECIPIENT, from_me=True, media="", ts=NOW_STR, quoted="", device=0, forwarded=False):
        rowid = len(self.rows) + 1
        self.rows.append(Msg(rowid, f"m{rowid}", chat, content, ts, from_me, media, quoted, device, forwarded))
        return rowid

    def max_rowid(self):
        return len(self.rows)

    def after(self, rowid, chats, limit=200):
        return [m for m in self.rows if m.rowid > rowid and m.chat_jid in chats][:limit]


@pytest.fixture(autouse=True)
def never_the_real_home(tmp_path, monkeypatch):
    """A test that forgets to say where the settings live gets an empty folder, not the owner's."""
    monkeypatch.setenv("WAZIR_HOME", str(tmp_path / "home"))


@pytest.fixture
def cfg(tmp_path: Path) -> Config:
    return Config(
        root=tmp_path / "home",
        owner="Sam",
        self_jids=frozenset({FIXTURE_RECIPIENT, FIXTURE_LID}),
        reply_to=FIXTURE_RECIPIENT,
        bridge_port=9,              # discard port; never used by tests
        claude_bin="/bin/false",
        task_timeout_s=600,
        approval_timeout_s=5,
        prewarm=False,              # test_lanes.py turns these on
        quick_lane=False,
    )


@pytest.fixture
def state(cfg) -> State:
    return State(cfg.paths.state_db)


@pytest.fixture
def sender():
    return FakeSender()


@pytest.fixture
def reader():
    return FakeReader()
