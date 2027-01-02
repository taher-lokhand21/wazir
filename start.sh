#!/bin/bash
# Sets up Wazir, a personal assistant you text on WhatsApp, on this Mac. It:
#   1. installs Claude Code, if you don't have it, and lets new Terminal windows find it
#   2. downloads this kit to ~/wazir
#   3. opens Claude Code there, which walks you through the rest
# It never asks for your Mac password and changes nothing outside your home folder.
set -euo pipefail

main() {
  local dir="$HOME/wazir" url="https://github.com/taher-lokhand21/wazir" path_before="$PATH" rc="" tty answer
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
  # The installer sees the PATH set above and thinks your shell already has it, so add it here.
  case "${SHELL:-}" in */zsh) rc="$HOME/.zshrc" ;; */bash) rc="$HOME/.bash_profile" ;; esac
  if [ -n "$rc" ] && [ -x "$HOME/.local/bin/claude" ] && [[ ":$path_before:" != *":$HOME/.local/bin:"* ]] \
    && ! grep -qs '\.local/bin' "$rc"; then
    printf '\nexport PATH="$HOME/.local/bin:$PATH"\n' >>"$rc"
  fi

  if [ -x "$dir/kit" ]; then
    echo "Found the kit in $dir."
  else
    echo "Downloading the kit to $dir..."
    mkdir -p "$dir"
    curl -fsSL "$url/archive/refs/heads/main.tar.gz" | tar xz -C "$dir" --strip-components 1
  fi

  cd "$dir"
  # This window's own name, such as /dev/ttys001. Claude can't use /dev/tty: macOS refuses to watch it
  # for typing, and Claude quits with "EINVAL: invalid argument, kqueue".
  tty="/dev/$(ps -o tty= -p $$ | tr -d ' ')"
  if [ -n "${KIT_NO_LAUNCH:-}" ] || ! { : <"$tty"; } 2>/dev/null; then
    echo "Ready. Next: cd ~/wazir && $(command -v claude) \"/setup\""; exit 0
  fi
  while true; do
    echo
    echo "Opening Claude Code. The first time, it asks for a text style and your Claude account."
    echo "When it says \"Terminal setup\", press Return."
    echo "When it asks \"Trust this folder?\", press the down arrow to pick Yes, then Return."
    # Control-C is Claude's to handle and mustn't stop this script. The trap stays inside the brackets, because
    # once a script has had one, the Mac's old bash ignores Control-C at the question below.
    ( trap : INT; claude "/setup" <"$tty" ) || true
    stty sane <"$tty" 2>/dev/null || true
    # Claude has "No, exit" selected to begin with, so it's easy to close it by accident. Until WhatsApp is
    # linked there's more to do, so offer to go back in.
    if grep -qs '"reply_to": *"[^"]' "${WAZIR_HOME:-$HOME/.wazir}/config.json"; then come_back; break; fi
    echo
    echo "Claude closed before the setup was finished. That's fine, nothing is lost."
    echo "If you picked \"No, exit\": it's the one already selected, so press the down arrow before Return."
    come_back
    echo
    printf 'Press Return to open it again now, or type q to stop: '
    read -r answer <"$tty" || break
    case "$answer" in [qQnN]*) break ;; esac
  done
}

# "claude" by itself isn't found in this window, only in new ones, so give a command that works in both.
come_back() {
  echo "To come back to this later, paste this into Terminal:  ~/wazir/start.sh"
}

main "$@"
