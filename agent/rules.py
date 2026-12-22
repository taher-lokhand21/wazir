"""Which messages in your own chat are commands, and what each one means."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .bridge import Msg
from .config import MARKER

_APPROVAL = re.compile(
    r"^\s*(?P<word>y|yes|ok|approve|n|no|deny|always)\b[\s,.:!-]*(?P<code>[A-Za-z0-9]{4})?\b\s*(?P<note>.*)$",
    re.IGNORECASE | re.DOTALL,
)
_BARE_APPROVAL = re.compile(r"^\s*(y|yes|ok|approve|n|no|deny|always)\s*[.!]*\s*$", re.IGNORECASE)
_DECISION = {"y": "allow", "yes": "allow", "ok": "allow", "approve": "allow",
             "n": "deny", "no": "deny", "deny": "deny", "always": "always"}
CONTROL = {"/new", "/reset", "/status", "/stop", "/help", "/schedules", "/approvals"}


def is_command(msg: Msg, self_jids: frozenset[str]) -> bool:
    if msg.chat_jid not in self_jids or not msg.is_from_me:
        return False
    text = msg.content.strip()
    if not text and not msg.media_type:
        return False
    return not text.startswith(MARKER)


@dataclass(frozen=True)
class Intent:
    kind: str                 # "approval" | "control" | "task" | "ambiguous_approval"
    text: str = ""
    code: str = ""
    decision: str = ""        # allow | deny | always
    command: str = ""
    bare: bool = False        # a "y" with no code


def parse(text: str, pending_codes: list[str]) -> Intent:
    stripped = text.strip()
    first = stripped.split(maxsplit=1)
    if first and first[0].lower() in CONTROL:
        return Intent("control", text=first[1].strip() if len(first) > 1 else "", command=first[0].lower())
    pending = {c.upper() for c in pending_codes}
    m = _APPROVAL.match(stripped)
    if m and pending:
        decision = _DECISION[m.group("word").lower()]
        code = (m.group("code") or "").upper()
        if code in pending:
            return Intent("approval", code=code, decision=decision, text=(m.group("note") or "").strip())
        if _BARE_APPROVAL.match(stripped):
            if len(pending) == 1:
                return Intent("approval", code=next(iter(pending)), decision=decision, bare=True)
            return Intent("ambiguous_approval", decision=decision)
    return Intent("task", text=stripped)


_FAST_PREFIX = re.compile(r"^\s*(?:fast|quick)\s*[:,-]\s*", re.IGNORECASE)
_DEEP_PREFIX = re.compile(r"^\s*deep\s*[:,-]\s*", re.IGNORECASE)


def route(text: str, quoted_text: str = "") -> tuple[str, str, bool]:
    """(lane, text, explicit). "fast: ..." and "deep: ..." pick a lane; a reply
    quoting the agent goes to main, which has the full conversation."""
    for prefix, lane in ((_FAST_PREFIX, "fast"), (_DEEP_PREFIX, "main")):
        m = prefix.match(text)
        if m and text[m.end():].strip():
            return lane, text[m.end():].strip(), True
    return "main", text, (quoted_text or "").lstrip().startswith(MARKER)


# Quick-lane routing. Deliberately conservative: a miss just means the main
# conversation answers (slower, same quality); a false hit costs a few seconds
# because the quick lane replies ESCALATE and the router hands it to main.
_QUESTION_START = re.compile(
    r"^(what|what'?s|whats|when|when'?s|where|where'?s|who|who'?s|whos|which|whose|is|are|am|was|were|do|does|"
    r"did|has|have|had|any|anything|how (many|much|long|far|is|are|was|did|do|does)|r u|ru|are u|u there|"
    r"you there|check|show me|list|tell me)\b", re.IGNORECASE)
_LOOKUP_TOPIC = re.compile(
    r"\b(cal|calendar|meetings?|agenda|flights?|status|weather|time|online|today|tomorrow|tonight|"
    r"this week|next week|inbox|unread|emails?)\b", re.IGNORECASE)
_ACTION = re.compile(
    r"\b(send|reply|respond|draft|write|order|buy|book|pay|reschedule|cancel|create|update|delete|remove|build|fix|"
    r"deploy|research|plan|analy[sz]e|compare|find me|make|set ?up|share|forward|invite|remind|sign|upload|"
    r"download|edit|move|add|text|message|tell (him|her|them)|call|schedule (a|an|the|it|this|that|with|for|me)|"
    r"check in|log ?in|summari[sz]e|translate|write up)\b", re.IGNORECASE)
_PAST_QUESTION = re.compile(r"^(did|has|have|had|was|were)\b", re.IGNORECASE)
_CONTINUATION = re.compile(
    r"^(also|and|actually|wait|but|no|nope|instead|then|ok|okay|yes|yeah|yep|sure|do it|go ahead|same|that|it|"
    r"this|those|these)\b", re.IGNORECASE)
QUICK_MAX_CHARS = 160


def looks_quick(text: str, has_media: bool = False) -> bool:
    """A short read-only question: calendar, inbox, flight status, a quick fact."""
    t = text.strip()
    if has_media or not t or len(t) > QUICK_MAX_CHARS or "\n" in t or _CONTINUATION.match(t):
        return False
    if not (_QUESTION_START.match(t) or t.endswith("?") or _LOOKUP_TOPIC.search(t)):
        return False
    return not _ACTION.search(t) or bool(_PAST_QUESTION.match(t))    # "did Ali reply?" is still a lookup


_ESCALATE = re.compile(r"^\W*ESCALATE\b|\bESCALATE\W*$")


def is_quiet(text: str) -> bool:
    """A tool has already put the answer in the chat, so there is nothing left to say."""
    return bool(re.fullmatch(r"\W*SENT\W*", text))


def is_escalation(text: str) -> bool:
    """The quick lane answers exactly ESCALATE when the main conversation should take it."""
    return bool(_ESCALATE.search((text or "").strip()))
