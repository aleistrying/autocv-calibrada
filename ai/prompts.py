"""Load versioned prompt files: prompts/<name>.v<N>.md with a YAML header (docs/CONTRACTS.md §7).

File layout:
    ---
    name: cv_extract
    version: 1
    ...
    ---
    # System
    ...system text...
    # User
    ...user template with {{placeholders}}...
"""

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from backend.app.config import REPO_ROOT, get_settings

PROMPT_DIR = REPO_ROOT / "prompts"
_FILE = re.compile(r"^(?P<name>[a-z_]+)\.v(?P<version>\d+)\.md$")


@dataclass(frozen=True)
class Prompt:
    name: str
    version: str
    header: dict = field(hash=False)
    system: str
    user_template: str

    def render(self, **values: str) -> str:
        """Fill `{{key}}` placeholders in the user template. Missing keys raise, extra keys are ignored."""
        return self.fill(self.user_template, values)

    def render_system(self, **values: str) -> str:
        """The system text may also contain placeholders (agent_system lists the tools there)."""
        return self.fill(self.system, values)

    def fill(self, template: str, values: dict) -> str:
        out = template
        for key in re.findall(r"\{\{(\w+)\}\}", template):
            if key not in values:
                raise KeyError(f"prompt {self.name}.v{self.version} needs '{key}'")
            out = out.replace("{{" + key + "}}", str(values[key]))
        return out


def available(name: str) -> list[int]:
    """Versions on disk for a prompt family, sorted ascending."""
    versions = []
    for p in PROMPT_DIR.glob(f"{name}.v*.md"):
        m = _FILE.match(p.name)
        if m and m["name"] == name:
            versions.append(int(m["version"]))
    return sorted(versions)


def _pins() -> dict[str, str]:
    pins = {}
    for part in get_settings().PROMPT_PINS.split(","):
        if "=" in part:
            k, v = part.split("=", 1)
            pins[k.strip()] = v.strip().lstrip("v")
    return pins


def load(name: str, version: str | int | None = None) -> Prompt:
    """Latest version unless `version` is given or pinned in PROMPT_PINS."""
    if version is None:
        version = _pins().get(name)
    if version is None:
        versions = available(name)
        if not versions:
            raise FileNotFoundError(f"no prompt file prompts/{name}.v*.md")
        version = versions[-1]
    return _parse(PROMPT_DIR / f"{name}.v{int(str(version).lstrip('v'))}.md")


@lru_cache
def _parse(path: Path) -> Prompt:
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if not m:
        raise ValueError(f"{path.name}: missing YAML header")
    header = yaml.safe_load(m[1]) or {}
    body = m[2]
    parts = re.split(r"^# (System|User)\s*$", body, flags=re.M)
    sections = {parts[i]: parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}
    if "System" not in sections or "User" not in sections:
        raise ValueError(f"{path.name}: needs '# System' and '# User' sections")
    return Prompt(name=str(header["name"]), version=str(header["version"]), header=header,
                  system=sections["System"], user_template=sections["User"])
