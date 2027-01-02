"""Checks behind `./kit doctor`. Each one says what's wrong, how to fix it, and who can."""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import shlex
import sqlite3
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from . import setup
from . import keys
from .brains import brain
from .config import REPO, Config
from .pair import linked_account

MIN_CLAUDE = (2, 1, 302)
MIN_MACOS = (13, 0)
GB = 1024 ** 3


@dataclass
class Check:
    name: str
    status: str            # ok | warn | bad
    detail: str
    fix: str = ""
    who: str = ""          # "agent" can run the fix; "you" means a person has to


def _run(*args: str, timeout: int = 20) -> str:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def version(text: str) -> tuple[int, ...]:
    m = re.search(r"\d+(\.\d+)+", text)
    return tuple(int(x) for x in m.group().split(".")) if m else ()


def computer() -> list[Check]:
    out = []
    mac = version(platform.mac_ver()[0])
    out.append(Check("macOS", "ok", ".".join(map(str, mac))) if mac >= MIN_MACOS else
               Check("macOS", "bad", platform.mac_ver()[0] or "not a Mac", "The installer needs macOS 13 or newer. See docs/hardware.md", "you"))
    ram = int(_run("/usr/sbin/sysctl", "-n", "hw.memsize") or 0) / GB
    chip = _run("/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string")
    out.append(Check("Memory", "ok" if ram >= 7.5 else "warn", f"{ram:.0f} GB, {chip}",
                     "" if ram >= 7.5 else "4 GB works but will feel slow. Keep other apps closed.", "" if ram >= 7.5 else "you"))
    free = shutil.disk_usage(Path.home()).free / GB
    out.append(Check("Disk", "ok" if free > 5 else "bad", f"{free:.0f} GB free", "" if free > 5 else "Free up 5 GB.", "" if free > 5 else "you"))
    parts = REPO.relative_to(Path.home()).parts if REPO.is_relative_to(Path.home()) else ()
    if parts and parts[0] in ("Documents", "Desktop", "Downloads", "Library"):
        out.append(Check("Kit folder", "bad", f"it's in ~/{parts[0]}, which macOS hides from background jobs",
                         f"Move it: mv '{REPO}' ~/wazir, then run ./kit install again from there.", "you"))
    else:
        out.append(Check("Kit folder", "ok", str(REPO)))
    return out


def over_ssh() -> bool:
    return bool(os.environ.get("SSH_CONNECTION"))


def in_login_session(command: list[str], seconds: int = 20) -> str:
    """Run something where the Mac's owner is logged in, and return what it printed.

    macOS locks the Keychain for remote sessions, so over SSH a working Claude
    sign-in looks signed out. A one-off background job sees what the agent sees."""
    label = f"{setup.LABEL}.check.{os.getpid()}"
    with tempfile.TemporaryDirectory(prefix="wazir-") as tmp:
        out = Path(tmp) / "out"
        script = f"{shlex.join(command)} > {shlex.quote(str(out))}.part 2>/dev/null; mv {shlex.quote(str(out))}.part {shlex.quote(str(out))}; sleep 60"
        subprocess.run(["/bin/launchctl", "submit", "-l", label, "--", "/bin/sh", "-c", script], capture_output=True)
        try:
            end = time.time() + seconds
            while time.time() < end and not out.exists():
                time.sleep(0.2)
            return out.read_text() if out.exists() else ""
        finally:
            subprocess.run(["/bin/launchctl", "remove", label], capture_output=True)


def key_saved(name: str) -> bool:
    if not over_ssh():
        return bool(keys.read(name))
    find = ["/usr/bin/security", "find-generic-password", "-s", keys.SERVICES[name]]
    return "keychain:" in in_login_session(find)          # describes the entry without its secret


def claude_status(binary: str) -> dict:
    if over_ssh():
        try:
            return json.loads(in_login_session([binary, "auth", "status", "--json"]))
        except ValueError:
            return {}
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN")}
    try:
        r = subprocess.run([binary, "auth", "status", "--json"], capture_output=True, text=True, timeout=20, env=env)
        return json.loads(r.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {}


def claude_code(cfg: Config, status: dict | None = None) -> list[Check]:
    try:
        binary = setup.find("claude")
    except FileNotFoundError:
        return [Check("Claude Code", "bad", "not installed", "curl -fsSL https://claude.ai/install.sh | bash", "you")]
    v = version(_run(binary, "--version"))
    out = [Check("Claude Code", "ok", ".".join(map(str, v))) if v >= MIN_CLAUDE else
           Check("Claude Code", "bad", f"{'.'.join(map(str, v)) or 'unknown version'} is too old", "claude update", "agent")]
    if brain(cfg).name != "claude":
        return out
    s = claude_status(binary) if status is None else status
    if not s.get("loggedIn"):
        out.append(Check("Claude sign-in", "bad", "not signed in", "Run `claude` in Terminal and type /login. Pick your Claude account.", "you"))
    elif s.get("authMethod") != "claude.ai":
        out.append(Check("Claude sign-in", "bad", "signed in with an API key or token, so Gmail, Calendar and Chrome won't load",
                         "Run `claude` in Terminal, type /login, and pick your Claude subscription.", "you"))
    else:
        out.append(Check("Claude sign-in", "ok", f"{s.get('subscriptionType') or 'Claude'} plan"))
        try:
            days = (datetime.fromisoformat(str(s["loginExpiresAt"]).replace("Z", "+00:00")) - datetime.now(timezone.utc)).days
            if days < 7:
                out.append(Check("Sign-in expiry", "warn", f"ends in {days} days", "Run `claude` in Terminal and type /login again.", "you"))
        except (KeyError, ValueError, TypeError):
            pass
    return out


def engine(cfg: Config) -> list[Check]:
    b = brain(cfg)
    if b.name == "openrouter":
        return [Check("OpenRouter key", "ok", "saved in Keychain") if key_saved("openrouter") else
                Check("OpenRouter key", "bad", "none saved", "./kit key openrouter (a box opens on screen; paste the key there)", "you")]
    if b.name == "local":
        return local_engine(cfg)
    return []


def local_engine(cfg: Config) -> list[Check]:
    from . import local
    out = []
    if not Path(cfg.opencode_bin).exists():
        out.append(Check("OpenCode", "bad", "not installed", "./kit brain local", "agent"))
    else:
        v = local.opencode_version(cfg.opencode_bin)
        out.append(Check("OpenCode", "ok", ".".join(map(str, v))) if v >= local.MIN_OPENCODE else
                   Check("OpenCode", "bad", f"{'.'.join(map(str, v)) or 'unknown version'} is too old", "opencode upgrade", "agent"))
    names = local.ollama_models(cfg)
    if names is None:
        out.append(Check("Ollama", "bad", f"not answering on port {cfg.ollama_port}", "./kit restart", "agent"))
    elif not local.has_model(names, cfg.model):
        out.append(Check("Ollama", "bad", f"{cfg.model} isn't downloaded", "./kit brain local", "agent"))
    else:
        out.append(Check("Ollama", "ok", f"{cfg.model}, {cfg.ollama_context:,} tokens of room"))
    return out


def port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def api_status(cfg: Config) -> int:
    """An empty send: 400 means the bridge took our token and refused the blank message. Nothing goes out."""
    try:
        token = cfg.paths.token.read_text().strip()
    except OSError:
        return 0
    req = urllib.request.Request(f"{cfg.bridge_url}/api/send", data=b"{}", headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except OSError:
        return 0


def log_problem(text: str) -> tuple[str, str, str] | None:
    """The last connection message in the bridge log decides; older trouble that recovered doesn't count."""
    marks = {"Connected to WhatsApp!": None, "Client outdated (405)": (
        "WhatsApp wants a newer bridge", "./kit update", "agent"), "Device logged out": (
        "your phone unlinked this computer", "./kit pair", "you")}
    last = max(marks, key=lambda m: text.rfind(m))
    return marks[last] if text.rfind(last) >= 0 else None


def marks_forwards(cfg: Config) -> bool:
    """Bridges before v0.1.2 don't say when somebody else wrote a message."""
    try:
        conn = sqlite3.connect(f"file:{quote(str(cfg.paths.messages_db))}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return True                                # no messages yet, and other checks cover a missing file
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(messages)")}
    except sqlite3.Error:
        return True
    finally:
        conn.close()
    return not cols or "forwarded" in cols


def running(cfg: Config) -> list[Check]:
    if not cfg.paths.bridge_bin.exists():
        return [Check("WhatsApp bridge", "bad", "not installed", "./kit install", "agent")]
    log = cfg.paths.logs / "bridge.log"
    problem = log_problem(log.read_text(errors="replace")[-200_000:]) if log.exists() else None
    account = linked_account(cfg.paths.session_db)
    if not account or not cfg.reply_to:
        return [Check("WhatsApp", "bad", "not linked yet", "./kit pair (you scan a code with your phone)", "you")]
    out = [Check("WhatsApp", "bad", *problem) if problem else Check("WhatsApp", "ok", "linked")]
    code = api_status(cfg)
    if code == 400:
        out.append(Check("Bridge", "ok", f"answering on port {cfg.bridge_port}") if marks_forwards(cfg) else
                   Check("Bridge", "warn", "an older version, so a message you forward counts as your own words", "./kit install && ./kit restart", "agent"))
    elif code == 401:
        out.append(Check("Bridge", "bad", f"another bridge is using port {cfg.bridge_port}", "./kit install --port 8765 && ./kit restart", "agent"))
    elif code == 503:
        out.append(Check("Bridge", "bad", "running, but not connected to WhatsApp yet", "check the Wi-Fi and wait a minute, then ./kit restart", "agent"))
    else:
        out.append(Check("Bridge", "bad", "not answering", "./kit restart", "agent"))
    try:
        age = time.time() - int(cfg.paths.heartbeat.read_text())
    except (OSError, ValueError):
        age = None
    out.append(Check("Agent", "ok", "listening") if age is not None and age < 60 else
               Check("Agent", "bad", "not running", "./kit restart", "agent"))
    return out


def always_on() -> list[Check]:
    on = re.search(r"SleepDisabled\s+1", _run("/usr/bin/pmset", "-g")) is not None
    return [Check("Stays awake", "ok", "won't sleep, lid open or shut") if on else
            Check("Stays awake", "warn", "this Mac can fall asleep, and the agent sleeps with it",
                  "./kit awake (asks for your Mac password on screen)", "you")]


def extras(cfg: Config) -> list[Check]:
    """Optional things. None of them stops the agent working."""
    from .voice import Listener, too_old
    out = []
    if cfg.voice_model and cfg.paths.bridge_bin.exists():
        ears = Listener(cfg)
        out.append(Check("Voice notes", "ok", "turned into text on this Mac") if ears.ready() else
                   Check("Voice notes", "warn", "need macOS 14 or newer on this Mac", "Update macOS in System Settings", "you") if too_old() else
                   Check("Voice notes", "warn", "still downloading in the background; nothing to do, and the rest works meanwhile") if ears.downloading() else
                   Check("Voice notes", "warn", "the 1.6 GB download isn't finished", "./kit install", "agent"))
    if cfg.bohra and key_saved("sahifa"):
        out.append(Check("Al-Ishraaq", "ok", "your account is linked"))
    if cfg.cloudflare_account:
        out.append(Check("Cloudflare", "ok", "can publish pages") if key_saved("cloudflare") else
                   Check("Cloudflare", "bad", "the key is missing", "./kit key cloudflare", "you"))
    return out


def everything(cfg: Config) -> list[Check]:
    return computer() + claude_code(cfg) + engine(cfg) + running(cfg) + extras(cfg) + always_on()


def as_json(checks: list[Check]) -> str:
    return json.dumps({"ready": not any(c.status == "bad" for c in checks), "checks": [asdict(c) for c in checks]}, indent=2)
