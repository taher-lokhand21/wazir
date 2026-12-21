"""./kit: every setup and upkeep step, one command each."""
from __future__ import annotations

import argparse
import getpass
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from dataclasses import replace
from pathlib import Path

from . import brains, doctor, setup
from .bridge import BridgeSender
from .config import REPO, Config, home, load_config, load_raw, save_raw
from .pair import Page, linked_account

ICON = {"ok": "✅", "warn": "⚠️ ", "bad": "❌"}


def say(text: str = "") -> None:
    print(text, flush=True)


def need_mac() -> None:
    if sys.platform != "darwin":
        sys.exit("The installer is for macOS. For Windows and Linux, see docs/hardware.md")


def dialog(script: str) -> str | None:
    """Ask on screen instead of in the terminal, so an agent running this never sees the answer."""
    r = subprocess.run(["/usr/bin/osascript", "-e", script], capture_output=True, text=True)
    return r.stdout.rstrip("\n") if r.returncode == 0 else None


def cmd_doctor(args) -> int:
    checks = doctor.everything(load_config())
    if args.json:
        say(doctor.as_json(checks))
        return 0                              # "ready" carries the answer; an error code reads as a crash
    else:
        for c in checks:
            say(f"{ICON[c.status]} {c.name}: {c.detail}")
            if c.fix:
                say(f"      Fix{' (needs you)' if c.who == 'you' else ''}: {c.fix}")
        say("\nEverything is working." if all(c.status == "ok" for c in checks) else "")
    return 1 if any(c.status == "bad" for c in checks) else 0


def free_port() -> int:
    for port in (8080, 8765, *range(8766, 8800)):
        if not doctor.port_open(port):
            return port
    raise RuntimeError("no free port between 8080 and 8800")


def cmd_install(args) -> int:
    need_mac()
    blocked = [c for c in doctor.computer() if c.status == "bad"]
    if blocked:
        for c in blocked:
            say(f"❌ {c.name}: {c.detail}\n      {c.fix}")
        return 1
    raw = load_raw()
    fresh = not raw
    provider = args.brain or raw.get("provider", "claude")
    claude = setup.find("claude")
    raw["provider"] = provider
    raw["owner"] = args.name or raw.get("owner") or getpass.getuser().title()
    raw["claude_bin"] = claude
    if args.port or "bridge_port" not in raw:
        raw["bridge_port"] = args.port or free_port()
    if args.chrome is not None or fresh:
        raw["chrome"] = bool(args.chrome)
    if provider == "claude":
        if fresh or args.plan or args.brain:
            plan = args.plan or doctor.claude_status(claude).get("subscriptionType") or "pro"
            raw.update(brains.PLANS.get(plan, brains.PLANS["pro"]))
            memory = int(subprocess.run(["/usr/sbin/sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout)
            raw["quick_lane"] = memory >= 12 * doctor.GB
    elif fresh or args.brain:
        raw.update(model=brains.DEFAULT_MODELS[provider], effort="medium", quick_lane=False)
        if provider == "ollama":
            raw["task_timeout_s"] = 2 * 3600
    if args.model:
        raw["model"] = args.model
    save_raw(raw)
    cfg = load_config()
    setup.write_runtime_files(cfg)
    say(f"✅ Settings for {cfg.owner}: {brains.brain(cfg).label}, {cfg.model}"
        + (f" with {cfg.quick_model} for quick questions" if cfg.quick_lane else ""))
    say(f"✅ WhatsApp bridge: {setup.install_bridge(cfg)}")
    if linked_account(cfg.paths.session_db) and cfg.reply_to:
        start(cfg)
        say("✅ Running.")
    else:
        say("Next: ./kit pair")
    return 0


def start(cfg: Config) -> None:
    for job in setup.JOBS:
        setup.start_job(cfg, job)


def wait_for(test, seconds: float, every: float = 1.0) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if test():
            return True
        time.sleep(every)
    return False


def cmd_pair(args) -> int:
    need_mac()
    cfg = load_config()
    if not cfg.paths.bridge_bin.exists():
        sys.exit("Run ./kit install first.")
    account = linked_account(cfg.paths.session_db)
    if account and cfg.reply_to and doctor.api_status(cfg) == 400:
        say("✅ WhatsApp is already linked.")
        return 0
    setup.stop_job("router")
    setup.start_job(cfg, "bridge")
    page = Page(cfg.paths)
    try:
        if args.no_open:
            say(f"Pairing page: {page.url}")
        else:
            subprocess.run(["/usr/bin/open", page.url])
            say("A page just opened with a code. On your phone: WhatsApp > Linked Devices > Link a device, and scan it.")
        if not wait_for(lambda: linked_account(cfg.paths.session_db), args.wait):
            say("No phone linked yet. Run ./kit pair again when you're ready.")
            return 1
        account = linked_account(cfg.paths.session_db)
        page.linked = True
        raw = load_raw()
        raw.update(reply_to=account["reply_to"], self_jids=account["self_jids"])
        save_raw(raw)
        cfg = load_config()
        say("✅ Linked. Waiting for WhatsApp to finish connecting...")
        if not wait_for(lambda: doctor.api_status(cfg) == 400, 120):
            say("❌ Linked, but the bridge isn't answering yet. Run ./kit doctor in a minute.")
            return 1
        setup.start_job(cfg, "router")
        time.sleep(3)                         # let the page show the good news
        return hello(cfg)
    finally:
        page.close()


def hello(cfg: Config) -> int:
    """The only message the installer ever sends, and only to your own chat."""
    sender = BridgeSender(cfg.bridge_url, cfg.reply_to, token_file=cfg.paths.token)
    ok = sender.send(f"Hi {cfg.owner}, I'm up. Text me here like you would a person.\n\n"
                     "Try: *what's on my calendar tomorrow?*\n\n"
                     "I look things up on my own. Before I send, change or delete anything, I ask you here first. "
                     "Send */help* for the rest.")
    say("✅ Sent you a WhatsApp message. Open your own chat (\"Message yourself\") and reply to it." if ok else
        "❌ Couldn't send. Run ./kit doctor.")
    return 0 if ok else 1


def cmd_hello(args) -> int:
    cfg = load_config()
    if not cfg.reply_to:
        sys.exit("WhatsApp isn't linked yet. Run ./kit pair")
    return hello(cfg)


def cmd_restart(args) -> int:
    need_mac()
    cfg = load_config()
    setup.write_runtime_files(cfg)
    start(cfg)
    say("✅ Restarted." if wait_for(lambda: doctor.api_status(cfg) == 400, 45) else "Started, but the bridge isn't answering yet. Run ./kit doctor")
    return 0


def cmd_stop(args) -> int:
    need_mac()
    for job in setup.JOBS:
        setup.stop_job(job, remove=True)
    say("Stopped. It won't start again until you run ./kit restart")
    return 0


def cmd_brain(args) -> int:
    raw = load_raw()
    if not raw:
        sys.exit("Run ./kit install first.")
    args.name = args.port = args.chrome = None
    code = cmd_install(args)
    if args.brain == "openrouter" and not brains.openrouter_key():
        say("Next: ./kit key")
    return code


def cmd_key(args) -> int:
    need_mac()
    key = dialog('text returned of (display dialog "Paste your OpenRouter key. It goes straight into your Mac\'s Keychain." '
                 'default answer "" with hidden answer with title "WhatsApp agent")')
    if not (key or "").strip():
        say("No key entered; nothing changed.")
        return 1
    # -w last with no value makes `security` ask for the key, so it never shows up in the process list. In its own
    # session it has no terminal to ask on and reads what we pass in.
    r = subprocess.run(["/usr/bin/security", "add-generic-password", "-U", "-a", getpass.getuser(),
                        "-s", brains.KEYCHAIN_SERVICE, "-T", "/usr/bin/security", "-w"],
                       input=f"{key.strip()}\n{key.strip()}\n", capture_output=True, text=True, start_new_session=True)
    ok = r.returncode == 0 and brains.openrouter_key() == key.strip()
    say("✅ Saved in Keychain. Run ./kit restart" if ok else "❌ Keychain didn't take it. Try again.")
    return 0 if ok else 1


def cmd_awake(args) -> int:
    need_mac()
    value = "0" if args.off else "1"
    why = "let this Mac sleep again" if args.off else "keep this Mac awake with the lid shut, so your agent can answer"
    done = dialog(f'do shell script "/usr/bin/pmset -a disablesleep {value}" with prompt "The WhatsApp agent wants to {why}." '
                  "with administrator privileges")
    if done is None:
        say("Not changed (password box cancelled).")
        return 1
    say("This Mac can sleep again." if args.off else "✅ This Mac will stay awake, lid open or shut. Keep it plugged in and out of a bag.")
    return 0


CONNECTORS = "https://claude.ai/customize/connectors"


def cmd_connect(args) -> int:
    """Open the connectors page, or list what's connected."""
    if not brains.brain(load_config()).connectors:
        say("Gmail, Calendar and Drive connect through a Claude plan, so they aren't available with this setup.")
        return 0
    if not args.check:
        subprocess.run(["/usr/bin/open", CONNECTORS])
        say(f"Opened {CONNECTORS}\nConnect Gmail and Google Calendar there, then run ./kit connect --check")
        return 0
    r = subprocess.run([setup.find("claude"), "mcp", "list"], capture_output=True, text=True, timeout=90, cwd=home().parent)
    apps = [line.removeprefix("claude.ai ") for line in r.stdout.splitlines() if line.startswith("claude.ai ")]
    for line in apps:
        name, _, rest = line.partition(":")
        say(f"{'✅' if 'connected' in rest.lower() and 'not connected' not in rest.lower() else '❌ needs sign-in:'} {name}")
    say("" if apps else "Nothing connected yet. Run ./kit connect")
    return 0 if apps else 1


def cmd_about(args) -> int:
    path = load_config().paths.about_me
    if not path.exists():
        sys.exit("Run ./kit install first.")
    if args.note:
        with open(path, "a") as f:
            f.write(f"- {' '.join(args.note).strip()}\n")
    say(path.read_text())
    return 0


def cmd_logs(args) -> int:
    folder = load_config().paths.logs
    for name in ("bridge", "router", "claude"):
        path = folder / f"{name}.log"
        lines = path.read_text(errors="replace").splitlines()[-args.lines:] if path.exists() else ["(none)"]
        say(f"--- {name}\n" + "\n".join(lines))
    return 0


def cmd_demo(args) -> int:
    from .demo import run
    cfg = load_config()
    if not load_raw():
        try:
            plan = doctor.claude_status(setup.find("claude")).get("subscriptionType") or "pro"
        except FileNotFoundError:
            sys.exit("Claude Code isn't installed. Run: curl -fsSL https://claude.ai/install.sh | bash")
        cfg = replace(cfg, owner=getpass.getuser().title(), claude_bin=setup.find("claude"), **brains.PLANS.get(plan, brains.PLANS["pro"]))
    return run(cfg)


KIT_URL = "https://github.com/taher-lokhand21/whatsapp-agent/archive/refs/heads/main.tar.gz"


def download_kit() -> None:
    """Update a copy that start.sh downloaded without git. Settings live elsewhere, so they're untouched."""
    with tempfile.TemporaryDirectory(prefix="whatsapp-agent-") as tmp:
        archive = Path(tmp) / "kit.tar.gz"
        with urllib.request.urlopen(KIT_URL, timeout=120) as r, open(archive, "wb") as f:
            shutil.copyfileobj(r, f)
        with tarfile.open(archive) as t:
            t.extractall(tmp, filter="data")
        shutil.copytree(next(p for p in Path(tmp).iterdir() if p.is_dir()), REPO, dirs_exist_ok=True)


def cmd_update(args) -> int:
    need_mac()
    if (REPO / ".git").exists():
        r = subprocess.run(["git", "-C", str(REPO), "pull", "--ff-only"], capture_output=True, text=True)
        say(r.stdout.strip() or r.stderr.strip())
        if r.returncode != 0:
            return 1
    else:
        download_kit()
        say("Downloaded the newest version.")
    # Run the new code, not the copy of it already in memory.
    return subprocess.run([str(REPO / "kit"), "install"]).returncode


def cmd_uninstall(args) -> int:
    need_mac()
    for job in setup.JOBS:
        setup.stop_job(job, remove=True)
    say("Stopped, and removed from login items.")
    if args.delete_data:
        shutil.rmtree(home(), ignore_errors=True)
        subprocess.run(["/usr/bin/security", "delete-generic-password", "-s", brains.KEYCHAIN_SERVICE], capture_output=True)
        say(f"Deleted {home()} (settings, message copies, logs).")
    else:
        say(f"Your settings and message copies are still in {home()}. To delete those too: ./kit uninstall --delete-data")
    say("On your phone: WhatsApp > Linked Devices > tap this computer > Log out.\nTo let this Mac sleep again: ./kit awake --off")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="./kit", description="Your own agent on WhatsApp. Start with: ./kit install, then ./kit pair")
    sub = p.add_subparsers(dest="command", metavar="command", required=True)

    def add(name, fn, text):
        s = sub.add_parser(name, help=text, description=text)
        s.set_defaults(fn=fn)
        return s

    add("demo", cmd_demo, "try it in this window, without WhatsApp")
    s = add("install", cmd_install, "download the bridge and write your settings (safe to run again)")
    s.add_argument("--name", help="what the agent calls you")
    s.add_argument("--plan", choices=sorted(brains.PLANS), help="your Claude plan; found automatically")
    s.add_argument("--brain", choices=sorted(brains.BRAINS), help="what powers it (default: claude)")
    s.add_argument("--model", help="a specific model name")
    s.add_argument("--chrome", action=argparse.BooleanOptionalAction, help="let it use Chrome")
    s.add_argument("--port", type=int, help="bridge port, if 8080 is taken")
    s = add("pair", cmd_pair, "link WhatsApp by scanning a code, then say hello")
    s.add_argument("--no-open", action="store_true", help="print the page address instead of opening it")
    s.add_argument("--wait", type=int, default=540, help="seconds to wait for the scan")
    add("doctor", cmd_doctor, "check everything and say how to fix what's wrong").add_argument("--json", action="store_true")
    add("awake", cmd_awake, "keep this Mac awake with the lid shut").add_argument("--off", action="store_true", help="undo it")
    add("connect", cmd_connect, "open the page where you connect Gmail and Calendar").add_argument(
        "--check", action="store_true", help="list what's connected")
    add("about", cmd_about, "show or add to what the agent knows about you").add_argument("note", nargs="*")
    s = add("brain", cmd_brain, "switch between your Claude plan, OpenRouter and Ollama")
    s.add_argument("brain", choices=sorted(brains.BRAINS))
    s.add_argument("--model")
    s.add_argument("--plan", choices=sorted(brains.PLANS))
    add("key", cmd_key, "save an OpenRouter key in Keychain")
    add("hello", cmd_hello, "send yourself the welcome message again")
    add("restart", cmd_restart, "restart it, picking up changed settings")
    add("stop", cmd_stop, "turn it off")
    add("logs", cmd_logs, "show recent logs").add_argument("--lines", type=int, default=15)
    add("update", cmd_update, "get the newest version")
    add("uninstall", cmd_uninstall, "remove it").add_argument("--delete-data", action="store_true", help="also delete settings and message copies")
    args = p.parse_args(argv)
    try:
        return args.fn(args)
    except FileNotFoundError as e:
        if str(e) == "claude":
            sys.exit("Claude Code isn't installed. Run: curl -fsSL https://claude.ai/install.sh | bash")
        raise
    except (RuntimeError, ValueError, json.JSONDecodeError) as e:
        sys.exit(f"❌ {e}")
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
