"""What `./kit install` puts on this computer: the WhatsApp bridge, the settings
files Claude Code reads, and two background jobs that start when you log in."""
from __future__ import annotations

import hashlib
import json
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

from . import policy
from .config import REPO, Config, write_private
from .prompts import ABOUT_ME_TEMPLATE

BRIDGE_VERSION = "v0.1.1"
BRIDGE_REPO = "https://github.com/taher-lokhand21/whatsapp-mcp"
# Pinned: a download that doesn't match is refused, even if the release is changed later.
BRIDGE_SHA256 = {
    "whatsapp-bridge-darwin-arm64.tar.gz": "79adbf9517ee4e51a75608b774c72d36ed52624cc3a9107046658dcbd1b5b7b9",
    "whatsapp-bridge-darwin-amd64.tar.gz": "52851086cc3db1fdd2e0f15a2bff11cb98438c9199465e114b605e5a4d65277f",
    f"whatsapp-mcp-{BRIDGE_VERSION}-source-with-deps.tar.gz":
        "1000b40cdb9190b36f9b91cfc8d4857b2ca86fe125ef5f249163958af60ee1f0",
}
LABEL = os.environ.get("WHATSAPP_AGENT_LABEL", "com.whatsapp-agent")
JOBS = ("bridge", "router")
AGENTS_DIR = Path("~/Library/LaunchAgents").expanduser()


# ---- downloads

def fetch(name: str, dest: Path, base: str | None = None) -> Path:
    url = f"{base or f'{BRIDGE_REPO}/releases/download/{BRIDGE_VERSION}'}/{name}"
    target = dest / name
    with urllib.request.urlopen(url, timeout=120) as resp, open(target, "wb") as f:
        shutil.copyfileobj(resp, f)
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
    with tempfile.TemporaryDirectory(prefix="whatsapp-agent-") as tmp:
        tmp = Path(tmp)
        with tarfile.open(fetch(f"whatsapp-bridge-darwin-{arch}.tar.gz", tmp, base)) as t:
            t.extractall(tmp / "bin", filter="data")
        with tarfile.open(fetch(f"whatsapp-mcp-{BRIDGE_VERSION}-source-with-deps.tar.gz", tmp, base)) as t:
            t.extractall(tmp / "src", filter="data")
        new = cfg.paths.bridge_bin.with_suffix(".new")
        shutil.copy(next((tmp / "bin").rglob("whatsapp-bridge")), new)
        new.chmod(0o755)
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
    env = {"PYTHONPATH": str(REPO), "WHATSAPP_AGENT_HOME": str(cfg.root),
           "WHATSAPP_AGENT_LANE": "${WHATSAPP_AGENT_LANE:-main}"}
    servers = {policy.OWN_SERVER: {"command": sys.executable, "args": ["-m", "agent.approver"], "env": env}}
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
    root, store = cfg.root, cfg.paths.store
    hook = f'PYTHONPATH="{REPO}" "{sys.executable}" -m agent.hook'
    return {
        "permissions": {
            "allow": ["Read", "Glob", "Grep", "WebSearch", "WebFetch", f"Edit({tree(cfg.paths.workspace)})"],
            "deny": [f"Edit({tree(REPO)})", f"Edit(/{cfg.paths.config})", f"Edit(/{cfg.paths.settings})",
                     f"Edit(/{cfg.paths.mcp})", f"Edit({tree(root / 'state')})", f"Edit({tree(cfg.paths.bridge)})",
                     f"Read({tree(root / 'state')})", f"Read(/{cfg.paths.token})", f"Read(/{cfg.paths.session_db})",
                     f"Edit({tree(AGENTS_DIR)})", "Edit(~/.claude/**)", "Edit(~/.claude.json)",
                     "Edit(~/.zshrc)", "Edit(~/.zprofile)", "Edit(~/.bash_profile)", "Edit(~/.ssh/**)",
                     "Read(~/.ssh/**)", "Read(~/.aws/**)", "Read(~/.claude/.credentials.json)",
                     "Read(~/Library/Keychains/**)"],
        },
        "hooks": {"PreToolUse": [{"matcher": "Bash|mcp__.*", "hooks": [{"type": "command", "command": hook, "timeout": 20}]}]},
        "includeCoAuthoredBy": False,
    }


def write_runtime_files(cfg: Config, whatsapp: bool = True) -> None:
    cfg.root.mkdir(parents=True, exist_ok=True)
    cfg.root.chmod(0o700)
    raw = {k: getattr(cfg, k) for k in ("owner", "reply_to", "bridge_port", "provider", "model", "effort",
                                        "quick_model", "quick_effort", "quick_lane", "chrome", "approval_timeout_s")}
    if not cfg.paths.config.exists():
        write_private(cfg.paths.config, json.dumps(raw | {"self_jids": sorted(cfg.self_jids)}, indent=2) + "\n")
    write_private(cfg.paths.mcp, json.dumps(mcp_config(cfg, whatsapp), indent=2) + "\n")
    write_private(cfg.paths.settings, json.dumps(claude_settings(cfg), indent=2) + "\n")
    for folder in (cfg.paths.logs, cfg.paths.workspace, cfg.paths.state_db.parent):
        folder.mkdir(parents=True, exist_ok=True)
    if not cfg.paths.about_me.exists():
        cfg.paths.about_me.write_text(ABOUT_ME_TEMPLATE)


# ---- background jobs (launchd)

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
    return common | {"ProgramArguments": [sys.executable, "-m", "agent.router"], "WorkingDirectory": str(REPO),
                     "SoftResourceLimits": {"NumberOfFiles": 4096},
                     "EnvironmentVariables": {"PATH": path, "PYTHONUNBUFFERED": "1", "LANG": "en_US.UTF-8",
                                              "WHATSAPP_AGENT_HOME": str(cfg.root)}}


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
    import time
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
