"""Fill the prompt templates in prompts/ for this owner and setup."""
from __future__ import annotations

from .brains import brain
from .config import REPO, Config

ABOUT_ME_TEMPLATE = """# About me

Anything your agent should know. It reads this at the start of every conversation.
Don't put passwords, card numbers or ID numbers here.

"""


def tools_text(cfg: Config) -> str:
    b = brain(cfg)
    lines = ["- WhatsApp: read any chat, and write to people once approved.",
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


def main_prompt(cfg: Config) -> str:
    about = cfg.paths.about_me.read_text().strip() if cfg.paths.about_me.exists() else "(nothing yet)"
    text = (REPO / "prompts" / "main.md").read_text()
    # Fill about_me last: it's free text and may itself contain braces.
    return text.replace("{owner}", cfg.owner).replace("{tools}", tools_text(cfg)).replace("{about_me}", about[:8000])


def fast_prompt(cfg: Config) -> str:
    return main_prompt(cfg) + "\n\n" + (REPO / "prompts" / "fast.md").read_text()
