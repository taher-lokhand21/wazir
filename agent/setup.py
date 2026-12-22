"""What `./kit install` puts on this computer: the WhatsApp bridge, the settings
files Claude Code reads, and two background jobs that start when you log in."""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import policy
from .config import REPO, Config, write_private
from .prompts import ABOUT_ME_TEMPLATE

BRIDGE_VERSION = "v0.1.2"
BRIDGE_REPO = "https://github.com/taher-lokhand21/whatsapp-mcp"
# Pinned: a download that doesn't match is refused, even if the release is changed later.
BRIDGE_SHA256 = {
    "whatsapp-bridge-darwin-arm64.tar.gz": "856c97614b09f784339c0aca3a4e5b12f6fe0e6239872116501d6490bf82d808",
    "whatsapp-bridge-darwin-amd64.tar.gz": "34afb306134a323b96b81eb5ac770e9390eebe9735dd7a4cac4476f708a7df49",
    f"whatsapp-mcp-{BRIDGE_VERSION}-source-with-deps.tar.gz":
        "d1e10b5857468ae405d62d5d6053ddb7ebc4d2ac4dbc6a717acc44ff8124b20f",
}
LABEL = os.environ.get("WAZIR_LABEL", "com.wazir")
JOBS = ("ollama", "bridge", "router")        # every job the kit can run; jobs(cfg) says which this setup uses
AGENTS_DIR = Path("~/Library/LaunchAgents").expanduser()


# ---- downloads

def download(url: str, target: Path, tries: int = 4, sleep=time.sleep) -> None:
    """Save a web address to a file, trying again when the connection drops."""
    for attempt in range(1, tries + 1):
        try:
            with urllib.request.urlopen(url, timeout=120) as resp, open(target, "wb") as f:
                shutil.copyfileobj(resp, f)
            return
        except (OSError, http.client.HTTPException) as e:
            missing = isinstance(e, urllib.error.HTTPError) and e.code in (403, 404, 410)
            if missing or attempt == tries:
                why = f"it answered {e.code}" if isinstance(e, urllib.error.HTTPError) else "the connection failed"
                raise RuntimeError(f"Couldn't download {url} ({why}). Check the internet connection and run this again.") from None
            sleep(2 * attempt)


def fetch(name: str, dest: Path, base: str | None = None) -> Path:
    url = f"{base or f'{BRIDGE_REPO}/releases/download/{BRIDGE_VERSION}'}/{name}"
    target = dest / name
    download(url, target)
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    if digest != BRIDGE_SHA256[name]:
        target.unlink()
        raise RuntimeError(f"{name} doesn't match its expected checksum, so it was thrown away. Nothing was installed.")
    return target


def install_bridge(cfg: Config, base: str | None = None) -> str:
    """Download the bridge program and its MCP server. Skips the work if this version is in place."""
    marker = cfg.paths.bridge / "VERSION"
    if marker.exists() and marker.read_text().strip() == BRIDGE_VERSION and cfg.paths.bridge_bin.exists():
        return f"already have {BRIDGE_VERSION}"
    arch = {"arm64": "arm64", "x86_64": "amd64"}[platform.machine()]
    cfg.paths.store.mkdir(parents=True, exist_ok=True)
    cfg.paths.store.chmod(0o700)
    with tempfile.TemporaryDirectory(prefix="wazir-") as tmp:
        tmp = Path(tmp)
        with tarfile.open(fetch(f"whatsapp-bridge-darwin-{arch}.tar.gz", tmp, base)) as t:
            t.extractall(tmp / "bin", filter="data")
        with tarfile.open(fetch(f"whatsapp-mcp-{BRIDGE_VERSION}-source-with-deps.tar.gz", tmp, base)) as t:
            t.extractall(tmp / "src", filter="data")
        new = cfg.paths.bridge_bin.with_suffix(".new")
        shutil.copy(next((tmp / "bin").rglob("whatsapp-bridge")), new)
        new.chmod(0o755)
        if sys.platform == "darwin":
            stop_job("bridge")                   # macOS refuses to relaunch a job whose program changed underneath it
        new.replace(cfg.paths.bridge_bin)
        shutil.rmtree(cfg.paths.mcp_server, ignore_errors=True)
        shutil.copytree(next((tmp / "src").rglob("whatsapp-mcp-server")), cfg.paths.mcp_server)
    subprocess.run([find("uv"), "sync", "--quiet", "--project", str(cfg.paths.mcp_server)], check=True,
                   env={k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"})
    marker.write_text(BRIDGE_VERSION + "\n")
    return f"installed {BRIDGE_VERSION}"


def find(program: str) -> str:
    extra = os.pathsep.join([os.path.expanduser("~/.local/bin"), "/opt/homebrew/bin", "/usr/local/bin"])
    path = shutil.which(program, path=extra + os.pathsep + os.environ.get("PATH", ""))
    if not path:
        raise FileNotFoundError(program)
    return path


# ---- files Claude Code reads

def mcp_config(cfg: Config, whatsapp: bool = True) -> dict:
    # PYTHONSAFEPATH: Python must not load code from the folder it starts in, because the agent can write there.
    env = {"PYTHONPATH": str(REPO), "PYTHONSAFEPATH": "1", "WAZIR_HOME": str(cfg.root),
           "WAZIR_LANE": "${WAZIR_LANE:-main}"}
    servers = {policy.OWN_SERVER: {"command": sys.executable, "args": ["-P", "-m", "agent.approver"], "env": env}}
    if whatsapp:
        servers["whatsapp"] = {
            "command": str(cfg.paths.mcp_server / ".venv" / "bin" / "python"),
            "args": [str(cfg.paths.mcp_server / "main.py")],
            "env": {"WHATSAPP_STORE_DIR": str(cfg.paths.store), "WHATSAPP_API_URL": f"{cfg.bridge_url}/api"},
        }
    extra = cfg.root / "extra-mcp.json"          # your own tool servers; survives updates
    if extra.exists():
        servers = json.loads(extra.read_text()).get("mcpServers", {}) | servers
    return {"mcpServers": servers}


def claude_settings(cfg: Config) -> dict:
    def tree(p: Path) -> str:
        return f"/{p}/**"                        # Claude Code spells absolute paths with a leading //
    root = cfg.root
    # -P: see mcp_config. Without it, a file the agent saves as agent/hook.py would replace this check.
    hook = f'PYTHONPATH="{REPO}" "{sys.executable}" -P -m agent.hook'
    kit_files = [root / f for f in ("config.json", "claude-settings.json", "mcp.json", "extra-mcp.json", "prompt-main.md", "prompt-fast.md")]
    secrets = [cfg.paths.token, cfg.paths.session_db]
    hidden = ["~/.ssh", "~/.aws", "~/.gnupg", "~/.config/gh", "~/.config/gcloud", "~/.docker", "~/.kube",
              "~/Library/Keychains", "~/Library/Cookies", "~/.azure", "~/.config/op", "~/.password-store", "~/.gmail-mcp", "~/Library/Safari",
              "~/Library/Containers/com.apple.Safari"]
    hidden += [f"~/Library/Application Support/{b}" for b in ("Google/Chrome", "Firefox", "BraveSoftware", "Microsoft Edge", "Arc", "Chromium", "Vivaldi",
                                                             "com.operasoftware.Opera", "1Password")]       # saved passwords and sign-ins
    hidden_files = ["~/.claude.json", "~/.claude/.credentials.json", "~/.netrc", "~/.npmrc", "~/.git-credentials", "~/.pypirc"]
    return {
        "permissions": {
            "allow": ["Read", "Glob", "Grep", "WebSearch", f"Edit({tree(cfg.paths.workspace)})"],
            "deny": [f"Edit(/{f})" for f in kit_files]
                    + [f"Edit({tree(d)})" for d in (REPO, root / "state", cfg.paths.bridge, cfg.paths.logs, cfg.paths.skills, AGENTS_DIR)]
                    + [f"Read({tree(root / 'state')})", f"Read({tree(root / 'opencode')})", f"Edit({tree(root / 'opencode')})"]
                    + [f"Read({tree(LEGACY_HOME)})", f"Edit({tree(LEGACY_HOME)})"]
                    + [f"Read(/{f})" for f in secrets + kit_files]
                    + ["Edit(~/.claude/**)", "Edit(~/.claude.json)", "Edit(~/.zshrc)", "Edit(~/.zprofile)",
                       "Edit(~/.zshenv)", "Edit(~/.bash_profile)", "Edit(~/.ssh/**)",
                       f"Edit({tree(root / 'outbox')})"]
                    + ["Skill(plugin-authoring)", "Skill(doctor)"]      # these change Claude Code itself
                    + [f"Read({d}/**)" for d in hidden] + [f"Read({f})" for f in hidden_files],
            # The owner's notes are read into every conversation, so a change to them waits for a yes.
            "ask": [f"Edit(/{cfg.paths.about_me})", f"Write(/{cfg.paths.about_me})"],
        },
        "hooks": {"PreToolUse": [{"matcher": "Bash|WebFetch|Edit|Write|MultiEdit|NotebookEdit|mcp__.*",
                                  "hooks": [{"type": "command", "command": hook, "timeout": 20}]}],
                  "PostToolUse": [{"matcher": "mcp__.*(create|copy|upload).*", "hooks": [{"type": "command", "command": hook, "timeout": 20}]}]},
        # The layer that doesn't depend on reading the command: macOS itself keeps the shell inside the workspace.
        "sandbox": {
            "enabled": True,
            "failIfUnavailable": True,
            "allowUnsandboxedCommands": False,
            "autoAllowBashIfSandboxed": False,
            "filesystem": {
                "denyWrite": [str(root / d) for d in ("state", "bridge", "logs", "outbox", "kit-skills", "opencode")]
                + [str(cfg.paths.about_me), str(LEGACY_HOME)] + [str(f) for f in kit_files] + [str(REPO)],
                "denyRead": [str(root / "state"), str(root / "opencode"), str(LEGACY_HOME)] + [str(f) for f in secrets + kit_files]
                + hidden + hidden_files,
            },
            "credentials": {"envVars": [{"name": n, "mode": "deny"} for n in ("ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY")]},
        },
        "includeCoAuthoredBy": False,
        "disableSkillShellExecution": True,      # a skill may not run commands just by being opened
        "disableBundledSkills": True,
    }


def write_runtime_files(cfg: Config, whatsapp: bool = True) -> None:
    cfg.root.mkdir(parents=True, exist_ok=True)
    cfg.root.chmod(0o700)
    raw = {k: getattr(cfg, k) for k in ("owner", "reply_to", "bridge_port", "provider", "model", "effort",
                                        "quick_model", "quick_effort", "quick_lane", "chrome", "approval_timeout_s",
                                        "cloudflare_account")}
    if not cfg.paths.config.exists():
        write_private(cfg.paths.config, json.dumps(raw | {"self_jids": sorted(cfg.self_jids)}, indent=2) + "\n")
    write_private(cfg.paths.mcp, json.dumps(mcp_config(cfg, whatsapp), indent=2) + "\n")
    write_private(cfg.paths.settings, json.dumps(claude_settings(cfg), indent=2) + "\n")
    for folder in (cfg.paths.logs, cfg.paths.workspace, cfg.paths.state_db.parent):
        folder.mkdir(parents=True, exist_ok=True)
    if not cfg.paths.about_me.exists():
        cfg.paths.about_me.write_text(ABOUT_ME_TEMPLATE)


# ---- background jobs (launchd)

LEGACY_HOME = Path("~/.whatsapp-agent").expanduser()      # where the kit kept everything before the name Wazir
LEGACY_LABEL = "com.whatsapp-agent"


def migrate_legacy(new: Path, old: Path = LEGACY_HOME, launchctl=None) -> list[str]:
    """Move an install from before the rename: stop its jobs and move its folder, WhatsApp session included."""
    launchctl = launchctl or _launchctl
    done = []
    for job in ("bridge", "router"):
        label_ = f"{LEGACY_LABEL}.{job}"
        plist = AGENTS_DIR / f"{label_}.plist"
        if plist.exists() or launchctl("print", f"{domain()}/{label_}").returncode == 0:
            launchctl("bootout", f"{domain()}/{label_}")
            plist.unlink(missing_ok=True)
            done.append(f"stopped the old {job} job")
    if old.is_dir() and not old.is_symlink() and not new.exists():
        old.rename(new)
        extra = new / "extra-mcp.json"
        if extra.exists():
            write_private(extra, extra.read_text().replace(str(old), str(new)))
        for leftover in ("mcp.json", "claude-settings.json"):          # rewritten from scratch below
            (new / leftover).unlink(missing_ok=True)
        done.append(f"moved {old} to {new}")
    elif old.is_dir():
        done.append(f"an old {old} folder is still here, with a WhatsApp session in it. Nothing uses it now; "
                    f"delete it with: rm -rf {old}")
    return done


def jobs(cfg: Config) -> tuple[str, ...]:
    return JOBS if cfg.provider == "local" else ("bridge", "router")


def label(job: str) -> str:
    return f"{LABEL}.{job}"


def plist(cfg: Config, job: str) -> dict:
    path = os.pathsep.join([os.path.expanduser("~/.local/bin"), "/opt/homebrew/bin", "/usr/local/bin",
                            "/usr/bin", "/bin", "/usr/sbin", "/sbin"])
    common = {"Label": label(job), "RunAtLoad": True, "KeepAlive": True, "ThrottleInterval": 15,
              "StandardOutPath": str(cfg.paths.logs / f"{job}.log"),
              "StandardErrorPath": str(cfg.paths.logs / f"{job}.log")}
    if job == "bridge":
        return common | {"ProgramArguments": [str(cfg.paths.bridge_bin)], "WorkingDirectory": str(cfg.paths.bridge),
                         "EnvironmentVariables": {"PATH": path, "WHATSAPP_BRIDGE_PORT": str(cfg.bridge_port)}}
    if job == "ollama":
        # The kit's own Ollama, so its settings can't be changed under it. Models are shared with any other copy.
        return common | {"ProgramArguments": [cfg.ollama_bin, "serve"], "WorkingDirectory": str(cfg.root),
                         "EnvironmentVariables": ollama_environment(cfg) | {"PATH": path}}
    return common | {"ProgramArguments": [sys.executable, "-m", "agent.router"], "WorkingDirectory": str(REPO),
                     "SoftResourceLimits": {"NumberOfFiles": 4096},
                     "EnvironmentVariables": {"PATH": path, "PYTHONUNBUFFERED": "1", "LANG": "en_US.UTF-8",
                                              "WAZIR_HOME": str(cfg.root)}}


def ollama_environment(cfg: Config) -> dict:
    return {"HOME": str(Path.home()), "OLLAMA_HOST": f"127.0.0.1:{cfg.ollama_port}",
            "OLLAMA_CONTEXT_LENGTH": str(cfg.ollama_context),   # the default 4k can't hold the agent's instructions
            "OLLAMA_FLASH_ATTENTION": "1", "OLLAMA_KV_CACHE_TYPE": "q8_0",   # half the memory for the context
            "OLLAMA_KEEP_ALIVE": "30m", "OLLAMA_NUM_PARALLEL": "1", "OLLAMA_MAX_LOADED_MODELS": "1"}


def _launchctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["/bin/launchctl", *args], capture_output=True, text=True)


def domain() -> str:
    return f"gui/{os.getuid()}"


def start_job(cfg: Config, job: str) -> None:
    AGENTS_DIR.mkdir(parents=True, exist_ok=True)
    target = AGENTS_DIR / f"{label(job)}.plist"
    data = plistlib.dumps(plist(cfg, job))
    if job_pid(job) and target.exists() and target.read_bytes() == data:
        _launchctl("kickstart", "-k", f"{domain()}/{label(job)}")
        return
    stop_job(job)
    target.write_bytes(data)
    r = _launchctl("bootstrap", domain(), str(target))
    if r.returncode != 0 and not job_loaded(job):
        raise RuntimeError(f"could not start the {job} job: {r.stderr.strip() or r.stdout.strip()}")


def stop_job(job: str, remove: bool = False) -> None:
    _launchctl("bootout", f"{domain()}/{label(job)}")
    for _ in range(40):                          # bootout returns before the job is really gone
        if not job_loaded(job):
            break
        time.sleep(0.25)
    if remove:
        (AGENTS_DIR / f"{label(job)}.plist").unlink(missing_ok=True)


def job_loaded(job: str) -> bool:
    return _launchctl("print", f"{domain()}/{label(job)}").returncode == 0


def job_pid(job: str) -> int | None:
    for line in _launchctl("print", f"{domain()}/{label(job)}").stdout.splitlines():
        if line.strip().startswith("pid = "):
            return int(line.split("=")[1])
    return None
