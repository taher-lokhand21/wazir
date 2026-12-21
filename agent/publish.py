"""Put a folder of web files online with a free Cloudflare account.

Runs outside the agent's sandbox, after you say yes, with a key the agent never
sees. The files are read once, before you're asked, so what you approve is what
goes up. It only ever replaces sites it published itself.
"""
from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import os
import re
import secrets
import stat
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

API = "https://api.cloudflare.com/client/v4"
NAME = re.compile(r"[a-z0-9](?:[a-z0-9-]{1,48}[a-z0-9])")
MAX_FILE, MAX_FILES, MAX_TOTAL = 25 * 1024 * 1024, 500, 60 * 1024 * 1024
HEADERS = "/*\n  X-Robots-Tag: noindex\n"          # keep it out of search engines


class PublishError(Exception):
    pass


@dataclass(frozen=True)
class File:
    path: str           # "/index.html"
    data: bytes

    @property
    def digest(self) -> str:
        ext = self.path.rsplit("/", 1)[-1].rpartition(".")[2] if "." in self.path.rsplit("/", 1)[-1] else ""
        return hashlib.sha256(base64.b64encode(self.data) + ext.encode()).hexdigest()[:32]

    @property
    def kind(self) -> str:
        kind = mimetypes.guess_type(self.path)[0] or "application/octet-stream"
        return kind + "; charset=utf-8" if kind.startswith("text/") else kind


def real_path(fd: int) -> Path:
    """Where an already opened file really is, whatever name was used to open it."""
    if sys.platform == "darwin":
        import fcntl
        return Path(os.fsdecode(fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(1024)).rstrip(b"\0")))
    return Path(os.readlink(f"/proc/self/fd/{fd}"))


def check_name(name: str) -> None:
    """Names are shown when you're asked. A line break in one could fake part of the question."""
    if not name.isprintable() or len(name) > 100:
        raise PublishError("A file or folder there has a very long or unprintable name. Rename it first.")


def folder_location(folder: Path, **how) -> Path:
    fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | how.get("flags", 0))
    try:
        return real_path(fd)
    finally:
        os.close(fd)


def snapshot(folder: Path, workspace: Path) -> list[File]:
    """Read the site into memory. The folder must really be inside the workspace once opened, links are skipped, and
    each file's true location is checked, so a page can't smuggle out a file from elsewhere on the Mac."""
    files: list[File] = []
    total = 0
    try:
        base, home = folder_location(folder, flags=os.O_NOFOLLOW), folder_location(workspace, flags=os.O_NOFOLLOW)
    except OSError:
        raise PublishError("I couldn't open that folder.") from None
    if base == home or not base.is_relative_to(home):
        raise PublishError("Put the site in its own folder inside your work folder first.")
    check_name(base.name)
    for root, dirs, names in os.walk(folder, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for d in dirs:
            check_name(d)
        for name in sorted(names):
            if name.startswith("."):
                continue
            check_name(name)
            path = Path(root) / name
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
            except OSError:
                continue
            with os.fdopen(fd, "rb") as f:
                info = os.fstat(f.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_nlink > 1:
                    continue
                if not real_path(f.fileno()).is_relative_to(base):
                    continue                      # a folder was swapped for a link while we were reading
                if info.st_size > MAX_FILE:
                    raise PublishError(f"{name} is over 25 MB, Cloudflare's limit for one file.")
                data = f.read()
            total += len(data)
            files.append(File("/" + path.relative_to(folder).as_posix(), data))
            if len(files) > MAX_FILES or total > MAX_TOTAL:
                raise PublishError("That's more than 500 files or 60 MB. Publish a smaller folder.")
    if not any(f.path == "/index.html" for f in files):
        raise PublishError("There's no index.html in that folder, so there would be nothing to open.")
    return files


def multipart(parts: list[tuple[str, str, bytes]]) -> tuple[bytes, str]:
    edge = "kit" + secrets.token_hex(16)
    out = b"".join(b"--%s\r\nContent-Disposition: form-data; name=\"%s\"%s\r\nContent-Type: %s\r\n\r\n%s\r\n" % (
        edge.encode(), name.encode(), b"" if name == "metadata" else b"; filename=\"%s\"" % name.encode(), kind.encode(), data)
        for name, kind, data in parts)
    return out + f"--{edge}--\r\n".encode(), f"multipart/form-data; boundary={edge}"


def http(method: str, url: str, token: str, body: bytes | None = None, kind: str = "application/json") -> dict:
    req = urllib.request.Request(url, data=body, method=method, headers={
        "Authorization": f"Bearer {token}", "User-Agent": "whatsapp-agent-kit", **({"Content-Type": kind} if body is not None else {})})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            errors = json.loads(e.read())["errors"]
            message = "; ".join(str(x.get("message")) for x in errors) or str(e.code)
        except (ValueError, KeyError, TypeError):
            message = str(e.code)
        raise PublishError(f"Cloudflare said no ({e.code}): {message}") from None
    except OSError as e:
        raise PublishError(f"Couldn't reach Cloudflare: {e}") from None


class Cloudflare:
    def __init__(self, token: str, account: str = "", call: Callable = http):
        self.token = token
        self.account = account
        self.call = call

    def _api(self, method: str, path: str, payload: dict | None = None) -> dict:
        body = None if payload is None else json.dumps(payload).encode()
        return self.call(method, f"{API}{path}", self.token, body)

    def accounts(self) -> list[dict]:
        return [{"id": a["id"], "name": a["name"]} for a in self._api("GET", "/accounts")["result"]]

    @property
    def _workers(self) -> str:
        return f"/accounts/{self.account}/workers"

    def subdomain(self) -> str:
        try:
            name = (self._api("GET", f"{self._workers}/subdomain").get("result") or {}).get("subdomain")
        except PublishError as e:
            if "(404)" not in str(e):
                raise
            name = None
        if not name:
            raise PublishError("This Cloudflare account has no web address yet. Open Workers & Pages at dash.cloudflare.com once, then try again.")
        return name

    def exists(self, name: str) -> bool:
        return any(s["id"] == name for s in self._api("GET", f"{self._workers}/scripts")["result"])

    def publish(self, name: str, files: list[File]) -> str:
        home = self.subdomain()
        manifest = {f.path: {"hash": f.digest, "size": len(f.data)} for f in files}
        session = self._api("POST", f"{self._workers}/scripts/{name}/assets-upload-session", {"manifest": manifest})["result"]
        done, by_hash = session["jwt"], {f.digest: f for f in files}
        for bucket in session.get("buckets") or []:
            body, kind = multipart([(h, by_hash[h].kind, base64.b64encode(by_hash[h].data)) for h in bucket])
            reply = self.call("POST", f"{API}{self._workers}/assets/upload?base64=true", session["jwt"], body, kind)
            done = (reply.get("result") or {}).get("jwt") or done
        metadata = {"compatibility_date": "2026-12-01", "assets": {"jwt": done, "config": {
            "html_handling": "auto-trailing-slash", "not_found_handling": "none", "_headers": HEADERS}}}
        body, kind = multipart([("metadata", "application/json", json.dumps(metadata).encode())])
        self.call("PUT", f"{API}{self._workers}/scripts/{name}", self.token, body, kind)
        self._api("POST", f"{self._workers}/scripts/{name}/subdomain", {"enabled": True, "previews_enabled": False})
        return f"https://{name}.{home}.workers.dev"

    def remove(self, name: str) -> None:
        self._api("DELETE", f"{self._workers}/scripts/{name}")
