"""PreToolUse hook: Claude Code runs this before each shell command and app tool."""
from __future__ import annotations

import json
import os
import sys

from .config import load_config
from .policy import check


def respond(event: dict, bridge_port: int, rules: dict | None = None, lane: str = "main") -> dict | None:
    decision, reason = check(str(event.get("tool_name", "")), event.get("tool_input") or {}, bridge_port,
                             str(event.get("permission_mode", "")), rules, lane)
    if decision is None:
        return None
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                   "permissionDecisionReason": reason}}


def main() -> int:
    try:
        out = respond(json.load(sys.stdin), int(os.environ.get("WAZIR_BRIDGE_PORT") or 0), load_config().approvals,
                      os.environ.get("WAZIR_LANE", "main"))
    except Exception as exc:                      # exit code 2 blocks the tool call: fail closed
        print(f"the kit's safety check failed: {exc!r}", file=sys.stderr)
        return 2
    if out:
        print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
