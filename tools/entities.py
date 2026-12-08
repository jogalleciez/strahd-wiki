"""The canonical entity and alias index, data/entities.yaml.

Each entry: id, type, name, aliases, path, link, first_seen, review, and
optionally note (why review is set) and ignore (true = noise; kept so a rerun
of discovery doesn't add it back).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq

from tools.common import TYPE_FOLDERS, kebab

HEADER = """\
# Canonical entities for the wiki. The pipeline reads this; Jacob decides it.
# - review: true blocks the pipeline until Jacob merges, renames or confirms the entry.
# - link: false stops automatic linking (for names that are also common words).
# - ignore: true marks noise. Keep the entry so discovery doesn't add it back.
"""


@dataclass
class Entity:
    id: str
    type: str
    name: str
    aliases: list[str] = field(default_factory=list)
    path: str = ""
    link: bool = True
    first_seen: str = ""
    review: bool = False
    note: str = ""
    ignore: bool = False

    def __post_init__(self):
        if not self.path:
            self.path = f"/{TYPE_FOLDERS.get(self.type, self.type + 's')}/{self.id}"

    @property
    def names(self) -> list[str]:
        return [self.name, *self.aliases]

    @property
    def page_file(self) -> str:
        return self.path.lstrip("/") + ".md"

    @property
    def active(self) -> bool:
        return not self.ignore and not self.review


def _yaml() -> YAML:
    y = YAML()
    y.indent(mapping=2, sequence=4, offset=2)
    y.width = 120
    return y


def load(path: Path) -> list[Entity]:
    if not path.exists():
        return []
    data = _yaml().load(path.read_text(encoding="utf-8")) or []
    out = []
    for d in data:
        out.append(Entity(
            id=str(d["id"]), type=str(d["type"]), name=str(d["name"]),
            aliases=[str(a) for a in (d.get("aliases") or [])], path=str(d.get("path") or ""),
            link=bool(d.get("link", True)), first_seen=str(d.get("first_seen") or ""),
            review=bool(d.get("review", False)), note=str(d.get("note") or ""), ignore=bool(d.get("ignore", False)),
        ))
    return out


def _fill(m: CommentedMap, e: Entity) -> None:
    aliases = CommentedSeq(e.aliases)
    aliases.fa.set_flow_style()
    values = {"id": e.id, "type": e.type, "name": e.name, "aliases": aliases, "path": e.path,
              "link": e.link, "first_seen": e.first_seen, "review": e.review,
              "note": e.note or None, "ignore": True if e.ignore else None}
    for k, v in values.items():
        if v is None:
            m.pop(k, None)
        elif k == "aliases" and list(m.get(k) or []) == e.aliases:
            continue  # keep the existing node and its comments
        else:
            m[k] = v


def save(path: Path, entities: list[Entity]) -> None:
    """Write entities, editing existing entries in place so hand-written comments survive."""
    y = _yaml()
    seq = y.load(path.read_text(encoding="utf-8")) if path.exists() else None
    if not isinstance(seq, CommentedSeq):
        seq = CommentedSeq()
    wanted = {e.id: e for e in entities}
    for i in reversed(range(len(seq))):
        if str(seq[i].get("id")) not in wanted:
            del seq[i]
    have = {str(m["id"]): m for m in seq}
    for e in sorted(entities, key=lambda e: (e.type, e.id)):
        if e.id in have:
            _fill(have[e.id], e)
        else:
            m = CommentedMap()
            _fill(m, e)
            seq.append(m)
    needs_header = not seq.ca.comment  # a loaded file keeps its own header comments
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        if needs_header:
            f.write(HEADER)
        y.dump(seq, f)


def new_id(name: str, taken: set[str]) -> str:
    base = kebab(name) or "entity"
    out, n = base, 2
    while out in taken:
        out, n = f"{base}-{n}", n + 1
    return out


class Matcher:
    """Finds whole-word, case-sensitive mentions of entity names and aliases, longest first."""

    def __init__(self, entities: list[Entity]):
        self.by_name: dict[str, Entity] = {}
        for e in entities:
            for n in e.names:
                self.by_name.setdefault(n, e)
        names = sorted(self.by_name, key=len, reverse=True)
        body = "|".join(re.escape(n) for n in names) or r"(?!x)x"
        self.regex = re.compile(rf"(?<![\w])(?:{body})(?![\w])")

    def find(self, text: str):
        for m in self.regex.finditer(text):
            yield m, self.by_name[m.group(0)]
