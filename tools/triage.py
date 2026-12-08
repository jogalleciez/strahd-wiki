"""Pre-sort review flags so Jacob only sees the judgment calls.

Run only when Jacob asks for it (`pipeline triage`). Every change is recorded in
the entity's `note` with a `triage:` prefix and listed in data/work/review.md,
so it can be checked and undone.

- An alias that is a spelling or a longer/shorter form of the name is accepted.
- Common English words and lowercase generic phrases are dropped as aliases
  (they would mislink and inflate appearances).
- Same-type near-duplicates that differ by a letter or two are merged into the
  spelling the log uses most.
- Everything else (different names joined together, unsure discoveries,
  unclear types) keeps `review: true`.
"""

from __future__ import annotations

import difflib
import re
from collections import Counter

from tools import entities as ent
from tools.common import Paths, read_json, write_text

TITLES = {"the", "of", "a", "an", "and", "in", "on", "baron", "baroness", "lord", "lady", "sir", "count",
          "king", "father", "madame", "mount", "mt", "mont", "st", "saint", "castle", "lake", "clan", "family",
          "col", "colonel", "commander", "von", "van", "s"}
COMMON_WORDS = {"kick", "knock", "golem", "tome", "watch", "wand", "gem", "gemstones", "medallion", "marionette",
                "meister", "baba", "fane", "the", "avatars", "wow", "shard"}
SAFE_REASONS = ("spelling variants proposed as aliases", "proposed aliases")
MERGE_RATIO = 0.9


def _fold(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", s.casefold().replace("’", "'").replace("'", "")).strip()


def _tokens(s: str) -> set[str]:
    return {t for t in _fold(s).split() if t not in TITLES and len(t) > 2}


def _close(a: str, b: str, ratio: float = 0.75) -> bool:
    return difflib.SequenceMatcher(None, _fold(a), _fold(b)).ratio() >= ratio


def initials(name: str) -> str:
    """First letters of each word, splitting CamelCase too: "Spring of the White Sun" -> "sotws"."""
    parts = re.findall(r"[A-Z][a-z']*|[a-z][a-z']*", name)
    return "".join(w[0] for w in parts).casefold()


def is_variant(alias: str, e: ent.Entity) -> bool:
    """Same thing spelled differently, or a longer or shorter form of the name."""
    if _fold(alias) == _fold(e.name) or _close(alias, e.name):
        return True
    if " " not in alias and len(alias) <= 6 and alias.casefold() == initials(e.name):
        return True  # CoG = Church of Gnome, PW = PitWick
    a, n = _tokens(alias), _tokens(e.name)
    if not a or not n:
        return False
    if a & n:
        return True
    return any(_close(x, y, 0.8) for x in a for y in n)


def is_generic(alias: str, e: ent.Entity) -> bool:
    """Common words, "the <lowercase noun>", and lowercase descriptions that aren't a form of the name."""
    if _fold(alias) in COMMON_WORDS:
        return True
    if not alias[:1].islower():
        return False
    if alias.startswith("the "):
        return alias[4:5].islower()  # "the study" is generic; "the Hold" is a nickname for Jacob
    return not (_close(alias, e.name) or is_variant(alias, e))


def triage(p: Paths) -> dict:
    entities = ent.load(p.entities)
    log_text = "\n".join((p.log / f"{s['id']}.md").read_text(encoding="utf-8") for s in read_json(p.sessions_json, []))
    counts = Counter()
    for e in entities:
        for n in e.names:
            counts[n] = len(re.findall(rf"(?<!\w){re.escape(n)}(?!\w)", log_text))
    stats = Counter()
    log: list[tuple[str, str]] = []

    # 1. merge near-duplicate names of the same type
    by_id = {e.id: e for e in entities}
    for a in list(entities):
        if a.id not in by_id or a.ignore:
            continue
        for b in list(entities):
            if b is a or b.id not in by_id or b.ignore or a.type != b.type:
                continue
            if f"similar name: {b.id}" not in a.note or not _close(a.name, b.name, MERGE_RATIO):
                continue
            keep, drop = (a, b) if counts[a.name] >= counts[b.name] else (b, a)
            if any(not _close(x, keep.name) for x in drop.aliases):
                continue  # the other entry has its own names (Baba Lysaga vs Baba Ysaga): Jacob decides
            for n in drop.names:
                if n != keep.name and n not in keep.aliases:
                    keep.aliases.append(n)
            keep.note = "; ".join(x for x in keep.note.split("; ") if x and x != f"similar name: {drop.id}")
            keep.note = "; ".join(filter(None, [keep.note, f"triage: merged {drop.id} ({drop.name})"]))
            if drop.first_seen and (not keep.first_seen):
                keep.first_seen = drop.first_seen
            del by_id[drop.id]
            entities = [x for x in entities if x.id != drop.id]
            stats["merged"] += 1
            log.append((keep.id, f"merged {drop.name} ({counts[drop.name]} mentions) into {keep.name} ({counts[keep.name]})"))

    # 2. drop generic aliases, accept spelling variants
    for e in entities:
        if not e.review or e.ignore:
            continue
        dropped = [a for a in e.aliases if is_generic(a, e)]
        if dropped:
            e.aliases = [a for a in e.aliases if a not in dropped]
            e.note = "; ".join(filter(None, [e.note, f"triage: dropped generic aliases {', '.join(dropped)}"]))
            stats["aliases dropped"] += len(dropped)
            log.append((e.id, f"dropped aliases {', '.join(dropped)}"))
        reasons = [r for r in e.note.split("; ") if r and not r.startswith("triage:")]
        open_reasons = [r for r in reasons if not r.startswith(SAFE_REASONS)]
        others = [a for a in e.aliases if not is_variant(a, e)]
        if not open_reasons and not others:
            e.review = False
            e.note = "; ".join(filter(None, [*(r for r in e.note.split("; ") if r.startswith("triage:")), "triage: accepted spelling variants"]))
            stats["cleared"] += 1
            log.append((e.id, "accepted"))
        elif others:
            tag = f"different names joined: {', '.join(others)}"
            if tag not in e.note:
                e.note = "; ".join(filter(None, [e.note, tag]))

    e_ids = {e.id for e in entities}
    for e in entities:  # "similar name" notes pointing at merged entities are stale
        e.note = "; ".join(x for x in e.note.split("; ") if not (x.startswith("similar name: ") and x[14:] not in e_ids))
    ent.save(p.entities, entities)
    write_text(p.work / "review.md", review_sheet(entities, log, counts))
    stats["still flagged"] = sum(1 for e in entities if e.review and not e.ignore)
    return dict(stats)


def review_sheet(entities: list[ent.Entity], log: list[tuple[str, str]], counts: Counter) -> str:
    left = [e for e in entities if e.review and not e.ignore]
    lines = [
        "# Entity review",
        "",
        f"{len(left)} entities still need a decision in `data/entities.yaml`. For each: fix `name`/`aliases`, "
        "merge into another entry (move its aliases, delete it), set `link: false` or `ignore: true`, "
        "then set `review: false`. Mentions = whole-word, case-sensitive matches in the log.",
        "",
        "| Entity | Type | Name (mentions) | Aliases (mentions) | Why |",
        "|---|---|---|---|---|",
    ]
    for e in sorted(left, key=lambda e: (e.type, e.name.casefold())):
        aliases = ", ".join(f"{a} ({counts.get(a, 0)})" for a in e.aliases)
        why = "; ".join(x for x in e.note.split("; ") if not x.startswith("triage:"))
        lines.append(f"| `{e.id}` | {e.type} | {e.name} ({counts.get(e.name, 0)}) | {aliases} | {why} |")
    lines += ["", "## What triage did", "", "| Entity | Change |", "|---|---|"]
    lines += [f"| `{i}` | {c} |" for i, c in log]
    return "\n".join(lines) + "\n"
