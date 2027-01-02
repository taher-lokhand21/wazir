"""Voice notes become text on this Mac, before the agent sees them. The recording never leaves the computer.

Whisper mishears names, and a wrong name can mean a message to the wrong person. So it's told which names to expect
(the people you chat with most), and you're shown what it heard.
"""
from __future__ import annotations

import fcntl
import json
import logging
import os
import platform
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from .config import REPO, Config, load_config

PACKAGES = ("faster-whisper==1.2.1", "av==19.1.0")
TESTED = "2026-12-22"          # nothing these pull in is newer than the day we tested them
WORKER = Path(__file__).with_name("voice_worker.py")
BOHRA_WORDS = ("Moula, Aqa Moula, Syedna, namaz, qasar, wuzu, Fajr, Zohr, Asr, Maghrib, Isha, sehri, iftar, thaal, jaman, miqaat, "
               "sabaq, misaq, jamaat, masjid, arzi, raza, dua, Dawat, Sahifa, sanad, Ashara, Lailatul Qadr, ziyarat, mannat, ITS")
LONGEST_S = 240
DOWNLOAD_S = 6 * 3600          # a cut download starts over, so a slow connection gets the time to finish


class VoiceError(RuntimeError):
    pass


def names(cfg: Config, most: int = 30) -> str:
    """People and words worth recognising: recent one-to-one chats first, then the community's own vocabulary."""
    found: list[str] = []
    try:
        db = sqlite3.connect(f"file:{cfg.paths.messages_db}?mode=ro", uri=True, timeout=5)
        try:
            rows = db.execute("SELECT name FROM chats WHERE jid NOT LIKE '%@g.us' AND name IS NOT NULL "
                              "ORDER BY last_message_time DESC LIMIT 80").fetchall()
        finally:
            db.close()
        found = [n for (n,) in rows if n and any(ch.isalpha() for ch in n) and "@" not in n]
    except sqlite3.Error:
        pass
    seen = list(dict.fromkeys(" ".join(n.split())[:40] for n in found))[:most]
    return ", ".join([cfg.owner, *seen] + ([BOHRA_WORDS] if cfg.bohra else []))


def too_old() -> bool:
    """On Apple silicon the audio decoder is only built for macOS 14 and newer."""
    mac = platform.mac_ver()[0]
    return bool(mac) and platform.machine() == "arm64" and int(mac.split(".")[0]) < 14


class Listener:
    def __init__(self, cfg: Config, run=None):
        self.cfg = cfg
        self.proc: subprocess.Popen | None = None
        self._run = run or self._worker
        self._stopping = threading.Event()

    @property
    def folder(self) -> Path:
        return self.cfg.root / "voice"

    def ready(self) -> bool:
        return (self.folder / f"ready-{self.cfg.voice_model}").exists()

    # The download takes minutes, so it gets a process of its own and nobody waits for it. Whoever is downloading holds the
    # lock on this file, so there's only ever one: the rest wait for it, or leave it to get on with it.
    @property
    def lock(self) -> Path:
        return self.folder / "download.lock"

    def downloading(self) -> bool:
        try:
            with open(self.lock) as f:
                fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except FileNotFoundError:
            return False
        except BlockingIOError:
            return True
        return False

    def begin(self) -> None:
        """Start the download in the background, unless it's finished or already going."""
        if self.ready() or too_old() or self.downloading():
            return
        self.folder.mkdir(parents=True, exist_ok=True)
        self.lock.touch()
        self.cfg.paths.logs.mkdir(parents=True, exist_ok=True)
        with open(self.cfg.paths.logs / "voice.log", "a") as log:
            subprocess.Popen([sys.executable, "-m", "agent.voice"], cwd=REPO, env=os.environ | {"WAZIR_HOME": str(self.cfg.root)},
                             stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)

    def carry_on(self) -> None:
        """Start a download again if it was cut short. After ./kit install --no-voice there is none, until the first voice note."""
        if self.lock.exists():
            self.begin()

    def cancel(self) -> None:
        """Stop the background download. The agent has to be stopped first, since it may be the one downloading."""
        for _ in range(40):
            if not self.downloading():
                return
            try:
                os.kill(int(self.lock.read_text()), signal.SIGTERM)
            except (ValueError, ProcessLookupError):       # it's only just starting, or only just gone
                pass
            time.sleep(0.25)

    @contextmanager
    def _only_one(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        with open(self.lock, "a+") as f:
            while True:
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if self._stopping.wait(0.5):
                        raise VoiceError("it was stopped") from None
            f.truncate(0)
            f.write(str(os.getpid()))
            f.flush()
            yield

    def _worker(self, job: dict, timeout: float) -> dict:
        from .setup import find
        cmd = [find("uv"), "run", "--quiet", "--no-project", "--no-config", "--python", "3.12", "--exclude-newer", TESTED,
               *[x for p in PACKAGES for x in ("--with", p)], "python", "-I", str(WORKER)]
        env = {k: v for k, v in os.environ.items() if k in ("HOME", "PATH", "TMPDIR", "LANG", "USER")}
        env |= {"HF_HUB_DISABLE_TELEMETRY": "1", "HF_HUB_OFFLINE": "0" if job.get("fetch") else "1"}
        self.folder.mkdir(parents=True, exist_ok=True)
        # Its own folder and session: nothing the agent wrote is importable, and stop() ends the whole group.
        self.proc = subprocess.Popen(cmd, cwd=self.folder, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True, start_new_session=True)
        try:
            out, err = self.proc.communicate(json.dumps(job), timeout=timeout)
        except subprocess.TimeoutExpired:
            raise VoiceError("it took too long") from None
        finally:
            self._end()
        if self.proc.returncode != 0:
            raise VoiceError((err.strip().splitlines() or ["the transcriber stopped"])[-1][:200])
        return json.loads(out.strip().splitlines()[-1])

    def prepare(self) -> None:
        """Download the model once (about 1.6 GB), or wait for the download that's running. Then it works without a connection."""
        if self.ready():
            return
        if too_old():
            raise VoiceError("voice notes need macOS 14 or newer on this Mac")
        with self._only_one():
            if not self.ready():
                for left in self.folder.glob("models--*/blobs/*.incomplete"):      # from a download that was cut short
                    left.unlink(missing_ok=True)
                self._run({"model": self.cfg.voice_model, "folder": str(self.folder), "fetch": True}, DOWNLOAD_S)
                (self.folder / f"ready-{self.cfg.voice_model}").touch()

    def hear(self, audio: str) -> str:
        self.prepare()
        heard = self._run({"audio": audio, "model": self.cfg.voice_model, "folder": str(self.folder),
                           "names": names(self.cfg)}, LONGEST_S)
        text = " ".join(str(heard.get("text", "")).split())
        if not text:
            raise VoiceError("I couldn't make out any words")
        return text

    def stop(self) -> None:
        self._stopping.set()
        self._end()

    def _end(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass


def main() -> None:
    """The background download: what begin() starts."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    ears = Listener(load_config())

    def leave(*_):                                       # cancel()
        signal.signal(signal.SIGTERM, signal.SIG_IGN)    # asked twice, it still ends the download properly
        sys.exit(0)
    signal.signal(signal.SIGTERM, leave)
    logging.info("downloading what voice notes need")
    try:
        ears.prepare()
        logging.info("voice notes are ready")
    except (VoiceError, OSError) as e:
        logging.error("the download stopped: %s. The agent tries again within the hour, or with the next voice note", e)
        sys.exit(1)


if __name__ == "__main__":
    main()
