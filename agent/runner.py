"""Long-lived headless Claude Code processes, one per lane.

Claude Code runs with --input-format stream-json, so it stays up between
messages: connected apps stay connected and follow-ups skip the ~7 s cold start.
A message that arrives mid-turn is folded into that turn by Claude Code, so one
`result` event can answer several messages; `pending` tracks which ones.

Two lanes share this class:
- main: the full agent. Remembers its conversation.
- fast: a small, cheap model for lookups. Read-only; hands real work to main.

Each process gets a short system prompt and nine tools instead of Claude Code's
defaults. That is about 6,400 tokens of overhead per message instead of 20,000,
which is most of what makes a $20 plan last.
"""
from __future__ import annotations

import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import certifi

from .brains import brain, environment
from .config import Config, write_private

APPROVER_TOOL = "mcp__wazir__approve"
TOOLS = ("Bash", "Read", "Write", "Edit", "Glob", "Grep", "WebFetch", "ToolSearch")
FAST_TOOLS = ("Read", "Glob", "Grep", "WebFetch", "ToolSearch")


@dataclass(frozen=True)
class Lane:
    name: str                       # "main" | "fast"; the approval tool sees it as WAZIR_LANE
    model: str
    effort: str
    tools: tuple[str, ...] = TOOLS
    chrome: bool = False
    resume: bool = True
    timeout_s: int = 45 * 60

    def key(self, base: str) -> str:
        """State key for this lane: main keeps the plain names."""
        return base if self.name == "main" else f"{base}:{self.name}"


def main_lane(cfg: Config) -> Lane:
    return Lane("main", cfg.model, cfg.effort, chrome=cfg.chrome and brain(cfg).chrome, timeout_s=cfg.task_timeout_s)


def fast_lane(cfg: Config) -> Lane:
    return Lane("fast", cfg.quick_model, cfg.quick_effort, tools=FAST_TOOLS, resume=False, timeout_s=cfg.quick_timeout_s)


def prompt_file(cfg: Config, lane: str, prompt: str) -> Path:
    """The prompt has the owner's notes in it, and any user of this Mac can read a program's command line."""
    path = cfg.root / f"prompt-{lane}.md"
    write_private(path, prompt)
    return path


def build_command(cfg: Config, resume_session: str | None, prompt: str, lane: Lane | None = None) -> list[str]:
    lane = lane or main_lane(cfg)
    b = brain(cfg)
    tools = lane.tools + (("WebSearch",) if b.web_search else ())
    skills = lane.name == "main" and any(cfg.paths.skills.glob("skills/*/SKILL.md"))
    if skills:
        tools += ("Skill",)
    cmd = [
        cfg.claude_bin, "-p",
        "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
        "--permission-mode", cfg.permission_mode or b.permission_mode,   # config can overrule the brain; docs/approvals.md
        "--permission-prompt-tool", APPROVER_TOOL,
        "--mcp-config", str(cfg.paths.mcp),
        "--settings", str(cfg.paths.settings),
        "--setting-sources", "",            # ignore whatever plugins and hooks this computer's own setup has
        *(["--plugin-dir", str(cfg.paths.skills)] if skills else ["--disable-slash-commands"]),
        "--tools", ",".join(tools),
        "--system-prompt-file", str(prompt_file(cfg, lane.name, prompt)),
        "--model", lane.model,
        "--effort", lane.effort,
        "--chrome" if lane.chrome else "--no-chrome",
    ]
    if not b.connectors:
        cmd.append("--strict-mcp-config")
    if resume_session and lane.resume:
        cmd += ["--resume", resume_session]
    return cmd


def session_file(cfg: Config, session_id: str) -> Path:
    """Where Claude Code keeps a session's transcript for this working directory."""
    slug = "".join(c if c.isalnum() else "-" for c in str(cfg.paths.workspace))
    return Path.home() / ".claude" / "projects" / slug / f"{session_id}.jsonl"


def user_line(text: str) -> str:
    return json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n"


@dataclass
class Outcome:
    kind: str                       # "result" | "exit" | "progress"
    task_ids: list[int] = field(default_factory=list)
    text: str = ""
    ok: bool = True
    session_id: str | None = None


def default_spawn(cfg: Config, cmd: list[str], lane: Lane):
    cfg.paths.logs.mkdir(parents=True, exist_ok=True)
    cfg.paths.workspace.mkdir(parents=True, exist_ok=True)
    env = environment(cfg) | {"WAZIR_LANE": lane.name, "WAZIR_BRIDGE_PORT": str(cfg.bridge_port),
                              "WAZIR_HOME": str(cfg.root)}
    # In the sandbox, curl can't reach the macOS service that knows newer certificate issuers. Give it Mozilla's list.
    env["CURL_CA_BUNDLE"] = certifi.where()
    # A Mac without Apple's developer tools has no working python3. Lend the agent ours; it can't change it.
    env["PATH"] = os.pathsep.join([str(Path(sys.executable).parent), env.get("PATH", "/usr/bin:/bin")])
    err = open(cfg.paths.logs / "claude.log", "a")
    try:
        return subprocess.Popen(cmd, cwd=str(cfg.paths.workspace), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=err, text=True, bufsize=1, start_new_session=True)
    finally:
        err.close()


class Conversation:
    PROGRESS_AFTER_S = 90
    PROGRESS_EVERY_S = 180

    def __init__(self, cfg: Config, state, spawn: Callable | None = None, clock=time.time,
                 lane: Lane | None = None, prompt: Callable[[], str] | None = None):
        self.cfg = cfg
        self.state = state
        self.lane = lane or main_lane(cfg)
        self.spawn = spawn or (lambda cmd: default_spawn(cfg, cmd, self.lane))
        self.clock = clock
        self.prompt = prompt or (lambda: "You are a personal assistant.")
        self.proc = None
        self.events: queue.Queue = queue.Queue()
        self.pending: list[int] = []
        self.turn_started = 0.0
        self.last_activity = 0.0
        self.last_progress = 0.0
        self.last_text = ""
        self.started_at = 0.0          # when the current process was spawned
        self.used = False              # has the current process been sent anything
        self.turns = 0                 # finished turns in the current process
        self.context_tokens = 0        # size of the context at the last model call
        self.failures = 0              # warm processes that died unused, in a row

    # process
    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def transcript(self, session_id: str) -> Path | None:
        return session_file(self.cfg, session_id)

    def receive(self, path: str, msg_id: str = "") -> str | None:
        """Where the agent should look for a file the owner sent. Claude Code can read the bridge's copy."""
        return path

    def shutdown(self) -> None:
        self.kill()

    def _start(self) -> None:
        resume = self.state.get("main_session") if self.lane.resume else None
        self.proc = self.spawn(build_command(self.cfg, resume, self.prompt(), self.lane))
        self.started_at = self.clock()
        self.used = False
        self.turns = 0
        self.context_tokens = 0
        if isinstance(self.proc, subprocess.Popen):
            self.state.set(self.lane.key("live_pgid"), str(self.proc.pid))
        threading.Thread(target=self._pump, args=(self.proc,), daemon=True).start()

    def _pump(self, proc) -> None:
        for line in proc.stdout:
            try:
                self.events.put((proc, json.loads(line)))
            except (json.JSONDecodeError, TypeError):
                continue
        self.events.put((proc, {"type": "_exit"}))

    def prewarm(self) -> bool:
        """Start a process that waits for its first message. True if one was started."""
        if self.alive():
            return False
        self._start()
        return True

    def send(self, task_id: int, text: str) -> bool:
        """Feed a message in. Returns True when a cold start was needed."""
        cold = not self.alive()
        if cold:
            self._start()
        try:
            self.proc.stdin.write(user_line(text))
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            self._start()
            cold = True
            self.proc.stdin.write(user_line(text))
            self.proc.stdin.flush()
        if not self.pending:
            self.turn_started = self.clock()
            self.last_progress = 0.0
            self.last_text = ""
        self.pending.append(task_id)
        self.used = True
        self.last_activity = self.clock()
        self.state.set(self.lane.key("current_task"), str(task_id))
        return cold

    def kill(self) -> list[int]:
        ids, self.pending = self.pending, []
        proc, self.proc = self.proc, None
        if proc is not None and proc.poll() is None:
            if isinstance(proc, subprocess.Popen):
                try:
                    os.killpg(proc.pid, signal.SIGTERM)   # Claude plus its MCP servers
                except (ProcessLookupError, PermissionError):
                    proc.terminate()
            else:
                proc.terminate()
        return ids

    # events
    def drain(self) -> list[Outcome]:
        out: list[Outcome] = []
        while True:
            try:
                proc, ev = self.events.get_nowait()
            except queue.Empty:
                break
            if proc is not self.proc:
                continue                      # from a process we already killed or closed
            kind = ev.get("type")
            if kind == "system" and ev.get("subtype") == "init" and ev.get("session_id") and self.lane.resume:
                self.state.set("live_session", ev["session_id"])
            elif kind == "assistant":
                msg = ev.get("message", {})
                usage = msg.get("usage") or {}
                ctx = sum(int(usage.get(k) or 0) for k in
                          ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
                if ctx:
                    self.context_tokens = ctx
                for block in msg.get("content", []):
                    if block.get("type") == "text" and block.get("text", "").strip():
                        self.last_text = block["text"].strip()
            elif kind == "result":
                ids, self.pending = self.pending, []
                self.last_activity = self.clock()
                self.turns += 1
                self.failures = 0
                ok = not ev.get("is_error")
                text = (ev.get("result") or "").strip() or ("(no reply text)" if ok else "the run reported an error")
                out.append(Outcome("result", ids, text, ok, ev.get("session_id")))
            elif kind == "_exit":
                ids, self.pending = self.pending, []
                if not self.used:
                    self.failures += 1
                self.proc = None
                if ids:
                    out.append(Outcome("exit", ids, "Claude Code stopped unexpectedly", ok=False))
        if self.pending and self.alive():
            now = self.clock()
            running_for = now - self.turn_started
            if running_for > self.lane.timeout_s:
                ids = self.kill()
                limit = f"{self.lane.timeout_s // 60}-minute" if self.lane.timeout_s >= 60 else f"{self.lane.timeout_s}-second"
                out.append(Outcome("exit", ids, f"hit the {limit} limit", ok=False))
            elif running_for > self.PROGRESS_AFTER_S and now - self.last_progress > self.PROGRESS_EVERY_S:
                self.last_progress = now
                out.append(Outcome("progress", list(self.pending), self.last_text))
        return out


def kill_stale(state, opencode_port: int = 0) -> int:
    """Kill Claude and OpenCode process groups left over from a previous router run.
    Checks each PID still belongs to that program before signalling (PIDs get reused)."""
    killed = 0
    stale = {"live_pgid": ["claude"], "live_pgid:fast": ["claude"],
             "local_pgid": ["opencode", "serve", f"--port {opencode_port}"]}
    for key, marks in stale.items():
        pgid = state.get(key)
        state.set(key, None)
        if not pgid:
            continue
        cmd = subprocess.run(["ps", "-o", "command=", "-p", pgid], capture_output=True, text=True).stdout
        if not all(m in cmd for m in marks):
            continue
        try:
            os.killpg(int(pgid), signal.SIGTERM)
            killed += 1
        except (ProcessLookupError, PermissionError, ValueError):
            continue
    return killed
