"""Claude Code runs this before each shell command and app tool, and after one that creates a file."""
from __future__ import annotations

import json
import os
import re
import sys

from .approver import FILE_TOOLS
from .config import load_config
from .policy import check, kind, places, wary_context, words
from .state import State


def respond(event: dict, bridge_port: int, rules: dict | None = None, lane: str = "main", state: State | None = None) -> dict | None:
    tool, given = str(event.get("tool_name", "")), event.get("tool_input") or {}
    mine = state.made() if state and places(given) else frozenset()
    if event.get("hook_event_name") == "PostToolUse":
        if state and tool.startswith("mcp__") and set(words(tool)) & {"create", "copy", "upload"} and kind(tool, given, mine) == "other":
            state.add_made(new_ids(given, event.get("tool_response")))
        return None
    decision, reason = check(tool, given, bridge_port, str(event.get("permission_mode", "")), rules, lane, mine)
    if decision == "allow" and tool in FILE_TOOLS:
        decision = "ask"                          # the approval tool checks and copies the file, then lets it through without asking
    if decision is None and tool not in ("Bash", "WebFetch"):
        return None
    wary = wary_context(tool, given)             # outside the safe zone: the model reads this next to what comes back
    if decision is None and wary is None:
        return None
    out = {"hookSpecificOutput": {"hookEventName": "PreToolUse"}}
    if decision is not None:
        out["hookSpecificOutput"].update(permissionDecision=decision, permissionDecisionReason=reason)
    if wary:
        out["hookSpecificOutput"]["additionalContext"] = wary
    return out


ID_FIELDS = {"id", "fileid", "documentid", "docid", "spreadsheetid", "presentationid", "folderid"}
WRAPPERS = {"file", "document", "doc", "spreadsheet", "presentation", "folder", "result", "data", "structuredcontent"}


def new_ids(tool_input: dict, response) -> list[str]:
    """The id of what a create call just made, from the field that holds it. Titles and text in the answer can be anybody's words, so
    they're never searched. An id that was in the request is somebody's idea, not a new file. Two different ids: not sure, so none."""
    asked, found = json.dumps(tool_input), set()

    def look(value, depth: int = 0) -> None:
        if isinstance(value, str):
            try:
                value = json.loads(value)
            except ValueError:
                return
        if isinstance(value, dict) and isinstance(value.get("content"), list):
            value = value["content"]
        if isinstance(value, list) and depth == 0:
            for block in value:
                if isinstance(block, dict) and block.get("type") == "text":
                    look(str(block.get("text", "")), 1)
        elif isinstance(value, dict) and depth < 4:
            for key, v in value.items():
                name = re.sub(r"[^a-z]", "", str(key).lower())
                if name in ID_FIELDS and isinstance(v, str) and re.fullmatch(r"[A-Za-z0-9_-]{25,80}", v):
                    found.add(v)
                elif name in WRAPPERS and isinstance(v, dict) or name == "result" and isinstance(v, str):      # how a text answer arrives
                    look(v, depth + 1)
    look(response)
    return [i for i in found if i not in asked] if len(found) == 1 else []


def main() -> int:
    try:
        cfg = load_config()
        out = respond(json.load(sys.stdin), int(os.environ.get("WAZIR_BRIDGE_PORT") or 0), cfg.approvals,
                      os.environ.get("WAZIR_LANE", "main"), State(cfg.paths.state_db))
    except Exception as exc:                      # exit code 2 blocks the tool call: fail closed
        print(f"the kit's safety check failed: {exc!r}", file=sys.stderr)
        return 2
    if out:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
