"""What the agent may do by itself, what waits for your "y", and what it may never do.

A PreToolUse hook (hook.py) asks this file about every shell command, web page
and connected-app tool. New tools work without editing a list: a tool runs by
itself only if its name starts with a lookup word like "get" or "search".
Everything else waits for you.

Matching text can't catch every shell trick, so it is only the first layer. The
shell also runs in a macOS sandbox (setup.py) that can't write outside the
agent's own folder or read the kit's secrets, whatever the command looks like.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

OWN_SERVER = "wazir"
OWN_TOOLS = {"approve", "send_me_file", "publish_site", "list_sites", "remove_site"}   # exact names, nothing else
CHROME = "mcp__claude-in-chrome__"

READ = set("""get list search read find fetch query view show check lookup describe count whoami suggest
resolve browse download""".split())
WRITE = set("""send reply forward post publish share unshare delete trash remove archive create update edit write
append insert move rename copy cancel respond rsvp accept decline invite pay transfer request purchase buy book order
execute exec run upload merge schedule add set upsert assign label unlabel mark react join leave call start stop pause
resume approve submit sign import sync disconnect connect revoke grant clear replace batch modify change save reset
enable disable toggle drop unsubscribe subscribe close reopen reserve checkout""".split())
# An app's name in front of the verb, as in drive_search or sheets_get.
APPS = set("gmail calendar drive sheets docs slides slack notion github outlook teams".split())
# "always" would hand a hijacked agent a way to message people, spend money or destroy things unseen.
NEVER_ALWAYS = set("""send reply forward post publish share delete trash remove pay transfer purchase buy book order
execute exec run call""".split())

_ASK_SHELL = re.compile(
    r"\b(osascript|sudo|launchctl|crontab|pmset|sendmail|scp|rsync|sftp|telnet|ftp)\b|\bdefaults\s+write\b"
    r"|\bsecurity\s+[a-z]+-|(^|[;&|(\n]\s*)(ssh|nc|ncat|mail)\s"
    r"|about-me\.md|\bgit\b[^;&|\n]*\bpush\b|\bgh\s+(?!\S+\s+(view|list|status)\b)|\brm\s+-\w*[rf]"
    # curl uploads, including bundled short options such as -sd; wget's equivalents
    r"|\bcurl\b.*(\s-[A-Za-z]*[dFTX]|--data|--form|--upload|--request|--json)"
    r"|\bwget\b.*--(post|body|method)", re.DOTALL)
# The kit's own controls. Without this the agent could approve its own requests
# or message people straight through the bridge.
_OFF_LIMITS = re.compile(r"api-token|whatsapp\.db|agent\.db|messages\.db|claude-settings\.json|extra-mcp"
                         r"|\.wazir/(config|mcp|state|bridge|kit-skills|opencode)|\.whatsapp-agent\b"
                         r"|/api/(send|react|creategroup|updateparticipants|setgroup)|agent\.(approver|hook|router|cli)"
                         r"|\./kit\b|(wazir|whatsapp-agent)-(openrouter|cloudflare)|sqlite3?\b[^|;&]*\bapprovals\b", re.IGNORECASE)
# Exact search pages, which may carry a short query. Whole sites won't do: anyone can make a page on google.com.
SEARCH_PAGES = {("duckduckgo.com", "/"), ("html.duckduckgo.com", "/html/"), ("www.google.com", "/search"),
                ("www.bing.com", "/search"), ("en.wikipedia.org", "/w/index.php")}
_HOST = re.compile(r"[a-z0-9-]{1,40}(\.[a-z0-9-]{1,40})+")


def plain_address(url: str) -> bool:
    """Short, ordinary, and with nothing tucked into it. A trickster's page could still read a few words from the
    path, so this narrows the leak without closing it; docs/privacy.md says so."""
    if len(url) > 200 or not re.fullmatch(r"https?://[!-\[\]-~]+", url):       # printable ASCII, no spaces or backslashes
        return False
    try:
        u = urlsplit(url)
        host, port = u.hostname or "", u.port
    except ValueError:
        return False
    if not _HOST.fullmatch(host) or len(host) > 60 or "@" in u.netloc or port not in (None, 80, 443) or u.fragment:
        return False
    if u.query:
        return (host, u.path) in SEARCH_PAGES
    return len(u.path) <= 120 and "%" not in u.path and all(len(part) <= 80 for part in u.path.split("/"))


def words(tool: str) -> list[str]:
    name = tool.split("__")[-1]
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    return [w for w in re.split(r"[^a-z0-9]+", name.lower()) if w]


def lookup_only(tool: str) -> bool:
    """True when the name leads with a lookup verb and no other word suggests a change."""
    w = words(tool)
    server = words(tool.split("__")[1].replace("__", "_"))
    while len(w) > 1 and w[0] in server:         # slack_read_channel -> read_channel
        w = w[1:]
    if len(w) > 1 and w[0] in APPS:
        w = w[1:]
    return bool(w) and w[0] in READ and not set(w) & WRITE


NOTES = "about-me.md"          # the owner's notes, read into every conversation


def touches_notes(path: str) -> bool:
    """The notes by name, through a symlink, or through a second hard link to the same file."""
    if not path:
        return False
    p = Path(path).expanduser()
    names = {p.name.lower()}
    try:
        names.add(p.resolve().name.lower())
        if p.exists() and p.stat().st_nlink > 1:
            return True
    except (OSError, RuntimeError):
        return True                               # can't tell; ask
    return NOTES in names


def check(tool: str, tool_input: dict, bridge_port: int = 0, mode: str = "") -> tuple[str | None, str]:
    """Returns (decision, reason): "allow", "ask", "deny", or None to leave it to Claude Code's own rules."""
    if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        path = str(tool_input.get("file_path") or tool_input.get("notebook_path") or "")
        if touches_notes(path):
            return "ask", "This changes your notes, which the agent reads at the start of every conversation."
        return None, ""
    if tool == "Bash":
        command = str(tool_input.get("command", ""))
        if _OFF_LIMITS.search(command) or (bridge_port and re.search(rf"(127\.0\.0\.1|localhost|\[::1\]):{bridge_port}\b", command)):
            return "deny", "That touches the agent's own controls. Use the WhatsApp tools, or tell the owner what is broken."
        if _ASK_SHELL.search(command.replace("\\\n", " ")):
            return "ask", "This command can change this computer or send something out."
        return None, ""
    if tool == "WebFetch":
        # An address can carry stolen text to whoever owns the site. On a Claude plan, Anthropic's check reviews each one.
        if mode == "auto":
            return None, ""
        if plain_address(str(tool_input.get("url", ""))):
            return "allow", "A short, plain web address."
        return "ask", "This web address has room to carry your information."
    if not tool.startswith("mcp__") or tool.startswith(CHROME):
        return None, ""
    if tool.startswith(f"mcp__{OWN_SERVER}__") and tool.split("__", 2)[2] in OWN_TOOLS:
        return "allow", "Built into the kit; it can only reach the owner's own chat."
    w = words(tool)
    if "share" in w and re.search(r'"(anyone|public)"', json.dumps(tool_input).lower()):
        return "deny", "Sharing with anyone who has the link is blocked. Share with named people instead."
    if "draft" in w and w[0] in ("create", "update", "draft") and not {"send", "delete"} & set(w):
        return "allow", "A draft stays in the owner's own account."
    if lookup_only(tool):
        return "allow", "Lookup only."
    if set(w) & WRITE:
        return "ask", "This sends, changes or deletes something."
    return "ask", "The kit doesn't recognise this tool, so it asks."


def can_always(tool: str) -> bool:
    if tool.startswith("mcp__"):
        return not set(words(tool)) & NEVER_ALWAYS
    return tool in ("WebSearch", "Read", "Glob", "Grep")


def warning(tool: str) -> str:
    w = set(words(tool)) if tool.startswith("mcp__") else set()
    if w & {"pay", "transfer", "purchase", "buy", "order"} or {"send", "money"} <= w or {"request", "money"} <= w:
        return "⚠️ This moves money."
    if tool == f"mcp__{OWN_SERVER}__publish_site":
        return "⚠️ Anyone with the link will be able to open this."
    if w & {"delete", "trash", "remove"}:
        return "⚠️ This deletes something."
    return ""
