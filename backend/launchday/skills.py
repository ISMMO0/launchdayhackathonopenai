"""Versioned Markdown skills. Each runtime stage loads its own file; a missing file fails the run."""
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

SKILL_DIR = Path(__file__).with_name("skills")
AGENTS = ("qualifier", "scout", "researcher", "analyst", "strategist", "planner", "watcher", "upgrader")
# Agents that may call the hosted web search tool. Everything else reasons over saved facts only.
SEARCH_AGENTS = frozenset({"scout", "researcher", "watcher", "upgrader"})


class SkillMissing(Exception):
    pass


@dataclass(frozen=True)
class Skill:
    name: str
    version: str
    sha256: str
    text: str            # common policy + this agent's instructions, as sent to the model

    @property
    def may_search(self) -> bool:
        return self.name in SEARCH_AGENTS

    def meta(self) -> dict:
        return {"skill": self.name, "skill_version": self.version, "skill_sha256": self.sha256}


def _read(name: str, directory: Path) -> tuple[str, str]:
    path = directory / f"{name}.md"
    if not path.is_file():
        raise SkillMissing(f"Missing skill file: {path.name}. The {name} stage cannot run without it.")
    text = path.read_text(encoding="utf-8")
    match = re.match(r"---\n(.*?)\n---\n", text, re.S)
    version = re.search(r"^version:\s*(\S+)\s*$", match.group(1), re.M) if match else None
    if not version or len(text[match.end():].strip()) < 200:
        raise SkillMissing(f"Skill file {path.name} needs a `version:` front matter and substantive instructions.")
    return version.group(1), text[match.end():].strip()


def load_skill(name: str, directory: Path | None = None) -> Skill:
    directory = directory or SKILL_DIR
    if name not in AGENTS:
        raise SkillMissing(f"Unknown agent skill: {name}")
    common_version, common = _read("_common", directory)
    version, body = _read(name, directory)
    text = f"{common}\n\n{body}"
    return Skill(name=name, version=f"{version}+common.{common_version}",
                 sha256=hashlib.sha256(text.encode()).hexdigest(), text=text)
