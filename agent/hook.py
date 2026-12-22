"""Claude Code runs this before each shell command and app tool, and after one that creates a file."""
from __future__ import annotations

import json
import os
import re
import sys

from .approver import FILE_TOOLS
from .config import load_config
from .policy import check, places
from .state import State


def respond(event: dict, bridge_port: int, rules: dict | None = None, lane: str = "main", state: State | None = None) -> dict | None:
    tool, given = str(event.get("tool_name", "")), event.get("tool_input") or {}
    mine = state.made() if state and places(given) else frozenset()
    if event.get("hook_event_name") == "PostToolUse":
        if state and tool.startswith("mcp__") and not places(given, mine):
            state.add_made(new_ids(given, event.get("tool_response")))
        return None
    decision, reason = check(tool, given, bridge_port, str(event.get("permission_mode", "")), rules, lane, mine)
    if decision == "allow" and tool in FILE_TOOLS:
        decision = "ask"                          # the approval tool checks and copies the file, then lets it through without asking
    if decision is None:
        return None
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                   "permissionDecisionReason": reason}}


def new_ids(tool_input: dict, response) -> list[str]:
    """The ids of what a create call just made. An id that was in the request is somebody's idea, not a new file."""
    asked = json.dumps(tool_input)
    return sorted({i for i in re.findall(r"[A-Za-z0-9_-]{25,80}", json.dumps(response)) if i not in asked})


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
