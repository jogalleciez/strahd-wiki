"""Entity discovery: batch the log for Claude, then merge Claude's candidates into entities.yaml.

Claude reads data/work/discover/batch-NN.md (following tools/prompts/discover.md)
and writes data/work/discover/candidates-NN.json. `merge` folds those into the
index. Proposed merges, spelling variants, conflicting types and near-duplicate
names get `review: true` with a note saying why.
"""

from __future__ import annotations

import difflib
import json
from collections import Counter
from pathlib import Path

from tools import entities as ent
from tools.common import Paths, read_json, write_json, write_text

BATCH_SIZE = 10
PROMPT = Path(__file__).parent / "prompts" / "discover.md"


def write_batches(p: Paths, session_ids: list[str] | None = None, size: int = BATCH_SIZE) -> list[Path]:
    sessions = read_json(p.sessions_json, [])  # lore pages too: the PC backstories live there
    if session_ids is not None:
        sessions = [s for s in sessions if s["slug"] in session_ids]
    known = sorted(e.name for e in ent.load(p.entities) if not e.ignore)
    out_dir = p.work / "discover"
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("batch-*.md"):
        old.unlink()
    files = []
    for i in range(0, len(sessions), size):
        chunk = sessions[i : i + size]
        parts = [
            f"# Discovery batch {i // size + 1:02d}",
            "",
            "Follow tools/prompts/discover.md. "
            f"Write your answer to candidates-{i // size + 1:02d}.json next to this file.",
            "",
            "Already in the index (reuse these exact names): " + (", ".join(known) or "none yet"),
            "",
        ]
        for s in chunk:
            body = (p.log / f"{s['id']}.md").read_text(encoding="utf-8")
            parts += [f"<<<SESSION {s['slug']} | {s['title']}>>>", body.strip(), f"<<<END {s['slug']}>>>", ""]
        f = out_dir / f"batch-{i // size + 1:02d}.md"
        write_text(f, "\n".join(parts))
        files.append(f)
    return files


def _norm(s: str) -> str:
    return " ".join(s.casefold().split())


def merge(p: Paths) -> dict:
    """Merge every unmerged candidates-*.json into entities.yaml. Returns counts."""
    cand_dir = p.work / "discover"
    done_file = cand_dir / "merged.json"
    done = set(read_json(done_file, []))
    files = sorted(f for f in cand_dir.glob("candidates-*.json") if f.name not in done)
    sessions = read_json(p.sessions_json, [])
    order = {s["slug"]: i for i, s in enumerate(sessions)}

    groups: dict[str, dict] = {}
    for f in files:
        for c in json.loads(f.read_text(encoding="utf-8")):
            key = _norm(c["name"])
            g = groups.setdefault(key, {"name": c["name"].strip(), "types": Counter(), "variants": set(),
                                        "sessions": set(), "uncertain": False})
            g["types"][c.get("type", "npc")] += 1
            g["variants"] |= {v.strip() for v in c.get("variants", []) if v.strip()}
            g["sessions"] |= set(c.get("sessions", []))
            g["uncertain"] |= bool(c.get("uncertain"))

    entities = ent.load(p.entities)
    index = {_norm(n): e for e in entities for n in e.names}
    taken = {e.id for e in entities}
    stats = Counter()

    for g in groups.values():
        names = {g["name"], *g["variants"]}
        first = min(g["sessions"], key=lambda s: order.get(s, 10**6), default="")
        matched = {id(index[_norm(n)]): index[_norm(n)] for n in names if _norm(n) in index}
        if not matched:
            etype = g["types"].most_common(1)[0][0]
            reasons = []
            if g["variants"] - {g["name"]}:
                reasons.append("spelling variants proposed as aliases")
            if len(g["types"]) > 1:
                reasons.append(f"type unclear: {', '.join(sorted(g['types']))}")
            if g["uncertain"]:
                reasons.append("discovery was unsure about this one")
            e = ent.Entity(id=ent.new_id(g["name"], taken), type=etype, name=g["name"],
                           aliases=sorted(names - {g["name"]}, key=str.casefold), first_seen=first,
                           review=bool(reasons), note="; ".join(reasons))
            entities.append(e)
            taken.add(e.id)
            for n in e.names:
                index[_norm(n)] = e
            stats["new"] += 1
        elif len(matched) == 1:
            e = next(iter(matched.values()))
            known = {_norm(n) for n in e.names}
            extra = sorted((n for n in names if _norm(n) not in known), key=str.casefold)
            if extra:
                e.aliases += extra
                e.review = True
                e.note = "; ".join(filter(None, [e.note, f"proposed aliases: {', '.join(extra)}"]))
                for n in extra:
                    index[_norm(n)] = e
                stats["aliases"] += 1
            if first and (not e.first_seen or order.get(first, 10**6) < order.get(e.first_seen, 10**6)):
                e.first_seen = first
        else:
            ids = sorted(e.id for e in matched.values())
            for e in matched.values():
                e.review = True
                e.note = "; ".join(filter(None, [e.note, f"may be the same as {', '.join(i for i in ids if i != e.id)}"]))
            stats["conflicts"] += 1

    live = [e for e in entities if not e.ignore]
    for i, a in enumerate(live):
        for b in live[i + 1 :]:
            if a.type == b.type and difflib.SequenceMatcher(None, _norm(a.name), _norm(b.name)).ratio() >= 0.85:
                for x, y in ((a, b), (b, a)):
                    tag = f"similar name: {y.id}"
                    if tag not in x.note:
                        x.review = True
                        x.note = "; ".join(filter(None, [x.note, tag]))
                stats["similar"] += 1

    ent.save(p.entities, entities)
    write_json(done_file, sorted(done | {f.name for f in files}))
    stats["files"] = len(files)
    return dict(stats)


def review_table(entities: list[ent.Entity]) -> str:
    rows = [e for e in entities if e.review and not e.ignore]
    if not rows:
        return "No entities await review.\n"
    lines = ["| id | type | name | aliases | why |", "|---|---|---|---|---|"]
    lines += [f"| {e.id} | {e.type} | {e.name} | {', '.join(e.aliases)} | {e.note} |" for e in rows]
    return "\n".join(lines) + "\n"
