"""Mention packs for Claude, and rendering of session, lore and entity pages.

Ownership:
- Session pages are rebuilt from data/log on every run (pipeline only).
- Lore pages are written once, then belong to Jacob.
- Entity pages are created from a template once. After that the pipeline only
  rewrites the `## Appearances` section and the `aliases` frontmatter key.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

from tools import entities as ent
from tools.common import Paths, dump_frontmatter, read_json, split_frontmatter, write_text
from tools.link import link_first_mentions

APPEARANCES = "## Appearances"


@dataclass
class Mentions:
    sessions: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))  # entity id -> slugs in order
    paragraphs: dict[str, list[tuple[str, str]]] = field(default_factory=lambda: defaultdict(list))


def load_sessions(p: Paths) -> list[dict]:
    return [s for s in read_json(p.sessions_json, []) if s["kind"] == "session"]


def load_records(p: Paths) -> list[dict]:
    """Every log page in document order: sessions and lore."""
    return read_json(p.sessions_json, [])


def session_body(p: Paths, s: dict) -> str:
    return (p.log / f"{s['id']}.md").read_text(encoding="utf-8")


def find_mentions(p: Paths, entities: list[ent.Entity]) -> Mentions:
    matcher = ent.Matcher([e for e in entities if not e.ignore])
    out = Mentions()
    for s in load_records(p):
        for para in re.split(r"\n\s*\n", session_body(p, s)):
            hit = {e.id for _, e in matcher.find(para)}
            for eid in hit:
                if s["slug"] not in out.sessions[eid]:
                    out.sessions[eid].append(s["slug"])
                out.paragraphs[eid].append((s["slug"], para.strip()))
    return out


def write_context(p: Paths, entities: list[ent.Entity]) -> list[str]:
    """Write a mention pack per active entity that has no summary yet. Returns their ids."""
    sessions = {s["slug"]: s for s in load_records(p)}
    mentions = find_mentions(p, entities)
    todo = []
    for e in entities:
        if not e.active or (p.summaries / f"{e.id}.md").exists():
            continue
        lines = [f"# {e.name} ({e.type})", "", f"Also written as: {', '.join(e.aliases) or 'none'}", "",
                 "Follow tools/prompts/summaries.md. Write the summary to "
                 f"data/summaries/{e.id}.md.", ""]
        current = None
        for slug, para in mentions.paragraphs.get(e.id, []):
            if slug != current:
                s = sessions[slug]
                lines += [f"## {s['title']}: link as [{s['title']}](/{s['id']})", ""]
                current = slug
            lines += [para, ""]
        write_text(p.work / "entities" / f"{e.id}.md", "\n".join(lines))
        todo.append(e.id)
    return todo


def missing_session_recaps(p: Paths) -> list[str]:
    return [s["slug"] for s in load_sessions(p) if not (p.summaries / "sessions" / f"{s['slug']}.md").exists()]


def _first_sentence(text: str, limit: int = 180) -> str:
    plain = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text).strip()
    plain = re.sub(r"\s+", " ", plain)
    m = re.match(r"(.+?[.!?])(\s|$)", plain)
    s = m[1] if m else plain
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def appearances_block(slugs: list[str], sessions: dict[str, dict]) -> str:
    items = [f"- [{sessions[s]['title']}](/{sessions[s]['id']})" for s in slugs]
    return APPEARANCES + "\n\n" + ("\n".join(items) if items else "None yet.") + "\n"


def replace_appearances(body: str, block: str) -> str:
    """Swap the `## Appearances` section (to the next `## ` heading or the end) for `block`."""
    m = re.search(r"^## Appearances[ \t]*$", body, re.M)
    if not m:
        return body.rstrip() + "\n\n" + block
    nxt = re.search(r"^## ", body[m.end():], re.M)
    end = m.end() + nxt.start() if nxt else len(body)
    tail = body[end:]
    return body[: m.start()] + block + ("\n" + tail if tail else "")


def render(p: Paths, sessions_only: bool = False) -> dict:
    """Render all pages. Returns counts and any proposed summary changes.

    sessions_only: render session and lore pages without entity links or entity pages,
    for publishing the log before the entity review is done.
    """
    entities = [] if sessions_only else ent.load(p.entities)
    active = [e for e in entities if e.active]
    linkable = ent.Matcher([e for e in active if e.link])
    all_sessions = read_json(p.sessions_json, [])
    sessions = {s["slug"]: s for s in all_sessions}
    order = [s for s in all_sessions if s["kind"] == "session"]
    stats = defaultdict(int)
    summary_changes = []

    for i, s in enumerate(order):
        recap_file = p.summaries / "sessions" / f"{s['slug']}.md"
        recap = recap_file.read_text(encoding="utf-8").strip() if recap_file.exists() else ""
        meta = {"title": s["title"],
                "description": _first_sentence(recap) if recap else f"Campaign log: {s['title']}",
                "tags": ["session"], "date": s.get("date"), "session": s.get("number"),
                "log_heading": s.get("heading") or None}
        parts = [dump_frontmatter(meta)]
        if recap:
            parts.append("> [!summary] AI summary\n" + "\n".join("> " + ln if ln else ">" for ln in recap.splitlines()) + "\n")
        parts.append(link_first_mentions(session_body(p, s), linkable, f"/sessions/{s['slug']}"))
        nav = []
        if i > 0:
            nav.append(f"Previous: [{order[i-1]['title']}](/sessions/{order[i-1]['slug']})")
        if i + 1 < len(order):
            nav.append(f"Next: [{order[i+1]['title']}](/sessions/{order[i+1]['slug']})")
        if nav:
            parts.append("---\n\n" + " · ".join(nav) + "\n")
        if write_text(p.content / "sessions" / f"{s['slug']}.md", "\n".join(parts)):
            stats["sessions written"] += 1

    for s in all_sessions:
        if s["kind"] != "lore":
            continue
        page = p.content / f"{s['id']}.md"
        if page.exists():
            continue
        meta = {"title": s["title"], "description": f"From the campaign log: {s['title'].lower()}.", "tags": ["lore"]}
        body = link_first_mentions((p.log / f"{s['id']}.md").read_text(encoding="utf-8"), linkable, f"/{s['id']}")
        write_text(page, dump_frontmatter(meta) + "\n" + body)
        stats["lore created"] += 1

    mentions = find_mentions(p, active)
    for e in active:
        page = p.content / e.page_file
        block = appearances_block(mentions.sessions.get(e.id, []), sessions)
        summary_file = p.summaries / f"{e.id}.md"
        summary = summary_file.read_text(encoding="utf-8").strip() if summary_file.exists() else ""
        if not page.exists():
            meta = {"title": e.name,
                    "description": _first_sentence(summary) if summary else f"{e.type.upper() if e.type in ('pc', 'npc') else e.type.capitalize()} in the campaign",
                    "tags": [e.type], "aliases": e.aliases}
            body = (summary or "_Summary pending._") + "\n\n## Details\n\n" + block
            write_text(page, dump_frontmatter(meta) + "\n" + body)
            stats["entities created"] += 1
            continue
        text = page.read_text(encoding="utf-8")
        meta, body = split_frontmatter(text)
        new_body = replace_appearances(body, block)
        new_text = text
        if new_body != body:
            new_text = text[: len(text) - len(body)] + new_body
        if list(meta.get("aliases") or []) != e.aliases:
            fm_end = len(text) - len(body)
            fm = text[:fm_end]
            line = dump_frontmatter({"aliases": e.aliases}).splitlines()[1]
            if re.search(r"^aliases:.*$", fm, re.M):
                fm = re.sub(r"^aliases:.*$", line, fm, count=1, flags=re.M)
            else:
                fm = re.sub(r"\n---\s*\n?$", f"\n{line}\n---\n", fm, count=1)
            new_text = fm + new_body
        if write_text(page, new_text):
            stats["entities updated"] += 1
        lead = body.split("\n## ", 1)[0].strip()
        if summary and lead != summary:
            summary_changes.append((e, lead, summary))

    if summary_changes:
        lines = ["# Proposed summary changes", "", "Not applied. Copy into the page by hand if you agree.", ""]
        for e, old, new in summary_changes:
            lines += [f"## {e.name} (`{e.page_file}`)", "", "Current:", "", old, "", "Proposed:", "", new, ""]
        write_text(p.work / "summary-changes.md", "\n".join(lines))
    stats["summary changes proposed"] = len(summary_changes)
    return dict(stats)
