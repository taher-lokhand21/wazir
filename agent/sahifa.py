"""Deen questions, answered from the Sahifa in its own words.

Al-Ishraaq finds the passages that answer a question and returns them word for word, with page and link. They go straight
to the owner's chat. The AI is told only which chapters were sent, so it can't reword a ruling, shorten it or add one.
Access is the owner's own Al-Ishraaq sign-in: ./kit alishraaq connects it, and the key stays in the Keychain.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from .config import Config

SHOWN = 3
LONGEST = 1400
CLOSING = "_Al-Ishraaq's English text of the Sahifa, word for word. The link has the printed page. For your own situation, ask your Aamil Saheb._"
TOLD = ("The owner has already been sent this in their chat, so don't repeat, summarise, explain or add to any ruling. "
        "If it was all they asked for, reply with just SENT. ")
ASK_FIRST = ("Not connected to Al-Ishraaq yet. Tell the owner they can connect it on this Mac with ./kit alishraaq (they sign in with "
             "their ITS), or search the Sahifa themselves at {url}/sahifa. Don't answer the question from your own knowledge.")


class SahifaError(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):          # following one would hand the key to wherever it points
        return None


def request(url: str, body: dict, token: str = "", opener=urllib.request.build_opener(NoRedirect).open) -> dict:
    headers = {"Content-Type": "application/json", "User-Agent": "wazir"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    try:
        with opener(req, timeout=40) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise SahifaError({401: "Al-Ishraaq no longer accepts this Mac's key. Run ./kit alishraaq to connect again.",
                           429: "That's the most questions Al-Ishraaq takes for now. Try again later."}.get(
                               e.code, f"Al-Ishraaq answered with an error ({e.code}).")) from None
    except (OSError, ValueError):
        raise SahifaError("Al-Ishraaq can't be reached right now.") from None


def link(cfg: Config, path: str) -> str:
    """Only ever a page on Al-Ishraaq itself."""
    base = cfg.sahifa_url.rstrip("/")
    return base + path if path.startswith("/sahifa") and "//" not in path else f"{base}/sahifa"


def label(text) -> str:
    """A chapter title or page number: one short line, with nothing in it to press."""
    return re.sub(r"\S*(://|www\.)\S*", "", " ".join(str(text or "").split()))[:120].strip()


def message(cfg: Config, question: str, found: dict) -> tuple[str, str]:
    """(what the owner reads, what the AI is told)."""
    passages = [p for p in found.get("passages", []) if p.get("text")][:SHOWN]
    chapters = found.get("chapters", [])[:SHOWN]
    told = TOLD
    if not passages:
        near = "\n".join(f"• {label(c.get('title'))}: {link(cfg, str(c.get('path', '')))}" for c in chapters)
        return ("The Sahifa doesn't state this directly." + (f" Nearest chapters:\n{near}" if near else "")
                + "\n_Your Aamil Saheb can answer it._"), told + "It found no passage that answers the question."
    lead = {"answered": "*From the Sahifa*", "closest": "*Closest passages in the Sahifa* (not checked against your question)"}.get(
        found.get("outcome", ""), "*On the same subject in the Sahifa.* These don't answer it as asked")
    parts = []
    for p in passages:
        text = re.sub(r"https?://\S+", "", str(p["text"])).strip()                # the only link in a passage is the one below it
        if len(text) > LONGEST:                   # stop at a sentence and say so; never trail off inside a ruling
            cut = re.sub(r"\n\d+$", "", text[:LONGEST].rsplit(". ", 1)[0]).rstrip(".")      # nor on a bare "11."
            text = cut + ".\n_This passage continues. Read all of it at the link before acting on it._"
        elif p.get("more"):
            text += "\n_This section says more. Read all of it at the link._"
        parts.append(f"{text}\n_{label(p.get('chapter'))} · {label(p.get('pages'))}_\n{link(cfg, str(p.get('path', '')))}")
    return "\n\n".join([lead, *parts, CLOSING]), told + "Chapters sent: " + "; ".join(label(p.get("chapter")) for p in passages) + "."


def ask(cfg: Config, question: str, token: str, sender, post=request) -> str:
    question = " ".join(question.split())[:400]
    if len(question) < 2:
        return "Pass the question in the owner's own words."
    if not token:
        return ASK_FIRST.format(url=cfg.sahifa_url.rstrip("/"))
    try:
        found = post(f"{cfg.sahifa_url.rstrip('/')}/api/wazir/sahifa", {"q": question}, token)
    except SahifaError as e:
        return f"{e} Tell the owner that. Don't answer the question from your own knowledge."
    text, told = message(cfg, question, found)
    return told if sender.send(text) else "The WhatsApp bridge didn't take the passages. Tell the owner, and don't answer from your own knowledge."


def switched_on(cfg: Config, post=request) -> bool:
    """Whether Al-Ishraaq offers this yet. A made-up code is turned down by name when it does."""
    try:
        post(f"{cfg.sahifa_url.rstrip('/')}/api/wazir/key", {"code": "check", "verifier": "check"})
    except SahifaError as e:
        return "(400)" in str(e)
    return False


def connect(cfg: Config, open_page, wait_s: int = 300, post=request) -> str:
    """Sign in on Al-Ishraaq in the browser, press Allow, and collect the key on this Mac only."""
    state, verifier, got = secrets.token_urlsafe(24), secrets.token_urlsafe(48), {}

    class Back(http.server.BaseHTTPRequestHandler):
        timeout = 5                                # another program on this Mac can't hold the line open

        def log_message(self, *a):
            pass

        def do_GET(self):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
            ok = self.path.startswith("/back?") and secrets.compare_digest(q.get("state", ""), state) and q.get("code")
            if ok:
                got["code"] = q["code"]
            self.send_response(200 if ok else 400)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"<p style='font:20px -apple-system;margin:3em'>Connected. You can close this page.</p>" if ok else b"")

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Back)
    server.daemon_threads, server.block_on_close = True, False
    try:
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        open_page(f"{cfg.sahifa_url.rstrip('/')}/connect/wazir?" + urllib.parse.urlencode(
            {"port": server.server_port, "state": state, "challenge": challenge}))
        server.timeout = 1
        end = time.monotonic() + wait_s
        while not got and time.monotonic() < end:
            server.handle_request()
        if not got:
            raise SahifaError("Nobody pressed Allow within five minutes. Run ./kit alishraaq to try again.")
    finally:
        server.server_close()
    key = post(f"{cfg.sahifa_url.rstrip('/')}/api/wazir/key", {"code": got["code"], "verifier": verifier}).get("key", "")
    if not key.startswith("wzr_"):
        raise SahifaError("Al-Ishraaq didn't return a key. Run ./kit alishraaq to try again.")
    return key
