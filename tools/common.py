"""Paths, frontmatter and slug helpers shared by the pipeline."""

from __future__ import annotations

import datetime as dt
import json
import re
import unicodedata
from pathlib import Path

from ruamel.yaml import YAML

ROOT = Path(__file__).resolve().parent.parent


class Paths:
    """Every file location the pipeline uses, relative to one repo root (tests use a temp root)."""

    def __init__(self, root: Path = ROOT):
        self.root = root
        self.content = root / "content"
        self.data = root / "data"
        self.raw = root / "raw"
        self.work = self.data / "work"
        self.log = self.data / "log"
        self.summaries = self.data / "summaries"
        self.entities = self.data / "entities.yaml"
        self.sessions_json = self.data / "sessions.json"
        self.overrides = self.data / "split-overrides.yaml"
        self.redactions = self.data / "redactions.yaml"


TYPE_FOLDERS = {"pc": "pcs", "npc": "npcs", "location": "locations", "faction": "factions", "item": "items"}

_PLAIN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._()/'’-]*$")
_YAMLISH = re.compile(r"^(true|false|yes|no|on|off|null|~|[-+]?[0-9][0-9._:eE+-]*)$", re.I)


def kebab(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = re.sub(r"['’]", "", s.lower())
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def alias_slug(alias: str) -> str:
    """Approximates Quartz's slug for a root-level alias redirect, for collision checks."""
    s = alias.strip().lower().replace("&", "-and-")
    s = re.sub(r"[?#%\"]", "", s)
    return re.sub(r"\s+", "-", s)


def _scalar(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, dt.date)):
        return str(v)
    s = str(v)
    if _PLAIN.match(s) and not _YAMLISH.match(s) and not s.endswith(" "):
        return s
    return json.dumps(s, ensure_ascii=False)


def dump_frontmatter(meta: dict) -> str:
    lines = ["---"]
    for k, v in meta.items():
        if v is None:
            continue
        if isinstance(v, (list, tuple)):
            lines.append(f"{k}: [{', '.join(_scalar(x) for x in v)}]")
        else:
            lines.append(f"{k}: {_scalar(v)}")
    lines.append("---")
    return "\n".join(lines) + "\n"


def split_frontmatter(text: str) -> tuple[dict, str]:
    """Return (meta, body). Missing or malformed frontmatter gives ({}, text)."""
    if not text.startswith("---"):
        return {}, text
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n?", text, re.S)
    if not m:
        return {}, text
    meta = YAML(typ="safe").load(m[1]) or {}
    return (meta if isinstance(meta, dict) else {}), text[m.end():]


def read_json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def write_text(path: Path, text: str) -> bool:
    """Write only when content changes. Returns True if the file changed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    path.write_text(text, encoding="utf-8", newline="\n")
    return True
