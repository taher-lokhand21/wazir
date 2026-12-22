"""What the agent may do by itself, what waits for your "y", and what it may never do.

A PreToolUse hook (hook.py) asks this file about every shell command, web page
and connected-app tool. Most app tools just run. The ones that reach other
people, delete, spend, publish, hand out access or run code wait for you.
Decisions come in this order, and none of them is made by a model:

1. Fixed blocks: the kit's own controls, and sharing with "anyone who has the link".
2. Your rules, from "approvals" in config.json. The strictest match wins.
3. Your "always" answers. Each covers one tool and the people it was given for.
4. The defaults below, by kind of action. "approvals" can change those too.

Matching text can't catch every shell trick, so it is only the first layer. The
shell also runs in a macOS sandbox (setup.py) that can't write outside the
agent's own folder or read the kit's secrets, whatever the command looks like.
"""
from __future__ import annotations

import json
import re
from fnmatch import fnmatchcase
from pathlib import Path
from urllib.parse import urlsplit

OWN_SERVER = "wazir"
OWN_TOOLS = {"approve", "send_me_file", "publish_site", "list_sites", "remove_site", "search_conversations", "add_schedule",
             "list_schedules", "remove_schedule", "ask_sahifa"}   # exact names, nothing else
CHROME = "mcp__claude-in-chrome__"

# What each kind of app action does unless you say otherwise.
DEFAULTS = {"lookups": "allow", "other": "allow", "sends": "ask", "deletes": "ask", "money": "ask", "public": "ask",
            "access": "ask", "code": "ask"}
EFFECTS = ("allow", "ask", "deny")
WHY = {"lookups": "Lookup only.", "other": "An everyday change in the owner's own apps.", "sends": "This reaches other people.",
       "deletes": "This deletes or cancels something.", "money": "This spends or moves money.",
       "public": "This puts something in public.", "access": "This changes who can get in, or where things are sent.",
       "code": "This runs code."}

READ = set("""get list search read find fetch query view show check lookup describe count whoami suggest
resolve browse download recall recent""".split())
MONEY = set("pay payment transfer purchase buy order checkout book reserve donate tip refund payout wire".split())
ACCESS = set("""grant revoke permission permissions sharing webhook webhooks forwarding filter filters token tokens credential
credentials password passwords secret secrets role roles delegate shared collaborator collaborators acl access admin
owner ownership visibility""".split())
PUBLIC = set("publish deploy push merge".split())
CODE = set("execute exec eval".split())
DELETE = set("delete trash remove purge wipe clear drop destroy cancel unsubscribe".split())
SEND = set("send reply forward post share invite respond rsvp comment tweet call message notify submit sms dm broadcast announce".split())
SEND_FIRST = set("email mail text ping".split())       # a verb only in front: email_customer sends, archive_email doesn't
# After a lookup verb these are things to read: get_message, list_orders, get_permission.
NOUNS = set("""message call comment post order book share payment payout transfer refund permission permissions sharing webhook
webhooks filter filters role roles draft label assign import shared collaborator collaborators acl access admin owner
ownership visibility sms dm""".split())
CHANGE = MONEY | ACCESS | PUBLIC | CODE | DELETE | SEND | set("""unshare archive create update edit write append insert move
rename copy accept decline request run upload merge schedule add set upsert assign label unlabel mark react join leave
start stop pause resume approve sign import sync disconnect connect replace batch modify change save reset enable disable
toggle subscribe close reopen discard draft""".split())
# An app's name in front of the verb, as in drive_search or sheets_get.
APPS = set("gmail calendar drive sheets docs slides slack notion github outlook teams".split())
# Fields that say who an action reaches. An "always" answer is tied to these.
PEOPLE = ("to", "cc", "bcc", "recipient", "recipients", "attendees", "guests", "invitees", "chat_jid", "jid", "phone", "email",
          "emails", "emailaddress", "channel", "channel_id", "conversation_id", "user_id", "username", "target")
THREAD = ("thread_id", "threadid", "thread_ts")
# Fields that can't change who an action reaches or hand over a file. Any other one (message_id, room, attachments...)
# might, so then there is no "always" and no rule about people can loosen it.
HARMLESS = set("""start end date time timezone time_zone start_time end_time starttime endtime location all_day allday format
parse_mode language priority""".split())
TEXT_FIELDS = {"body", "text", "message", "content", "subject", "caption", "html", "htmlbody", "description", "title", "summary", "account"}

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
                         r"|\.wazir/(config|mcp|state|bridge|kit-skills|opencode|voice)|\.whatsapp-agent\b"
                         r"|/api/(send|react|creategroup|updateparticipants|setgroup)|agent\.(approver|hook|router|cli)"
                         r"|\./kit\b|(wazir|whatsapp-agent)-(openrouter|cloudflare|sahifa)|sqlite3?\b[^|;&]*\bapprovals\b", re.IGNORECASE)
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


def verbs(tool: str) -> list[str]:
    """The tool's words without its server's or app's name in front: slack_read_channel -> read, channel."""
    w = words(tool)
    server = words(tool.split("__")[1]) if tool.count("__") >= 2 else []
    while len(w) > 1 and w[0] in server:
        w = w[1:]
    return w[1:] if len(w) > 1 and w[0] in APPS else w


def joined(w: list[str]) -> bool:
    """A name that says it does one thing and then another."""
    return bool({"and", "then", "or"} & set(w))


def lookup_only(tool: str) -> bool:
    """True when the name leads with a lookup verb and no other word suggests a change."""
    w = verbs(tool)
    if not w or w[0] not in READ:
        return False
    rest = words(tool)
    rest.remove(w[0])
    if joined(rest):                               # get_and_share does two things, so its nouns are verbs
        return not set(rest) & (CHANGE | SEND_FIRST)
    name = re.sub(r"\bmerge requests?\b", "", " ".join(rest))          # GitLab's name for a pull request
    return not set(name.split()) & (CHANGE - NOUNS)


def kind(tool: str, tool_input: dict | None = None) -> str:
    """Which row of DEFAULTS an app tool falls under."""
    if lookup_only(tool):
        return "lookups"
    have = set(words(tool))                        # the whole name: a server called "pay" doesn't hide pay_invoice
    first = words(tool) if joined(words(tool)) else verbs(tool)[:1]
    if have & MONEY or {"send", "money"} <= have or {"request", "money"} <= have:
        return "money"
    if have & ACCESS or (have & {"link", "links"} and have & {"create", "generate", "make", "enable"}) or (have & {"add", "create", "remove", "delete", "invite"} and have & {"account", "user", "member", "key"}):
        return "access"
    if have & PUBLIC:
        return "public"
    if have & CODE or ("run" in have and have & {"script", "command", "code", "shell", "sql"}):
        return "code"
    if have & {"label", "labels", "unlabel", "reaction"} or ("draft" in have and not have & {"send", "trash"}):
        return "other"                             # labels and drafts stay in the owner's own account
    if have & DELETE:
        return "deletes"
    guests = any(v and re.search(r"attendee|guest|invitee", k, re.IGNORECASE) for k, v in (tool_input or {}).items())
    if have & SEND or guests or set(first) & SEND_FIRST:           # an event with guests emails them
        return "sends"
    if have & {"issue", "issues", "pull", "pr", "ticket", "tickets"}:
        return "sends"                             # the rest of the project hears about these
    if have & {"event", "events", "meeting"} and have & {"update", "move", "edit", "change", "patch", "modify", "reschedule"} \
            and not have & {"note", "notes"} and not quiet(tool_input or {}):
        return "sends"                             # it may have guests already, and the call doesn't say
    return "other"


def quiet(tool_input: dict) -> bool:
    """The call itself says no guest is told, in a field whose meaning we know, and nothing else in it disagrees."""
    says = [(re.sub(r"[^a-z]", "", k.lower()), v) for k, v in tool_input.items()         # every one, even two spellings of one name
            if re.search(r"send.?updates|notif", k, re.IGNORECASE)]
    known = {"sendupdates", "sendnotifications", "notificationlevel", "notifyguests", "notifyattendees"}
    return bool(says) and all(k in known and (v is False or (isinstance(v, str) and v.lower() in ("none", "false"))) for k, v in says)


UNCLEAR = "(someone I can't make out)"


def flat(value) -> list[str]:
    """Every address or value inside an argument: lists, {"email": ...} entries, and "a@x, Bob <b@x>" text."""
    if isinstance(value, dict):
        named = [v for k, v in value.items() if k.lower() in ("email", "address", "id", "jid", "phone")]
        return [x for v in (named or list(value.values())) for x in flat(v)]
    if isinstance(value, (list, tuple)):
        return [x for v in value for x in flat(v)]
    out = []
    for part in re.split(r"[,;\n]", "" if value is None else str(value)):
        part = part.strip().lower()
        if "<" in part or ">" in part or part.count("@") > 1 or re.search(r"@\S*\s", part):
            m = re.fullmatch(r"[^<>@]*<([^<>\s@:]+(?:@[^<>\s@:]+)?)>", part)
            if not m:                              # two addresses, or one hiding in the name: count them all, trust none
                out += [*re.findall(r"[^\s<>\"'()]+@[^\s<>\"'()]+", part), UNCLEAR]
                continue
            part = m[1]
        if part:
            out.append(re.sub(r"^\+?(\d{7,15})(@s\.whatsapp\.net)?$", r"\1", part))
    return out


_ADDRESS = re.compile(r"[^\s@]+@[^\s@]+")


def people(tool_input: dict) -> list[str]:
    """Everyone a call would reach. An address hiding in a field we don't know counts too."""
    found, threads = set(), set()
    for key, value in tool_input.items():
        name = key.lower()
        if name in PEOPLE or re.search(r"attendee|guest|invitee|recipient", name):
            found |= set(flat(value))
        elif name in THREAD:
            threads |= {f"thread {v}" for v in flat(value)}
        elif name not in TEXT_FIELDS:
            found |= {v for v in flat(value) if _ADDRESS.fullmatch(v)}
    return sorted(found | threads)                 # a reply with someone added reaches the thread and them


def understood(tool_input: dict) -> bool:
    """Whether people() can account for everyone this reaches, and it carries no file: a yes to texts isn't a yes to those."""
    for key, value in tool_input.items():
        name = key.lower()
        if value in (None, "", [], {}) or isinstance(value, bool) or name in PEOPLE or name in THREAD or name in TEXT_FIELDS \
                or name in HARMLESS or re.search(r"attendee|guest|invitee|recipient", name):
            continue
        return False
    return UNCLEAR not in people(tool_input)


_RULE = re.compile(r"(?P<name>[^()]+?)(?:\((?P<arg>[^=()]+)=(?P<glob>.*)\))?")


def read_rules(raw: dict) -> dict[str, str]:
    """Check the owner's rules once, so a typo stops the agent with an explanation and never loosens anything."""
    if not isinstance(raw, dict):
        raise ValueError('"approvals" has to be a list of rules like {"send_message": "ask"}')
    for rule, effect in raw.items():
        if not _RULE.fullmatch(rule) or effect not in EFFECTS:
            raise ValueError(f'approvals: "{rule}": "{effect}" isn\'t a rule. Use allow, ask or deny, as in "send_message(to=*@work.com)": "allow"')
    return raw


def matches(rule: str, tool: str, tool_input: dict, effect: str) -> bool:
    m = _RULE.fullmatch(rule)
    name = m["name"].strip().lower()
    full, short = tool.lower(), tool.split("__")[-1].lower()
    if not (fnmatchcase(full, name) or fnmatchcase(short, name)):
        return False
    if not m["arg"]:
        return True
    arg, glob = m["arg"].strip().lower(), m["glob"].strip().lower()
    values = [v for k, v in tool_input.items() if k.lower() == arg]
    values = flat(values) or [""]
    if effect == "allow":                          # to loosen, it has to hold for everyone the call reaches
        if arg not in PEOPLE:
            return all(fnmatchcase(v, glob) for v in values)
        everyone = people(tool_input)
        return bool(everyone) and understood(tool_input) and all(fnmatchcase(v, glob) for v in everyone)
    if arg in PEOPLE:                              # to tighten, anyone it reaches is enough, whichever field they're in
        values = values + people(tool_input)
    return any(fnmatchcase(v, glob) for v in values)


def app_rule(tool: str, tool_input: dict, rules: dict[str, str]) -> tuple[str, str, bool]:
    """(effect, reason, whether one of the owner's own rules decided)."""
    own = [(effect, rule) for rule, effect in rules.items() if rule not in DEFAULTS and matches(rule, tool, tool_input, effect)]
    if own:
        effect, rule = max(own, key=lambda r: EFFECTS.index(r[0]))
        return effect, f"Your rule: {rule}.", True
    what = kind(tool, tool_input)
    return rules.get(what, DEFAULTS[what]), WHY[what], False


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


def check(tool: str, tool_input: dict, bridge_port: int = 0, mode: str = "", rules: dict[str, str] | None = None,
          lane: str = "main") -> tuple[str | None, str]:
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
    if have_public_link(tool, tool_input):
        return "deny", "Sharing with anyone who has the link is blocked. Share with named people instead."
    if lane != "main" and not lookup_only(tool):
        return "deny", "The quick lane only looks things up. Reply with exactly ESCALATE so the main agent takes this message."
    effect, reason, _ = app_rule(tool, tool_input, rules or {})
    return effect, reason


def have_public_link(tool: str, tool_input: dict) -> bool:
    w = set(words(tool))
    return bool(w & {"share", "shared", "permission", "permissions", "sharing", "link", "links", "access", "visibility"}) and \
        re.search(r'"(anyone|public|anyonewithlink|anyone_with_link)"', json.dumps(tool_input).lower()) is not None


def always_for(tool: str, tool_input: dict, rules: dict[str, str] | None = None) -> list[str]:
    """Who an "always" answer would cover, or nothing when the question has to come up every time: money, deletes,
    public pages, access and code always ask, and so does anything you wrote an "ask" rule for."""
    if not tool.startswith("mcp__") or tool.startswith((f"mcp__{OWN_SERVER}__", CHROME)) or kind(tool, tool_input) != "sends":
        return []
    effect, _, own = app_rule(tool, tool_input, rules or {})
    return people(tool_input) if effect == "ask" and not own and understood(tool_input) else []


def warning(tool: str, tool_input: dict | None = None) -> str:
    if not tool.startswith("mcp__"):
        return ""
    if tool == f"mcp__{OWN_SERVER}__publish_site":
        return "⚠️ Anyone with the link will be able to open this."
    return {"money": "⚠️ This moves money.", "deletes": "⚠️ This deletes or cancels something.",
            "access": "⚠️ This changes who can get in.", "public": "⚠️ This will be public."}.get(kind(tool, tool_input), "")
