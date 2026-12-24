"""start.sh run the way people run it: piped into bash, in a real terminal window."""
import os
import pty
import select
import signal
import sys
import time
from pathlib import Path

import pytest

START = Path(__file__).resolve().parent.parent / "start.sh"
pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="start.sh is for Macs")

# Stands in for Claude Code, which watches its keyboard with kqueue and exits if macOS refuses.
FAKE_CLAUDE = f"""#!{sys.executable} -I
import os, select, sys
select.kqueue().control([select.kevent(0, select.KQ_FILTER_READ, select.KQ_EV_ADD)], 0, 0)
print("claude started", sys.argv[1], os.getcwd(), os.isatty(0))
"""


@pytest.fixture
def mac(tmp_path):
    """A home folder with Claude Code and the kit already downloaded, so nothing touches the network."""
    claude, kit = tmp_path / ".local/bin/claude", tmp_path / "wazir/kit"
    for f, text in ((claude, FAKE_CLAUDE), (kit, "#!/bin/sh\n")):
        f.parent.mkdir(parents=True)
        f.write_text(text)
        f.chmod(0o755)
    return tmp_path


def run(home, path="/usr/bin:/bin:/usr/sbin:/sbin", shell="/bin/zsh", **env):
    pid, fd = pty.fork()
    if pid == 0:
        os.execve("/bin/bash", ["bash", "-c", f"cat '{START}' | bash"],
                  {"HOME": str(home), "PATH": path, "SHELL": shell, "TERM": "xterm", **env})
    out, end = b"", time.time() + 20
    while time.time() < end:
        if not select.select([fd], [], [], 0.2)[0]:
            continue
        try:
            chunk = os.read(fd, 4096)
        except OSError:
            break
        if not chunk:
            break
        out += chunk
    else:
        os.kill(pid, signal.SIGKILL)
    os.close(fd)
    os.waitpid(pid, 0)
    return out.decode()


def test_claude_opens_with_a_keyboard_it_can_watch(mac):
    out = run(mac)
    assert f"claude started /setup {(mac / 'wazir').resolve()} True" in out, out


@pytest.mark.parametrize("shell, rc", [("/bin/zsh", ".zshrc"), ("/bin/bash", ".bash_profile")])
def test_new_windows_can_find_claude(mac, shell, rc):
    (mac / rc).write_text("alias ll='ls -l'")  # no newline at the end
    run(mac, shell=shell)
    run(mac, shell=shell)
    text = (mac / rc).read_text()
    assert text.startswith("alias ll='ls -l'\n")
    assert text.count(".local/bin") == 1


def test_shell_settings_are_left_alone_when_claude_is_already_found(mac):
    run(mac, path=f"{mac}/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin")
    assert not (mac / ".zshrc").exists()


def test_the_no_launch_message_works_in_this_window(mac):
    out = run(mac, KIT_NO_LAUNCH="1")
    assert "claude started" not in out
    assert f'cd ~/wazir && {mac}/.local/bin/claude "/setup"' in out
