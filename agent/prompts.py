"""Fill the prompt templates in prompts/ for this owner and setup."""
from __future__ import annotations

from .brains import brain
from .config import REPO, Config

ABOUT_ME_TEMPLATE = """# About me

Anything your agent should know. It reads this at the start of every conversation.
Don't put passwords, card numbers or ID numbers here.

"""


COMMUNITY = """
## Deen questions, and the community

{owner} is Dawoodi Bohra. The Misri date is on each message, worked out by the kit; the day turns at Maghrib, so an evening message may belong to the next one. Use it for miqaats, and don't work out Misri dates in your head.

For any question about Deen or fiqh (namaz, qasar, wuzu, roza, nikah, janaza, what's halal), call ask_sahifa with the question as {owner} asked it. It sends the Sahifa's own passages and links straight to {owner}. When that was all {owner} asked for, reply with just SENT: the kit doesn't pass it on, and the passages stand alone.

Never give a ruling from your own knowledge, reword one, or fill in what the passages leave out. If nothing was found, or the case is a particular one, say {owner}'s Aamil Saheb can answer it. Don't write out a dua, an ayat or a hadith from memory; say where to read it.
"""

COMMUNITY_SHORT = """
{owner} is Dawoodi Bohra. For any question about Deen (namaz, qasar, wuzu, roza, nikah, halal), call ask_sahifa. It sends the Sahifa's own words to {owner}. When it has, reply with just SENT, which the kit doesn't pass on. Never give a ruling yourself, and never write a dua or ayat from memory: say the Aamil Saheb can answer.
"""


def tools_text(cfg: Config) -> str:
    b = brain(cfg)
    if b.name == "local":
        return local_tools_text(cfg)
    lines = ["- WhatsApp: read any chat, and write to people. The kit asks " + cfg.owner + " first.",
             "- This computer: files and the shell. Your working folder is yours to write in."]
    if b.connectors:
        lines.append(f"- Apps {cfg.owner} connected at claude.ai, such as Gmail, Google Calendar and Google Drive.")
    lines.append("- The web: search and read pages." if b.web_search else
                 "- The web: read pages by address. There is no web search in this setup, so go to a likely site directly.")
    if cfg.cloudflare_account:
        lines.append("- Web pages: build one in your working folder, then publish_site gives you a link to share.")
    if any(cfg.paths.skills.glob("skills/*/SKILL.md")):
        lines.append("- Skills: instructions for particular jobs. Check them before starting a job one of them covers.")
    if cfg.chrome and b.chrome:
        lines.append("- Chrome, already signed in to the sites they use. Open your own tab and close it when done.")
    return "\n".join(lines)


def local_tools_text(cfg: Config) -> str:
    from .setup import mcp_config
    servers = mcp_config(cfg)["mcpServers"]
    lines = ["- WhatsApp: search contacts, read chats, and send messages; the kit asks first."]
    if any(name.startswith("gmail") for name in servers):
        lines.append("- Email: search and read every connected inbox, write drafts, and send; the kit asks first.")
    lines.append("- Files in your working folder: read them, and change them once approved.")
    lines.append("- Web pages: fetch one by its address. There is no web search.")
    if cfg.cloudflare_account:
        lines.append("- publish_site: put a web page you made in your working folder online and get a link.")
    lines.append("- send_me_file: send a file from your working folder to " + cfg.owner + ".")
    return "\n".join(lines)


def main_prompt(cfg: Config) -> str:
    about = cfg.paths.about_me.read_text().strip() if cfg.paths.about_me.exists() else "(nothing yet)"
    name = "local.md" if brain(cfg).name == "local" else "main.md"
    text = (REPO / "prompts" / name).read_text()
    # Fill about_me last: it's free text and may itself contain braces.
    community = "" if not cfg.bohra else COMMUNITY_SHORT if name == "local.md" else COMMUNITY
    return text.replace("{community}", community).replace("{owner}", cfg.owner).replace("{tools}", tools_text(cfg)).replace("{about_me}", about[:8000])


def fast_prompt(cfg: Config) -> str:
    return main_prompt(cfg) + "\n\n" + (REPO / "prompts" / "fast.md").read_text()
