"""Secrets the kit keeps in the Mac's Keychain. Nothing here is ever shown to the agent."""
from __future__ import annotations

import getpass
import os
import subprocess
import sys

SERVICES = {"openrouter": "wazir-openrouter", "cloudflare": "wazir-cloudflare", "sahifa": "wazir-sahifa"}
LEGACY = {"openrouter": "whatsapp-agent-openrouter", "cloudflare": "whatsapp-agent-cloudflare"}    # before the rename
VARIABLES = {"openrouter": "OPENROUTER_API_KEY", "cloudflare": "CLOUDFLARE_API_TOKEN",
             "sahifa": "WAZIR_SAHIFA_KEY"}      # used off the Mac


def read(name: str) -> str:
    if sys.platform != "darwin":
        return os.environ.get(VARIABLES[name], "")
    r = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", SERVICES[name], "-w"], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def save(name: str, secret: str) -> bool:
    # -w last with no value makes `security` ask for the key, so it never shows up in the process list. In its own
    # session it has no terminal to ask on and reads what we pass in.
    r = subprocess.run(["/usr/bin/security", "add-generic-password", "-U", "-a", getpass.getuser(), "-s", SERVICES[name],
                        "-T", "/usr/bin/security", "-w"],
                       input=f"{secret}\n{secret}\n", capture_output=True, text=True, start_new_session=True)
    return r.returncode == 0 and read(name) == secret


def forget(name: str) -> None:
    subprocess.run(["/usr/bin/security", "delete-generic-password", "-s", SERVICES[name]], capture_output=True)


def migrate() -> list[str]:
    """Copy keys saved under the kit's old name to the new one, then delete the old entries."""
    moved = []
    for name, old in LEGACY.items():
        r = subprocess.run(["/usr/bin/security", "find-generic-password", "-s", old, "-w"], capture_output=True, text=True)
        if r.returncode != 0:
            continue
        if read(name) or save(name, r.stdout.strip()):
            subprocess.run(["/usr/bin/security", "delete-generic-password", "-s", old], capture_output=True)
            moved.append(name)
    return moved
