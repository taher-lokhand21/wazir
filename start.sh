#!/bin/bash
# Sets up a personal WhatsApp agent on this Mac. It:
#   1. installs Claude Code, if you don't have it
#   2. downloads this kit to ~/whatsapp-agent
#   3. opens Claude Code there, which walks you through the rest
# It never asks for your Mac password and changes nothing outside your home folder.
set -euo pipefail

main() {
  local dir="$HOME/whatsapp-agent" url="https://github.com/taher-lokhand21/whatsapp-agent"
  export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

  if [ "$(uname -s)" != "Darwin" ]; then
    echo "This installer is for Macs. For Windows and Linux, see $url/blob/main/docs/hardware.md"; exit 1
  fi
  if [ "$(sw_vers -productVersion | cut -d. -f1)" -lt 13 ]; then
    echo "This Mac runs macOS $(sw_vers -productVersion). Claude Code needs macOS 13 or newer."
    echo "Open System Settings (or System Preferences) and look for a Software Update."; exit 1
  fi
  if [ "$(id -u)" -eq 0 ]; then echo "Please run this without sudo."; exit 1; fi

  if ! command -v claude >/dev/null 2>&1; then
    echo "Installing Claude Code..."
    curl -fsSL https://claude.ai/install.sh | bash
  fi

  if [ -x "$dir/kit" ]; then
    echo "Found the kit in $dir."
  else
    echo "Downloading the kit to $dir..."
    mkdir -p "$dir"
    curl -fsSL "$url/archive/refs/heads/main.tar.gz" | tar xz -C "$dir" --strip-components 1
  fi

  cd "$dir"
  if [ -n "${KIT_NO_LAUNCH:-}" ] || ! { : </dev/tty; } 2>/dev/null; then
    echo "Ready. Next: cd ~/whatsapp-agent && claude \"/setup\""; exit 0
  fi
  echo
  echo "Opening Claude Code. Sign in with your Claude account if it asks."
  echo "When it asks \"Trust this folder?\", press the down arrow to pick Yes, then Return."
  exec claude "/setup" </dev/tty
}

main "$@"
