"""The agent's own tool server.

Claude Code calls `approve` whenever a tool call needs permission. That posts
the request in your WhatsApp chat and waits for the router to record your
answer. No answer in time means no.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import sys
import tempfile
import time
from pathlib import Path

from . import keys, policy, publish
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
        if parts[1] == policy.OWN_SERVER:
            return parts[-1].replace("_", " ")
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


SHAREABLE = ("Desktop", "Documents", "Downloads", "Pictures", "Movies")     # plus the workspace, chat media and temp files


def inside(path: Path, folder: Path) -> bool:
    """Compare folders by identity. macOS ignores case in names, so ~/.SSH and ~/.ssh are one folder with two spellings."""
    try:
        target = folder.stat()
        return any(os.path.samestat(parent.stat(), target) for parent in path.parents)
    except OSError:
        return False


def sendable(path: Path, cfg) -> bool:
    """Only from places people keep things to share. Everything else, including the kit's own files, stays put."""
    if inside(path, cfg.root):
        store = cfg.paths.store
        chat_media = inside(path, store) and not os.path.samestat(path.parent.stat(), store.stat())
        return inside(path, cfg.paths.workspace) or chat_media
    slug = "".join(c if c.isalnum() else "-" for c in str(cfg.paths.workspace))
    screenshots = Path.home() / ".claude" / "projects" / slug              # where Claude in Chrome saves them
    folders = [Path.home() / f for f in SHAREABLE] + [Path(tempfile.gettempdir()), screenshots]
    return any(inside(path, f) for f in folders)


def real_path(fd: int) -> Path:
    """Where an already opened file really is, whatever name was used to open it."""
    if sys.platform == "darwin":
        import fcntl
        return Path(os.fsdecode(fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(1024)).rstrip(b"\0")))
    return Path(os.readlink(f"/proc/self/fd/{fd}"))


def send_file_checked(cfg, sender, path: str, caption: str, lane_name: str = "main") -> str:
    """Open once, check what was opened, then send a copy the agent can't swap in between."""
    if lane_name != "main":
        return LANE_REFUSAL
    try:
        with open(Path(path).expanduser(), "rb") as f:
            info = os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode):
                return f"No file at {path}."
            real = real_path(f.fileno())
            if not sendable(real, cfg):
                return "That file isn't somewhere the kit may send from. Copy it to your work folder first if it's safe to share."
            if info.st_size > MAX_FILE_BYTES:
                return "That file is over 60 MB; WhatsApp won't take it."
            outbox = cfg.root / "outbox"
            outbox.mkdir(mode=0o700, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=outbox) as tmp:
                copy = Path(tmp) / real.name
                with open(copy, "wb") as out:
                    shutil.copyfileobj(f, out)
                return "Sent." if sender.send_file(str(copy), caption) else "The WhatsApp bridge refused the file."
    except OSError:
        return f"No file at {path}."


def published(state: State) -> dict:
    return json.loads(state.get("sites") or "{}")


def publish_site_checked(cfg, state: State, sender, folder: str, name: str, task_id: str, lane_name: str = "main",
                         cloud=None, **wait) -> str:
    """Read the files, ask, then upload exactly what was read."""
    if lane_name != "main":
        return LANE_REFUSAL
    token = keys.read("cloudflare") if cloud is None else ""
    if cloud is None and not (token and cfg.cloudflare_account):
        return f"Publishing isn't set up. {cfg.owner} can turn it on with ./kit key cloudflare"
    cloud = cloud or publish.Cloudflare(token, cfg.cloudflare_account)
    path = Path(folder).expanduser().resolve()
    if not path.is_dir() or not (inside(path, cfg.paths.workspace) or path == cfg.paths.workspace.resolve()):
        return "Put the site in its own folder inside your work folder first."
    if not publish.NAME.fullmatch(name):
        return "Pick a name of 3 to 50 lowercase letters, numbers and dashes."
    try:
        files = publish.snapshot(path)
        mine = published(state)
        if name not in mine and cloud.exists(name):
            return "That name belongs to something else in the Cloudflare account, so I left it alone. Pick another name."
        listing = ", ".join(f.path.lstrip("/") for f in files[:25]) + (f" and {len(files) - 25} more" if len(files) > 25 else "")
        answer = decide(cfg, state, sender, f"mcp__{policy.OWN_SERVER}__publish_site",
                        {"title": name, "action": "replace the page that's there now" if name in mine else "new page",
                         "files": listing}, task_id, **wait)
        if answer["behavior"] != "allow":
            return answer["message"]
        url = cloud.publish(name, files)
    except publish.PublishError as e:
        return str(e)
    state.set("sites", json.dumps(published(state) | {name: url}))
    return f"Live at {url} (a new address can take a minute to work)"


def unpublish_site_checked(cfg, state: State, sender, name: str, task_id: str, lane_name: str = "main", cloud=None, **wait) -> str:
    if lane_name != "main":
        return LANE_REFUSAL
    if name not in published(state):
        return "That isn't a page I published. Mine are: " + (", ".join(published(state)) or "none")
    answer = decide(cfg, state, sender, f"mcp__{policy.OWN_SERVER}__remove_site", {"title": name}, task_id, **wait)
    if answer["behavior"] != "allow":
        return answer["message"]
    try:
        (cloud or publish.Cloudflare(keys.read("cloudflare"), cfg.cloudflare_account)).remove(name)
    except publish.PublishError as e:
        return str(e)
    state.set("sites", json.dumps({k: v for k, v in published(state).items() if k != name}))
    return f"{name} is offline."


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

    if cfg.cloudflare_account and my_lane == "main":
        @server.tool(structured_output=False)
        def publish_site(folder: str, name: str) -> str:
            """Put a folder of web files on the public internet and get back a link. The folder must be in your work
            folder and contain index.html. Plain HTML, CSS, JavaScript and images only; there is no server code or
            database. `name` becomes part of the address. Publishing the same name again updates the page. The owner
            is asked first, and everything in the folder becomes public, so leave private details out."""
            return publish_site_checked(cfg, state, sender, folder, name, state.get(task_key(my_lane)) or "?", my_lane)

        @server.tool(structured_output=False)
        def list_sites() -> str:
            """Pages published with publish_site, with their links."""
            return "\n".join(f"{n}: {u}" for n, u in published(state).items()) or "Nothing published yet."

        @server.tool(structured_output=False)
        def remove_site(name: str) -> str:
            """Take a page made with publish_site offline. The owner is asked first."""
            return unpublish_site_checked(cfg, state, sender, name, state.get(task_key(my_lane)) or "?", my_lane)

    server.run()


if __name__ == "__main__":
    main()
