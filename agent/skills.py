"""Add skills (folders of instructions, sometimes with scripts) to the agent.

A skill's header can ask Claude Code to run programs outside the sandbox or to
skip questions. So the kit never copies a header. It writes a new one with just
the name and description, and keeps the instructions below it.
"""
from __future__ import annotations

import json
import re
import shutil
import tarfile
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .config import Config

NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,49}")
GITHUB = re.compile(r"https://github\.com/([\w.-]+)/([\w.-]+?)(?:\.git)?(?:/tree/([\w.-]+)(?:/(.+?))?)?/?")
MAX_BYTES = 30 * 1024 * 1024


class SkillError(Exception):
    pass


@dataclass(frozen=True)
class Skill:
    name: str
    description: str


def folder(cfg: Config) -> Path:
    return cfg.root / "kit-skills" / "skills"


def header(text: str) -> tuple[dict, str]:
    """(fields, body). Reads only name, description and when_to_use, on one line or wrapped over several."""
    m = re.match(r"\ufeff?---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)(.*)", text, re.DOTALL)
    if not m:
        raise SkillError("its SKILL.md has no header with a name and description")
    fields: dict[str, list[str]] = {}
    current = None
    for line in m.group(1).splitlines():
        top = re.match(r"([A-Za-z_-]+)\s*:\s*(.*)", line)
        if top:
            current = top.group(1).lower()
            fields[current] = [] if re.fullmatch(r"[|>][+-]?\d?", top.group(2).strip()) else [top.group(2)]
        elif current and (not line.strip() or line[0] in " \t"):
            fields[current].append(line)
    out = {}
    for key in ("name", "description", "when_to_use"):
        value = " ".join(" ".join(fields.get(key, [])).split())
        if len(value) > 1 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        if value:
            out[key] = value
    return out, m.group(2)


def clean(text: str, name: str) -> tuple[str, str]:
    fields, body = header(text)
    about = " ".join(fields[k] for k in ("description", "when_to_use") if k in fields)[:1500]
    if not about:
        raise SkillError("its SKILL.md doesn't say what it's for")
    # JSON strings are valid YAML, so nothing in the text can add another field.
    return f"---\nname: {json.dumps(name)}\ndescription: {json.dumps(about)}\n---\n{body}", about


def find(source: Path) -> dict[str, Path]:
    """Skill name -> folder, for one skill or a collection."""
    found = {}
    for path in sorted(source.rglob("SKILL.md")):
        name = re.sub(r"[^a-z0-9]+", "-", path.parent.name.lower()).strip("-")
        if NAME.fullmatch(name) and not any(p in path.parents for p in found.values()):
            found[name] = path.parent
    return found


def download(url: str, into: Path) -> Path:
    m = GITHUB.fullmatch(url)
    if not m:
        raise SkillError("use a folder on this Mac or a https://github.com/... address")
    owner, repo, branch, path = m.groups()
    archive = into / "repo.tar.gz"
    with urllib.request.urlopen(f"https://codeload.github.com/{owner}/{repo}/tar.gz/{branch or 'HEAD'}", timeout=120) as r, \
            open(archive, "wb") as f:
        shutil.copyfileobj(r, f)
    with tarfile.open(archive) as t:
        t.extractall(into / "repo", filter="data")
    root = next((into / "repo").iterdir())
    target = (root / (path or "")).resolve()
    if not target.is_relative_to(root.resolve()) or not target.is_dir():
        raise SkillError(f"there's no folder {path} in that repo")
    return target


def install(cfg: Config, source: Path, name: str) -> Skill:
    text = (source / "SKILL.md").read_text(errors="replace")
    skill_md, about = clean(text, name)
    folder(cfg).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cfg.root) as tmp:
        new = Path(tmp) / name
        size = 0
        for path in source.rglob("*"):
            rel = path.relative_to(source)
            if path.is_symlink() or not path.is_file() or any(part.startswith(".") for part in rel.parts):
                continue
            size += path.stat().st_size
            if size > MAX_BYTES:
                raise SkillError("it's over 30 MB")
            if rel.name.lower() == "skill.md":
                continue                          # only the one we write; a nested header could carry its own requests
            (new / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, new / rel)
            if path.stat().st_mode & 0o100:
                (new / rel).chmod(0o755)
        new.mkdir(exist_ok=True)
        (new / "SKILL.md").write_text(skill_md)
        target = folder(cfg) / name
        shutil.rmtree(target, ignore_errors=True)
        new.replace(target)
    return Skill(name, about)


def add(cfg: Config, source: str, names: list[str]) -> list[Skill]:
    with tempfile.TemporaryDirectory(prefix="whatsapp-agent-") as tmp:
        root = download(source, Path(tmp)) if source.startswith("https://") else Path(source).expanduser().resolve()
        found = find(root)
        if not found:
            raise SkillError("no skill found there (a skill is a folder with a SKILL.md in it)")
        if not names and len(found) > 1:
            raise SkillError("pick from: " + ", ".join(found))
        missing = [n for n in names if n not in found]
        if missing:
            raise SkillError(f"no skill called {', '.join(missing)}. There's: {', '.join(found)}")
        return [install(cfg, found[n], n) for n in (names or found)]


def installed(cfg: Config) -> list[Skill]:
    out = []
    for path in sorted(folder(cfg).glob("*/SKILL.md")):
        fields, _ = header(path.read_text(errors="replace"))
        out.append(Skill(path.parent.name, json.loads(f'"{fields.get("description", "")}"')))
    return out


def remove(cfg: Config, name: str) -> bool:
    target = folder(cfg) / name
    if not NAME.fullmatch(name) or not target.is_dir():
        return False
    shutil.rmtree(target)
    return True
