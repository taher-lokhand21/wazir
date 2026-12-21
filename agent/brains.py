"""The three ways to power the agent. All of them run the same Claude Code
binary; only the environment and the model names change."""
from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass

from .config import Config

KEYCHAIN_SERVICE = "whatsapp-agent-openrouter"

# A leftover key in someone's shell profile would silently bill the API instead of
# using their plan, so every one of these is cleared before the brain sets its own.
_CLEAR = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "ANTHROPIC_MODEL",
          "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDECODE")


@dataclass(frozen=True)
class Brain:
    name: str
    label: str
    connectors: bool        # Gmail, Calendar, Drive from claude.ai
    chrome: bool            # Claude in Chrome
    web_search: bool        # Anthropic's hosted search
    permission_mode: str    # "auto" needs Anthropic's server-side review; without it, use manual


BRAINS = {
    "claude": Brain("claude", "Claude plan", True, True, True, "auto"),
    "openrouter": Brain("openrouter", "OpenRouter", False, False, False, "manual"),
    "ollama": Brain("ollama", "Ollama (on this machine)", False, False, False, "manual"),
}

# plan -> settings. Opus on a $20 plan runs out quickly; Sonnet does this work well.
PLANS = {
    "pro": {"model": "sonnet", "effort": "medium"},
    "max": {"model": "opus", "effort": "medium"},
    "ultra": {"model": "opus", "effort": "medium"},
}

DEFAULT_MODELS = {"openrouter": "anthropic/claude-haiku-5.5", "ollama": "gpt-oss:20b"}


def brain(cfg: Config) -> Brain:
    try:
        return BRAINS[cfg.provider]
    except KeyError:
        raise ValueError(f"unknown provider {cfg.provider!r}; use one of {', '.join(BRAINS)}") from None


def openrouter_key() -> str:
    if sys.platform != "darwin":
        return os.environ.get("OPENROUTER_API_KEY", "")
    r = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-w"],
                       capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def environment(cfg: Config, base: dict | None = None, key=openrouter_key) -> dict:
    env = {k: v for k, v in (os.environ if base is None else base).items() if k not in _CLEAR}
    b = brain(cfg)
    if b.name == "openrouter":
        secret = key()
        if not secret:
            raise RuntimeError("no OpenRouter key saved; run ./kit key")
        env.update(ANTHROPIC_BASE_URL="https://openrouter.ai/api", ANTHROPIC_AUTH_TOKEN=secret, ANTHROPIC_API_KEY="")
    elif b.name == "ollama":
        env.update(ANTHROPIC_BASE_URL="http://127.0.0.1:11434", ANTHROPIC_AUTH_TOKEN="ollama", ANTHROPIC_API_KEY="")
    if b.name != "claude":
        # Claude Code also makes small background calls; keep them on the chosen model.
        for var in ("ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL", "ANTHROPIC_DEFAULT_HAIKU_MODEL"):
            env[var] = cfg.model
        env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] = "1"
    return env
