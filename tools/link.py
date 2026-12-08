"""Deterministic first-mention linking for log pages."""

from __future__ import annotations

import re

from tools.entities import Matcher

# Spans that must never be rewritten: frontmatter, code, existing links and images,
# raw HTML, bare URLs, and whole heading lines.
PROTECTED = re.compile(
    r"\A---\n.*?\n---\n"
    r"|```.*?```"
    r"|`[^`\n]*`"
    r"|!?\[[^\]\n]*\]\([^)\n]*\)"
    r"|<[^>\n]+>"
    r"|https?://[^\s)]+"
    r"|^#{1,6}[ \t][^\n]*$",
    re.S | re.M,
)


def link_first_mentions(md: str, matcher: Matcher, self_path: str | None = None) -> str:
    """Link the first mention of each entity on the page, longest alias first."""
    linked: set[str] = set()
    out, pos = [], 0

    def link_segment(seg: str) -> str:
        parts, last = [], 0
        for m, e in matcher.find(seg):
            if e.id in linked or e.path == self_path:
                continue
            linked.add(e.id)
            parts += [seg[last : m.start()], f"[{m.group(0)}]({e.path})"]
            last = m.end()
        parts.append(seg[last:])
        return "".join(parts)

    for p in PROTECTED.finditer(md):
        out += [link_segment(md[pos : p.start()]), p.group(0)]
        pos = p.end()
    out.append(link_segment(md[pos:]))
    return "".join(out)
