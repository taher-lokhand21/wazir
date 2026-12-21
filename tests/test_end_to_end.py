"""The real router, bridge client, background process and approvals, with a
pretend bridge and a stand-in for the `claude` program. No account needed."""
import json
import stat
import sys
import time

from agent.bridge import BridgeReader, BridgeSender
from agent.demo import PretendBridge, demo_config
from agent.router import build
from agent.setup import write_runtime_files
from agent.state import State

FAKE_CLAUDE = """#!{python}
import json, os, sys
with open(os.environ["WHATSAPP_AGENT_HOME"] + "/logs/argv.json", "w") as f:
    json.dump({{"argv": sys.argv[1:], "cwd": os.getcwd(), "key": os.environ.get("ANTHROPIC_API_KEY")}}, f)
for line in sys.stdin:
    text = json.loads(line)["message"]["content"].split("\\n")[-1]
    print(json.dumps({{"type": "result", "result": "echo: " + text, "session_id": "s1", "is_error": False}}), flush=True)
"""


def test_text_in_reaction_and_reply_out(cfg, tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-stray")
    fake = tmp_path / "claude"
    fake.write_text(FAKE_CLAUDE.format(python=sys.executable))
    fake.chmod(fake.stat().st_mode | stat.S_IEXEC)
    bridge = PretendBridge(tmp_path / "home" / "bridge" / "store")
    demo = demo_config(cfg, tmp_path / "home", bridge.port)
    demo = type(demo)(**{**demo.__dict__, "claude_bin": str(fake)})
    write_runtime_files(demo, whatsapp=False)
    router = build(demo, State(demo.paths.state_db), BridgeReader(demo.paths.messages_db),
                   BridgeSender(demo.bridge_url, demo.reply_to, token_file=demo.paths.token, react_chats=demo.self_jids))
    router.bootstrap()
    try:
        bridge.type("hello there")
        bridge.type("typed on a laptop", device=7)
        end = time.time() + 20
        while time.time() < end and not any("echo" in m["message"] for m in bridge.sent):
            router.poll_once()
            time.sleep(0.05)
        texts = [m["message"] for m in bridge.sent]
        assert "🤖 echo: hello there" in texts
        assert any("linked device 7" in t for t in texts) and not any("laptop" in t for t in texts)
        assert len(bridge.reactions) == 1 and {m["recipient"] for m in bridge.sent} == {demo.reply_to}
        ran = json.loads((demo.paths.logs / "argv.json").read_text())
        assert ran["key"] is None and "--permission-prompt-tool" in ran["argv"]
    finally:
        router.conv.kill()
        bridge.close()
