"""The agent's own tool server.

Claude Code calls `approve` whenever a tool call needs permission. That posts
the request in your WhatsApp chat and waits for the router to record your
answer. No answer in time means no.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from . import policy
from .bridge import BridgeSender
from .config import load_config
from .state import State

FIRST = ("to", "recipient", "recipients", "cc", "bcc", "chat_jid", "channel", "channel_id", "subject", "summary",
         "title", "start", "end", "amount", "command", "message", "text", "body", "content")
LIMIT = 3000
LANE_REFUSAL = ("Not available in the quick lane: it only looks things up. Reply with exactly ESCALATE "
                "and nothing else, so the main agent takes this message.")


def friendly_tool(name: str) -> str:
    if name == "Bash":
        return "run a command on this computer"
    if name.startswith("mcp__"):
        parts = name.split("__")
        server = parts[1].replace("claude_ai_", "").replace("_", " ")
        return f"{parts[-1].replace('_', ' ').replace('-', ' ')} ({server})"
    return name


def summarize(tool_input: dict, limit: int = LIMIT) -> str:
    """Every input the tool will get, most telling first. Nothing is left out
    silently: hidden fields are how you'd approve something you didn't see."""
    keys = [k for k in FIRST if k in tool_input] + [k for k in tool_input if k not in FIRST]
    lines = []
    for key in keys:
        value = tool_input[key]
        if value in (None, "", [], {}):
            continue
        if isinstance(value, list) and all(isinstance(v, str) for v in value):
            value = ", ".join(value)
        lines.append(f"{key}: {value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)}")
    text = "\n".join(lines) or "(no details)"
    return text if len(text) <= limit else f"{text[:limit]}\n… and {len(text) - limit} more characters not shown"


def request_text(code: str, tool: str, tool_input: dict) -> str:
    warning = policy.warning(tool)
    always = f", or *always {code}* to stop asking for this tool" if policy.can_always(tool) else ""
    return (f"{warning + chr(10) if warning else ''}Can I do this? *{friendly_tool(tool)}*\n{summarize(tool_input)}\n\n"
            f"Reply *y {code}* or *n {code}* (you can add a reason){always}.")


def lane() -> str:
    return os.environ.get("WHATSAPP_AGENT_LANE", "main")


def task_key(lane_name: str) -> str:
    return "current_task" if lane_name == "main" else f"current_task:{lane_name}"


def decide(cfg, state: State, sender, tool: str, tool_input: dict, task_id: str,
           sleep=time.sleep, clock=time.time, lane_name: str = "main") -> dict:
    if lane_name != "main":
        return {"behavior": "deny", "message": LANE_REFUSAL}
    blocked, reason = policy.check(tool, tool_input, cfg.bridge_port)
    if blocked == "deny":                       # the hook already refuses these; this is the second lock
        return {"behavior": "deny", "message": reason}
    if policy.can_always(tool) and state.is_always(tool):
        return {"behavior": "allow", "updatedInput": tool_input}
    code = state.create_approval(task_id, tool, tool_input)
    if not sender.send(request_text(code, tool, tool_input)):
        state.decide(code, "expired")
        return {"behavior": "deny", "message": "The approval request could not be delivered on WhatsApp, so nothing ran."}
    deadline = clock() + cfg.approval_timeout_s
    while clock() < deadline:
        row = state.approval(code)
        if row["status"] == "allow":
            return {"behavior": "allow", "updatedInput": tool_input}
        if row["status"] in ("deny", "expired"):
            return {"behavior": "deny", "message": f"{cfg.owner} said no on WhatsApp ({row['note'] or 'no reason given'})."}
        sleep(1.0)
    state.decide(code, "expired")
    sender.send(f"{code} got no answer in {cfg.approval_timeout_s // 60} min, so I skipped it.")
    return {"behavior": "deny", "message": "No answer within the time limit; the action was skipped."}


MAX_FILE_BYTES = 60 * 1024 * 1024


PRIVATE = (".ssh", ".aws", ".gnupg", ".config", ".claude", ".claude.json", ".netrc", "Library/Keychains", "Library/Cookies",
           "Library/Application Support/Google/Chrome", "Library/Messages")


def sendable(path: Path, cfg) -> bool:
    """Keep passwords, sessions and the kit's own files out of chat. Call with a resolved path, so links don't fool it."""
    root = cfg.root.resolve()
    if path.is_relative_to(root):
        store = cfg.paths.store.resolve()
        chat_media = path.is_relative_to(store) and path.parent != store
        return path.is_relative_to(cfg.paths.workspace.resolve()) or chat_media
    return not any(path.is_relative_to(Path.home().resolve() / p) for p in PRIVATE)


def send_file_checked(cfg, sender, path: str, caption: str, lane_name: str = "main") -> str:
    if lane_name != "main":
        return LANE_REFUSAL
    p = Path(path).expanduser().resolve()
    if not p.is_file():
        return f"No file at {path}."
    if not sendable(p, cfg):
        return "That file is private to this computer, so it can't be sent."
    if p.stat().st_size > MAX_FILE_BYTES:
        return "That file is over 60 MB; WhatsApp won't take it."
    return "Sent." if sender.send_file(str(p), caption) else "The WhatsApp bridge refused the file."


def main() -> None:
    from mcp.server.fastmcp import FastMCP

    cfg = load_config()
    state = State(cfg.paths.state_db)
    sender = BridgeSender(cfg.bridge_url, cfg.reply_to, token_file=cfg.paths.token)
    server = FastMCP(policy.OWN_SERVER)
    my_lane = lane()

    @server.tool(structured_output=False)
    def approve(tool_name: str, input: dict, tool_use_id: str | None = None) -> str:
        """Ask the owner on WhatsApp whether this tool call may run."""
        return json.dumps(decide(cfg, state, sender, tool_name, input, state.get(task_key(my_lane)) or "?",
                                 lane_name=my_lane))

    @server.tool(structured_output=False)
    def send_me_file(path: str, caption: str = "") -> str:
        """Send a file (screenshot, PDF, boarding pass, receipt) to the owner's own WhatsApp chat.
        Use it to show a page that needs them (login, bot check) or a confirmation."""
        return send_file_checked(cfg, sender, path, caption, my_lane)

    server.run()


if __name__ == "__main__":
    main()
