"""Split a cleaned log into session and lore pages.

A session starts at a heading that carries a date (`7.13.23`, `November 6, 2022`)
or a session number (`Session 56`, `Episode 41`). Headings with "to do" are not
sessions. The unmarked opening of the log is cut by hand-picked lines listed in
`data/split-overrides.yaml`, so no session dates or numbers are invented.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from bs4 import Tag
from ruamel.yaml import YAML

from tools.convert import HEADING_TAGS, ImageStore, demote_heading, normalize_text, to_markdown

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
LONG_DATE = re.compile(rf"^(?:Curse of Strahd\s+)?({MONTHS})\s+(\d{{1,2}}),\s*(\d{{4}})\s*$", re.I)
SHORT_DATE = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{2})(?!\d)(.*)$")
NUMBER = re.compile(r"\b(session|episode)\s*(\d+)\b", re.I)
SEPARATORS = " \t-–—.:,"


@dataclass
class Boundary:
    date: dt.date | None
    number: int | None
    subtitle: str
    heading: str


@dataclass
class Page:
    id: str  # path under content/ without extension, e.g. sessions/2023-07-13
    title: str = ""
    kind: str = "session"  # session | lore
    date: dt.date | None = None
    number: int | None = None
    heading: str = ""  # the log's own heading line, kept for reference
    blocks: list[Tag] = field(default_factory=list)
    markdown: str = ""

    @property
    def slug(self) -> str:
        return self.id.split("/")[-1]

    @property
    def words(self) -> int:
        return len(self.markdown.split())

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.markdown.encode("utf-8")).hexdigest()


def parse_boundary(text: str) -> Boundary | None:
    text = normalize_text(text)
    if "to do" in text.lower():
        return None
    if m := LONG_DATE.match(text):
        date = dt.datetime.strptime(f"{m[1]} {m[2]} {m[3]}", "%B %d %Y").date()
        return Boundary(date, None, "", text)
    rest, date = None, None
    if m := SHORT_DATE.match(text):
        month, day, year = int(m[1]), int(m[2]), 2000 + int(m[3])
        try:
            date = dt.date(year, month, day)
        except ValueError:
            return None
        rest = m[4]
    elif NUMBER.match(text):
        rest = text
    if rest is None:
        return None
    number = None
    if n := NUMBER.search(rest):
        number = int(n[2])
        rest = rest[: n.start()] + " " + rest[n.end() :]
    subtitle = re.sub(r"\s+", " ", rest).strip(SEPARATORS)
    return Boundary(date, number, subtitle, text)


def session_title(b: Boundary) -> str:
    if b.number is not None:
        head = f"Session {b.number}"
    elif b.date:
        head = f"{b.date:%B} {b.date.day}, {b.date.year}"
    else:
        head = "Session"
    return f"{head}: {b.subtitle}" if b.subtitle else head


def load_overrides(path: Path) -> list[dict]:
    if not path.exists():
        return []
    data = YAML(typ="safe").load(path.read_text(encoding="utf-8")) or {}
    return list(data.get("early") or [])


def load_redactions(path: Path) -> list[dict]:
    """Passages to drop, plus a `strip_links` host rule turned into an entry that applies to every page."""
    if not path.exists():
        return []
    data = YAML(typ="safe").load(path.read_text(encoding="utf-8")) or {}
    out = list(data.get("redactions") or [])
    if data.get("strip_links"):
        out.append({"page": "*", "strip_links": list(data["strip_links"])})
    return out


def strip_links(md: str, hosts: list[str]) -> tuple[str, int]:
    """Unlink URLs on the given hosts: `[label](url)` keeps its label, a bare `<url>` becomes a note."""
    host = "|".join(re.escape(h) for h in hosts)
    md, n1 = re.subn(rf"\[([^\]\n]*)\]\(https?://(?:[\w-]+\.)*(?:{host})/[^)\s]*\)", r"\1", md)
    md, n2 = re.subn(rf"<https?://(?:[\w-]+\.)*(?:{host})/[^>\s]*>", "*(link not published)*", md)
    md, n3 = re.subn(rf"https?://(?:[\w-]+\.)*(?:{host})/[^\s)>\]]*", "*(link not published)*", md)
    return md, n1 + n2 + n3


def split_blocks(blocks: list[Tag], overrides: list[dict]) -> list[Page]:
    """Assign every block to a page. Returns pages in document order."""
    pages: dict[str, Page] = {}
    current: Page | None = None
    pending = list(overrides)

    def open_page(page_id: str, title: str | None) -> Page:
        page = pages.get(page_id)
        if page is None:
            kind = "lore" if page_id.startswith("lore/") else "session"
            page = pages[page_id] = Page(id=page_id, kind=kind, title=title or "")
        elif title and not page.title:
            page.title = title
        return page

    for block in blocks:
        text = normalize_text(block.get_text())
        hit = next((o for o in pending if text.startswith(o["start"])), None)
        if hit:
            pending.remove(hit)
            current = open_page(hit["page"], hit.get("title"))
        if block.name in HEADING_TAGS and (b := parse_boundary(text)):
            base = f"sessions/{b.date.isoformat()}" if b.date else f"sessions/session-{b.number:02d}"
            if current is not None and current.id == base and not current.heading:
                page = current  # an override opened this session just before its heading
            else:
                page_id, n = base, 2
                while page_id in pages:
                    page_id, n = f"{base}-{n}", n + 1
                page = open_page(page_id, None)
            page.date, page.number, page.heading = b.date, b.number, b.heading
            page.title = page.title or session_title(b)
            current = page
            continue  # the heading becomes the page title
        if current is None:
            current = open_page("lore/introduction", "Introduction")
        current.blocks.append(block)
    for page in pages.values():
        if not page.title:
            page.title = page.slug.replace("-", " ").capitalize()
    return list(pages.values())


def apply_redactions(page: Page, redactions: list[dict]) -> list[str]:
    """Drop (or replace with `with`) exact passages listed for this page. Returns any not found."""
    missing = []
    for r in redactions:
        if r.get("strip_links"):
            page.markdown, _ = strip_links(page.markdown, r["strip_links"])
            continue
        if r.get("page") != page.id:
            continue
        if r["text"] in page.markdown:
            page.markdown = page.markdown.replace(r["text"], str(r.get("with", "")))
            page.markdown = re.sub(r"\n{3,}", "\n\n", page.markdown).strip() + "\n"
        else:
            missing.append(r["text"][:60])
    return missing


def render_pages(pages: list[Page], images: ImageStore | None, redactions: list[dict]) -> list[str]:
    """Convert each page's blocks to markdown. Returns warnings."""
    warnings = []
    for page in pages:
        html_parts = []
        for block in page.blocks:
            demote_heading(block)
            for img in block.find_all("img"):
                if images is None:
                    continue
                try:
                    img["src"] = images.add(img["src"], page.id)
                except FileNotFoundError:
                    warnings.append(f"{page.id}: missing image {img['src']}")
            html_parts.append(str(block))
        page.markdown = to_markdown("\n".join(html_parts)) if html_parts else ""
        for m in apply_redactions(page, redactions):
            warnings.append(f"{page.id}: redaction not found: {m!r}")
    return warnings


def report(pages: list[Page]) -> str:
    """Markdown split report for review before anything else runs."""
    sessions = [p for p in pages if p.kind == "session"]
    lines = [
        "# Split report",
        "",
        f"{len(sessions)} session pages, {len(pages) - len(sessions)} lore pages, "
        f"{sum(p.words for p in pages):,} words.",
        "",
        "| # | Page | Title | Log heading | Words | Flags |",
        "|---|---|---|---|---|---|",
    ]
    last_date = None
    for i, p in enumerate(pages, 1):
        flags = []
        if p.kind == "session" and p.words < 150:
            flags.append("short")
        if p.words > 8000:
            flags.append("long")
        if p.date and last_date and p.date < last_date:
            flags.append("date out of order")
        if p.kind == "session" and not p.date:
            flags.append("no date")
        for line in p.markdown.splitlines():
            if parse_boundary(line.lstrip("#* ").rstrip("*")):
                flags.append(f"possible boundary in body: {line[:40]!r}")
                break
        if p.date:
            last_date = p.date
        lines.append(f"| {i} | `{p.id}` | {p.title} | {p.heading} | {p.words:,} | {', '.join(flags)} |")
    return "\n".join(lines) + "\n"
