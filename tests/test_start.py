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
import json, os, select, sys
select.kqueue().control([select.kevent(0, select.KQ_FILTER_READ, select.KQ_EV_ADD)], 0, 0)
print("claude started", sys.argv[1], os.getcwd(), os.isatty(0))
home, runs = os.environ["HOME"], os.path.join(os.environ["HOME"], "runs")
open(runs, "a").write(".")
if len(open(runs).read()) == int(os.environ.get("LINKS_ON_RUN", 0)):
    os.makedirs(home + "/.wazir", exist_ok=True)
    json.dump(dict(reply_to="0@s.whatsapp.net"), open(home + "/.wazir/config.json", "w"), indent=2)
sys.exit(int(os.environ.get("CLAUDE_EXIT", 0)))
"""
AGAIN = b"or type q to stop: "


@pytest.fixture
def mac(tmp_path):
    """A home folder with Claude Code and the kit already downloaded, so nothing touches the network."""
    claude, kit = tmp_path / ".local/bin/claude", tmp_path / "wazir/kit"
    for f, text in ((claude, FAKE_CLAUDE), (kit, "#!/bin/sh\n")):
        f.parent.mkdir(parents=True)
        f.write_text(text)
        f.chmod(0o755)
    return tmp_path


def run(home, path="/usr/bin:/bin:/usr/sbin:/sbin", shell="/bin/zsh", keys=("q\n",), command=f"cat '{START}' | bash", **env):
    """Types the next of `keys` each time it offers to open Claude again."""
    keys = list(keys)
    pid, fd = pty.fork()
    if pid == 0:
        signal.signal(signal.SIGINT, signal.SIG_DFL)      # a test run started with & ignores Control-C, and would pass that on
        os.execve("/bin/bash", ["bash", "-c", "trap : INT; " + command],      # like a Terminal window, this one outlives Control-C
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
        if AGAIN in out[-len(AGAIN) - 5:] and keys:
            os.write(fd, keys.pop(0).encode())
    else:
        os.kill(pid, signal.SIGKILL)
        pytest.fail(f"still waiting after 20 seconds: {out.decode()}")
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


@pytest.mark.parametrize("code", ["1", "0"])       # "No, exit" gives 1 and Esc gives 0
def test_closing_claude_by_accident_offers_to_open_it_again(mac, code):
    out = run(mac, keys=["\n", "\n"], CLAUDE_EXIT=code, LINKS_ON_RUN="3")
    assert out.count("claude started") == 3
    assert out.count("press the down arrow before Return") == 2
    assert out.splitlines()[-1].endswith("~/wazir/start.sh")


@pytest.mark.parametrize("key", ["q\n", "\x04", "\x03"])       # q, Control-D and Control-C
def test_stopping_says_how_to_come_back_in_the_same_window(mac, key):
    out = run(mac, keys=[key], CLAUDE_EXIT="1")
    assert out.count("claude started") == 1 and "later, paste this into Terminal:  ~/wazir/start.sh" in out


def test_the_way_back_works_without_the_new_path(mac):
    (mac / "wazir/start.sh").write_text(START.read_text())
    (mac / "wazir/start.sh").chmod(0o755)
    assert "claude started /setup" in run(mac, command="~/wazir/start.sh")


def test_a_finished_setup_is_not_offered_again(mac):
    out = run(mac, keys=[], LINKS_ON_RUN="1")
    assert out.count("claude started") == 1 and "before the setup was finished" not in out


def test_control_c_inside_claude_does_not_lose_the_way_back(mac):
    """Before Claude takes over the keyboard, Control-C reaches everything in the window."""
    claude = mac / ".local/bin/claude"
    claude.write_text("#!/bin/sh\necho claude started\nkill -INT 0\nsleep 5\n")
    out = run(mac)
    assert "To come back to this later" in out
