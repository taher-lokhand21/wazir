"""Where everything lives, and the settings `./kit` writes.

Code stays in the folder you cloned. Everything personal (settings, WhatsApp
session, messages, logs) stays in ~/.wazir, readable only by you.
There are no built-in phone numbers or addresses, so nothing can message a
real person by accident; tests build Config directly with fixture values.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, fields
from pathlib import Path

MARKER = "🤖"
FAST_MARKER = "🤖⚡"          # replies from the quick lane
REPO = Path(__file__).resolve().parent.parent


def home() -> Path:
    return Path(os.environ.get("WAZIR_HOME") or "~/.wazir").expanduser()


@dataclass(frozen=True)
class Paths:
    """Every file the kit creates, relative to one folder."""
    root: Path

    config = property(lambda s: s.root / "config.json")
    settings = property(lambda s: s.root / "claude-settings.json")
    mcp = property(lambda s: s.root / "mcp.json")
    state_db = property(lambda s: s.root / "state" / "agent.db")
    heartbeat = property(lambda s: s.root / "state" / "heartbeat")
    logs = property(lambda s: s.root / "logs")
    workspace = property(lambda s: s.root / "workspace")
    about_me = property(lambda s: s.root / "workspace" / "about-me.md")
    bridge = property(lambda s: s.root / "bridge")
    bridge_bin = property(lambda s: s.root / "bridge" / "whatsapp-bridge")
    store = property(lambda s: s.root / "bridge" / "store")
    messages_db = property(lambda s: s.root / "bridge" / "store" / "messages.db")
    session_db = property(lambda s: s.root / "bridge" / "store" / "whatsapp.db")
    token = property(lambda s: s.root / "bridge" / "store" / "api-token")
    qr = property(lambda s: s.root / "bridge" / "store" / "qr.png")
    mcp_server = property(lambda s: s.root / "bridge" / "whatsapp-mcp-server")
    skills = property(lambda s: s.root / "kit-skills")        # laid out as a Claude Code plugin


@dataclass(frozen=True)
class Config:
    root: Path
    owner: str = "the owner"
    self_jids: frozenset[str] = frozenset()
    reply_to: str = ""
    bridge_port: int = 8080
    claude_bin: str = "claude"
    # What powers the agent: "claude" (your plan), "openrouter", or "local" (OpenCode + Ollama). See brains.py.
    provider: str = "claude"
    # Empty: whatever the brain in brains.py picks. "manual" or "auto" overrules it; "bypass" turns off
    # every question (see docs/approvals.md). load_config checks the value.
    permission_mode: str = ""
    model: str = "sonnet"
    effort: str = "medium"
    chrome: bool = False
    cloudflare_account: str = ""          # where publish_site puts pages
    approvals: dict = field(default_factory=dict)      # the owner's rules; see policy.py and docs/approvals.md
    voice_model: str = "large-v3-turbo"   # turns voice notes into text on this Mac; "" leaves them as files
    bohra: bool = True                    # Deen questions from the Sahifa, the Misri date, and names we'd recognise
    sahifa_url: str = "https://alishraaq.com"
    command_devices: tuple = (0,)         # WhatsApp devices allowed to give orders (0 = your phone)
    task_timeout_s: int = 45 * 60
    approval_timeout_s: int = 15 * 60
    poll_interval_s: float = 1.0
    # Keep a Claude process waiting, so a message never pays the ~7 s cold start.
    prewarm: bool = True
    prewarm_max_age_s: int = 4 * 3600
    # Start a fresh conversation when the old one is stale or big (big = slow and costly).
    rotate_idle_s: int = 2 * 3600
    rotate_ctx_tokens: int = 120_000      # ...after rotate_ctx_idle_s of quiet
    rotate_ctx_idle_s: int = 15 * 60
    rotate_hard_tokens: int = 300_000     # ...after a minute of quiet
    followup_s: int = 180
    # Quick lane: a second, lighter model for read-only lookups. Hands anything else to the main one.
    quick_lane: bool = False
    quick_model: str = "haiku"
    quick_effort: str = "low"
    quick_turns: int = 6
    quick_idle_s: int = 10 * 60
    quick_timeout_s: int = 60
    # Local model: the kit runs its own Ollama on this port, and OpenCode on the other. See local.py.
    opencode_bin: str = "opencode"
    opencode_port: int = 4791
    ollama_bin: str = "ollama"
    ollama_port: int = 11435
    ollama_context: int = 32768
    local_reasoning: str = ""             # "none" turns the local model's thinking off; empty keeps its own setting

    @property
    def paths(self) -> Paths:
        return Paths(self.root)

    @property
    def bridge_url(self) -> str:
        return f"http://127.0.0.1:{self.bridge_port}"

    @property
    def ollama_url(self) -> str:
        return f"http://127.0.0.1:{self.ollama_port}"


_FIELDS = {f.name for f in fields(Config)} - {"root"}


def load_raw(root: Path | None = None) -> dict:
    path = Paths(root or home()).config
    return json.loads(path.read_text()) if path.exists() else {}


def save_raw(raw: dict, root: Path | None = None) -> None:
    path = Paths(root or home()).config
    write_private(path, json.dumps(raw, indent=2, ensure_ascii=False) + "\n")


def write_private(path: Path, text: str) -> None:
    """Write a file only the owner can read, replacing the old one in one step."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    tmp.replace(path)


def load_config(root: Path | None = None) -> Config:
    root = root or home()
    raw = load_raw(root)
    unknown = set(raw) - _FIELDS
    if unknown:
        raise ValueError(f"unknown settings in {Paths(root).config}: {', '.join(sorted(unknown))}")
    raw["self_jids"] = frozenset(raw.get("self_jids", []))
    if raw.get("provider") == "ollama":          # the name before OpenCode ran local models
        raw["provider"] = "local"
    if "command_devices" in raw:
        raw["command_devices"] = tuple(raw["command_devices"])
    from .policy import read_rules
    read_rules(raw.get("approvals", {}))
    if (raw.get("permission_mode") or "") not in ("", "manual", "default", "auto", "bypassPermissions"):
        raise ValueError("permission_mode must be manual, auto or bypass")
    cfg = Config(root=root, **raw)
    if cfg.reply_to and cfg.reply_to not in cfg.self_jids:
        raise ValueError("reply_to must be one of self_jids: the agent only replies in your own chat")
    return cfg
