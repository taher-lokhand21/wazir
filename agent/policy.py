"""What the agent may do by itself, what waits for your "y", and what it may never do.

A PreToolUse hook (hook.py) asks this file about every shell command and every
connected-app tool. New tools work without editing a list: the tool's name is
split into words, and anything that isn't clearly a lookup waits for you.
"""
from __future__ import annotations

import json
import re

OWN_SERVER = "agentkit"
CHROME = "mcp__claude-in-chrome__"

READ = set("""get list search read find fetch query view show check lookup describe count status whoami suggest
resolve browse download recent info""".split())
WRITE = set("""send reply forward post publish share unshare delete trash remove archive create update edit write
append insert move rename copy cancel respond rsvp accept decline invite pay transfer request purchase buy book order
execute exec run upload merge schedule add set upsert assign label unlabel mark react join leave call start stop pause
resume approve submit sign import sync disconnect connect revoke grant clear replace batch""".split())
# "always" would hand a hijacked agent a way to message people, spend money or destroy things unseen.
NEVER_ALWAYS = set("""send reply forward post publish share delete trash remove pay transfer purchase buy book order
execute exec run call""".split())

_ASK_SHELL = re.compile(
    r"\b(osascript|sudo|launchctl|crontab|pmset|sendmail|scp|rsync)\b|\bdefaults\s+write\b"
    r"|\bsecurity\s+[a-z]+-|(^|[;&|(\n]\s*)(ssh|nc|ncat|mail)\s"
    r"|\bgit\s+push\b|\bgh\s+(?!\S+\s+(view|list|status)\b)|\brm\s+-\w*[rf]"
    r"|\bcurl\b.*(\s-X|\s-d|\s-F|\s-T|--data|--form|--upload|--request|--json)")
# The kit's own controls. Without this the agent could approve its own requests
# or message people straight through the bridge.
_OFF_LIMITS = re.compile(r"api-token|whatsapp\.db|agent\.db|claude-settings\.json|\.whatsapp-agent/(config|mcp|state)"
                         r"|/api/(send|react|creategroup|updateparticipants|setgroup)|agent\.(approver|hook|router|cli)"
                         r"|\./kit\b|whatsapp-agent-openrouter|sqlite3?\b[^|;&]*\bapprovals\b", re.IGNORECASE)


def words(tool: str) -> list[str]:
    name = tool.split("__")[-1]
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    return [w for w in re.split(r"[^a-z0-9]+", name.lower()) if w]


def check(tool: str, tool_input: dict, bridge_port: int = 0) -> tuple[str | None, str]:
    """Returns (decision, reason): "allow", "ask", "deny", or None to leave it to Claude Code's own rules."""
    if tool == "Bash":
        command = str(tool_input.get("command", ""))
        if _OFF_LIMITS.search(command) or (bridge_port and re.search(rf"(127\.0\.0\.1|localhost|\[::1\]):{bridge_port}\b", command)):
            return "deny", "That touches the agent's own controls. Use the WhatsApp tools, or tell the owner what is broken."
        if _ASK_SHELL.search(command):
            return "ask", "This command can change this computer or send something out."
        return None, ""
    if not tool.startswith("mcp__") or tool.startswith(CHROME):
        return None, ""
    if tool.startswith(f"mcp__{OWN_SERVER}__"):
        return "allow", "Built into the kit; it can only reach the owner's own chat."
    w = words(tool)
    if "share" in w and re.search(r'"(anyone|public)"', json.dumps(tool_input).lower()):
        return "deny", "Sharing with anyone who has the link is blocked. Share with named people instead."
    if "draft" in w and w[0] in ("create", "update", "draft") and not {"send", "delete"} & set(w):
        return "allow", "A draft stays in the owner's own account."
    if set(w) & WRITE:
        return "ask", "This sends, changes or deletes something."
    if set(w) & READ:
        return "allow", "Lookup only."
    return "ask", "The kit doesn't recognise this tool, so it asks."


def can_always(tool: str) -> bool:
    if tool.startswith("mcp__"):
        return not set(words(tool)) & NEVER_ALWAYS
    return tool in ("WebFetch", "WebSearch", "Read", "Glob", "Grep")


def warning(tool: str) -> str:
    w = set(words(tool)) if tool.startswith("mcp__") else set()
    if w & {"pay", "transfer", "purchase", "buy", "order"} or {"send", "money"} <= w or {"request", "money"} <= w:
        return "⚠️ This moves money."
    if w & {"delete", "trash", "remove"}:
        return "⚠️ This deletes something."
    return ""
