"""./kit: every step of setting up and looking after Wazir, one command each."""
from __future__ import annotations

import argparse
import getpass
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from dataclasses import replace
from pathlib import Path

from . import brains, doctor, keys, local, policy, publish, sahifa, setup, skills, voice
from .bridge import BridgeSender
from .config import REPO, Config, home, load_config, load_raw, save_raw, write_private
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
    for note in setup.migrate_legacy(home()) + [f"moved the {k} key" for k in keys.migrate()]:
        icon = "⚠️ " if "still here" in note else "✅"
        say(f"{icon} From before the rename to Wazir: {note}.")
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
    if provider != "local" and args.brain:
        for key in ("rotate_ctx_tokens", "rotate_hard_tokens"):      # the local model's shorter conversations
            raw.pop(key, None)
    if provider == "local":
        prepare_local(raw, args.model, fresh or bool(args.brain))
    elif provider == "claude":
        if fresh or args.plan or args.brain:
            found = None if args.plan else doctor.claude_status(claude).get("subscriptionType")
            plan = args.plan or found or "pro"
            raw.update(brains.PLANS.get(plan, brains.PLANS["pro"]))
            raw["quick_lane"] = memory() >= 12 * doctor.GB
            if not args.plan and not found:
                say("⚠️  Claude isn't signed in yet, so I set it up for the $20 Pro plan. "
                    "After you sign in (run `claude`, then /login), run ./kit install again to match your plan.")
    elif fresh or args.brain:
        raw.update(model=brains.DEFAULT_MODELS[provider], effort="medium", quick_lane=False)
    if args.model:
        raw["model"] = args.model
    if args.bohra is not None:
        raw["bohra"] = args.bohra
    save_raw(raw)
    cfg = load_config()
    setup.write_runtime_files(cfg)
    say(f"✅ Settings for {cfg.owner}: {brains.brain(cfg).label}, {cfg.model}"
        + (f" with {cfg.quick_model} for quick questions" if cfg.quick_lane else ""))
    if provider == "local":
        start_local(cfg)
    say(f"✅ WhatsApp bridge: {setup.install_bridge(cfg)}")
    if args.voice:
        prepare_voice(cfg)
    if linked_account(cfg.paths.session_db) and cfg.reply_to:
        start(cfg)
        say("✅ Running.")
    else:
        say("Next: ./kit pair")
    return 0


def prepare_voice(cfg: Config) -> None:
    """Voice notes are worth having from the first day, and never worth stopping an install for."""
    ears = voice.Listener(cfg)
    if not cfg.voice_model or ears.ready():
        return
    say("Downloading what it needs to understand voice notes (1.6 GB, once). They're turned into text on this Mac...")
    try:
        ears.prepare()
        say("✅ Voice notes.")
    except (voice.VoiceError, OSError) as e:
        say(f"⚠️  Voice notes aren't ready ({e}). It tries again when you send the first one.")


def start(cfg: Config) -> None:
    for job in setup.jobs(cfg):
        setup.start_job(cfg, job)
    for job in set(setup.JOBS) - set(setup.jobs(cfg)):
        setup.stop_job(job, remove=True)          # e.g. the kit's Ollama after switching back to a Claude plan


def memory() -> int:
    return int(subprocess.run(["/usr/sbin/sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout)


def brew_install(name: str) -> str | None:
    """Install with Homebrew when it's there. Returns the program's path, or None."""
    found = local.find_program(name)
    if found:
        return found
    brew = shutil.which("brew", path="/opt/homebrew/bin:/usr/local/bin")
    if not brew:
        return None
    say(f"Installing {name} with Homebrew...")
    subprocess.run([brew, "install", name], capture_output=True, text=True)
    return local.find_program(name)


def prepare_local(raw: dict, model: str | None, refresh: bool) -> None:
    """Settings for a model on this Mac: find or install Ollama and OpenCode, and pick a model that fits."""
    ollama = brew_install("ollama")
    if not ollama:
        sys.exit("❌ Ollama isn't installed. Download it from https://ollama.com/download, open it once, "
                 "then run this again.")
    opencode = brew_install("opencode")
    if not opencode:
        sys.exit("❌ OpenCode isn't installed. Run: curl -fsSL https://opencode.ai/install | bash\nThen run this again.")
    if local.opencode_version(opencode) < local.MIN_OPENCODE and shutil.which("brew", path="/opt/homebrew/bin:/usr/local/bin"):
        subprocess.run([shutil.which("brew", path="/opt/homebrew/bin:/usr/local/bin"), "upgrade", "opencode"],
                       capture_output=True, text=True)
        opencode = local.find_program("opencode") or opencode
    if local.opencode_version(opencode) < local.MIN_OPENCODE:
        sys.exit(f"❌ OpenCode at {opencode} is older than {'.'.join(map(str, local.MIN_OPENCODE))}. Run: opencode upgrade")
    picked, context, reasoning = local.pick_model(memory())
    if refresh or "ollama_context" not in raw:
        chosen = model or picked
        raw.update(model=chosen, ollama_context=context, effort="medium", quick_lane=False,
                   local_reasoning=reasoning if chosen == picked else "",
                   rotate_ctx_tokens=context // 2, rotate_hard_tokens=context * 3 // 4)
    raw.update(ollama_bin=ollama, opencode_bin=opencode)
    for key, first in (("ollama_port", 11435), ("opencode_port", 4791)):
        if key not in raw:
            raw[key] = next(p for p in range(first, first + 40) if not doctor.port_open(p))


def start_local(cfg: Config) -> None:
    setup.start_job(cfg, "ollama")
    if not wait_for(lambda: local.ollama_models(cfg) is not None, 30):
        sys.exit(f"❌ Ollama didn't start. See {cfg.paths.logs / 'ollama.log'}")
    if not local.has_model(local.ollama_models(cfg) or [], cfg.model):
        say(f"Downloading {cfg.model}. It's a few gigabytes, so this can take a while...")
        env = dict(os.environ, OLLAMA_HOST=f"127.0.0.1:{cfg.ollama_port}")
        if subprocess.run([cfg.ollama_bin, "pull", cfg.model], env=env).returncode != 0:
            sys.exit(f"❌ Couldn't download {cfg.model}. Check the name at https://ollama.com/library")
    say(f"✅ {cfg.model} runs on this Mac. Nothing you send it leaves the Mac, but answers are slower and "
        "less reliable than Claude's. See docs/local.md")


def wait_for(test, seconds: float, every: float = 1.0) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if test():
            return True
        time.sleep(every)
    return False


def cmd_pair(args) -> int:
    need_mac()
    need_screen("Scanning the code")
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
    ok = sender.send(f"Salaam {cfg.owner}, I'm Wazir, and I'm up. Text me here like you would a person.\n\n"
                     "Try: *what's on my calendar tomorrow?*\n\n"
                     "I look things up and handle small changes on my own. Before anything goes to someone else, or gets deleted or paid "
                     "for, I ask you here first. You can also send me a voice note. "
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
    args.name = args.port = args.chrome = args.bohra = None
    args.voice = False
    code = cmd_install(args)
    if args.brain == "openrouter" and not doctor.key_saved("openrouter"):
        say("Next: ./kit key openrouter")
    return code


def need_screen(what: str) -> None:
    if doctor.over_ssh():
        sys.exit(f"{what} has to happen on this Mac's own screen. From your main Mac, open Finder > Go > Connect to Server, "
                 "type vnc:// and this Mac's name, and run the command in Terminal there. See docs/main-computer.md")


def ask_secret(label: str) -> str:
    return (dialog(f'text returned of (display dialog "Paste your {label}. It goes straight into your Mac\'s Keychain, and the agent never sees it." '
                   'default answer "" with hidden answer with title "Wazir")') or "").strip()


def cmd_key(args) -> int:
    need_mac()
    need_screen("Saving a key")
    if args.name == "openrouter":
        secret = ask_secret("OpenRouter key")
        if not secret:
            say("No key entered; nothing changed.")
            return 1
    else:
        if not load_raw():
            sys.exit("Run ./kit install first.")
        secret = ask_secret("Cloudflare API token")
        if not secret:
            say("No key entered; nothing changed.")
            return 1
        accounts = publish.Cloudflare(secret).accounts()
        if args.account:
            accounts = [a for a in accounts if args.account.lower() in a["name"].lower() or args.account == a["id"]]
        if len(accounts) != 1:
            say("That token can see " + (f"{len(accounts)} accounts: " + ", ".join(a["name"] for a in accounts) if accounts else "no matching account")
                + '. Run it again with --account "part of the name".')
            return 1
        home_address = publish.Cloudflare(secret, accounts[0]["id"]).subdomain()
        raw = load_raw()
        raw["cloudflare_account"] = accounts[0]["id"]
        save_raw(raw)
        say(f"Pages will appear at NAME.{home_address}.workers.dev")
    ok = keys.save(args.name, secret)
    say("✅ Saved in Keychain. Run ./kit restart" if ok else "❌ Keychain didn't take it. Try again.")
    return 0 if ok else 1


def cmd_sahifa(args) -> int:
    """Let Wazir ask the Sahifa on Al-Ishraaq, with the owner's own sign-in."""
    if args.off:
        keys.forget("sahifa")
        say(f"This Mac's key is deleted. To cancel it on Al-Ishraaq too: {load_config().sahifa_url}/connect/wazir")
        return 0
    need_mac()
    need_screen("Signing in to Al-Ishraaq")
    if not load_raw():
        sys.exit("Run ./kit install first.")
    cfg = load_config()
    if not sahifa.switched_on(cfg):
        say("Al-Ishraaq isn't taking questions from Wazir right now, or can't be reached. Try again another day.")
        return 1
    say("Opening Al-Ishraaq. Sign in with your ITS number if it asks, then press Allow.")
    try:
        key = sahifa.connect(cfg, lambda url: subprocess.run(["/usr/bin/open", url]))
    except sahifa.SahifaError as e:
        say(f"❌ {e}")
        return 1
    if not keys.save("sahifa", key):
        say("❌ Keychain didn't take the key. Try again.")
        return 1
    say("✅ Connected. Text it a question, such as: what are the qasar rules?")
    return 0


SAMPLES = {"lookups": "look things up", "other": "add events, save drafts, tidy labels and other everyday changes",
           "sends": "send, reply, invite or share", "deletes": "delete or cancel", "money": "pay, order or book",
           "public": "publish", "access": "change passwords, permissions or forwarding", "code": "run code in an app"}
SAYS = {"allow": "just does it", "ask": "asks you", "deny": "never"}


def cmd_approvals(args) -> int:
    """Show or change what Wazir does by itself, what it asks about, and what it never does."""
    raw = load_raw()
    if not raw:
        sys.exit("Run ./kit install first.")
    rules = dict(raw.get("approvals", {}))
    if args.rule and (args.off or args.effect):
        if args.off:
            if rules.pop(args.rule, None) is None:
                say(f"There's no rule called {args.rule}.")
                return 1
        else:
            rules[args.rule] = args.effect
        policy.read_rules(rules)
        raw["approvals"] = rules
        save_raw(raw)
        say("Saved. Run ./kit restart")
    elif args.rule:
        say('Say what it should do: ./kit approvals "' + args.rule + '" allow, ask or deny (or --off to drop the rule)')
        return 1
    for name, what in SAMPLES.items():
        say(f"{SAYS[rules.get(name, policy.DEFAULTS[name])]:13} {what}  ({name})")
    own = {k: v for k, v in rules.items() if k not in policy.DEFAULTS}
    for rule, effect in own.items():
        say(f"{SAYS[effect]:13} {rule}  (your rule)")
    say("\nHow to change these: docs/approvals.md. Answers of \"always\" you gave on WhatsApp: text it /approvals")
    return 0


def cmd_skills(args) -> int:
    cfg = load_config()
    if not load_raw():
        sys.exit("Run ./kit install first.")
    try:
        if args.action == "add":
            if not args.items:
                sys.exit("Say where from: ./kit skills add FOLDER_OR_GITHUB_ADDRESS [NAME...]")
            for skill in skills.add(cfg, args.items[0], args.items[1:]):
                say(f"✅ {skill.name}: {skill.description[:160]}")
            say("Skills are instructions your agent will follow, so only add ones you trust. Run ./kit restart")
        elif args.action == "remove":
            for name in args.items:
                say(f"Removed {name}." if skills.remove(cfg, name) else f"There's no skill called {name}.")
        else:
            for skill in skills.installed(cfg):
                say(f"{skill.name}: {skill.description[:160]}")
            say("" if skills.installed(cfg) else "No skills yet. See docs/skills.md")
    except skills.SkillError as e:
        say(f"❌ Couldn't add it: {e}.")
        return 1
    return 0


GMAIL_MCP = "git+https://github.com/taher-lokhand21/gmail-mcp"


def gmail_mcp_entry(cfg: Config, command: str) -> dict:
    # Its usual folders are in Downloads, where Wazir can't write, so they move into its work folder.
    box = cfg.paths.workspace
    return {"type": "stdio", "command": command, "args": [],
            "env": {"GMAIL_MCP_INBOX": str(box / "saved"), "GMAIL_MCP_OUTBOX": str(box / "to-send")}}


def save_tool(cfg: Config, name: str, entry: dict | None) -> None:
    path = cfg.root / "extra-mcp.json"
    mine = json.loads(path.read_text()).get("mcpServers", {}) if path.exists() else {}
    if entry is None:
        mine.pop(name, None)
    else:
        mine[name] = entry
    write_private(path, json.dumps({"mcpServers": mine}, indent=2) + "\n")


def cmd_gmail(args) -> int:
    """Install gmail-mcp, give it the Google key, and sign in to accounts."""
    cfg = load_config()
    if not load_raw():
        sys.exit("Run ./kit install first.")
    uv = setup.find("uv")
    if args.key or args.add or not shutil.which("gmail-mcp", path=str(Path.home() / ".local/bin")):
        r = subprocess.run([uv, "tool", "install", "--quiet", "--upgrade", GMAIL_MCP], capture_output=True, text=True)
        if r.returncode != 0:
            sys.exit(f"❌ Couldn't install gmail-mcp: {r.stderr.strip()[-300:]}")
    program = str(Path.home() / ".local/bin/gmail-mcp")
    if args.key:
        # gmail-mcp reads the file and keeps the key in the Keychain; Wazir only passes the file's location.
        r = subprocess.run([program, "setup", args.key], input="\n", capture_output=True, text=True)
        say(r.stdout.strip().splitlines()[0] if r.returncode == 0 else f"❌ {r.stderr.strip() or r.stdout.strip()}")
        if r.returncode != 0:
            return 1
    for email in args.add:
        need_screen("A Google sign-in")
        say(f"Opening Google's sign-in for {email}. Pick that account and tick every box.")
        r = subprocess.run([program, "add", email], capture_output=True, text=True)
        say(("✅ " if r.returncode == 0 else "❌ ") + (r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr.strip()))
    save_tool(cfg, "gmail-mcp", gmail_mcp_entry(cfg, program))
    listed = subprocess.run([program, "list"], capture_output=True, text=True).stdout.strip()
    say("Signed in: " + (", ".join(listed.split()) if "@" in listed else "nobody yet"))
    say("Setup steps: https://github.com/taher-lokhand21/gmail-mcp#set-it-up . Then ./kit restart")
    return 0


def cmd_tools(args) -> int:
    """Tool servers beyond the built-in ones, kept in extra-mcp.json."""
    cfg = load_config()
    if not load_raw():
        sys.exit("Run ./kit install first.")
    path = cfg.root / "extra-mcp.json"
    mine = json.loads(path.read_text()).get("mcpServers", {}) if path.exists() else {}
    if args.action == "import":
        source = Path("~/.claude.json").expanduser()
        available = json.loads(source.read_text()).get("mcpServers", {}) if source.exists() else {}
        available = {n: s for n, s in available.items() if n not in ("whatsapp", "wazir")}
        if not args.items:
            say("Claude Code on this Mac has: " + (", ".join(available) or "none") + "\nPick with: ./kit tools import NAME...")
            return 0
        for name in args.items:
            if name not in available:
                say(f"❌ Claude Code on this Mac has no tool called {name}. Add it with: claude mcp add")
                return 1
            mine[name] = {k: v for k, v in available[name].items() if k in ("type", "command", "args", "env", "url", "headers")}
            if name == "gmail-mcp":
                mine[name] = gmail_mcp_entry(cfg, mine[name].get("command", "gmail-mcp"))
            say(f"✅ {name}")
    elif args.action == "remove":
        for name in args.items:
            say(f"Removed {name}." if mine.pop(name, None) else f"There's no tool called {name}.")
    else:
        for name, server in mine.items():
            say(f"{name}: {server.get('url') or server.get('command')}")
        say("" if mine else "Nothing extra yet. See docs/skills.md")
        return 0
    write_private(path, json.dumps({"mcpServers": mine}, indent=2) + "\n")
    say("Run ./kit restart")
    return 0


def cmd_awake(args) -> int:
    need_mac()
    need_screen("The password box")
    value = "0" if args.off else "1"
    why = "let this Mac sleep again" if args.off else "keep this Mac awake with the lid shut, so your agent can answer"
    done = dialog(f'do shell script "/usr/bin/pmset -a disablesleep {value}" with prompt "Wazir wants to {why}." '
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


KIT_URL = "https://github.com/taher-lokhand21/wazir/archive/refs/heads/main.tar.gz"


def download_kit() -> None:
    """Update a copy that start.sh downloaded without git. Settings live elsewhere, so they're untouched."""
    with tempfile.TemporaryDirectory(prefix="wazir-") as tmp:
        archive = Path(tmp) / "kit.tar.gz"
        setup.download(KIT_URL, archive)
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
        for name in keys.SERVICES:
            keys.forget(name)
        say(f"Deleted {home()} (settings, message copies, logs).")
    else:
        say(f"Your settings and message copies are still in {home()}. To delete those too: ./kit uninstall --delete-data")
    say("On your phone: WhatsApp > Linked Devices > tap this computer > Log out.\nTo let this Mac sleep again: ./kit awake --off")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="./kit", description="Wazir, your own assistant on WhatsApp. Start with: ./kit install, then ./kit pair")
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
    s.add_argument("--voice", action=argparse.BooleanOptionalAction, default=True, help="download the voice-note model now (default)")
    s.add_argument("--bohra", action=argparse.BooleanOptionalAction, help="Misri dates and Deen questions from the Sahifa (default: on)")
    s = add("pair", cmd_pair, "link WhatsApp by scanning a code, then say hello")
    s.add_argument("--no-open", action="store_true", help="print the page address instead of opening it")
    s.add_argument("--wait", type=int, default=540, help="seconds to wait for the scan")
    add("doctor", cmd_doctor, "check everything and say how to fix what's wrong").add_argument("--json", action="store_true")
    add("awake", cmd_awake, "keep this Mac awake with the lid shut").add_argument("--off", action="store_true", help="undo it")
    s = add("gmail", cmd_gmail, "install gmail-mcp for several Gmail accounts, or Gmail without a Claude plan")
    s.add_argument("--key", metavar="FILE", help="the JSON file Google gave you for your key")
    s.add_argument("--add", metavar="EMAIL", action="append", default=[], help="sign in to an account (repeat for more)")
    add("connect", cmd_connect, "open the page where you connect Gmail and Calendar").add_argument(
        "--check", action="store_true", help="list what's connected")
    add("about", cmd_about, "show or add to what the agent knows about you").add_argument("note", nargs="*")
    s = add("brain", cmd_brain, "switch between your Claude plan, OpenRouter, and a model on this Mac (local)")
    s.add_argument("brain", choices=sorted(brains.BRAINS))
    s.add_argument("--model")
    s.add_argument("--plan", choices=sorted(brains.PLANS))
    s = add("key", cmd_key, "save a key in Keychain: openrouter, or cloudflare for publishing pages")
    s.add_argument("name", choices=["cloudflare", "openrouter"])
    s.add_argument("--account", help="which Cloudflare account, if the token sees several")
    add("sahifa", cmd_sahifa, "answer Deen questions from the Sahifa, with your Al-Ishraaq sign-in").add_argument(
        "--off", action="store_true", help="disconnect it")
    s = add("approvals", cmd_approvals, "see or change what it does by itself and what it asks about")
    s.add_argument("rule", nargs="?", help='a kind of action, or a tool: sends, "send_message(to=*@work.com)"')
    s.add_argument("effect", nargs="?", choices=list(policy.EFFECTS))
    s.add_argument("--off", action="store_true", help="drop this rule")
    s = add("skills", cmd_skills, "add, list or remove skills")
    s.add_argument("action", nargs="?", choices=["list", "add", "remove"], default="list")
    s.add_argument("items", nargs="*")
    s = add("tools", cmd_tools, "bring over tools you've set up in Claude Code")
    s.add_argument("action", nargs="?", choices=["list", "import", "remove"], default="list")
    s.add_argument("items", nargs="*")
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
    except (RuntimeError, ValueError, json.JSONDecodeError, publish.PublishError) as e:
        sys.exit(f"❌ {e}")
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
