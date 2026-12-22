"""Wazir on a model that runs on this computer: OpenCode drives a model served by Ollama.

Nothing leaves the machine except what the tools themselves fetch (WhatsApp,
Gmail, web pages). The router talks to `opencode serve` over 127.0.0.1 with a
password it makes up at each start, and polls it: a turn is done when an "idle"
message newer than the owner's message appears.

Permissions work like the Claude engine's hook. Every tool that isn't a plain
file lookup is set to "ask" in OpenCode, and the router answers each request
with policy.check(): lookups go ahead, the kit's own controls are refused, and
everything else waits for a "y" on WhatsApp. OpenCode is never told "always";
the kit keeps that list itself, so one place decides.

OpenCode has no sandbox like Claude Code's, so this engine gets no shell at all.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import signal
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path, PurePosixPath
from typing import Callable

from . import policy
from .approver import FILE_TOOLS, TOO_LONG, TooLong, request_text, set_aside
from .config import Config, write_private
from .runner import Outcome

log = logging.getLogger("agent.local")

# OpenCode's built-in tools. The kit answers every request itself (see decide()): reads inside the working folder
# go ahead, edits wait for a yes. The rest are hidden, so a small model has fewer tools to choose from and no shell.
ASKED = ("read", "edit", "write", "webfetch")
HIDDEN = ("patch", "shell", "bash", "subagent", "task", "skill", "todowrite", "todoread", "todo", "websearch",
          "codesearch", "question", "external_directory", "lsp", "glob", "grep", "list",
          # These never raise a permission request: code mode, and OpenCode's own session and worktree tools,
          # which could start a session elsewhere or move this one out of the relay's sight.
          "execute", "opencode_*")
MAX_PATCH = 2500                # an approval message shows about this much; a bigger change can't be checked by eye
# Tools a small model rarely needs; each one costs prompt space on every message.
GMAIL_HIDE = ("drive_*", "sheets_*", "docs_*", "slides_*", "workspace_*", "view_audit_log", "add_account",
              "remove_account")
# OpenCode reads a file with one of these names as instructions when the model reads a file beside or below it.
INSTRUCTION_NAMES = {"agents.md", "claude.md", "context.md"}
SETTINGS_FILE = re.compile(r"(^|/)(opencode\.jsonc?|\.opencode)(/|$)", re.IGNORECASE)
STEPS = 16                      # tool rounds per message before OpenCode makes the model answer
TOOL_OUTPUT_BYTES = 16_000      # about 4,000 tokens per tool result
NO_DETAILS = "OpenCode didn't say what this tool would do, so the kit refused it."


def model_ref(cfg: Config) -> str:
    return f"ollama/{cfg.model}"


def server_keys(servers: dict) -> dict[str, str]:
    """OpenCode's name for each tool server -> the kit's name. OpenCode names a tool "<server>_<tool>" after turning
    odd characters into "_", so "wazir.x" would pass for the kit's own "wazir". Keys here never contain "_", which
    makes the split exact. The kit's own servers claim their names first; a server whose key is taken is left out."""
    keys: dict[str, str] = {}
    for name in sorted(servers, key=lambda n: (n not in (policy.OWN_SERVER, "whatsapp"), n)):
        key = re.sub(r"[^A-Za-z0-9-]", "-", name).strip("-")
        if key and key not in keys:
            keys[key] = name
    return keys


def mcp_environment(env: dict) -> dict:
    """Tool servers inherit OpenCode's environment. Hand back the computer's own folders, and not OpenCode's password."""
    home = Path.home()
    real = {"XDG_CONFIG_HOME": home / ".config", "XDG_DATA_HOME": home / ".local/share",
            "XDG_STATE_HOME": home / ".local/state", "XDG_CACHE_HOME": home / ".cache"}
    out = {k: os.environ.get(k) or str(v) for k, v in real.items()}
    return out | {"OPENCODE_PASSWORD": "", "OPENCODE_CONFIG": ""} | env


def opencode_config(cfg: Config, servers: dict, prompt: str) -> dict:
    """OpenCode's settings for Wazir. `servers` is the kit's mcp.json content (Claude Code format)."""
    mcp = {}
    for key, name in server_keys(servers).items():
        s = servers[name]
        env = dict(s.get("env") or {})
        if name == policy.OWN_SERVER:
            env["WAZIR_LANE"] = "main"               # OpenCode doesn't expand ${...}
        mcp[key] = {"type": "local", "command": [s["command"], *s.get("args", [])], "codemode": False,
                    "environment": mcp_environment(env),
                    "cwd": str(cfg.root / "opencode" / "tools")}   # not the working folder, where the model writes
    rules = [{"action": "*", "resource": "*", "effect": "ask"}]
    rules += [{"action": a, "resource": "*", "effect": "deny"} for a in HIDDEN]
    rules += [{"action": a, "resource": "*", "effect": "ask"} for a in ASKED]
    rules += [{"action": f"{policy.OWN_SERVER}_approve", "resource": "*", "effect": "deny"}]
    model = {"name": cfg.model, "limit": {"context": cfg.ollama_context, "output": 8192}}
    if cfg.local_reasoning:
        # Sent with each request; Ollama reads it, and "none" turns thinking off. (OpenCode drops this field
        # when it's set on the agent instead: checked against 2.6.6.)
        model["body"] = {"reasoning_effort": cfg.local_reasoning}
    for key, name in server_keys(servers).items():
        if name.startswith("gmail"):
            rules += [{"action": f"{key}_{t}", "resource": "*", "effect": "deny"} for t in GMAIL_HIDE]
    return {
        "$schema": "https://opencode.ai/config.json",
        "model": model_ref(cfg),
        "providers": {"ollama": {
            "name": "Ollama", "package": "@ai-sdk/openai-compatible",
            "settings": {"baseURL": f"{cfg.ollama_url}/v1", "timeout": 900_000},
            # The real room, so OpenCode compacts the conversation before Ollama would cut it off.
            "models": {cfg.model: model},
        }},
        "mcp": {"servers": mcp},
        "agents": {
            "wazir": {"system": prompt, "mode": "primary", "steps": STEPS, "permissions": rules},
            # Side jobs (naming the chat, summaries) send their own request, which re-reads everything on a slow machine.
            "title": {"disabled": True},
            "summary": {"disabled": True},
        },
        "default_agent": "wazir",
        "permissions": rules,
        # OpenCode's own tools (sessions, worktrees, model lists) come from this plugin. Wazir needs none of them.
        # A long email search can be 100 KB. A small model re-reads all of it at every step, which is where most
        # of its time went in our test. Bigger results are cut, and OpenCode tells the model so.
        "tool_output": {"max_bytes": TOOL_OUTPUT_BYTES},
        "share": "disabled",
        "update": "disable",
        "snapshots": False,
        "formatter": False,
        "lsp": False,
        "websearch": False,
        "automations": False,
    }


def kit_tool(action: str, keys: dict[str, str]) -> str:
    """OpenCode's name for a tool -> the name policy.py and the approval messages use."""
    key, sep, tool = action.partition("_")
    if sep and tool and key in keys:
        return f"mcp__{keys[key]}__{tool}"
    return action


def target(resource: str, workspace: Path) -> Path:
    """The file OpenCode means. It names one relative to the working folder, or by its full path with the first
    "/" dropped. (OpenCode's own outside-the-folder check, set to deny, stops the second kind as well.)"""
    if os.path.isabs(resource):
        return Path(resource)
    here = workspace / resource
    if here.exists() or here.is_symlink() or not (Path("/") / resource).exists():
        return here
    return Path("/") / resource


def inside(path: Path, folder: Path) -> bool:
    try:
        path.resolve().relative_to(folder.resolve())     # resolve() follows symlinks, so a link out of the folder fails
        return True
    except (ValueError, OSError, RuntimeError):
        return False


def instructions_near(path: Path, workspace: Path) -> Path | None:
    """An AGENTS.md (or similar) in this folder or any folder above it, up to the working folder."""
    ws = workspace.resolve()
    folder = path.resolve()
    if not folder.is_dir():
        folder = folder.parent
    while True:
        try:
            for entry in os.scandir(folder):
                if entry.name.lower() in INSTRUCTION_NAMES:
                    return Path(entry.path)
        except OSError:
            pass
        if folder == ws or ws not in folder.parents:
            return None
        folder = folder.parent


def check_read(resources: list[str], workspace: Path) -> tuple[str, str]:
    if not resources:
        return "deny", NO_DETAILS
    for res in resources:
        path = target(res, workspace)
        if not inside(path, workspace):
            return "deny", "Only files in the working folder can be read."
        near = instructions_near(path, workspace)
        if near:
            return "deny", (f"{near.name} in {near.parent.name or 'the working folder'} would be read as instructions. "
                            "Ask the owner to rename or remove it.")
    return "allow", "A file in the working folder."


def check_edit(paths: list[str], workspace: Path) -> tuple[str, str]:
    if not paths:
        return "deny", NO_DETAILS
    for res in paths:
        path = target(res, workspace)
        try:
            real = path.resolve()
            linked = path.exists() and path.stat().st_nlink > 1        # a second name for some other file
        except (OSError, RuntimeError):
            return "deny", "Only files in the working folder can be changed."
        for name in (res, str(real)):
            if Path(name).name.lower() in INSTRUCTION_NAMES or SETTINGS_FILE.search(PurePosixPath(name).as_posix()):
                return "deny", "That file would change how the agent behaves. Tell the owner instead."
        if linked or not inside(path, workspace):
            return "deny", "Only files in the working folder can be changed."
    return "ask", "This changes a file."


def fingerprint(cfg: Config, path: str) -> tuple[str, str]:
    """(what is in the file now, "") or ("", why it can't be sent). OpenCode can't be handed a copy, so the file is checked again after the yes."""
    copy, problem = set_aside(cfg, path)
    if problem:
        return "", problem
    try:
        return hashlib.sha256(copy.read_bytes()).hexdigest(), ""
    finally:
        shutil.rmtree(copy.parent, ignore_errors=True)


def decide(req: dict, keys: dict[str, str], bridge_port: int, workspace: Path,
           rules: dict | None = None, mine: frozenset[str] = frozenset()) -> tuple[str, str, str, dict]:
    """(decision, reason, tool name, details to show) for one OpenCode permission request. Fails closed."""
    action = str(req.get("action", "?"))
    meta = req.get("metadata") if isinstance(req.get("metadata"), dict) else {}
    resources = [str(r) for r in req.get("resources") or []]
    if action == "read":                         # also how OpenCode lists a folder
        return (*check_read(resources, workspace), "Read", {"path": ", ".join(resources)})
    if action in ("edit", "write"):
        files = [f for f in meta.get("files") or [] if isinstance(f, dict)]
        paths = [str(f.get("file", "")) for f in files] + resources
        details = {"file": ", ".join(dict.fromkeys(paths)),
                   "change": "\n".join(str(f.get("patch", "")) for f in files) or "(not shown)"}
        decision, reason = check_edit(paths, workspace)
        if decision == "ask" and not files:
            decision, reason = "deny", NO_DETAILS
        elif decision == "ask" and len(details["change"]) > MAX_PATCH:
            decision, reason = "deny", "That change is too long to show on WhatsApp. Make it in smaller steps."
        return decision, reason, "Edit", details
    if action == "webfetch":
        details = {"url": str(meta.get("url") or "")}
        if not details["url"]:
            return "deny", NO_DETAILS, "WebFetch", details
        decision, reason = policy.check("WebFetch", details, bridge_port, mode="manual")
        return decision or "ask", reason, "WebFetch", details
    tool = kit_tool(action, keys)
    details = meta.get("input")
    if not tool.startswith("mcp__") or not isinstance(details, dict):
        return "deny", NO_DETAILS, tool, {"resources": resources}
    decision, reason = policy.check(tool, details, bridge_port, mode="manual", rules=rules, mine=mine)
    if decision not in ("allow", "deny"):
        decision, reason = "ask", reason or "This needs a yes."
    return decision, reason, tool, details


class OpenCodeServer:
    """One `opencode serve` on 127.0.0.1, with its own settings folders so the
    computer's own OpenCode setup (or Claude Code's) never leaks in."""

    def __init__(self, cfg: Config, servers: Callable[[], dict], prompt: Callable[[], str],
                 spawn: Callable | None = None, http: Callable | None = None):
        self.cfg = cfg
        self.servers = servers
        self.prompt = prompt
        self.home = cfg.root / "opencode"
        self.log_path = cfg.paths.logs / "opencode.log"
        self.proc = None
        self.password: str | None = None
        self._spawn = spawn or self._default_spawn
        self._http = http or self._default_http

    def _default_spawn(self, cmd: list[str], env: dict):
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        log = open(self.log_path, "w")
        try:
            return subprocess.Popen(cmd, cwd=str(self.cfg.paths.workspace), env=env, stdin=subprocess.DEVNULL,
                                    stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        finally:
            log.close()

    @staticmethod
    def _default_http(method: str, url: str, body: dict | None, password: str) -> dict:
        data = json.dumps(body).encode() if body is not None else None
        auth = base64.b64encode(f"opencode:{password}".encode()).decode()
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={"Content-Type": "application/json", "Authorization": f"Basic {auth}"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
        return json.loads(raw) if raw else {}

    def environment(self, password: str) -> dict:
        env = {k: v for k, v in os.environ.items() if k in ("HOME", "USER", "LOGNAME", "LANG", "TMPDIR", "PATH")}
        h = self.home
        env.update(XDG_CONFIG_HOME=str(h / "config"), XDG_DATA_HOME=str(h / "data"), XDG_STATE_HOME=str(h / "state"),
                   XDG_CACHE_HOME=str(h / "cache"), OPENCODE_CONFIG=str(h / "opencode.json"),
                   OPENCODE_PASSWORD=password, OPENCODE_DISABLE_AUTOUPDATE="1",
                   OPENCODE_DISABLE_PROJECT_CONFIG="1", OPENCODE_CONFIG_PROJECT_DISABLE="1",
                   OPENCODE_DISABLE_CLAUDE_CODE="1", OPENCODE_DISABLE_CLAUDE_CODE_PROMPT="1",
                   OPENCODE_DISABLE_CLAUDE_CODE_SKILLS="1", OPENCODE_DISABLE_MODELS_FETCH="1",
                   OPENCODE_DISABLE_FREE_MODELS="1", OPENCODE_DISABLE_FILEWATCHER="1",
                   WAZIR_HOME=str(self.cfg.root), WAZIR_LANE="main")
        return env

    def write_config(self) -> None:
        (self.home / "tools").mkdir(parents=True, exist_ok=True)
        self.home.chmod(0o700)
        conf = opencode_config(self.cfg, self.servers(), self.prompt())
        write_private(self.home / "opencode.json", json.dumps(conf, indent=2, ensure_ascii=False) + "\n")

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None and self.password is not None

    def ensure(self, wait_s: float = 45.0, sleep=time.sleep) -> bool:
        """Start the server if needed. True on a cold start."""
        if self.alive():
            return False
        self.write_config()                 # picks up a new about-me.md or a new tool
        self.cfg.paths.workspace.mkdir(parents=True, exist_ok=True)
        password = secrets.token_urlsafe(24)
        cmd = [self.cfg.opencode_bin, "serve", "--hostname", "127.0.0.1", "--port", str(self.cfg.opencode_port)]
        self.proc = self._spawn(cmd, self.environment(password))
        self.password = password
        deadline = time.time() + wait_s
        while time.time() < deadline:
            if self.proc.poll() is not None:
                break
            log = self.log_path.read_text(errors="replace") if self.log_path.exists() else ""
            if "listening" in log:
                return True
            sleep(0.3)
        self.stop()
        raise RuntimeError(f"OpenCode did not start; see {self.log_path}")

    def call(self, method: str, path: str, body: dict | None = None) -> dict:
        return self._http(method, f"http://127.0.0.1:{self.cfg.opencode_port}{path}", body, self.password or "")

    def stop(self) -> None:
        proc, self.proc, self.password = self.proc, None, None
        if proc is None or proc.poll() is not None:
            return
        if isinstance(proc, subprocess.Popen):
            try:
                os.killpg(proc.pid, signal.SIGTERM)           # OpenCode plus its tool servers
            except (ProcessLookupError, PermissionError):
                proc.terminate()
            try:
                proc.wait(timeout=8)                          # free the port before anyone restarts it
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=5)
        else:
            proc.terminate()


class LocalLane:
    name = "main"


class LocalConversation:
    """The main conversation on OpenCode. Same surface the router uses on runner.Conversation."""
    PROGRESS_AFTER_S = 90
    PROGRESS_EVERY_S = 180
    lane = LocalLane()

    def __init__(self, cfg: Config, state, server: OpenCodeServer, sender, clock=time.time,
                 warm_model: Callable[[], None] | None = None):
        self.cfg = cfg
        self.state = state
        self.server = server
        self.sender = sender
        self.clock = clock
        self.warm_model = warm_model or (lambda: warm_ollama(cfg))
        self.pending: list[int] = []
        self.turn_started = 0.0
        self.last_activity = 0.0
        self.last_progress = 0.0
        self.last_text = ""
        self.started_at = 0.0
        self.used = False
        self.turns = 0
        self.context_tokens = 0
        self.failures = 0
        self.stash: list[Outcome] = []         # answers collected early, delivered by the next drain()

    def alive(self) -> bool:
        return self.server.alive()

    def _boot(self) -> bool:
        cold = self.server.ensure()
        if cold:
            self.started_at = self.clock()
            self.used = False
            self.turns = 0
            if isinstance(self.server.proc, subprocess.Popen):
                self.state.set("local_pgid", str(self.server.proc.pid))
            threading.Thread(target=self.warm_model, daemon=True).start()
        return cold

    def prewarm(self) -> bool:
        return self._boot()

    def _session(self) -> str:
        sid = self.state.get("main_session")
        if sid:
            return sid
        made = self.server.call("POST", "/api/session", {
            "title": "Wazir", "model": {"providerID": "ollama", "id": self.cfg.model}})
        sid = (made.get("data") or made)["id"]
        self.state.set("main_session", sid)
        self.context_tokens = 0
        return sid

    def send(self, task_id: int, text: str) -> bool:
        cold = self._boot()
        sid = self._session()
        if self.pending:
            # The turn may have ended since the last look. Collect its answer first, or the new message would hide it.
            self.stash += self._poll(sid)
        if not self.pending:
            self.turn_started = self.clock()
            self.last_progress = 0.0
            self.last_text = ""
        try:
            self.server.call("POST", f"/api/session/{sid}/prompt", {"text": text, "delivery": "steer"})
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise
            self.state.set("main_session", None)       # OpenCode lost the session; start a new one
            sid = self._session()
            self.server.call("POST", f"/api/session/{sid}/prompt", {"text": text, "delivery": "steer"})
        self.pending.append(task_id)
        self.used = True
        self.last_activity = self.clock()
        self.state.set("current_task", str(task_id))
        return cold

    def kill(self) -> list[int]:
        """Stop the current turn. With nothing running, stop OpenCode too (the router recycles a stale one this way)."""
        ids, self.pending = self.pending, []
        sid = self.state.get("main_session")
        for code, link in self._links().items():
            if self.state.decide(code, "expired"):
                self._reply(link["sid"], link["req"], "reject", "Stopped.")
        self._save_links({})
        if ids and sid and self.server.alive():
            try:
                self.server.call("POST", f"/api/session/{sid}/interrupt")
            except Exception:
                pass
        elif not ids:
            self.server.stop()
        return ids

    def shutdown(self) -> None:
        self.kill()
        self.server.stop()

    def transcript(self, session_id: str) -> Path | None:
        return None                     # kept inside OpenCode; the model has no shell to read it anyway

    def receive(self, path: str, msg_id: str = "") -> str | None:
        """OpenCode can only read the working folder, so a photo or file the owner sent is copied in. The copy is
        named after the message, so a sender can't choose a name like AGENTS.md or one that reads as a router note."""
        src = Path(path)
        if not src.is_file() or src.is_symlink():
            return None
        folder = self.cfg.paths.workspace / "received"
        folder.mkdir(parents=True, exist_ok=True)
        if folder.is_symlink() or not inside(folder, self.cfg.paths.workspace):
            return None
        stem = re.sub(r"[^A-Za-z0-9]", "", msg_id)[:40] or "file"
        ext = src.suffix.lower() if re.fullmatch(r"\.[a-z0-9]{1,8}", src.suffix.lower()) else ""
        for n in range(1, 100):
            dest = folder / (f"{stem}{ext}" if n == 1 else f"{stem}-{n}{ext}")
            try:
                fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            except FileExistsError:
                continue
            except OSError:
                return None
            with os.fdopen(fd, "wb") as out, open(src, "rb") as data:
                shutil.copyfileobj(data, out)
            return str(dest)
        return None

    # permissions: approval code -> {"sid", "req"}
    def _links(self) -> dict:
        return json.loads(self.state.get("local_links") or "{}")

    def _save_links(self, links: dict) -> None:
        self.state.set("local_links", json.dumps(links))

    def _reply(self, sid: str, req_id: str, decision: str, message: str | None = None) -> bool:
        body = {"decision": decision} | ({"message": message} if message else {})
        try:
            self.server.call("POST", f"/api/session/{sid}/permission/{req_id}/reply", body)
            return True
        except Exception:
            log.warning("could not answer OpenCode's request %s", req_id)
            return False

    def _relay_permissions(self, sid: str) -> None:
        links = self._links()
        try:
            reqs = self.server.call("GET", "/api/permission/request").get("data", [])
        except Exception:
            return                                   # try again next time; nothing is decided without seeing them
        waiting = {r.get("id") for r in reqs}
        relayed = {v["req"] for v in links.values()}
        keys = server_keys(self.server.servers())
        for req in reqs:
            if req.get("sessionID") != sid or req.get("id") in relayed:
                continue
            mine = self.state.made()
            decision, reason, tool, details = decide(req, keys, self.cfg.bridge_port, self.cfg.paths.workspace, self.cfg.approvals, mine)
            was = ""
            if tool in FILE_TOOLS and decision != "deny":
                was, problem = fingerprint(self.cfg, str(details.get("media_path") or ""))
                if problem:
                    decision, reason = "deny", problem
            if decision == "allow" or (decision == "ask" and
                                       self.state.granted(tool, policy.always_for(tool, details, self.cfg.approvals, mine))):
                self._reply(sid, req["id"], "once")
                continue
            if decision == "deny":
                self._reply(sid, req["id"], "reject", reason)
                continue
            task = self.state.get("current_task") or "?"
            code = self.state.create_approval(task, tool, details)
            try:
                question = request_text(code, tool, details, self.cfg.approvals, mine)
            except TooLong:
                self.state.decide(code, "expired")
                self._reply(sid, req["id"], "reject", TOO_LONG)
                continue
            if not self.sender.send(question):
                self.state.decide(code, "expired")
                self._reply(sid, req["id"], "reject", "The approval request could not be delivered on WhatsApp, so nothing ran.")
                continue
            self.state.set("question", code)
            links[code] = {"sid": sid, "req": req["id"], "file": was}
        for code, link in list(links.items()):
            row = self.state.approval(code)
            if row is None:
                links.pop(code)
                continue
            if row["status"] == "pending":
                if time.time() - row["created_at"] > self.cfg.approval_timeout_s:     # State stamps real time
                    self.state.decide(code, "expired")
                    self.sender.send(f"{code} got no answer in {self.cfg.approval_timeout_s // 60} min, so I skipped it.")
                    self._reply(link["sid"], link["req"], "reject", "No answer within the time limit; the action was skipped.")
                    links.pop(code)
                continue
            changed = link.get("file") and fingerprint(self.cfg, json.loads(row["input_json"]).get("media_path") or "")[0] != link["file"]
            if row["status"] == "allow" and changed:
                done = self._reply(link["sid"], link["req"], "reject", "The file changed after the owner was asked, so nothing was sent. Ask again.")
            elif row["status"] == "allow":
                done = self._reply(link["sid"], link["req"], "once")
            else:
                why = row["note"] or "no reason given"
                done = self._reply(link["sid"], link["req"], "reject", f"{self.cfg.owner} said no on WhatsApp ({why}).")
            if done or link["req"] not in waiting:
                links.pop(code)                      # otherwise answer it again next time, not as a new request
        self._save_links(links)

    # results
    def drain(self) -> list[Outcome]:
        out, self.stash = self.stash, []
        sid = self.state.get("main_session")
        if not self.pending:
            return out
        if not sid or not self.server.alive():
            ids, self.pending = self.pending, []
            self.failures += 1
            return out + [Outcome("exit", ids, "OpenCode stopped unexpectedly", ok=False)]
        self._relay_permissions(sid)
        return out + self._poll(sid)

    def _poll(self, sid: str) -> list[Outcome]:
        try:
            msgs = self.server.call("GET", f"/api/session/{sid}/message?limit=60&order=desc").get("data", [])
        except Exception:
            msgs = []
        since_ms = self.turn_started * 1000 - 1000
        recent = sorted((m for m in reversed(msgs) if (m.get("time") or {}).get("created", 0) >= since_ms),
                        key=lambda m: m["time"]["created"])
        users = [i for i, m in enumerate(recent) if m.get("type") == "user"]
        if users:
            tail = recent[users[-1] + 1:]
            texts = [tidy(p.get("text", "")) for m in tail if m.get("type") == "assistant"
                     for p in m.get("content", []) if p.get("type") == "text"]
            texts = [t for t in texts if t]
            if texts:
                self.last_text = texts[-1]
            for m in tail:
                tokens = m.get("tokens") if m.get("type") == "assistant" else None
                if tokens:
                    cache = tokens.get("cache") or {}
                    used = int(tokens.get("input") or 0) + int(cache.get("read") or 0) + int(cache.get("write") or 0)
                    if used:
                        self.context_tokens = used
            idle = [m for m in tail if m.get("type") == "idle"]
            if idle:
                errors = [((m.get("error") or {}).get("message") or "") for m in tail if m.get("error")]
                errors = [e for e in errors if e]
                last = idle[-1]
                ids, self.pending = self.pending, []
                self.last_activity = self.clock()
                self.turns += 1
                self.failures = 0
                ok = last.get("outcome") == "succeeded" and not (errors and not texts)
                text = (self.last_text or "(no reply text)") if ok else (errors[-1] if errors else f"the run {last.get('outcome')}")[:500]
                return [Outcome("result", ids, text, ok, sid)]
        now = self.clock()
        running_for = now - self.turn_started
        if running_for > self.cfg.task_timeout_s:
            limit = self.cfg.task_timeout_s // 60
            return [Outcome("exit", self.kill(), f"hit the {limit}-minute limit", ok=False)]
        if running_for > self.PROGRESS_AFTER_S and now - self.last_progress > self.PROGRESS_EVERY_S:
            self.last_progress = now
            return [Outcome("progress", list(self.pending), self.last_text)]
        return []


def tidy(text: str) -> str:
    """Small models leak their thinking tags and write Markdown. WhatsApp shows both as clutter."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    if "</think>" in text:
        before, _, after = text.rpartition("</think>")
        text = after if after.strip() else before
    text = text.replace("<think>", "")
    text = re.sub(r"\*\*(.+?)\*\*", r"*\1*", text)                     # **bold** -> *bold*
    text = re.sub(r"(?m)^#{1,6}\s+(.+)$", r"*\1*", text)                 # headers -> bold lines
    return text.strip()


def warm_ollama(cfg: Config, opener=urllib.request.urlopen) -> None:
    """Load the model into memory so the first message doesn't wait for it."""
    body = json.dumps({"model": cfg.model, "prompt": "", "keep_alive": "30m"}).encode()
    try:
        opener(urllib.request.Request(f"{cfg.ollama_url}/api/generate", data=body, method="POST",
                                      headers={"Content-Type": "application/json"}), timeout=300).read()
    except Exception:
        pass


# ---- setting it up

GB = 1024 ** 3
# (least memory, model, context, thinking). From our blind-graded test on real requests (docs/local.md#the-benchmark).
# From 32 GB, qwen3.6:27b (19 GB) scored highest of every local model, level with Claude Opus on the screening set and
# ahead of the bigger qwen3.6:35b and qwen4:35b-a3b. At 24 GB it doesn't leave room, and gemma4:26b (16 GB) came next.
# Below that nothing beat qwen3.5:4b, with its thinking left on; qwen3.5:9b scored lower.
MODELS = ((32 * GB, "qwen3.6:27b", 65536, ""), (24 * GB, "gemma4:26b-a4b-it-qat", 32768, ""),
          (0, "qwen3.5:4b", 32768, ""))
MIN_OPENCODE = (2, 4)


def pick_model(memory: int) -> tuple[str, int, str]:
    """(model, context, reasoning effort) for a Mac with this much memory. An empty effort leaves the model's own."""
    for least, model, context, effort in MODELS:
        if memory >= least:
            return model, context, effort
    return MODELS[-1][1:]


def find_program(name: str) -> str | None:
    """Where the program is. For OpenCode, the newest copy: Homebrew's can lag behind OpenCode's own installer."""
    from .setup import find
    found = []
    try:
        found.append(find(name))
    except FileNotFoundError:
        pass
    for path in {"opencode": ["~/.opencode/bin/opencode"],
                 "ollama": ["/Applications/Ollama.app/Contents/Resources/ollama"]}.get(name, []):
        p = Path(path).expanduser()
        if p.exists() and str(p) not in found:
            found.append(str(p))
    if name == "opencode" and len(found) > 1:
        return max(found, key=opencode_version)
    return found[0] if found else None


def opencode_version(binary: str) -> tuple[int, ...]:
    out = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=30).stdout
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", out)
    return tuple(int(x) for x in m.groups() if x is not None) if m else ()


def ollama_models(cfg: Config, opener=urllib.request.urlopen) -> list[str] | None:
    """Models the kit's Ollama has, or None when it isn't answering."""
    try:
        with opener(f"{cfg.ollama_url}/api/tags", timeout=5) as r:
            return [m["name"] for m in json.load(r)["models"]]
    except (OSError, ValueError, KeyError):
        return None


def has_model(names: list[str], model: str) -> bool:
    return model in names or f"{model}:latest" in names
