"""Clean Google Docs HTML exports and turn fragments into GitHub-flavored markdown.

Google's export carries bold, italic and strikethrough only as CSS classes, so
those are turned into real tags before every style, class and span is dropped.
"""

from __future__ import annotations

import hashlib
import io
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pypandoc
from bs4 import BeautifulSoup, NavigableString, Tag
from PIL import Image

KEEP_ATTRS = {"a": {"href"}, "img": {"src", "alt"}}
BLOCK_TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "table", "hr", "div", "blockquote", "pre"}
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
MAX_IMAGE_PX = 1600


def style_flags(css: str) -> dict[str, set[str]]:
    """Map each `.cN` class in a Google export stylesheet to bold/italic/strike flags."""
    flags: dict[str, set[str]] = {}
    for name, body in re.findall(r"\.(c\d+)\{([^}]*)\}", css):
        f = set()
        if re.search(r"font-weight:\s*(700|bold)", body):
            f.add("bold")
        if re.search(r"font-style:\s*italic", body):
            f.add("italic")
        if "line-through" in body:
            f.add("strike")
        if f:
            flags.setdefault(name, set()).update(f)
    return flags


def unwrap_google_redirect(href: str) -> str:
    u = urlparse(href)
    if u.netloc.endswith("google.com") and u.path == "/url":
        q = parse_qs(u.query).get("q")
        if q:
            return q[0]
    return href


def normalize_text(s: str) -> str:
    """Whitespace-normalized text: nbsp to space, runs collapsed, ends trimmed."""
    return re.sub(r"\s+", " ", s.replace("\xa0", " ")).strip()


def clean_html(html: str) -> Tag:
    """Return the export's <body> with formatting made explicit and Google cruft removed."""
    soup = BeautifulSoup(html, "html.parser")
    css = "\n".join(s.get_text() for s in soup.find_all("style"))
    flags = style_flags(css)
    body = soup.body or soup

    for el in list(body.find_all(True)):
        f: set[str] = set()
        for c in el.get("class") or []:
            f |= flags.get(c, set())
        if el.name in HEADING_TAGS:
            f.discard("bold")  # headings are bold already
        for flag, tag in (("strike", "del"), ("italic", "em"), ("bold", "strong")):
            if flag in f and el.get_text(strip=True):
                wrapper = soup.new_tag(tag)
                for child in list(el.contents):
                    wrapper.append(child.extract())
                el.append(wrapper)

    for a in body.find_all("a"):
        if a.get("href"):
            a["href"] = unwrap_google_redirect(a["href"])
        else:
            a.decompose()
    for span in body.find_all("span"):
        span.unwrap()
    for el in body.find_all(True):
        keep = KEEP_ATTRS.get(el.name, set())
        el.attrs = {k: v for k, v in el.attrs.items() if k in keep}
    for text in body.find_all(string=True):
        if "\xa0" in text:
            text.replace_with(NavigableString(text.replace("\xa0", " ")))
    for p in body.find_all("p"):
        if not p.get_text(strip=True) and not p.find("img"):
            p.decompose()
    return body


def blocks(body: Tag) -> list[Tag]:
    """Top-level block elements of a cleaned body, in document order."""
    out = []
    for child in body.children:
        if isinstance(child, Tag):
            if child.name in BLOCK_TAGS:
                out.append(child)
        elif child.strip():
            p = BeautifulSoup("", "html.parser").new_tag("p")
            p.string = str(child)
            out.append(p)
    return out


def demote_heading(block: Tag) -> Tag:
    """Keep real subheadings as h2. Misused headings (house-rule lines, long sentences) become paragraphs."""
    if block.name not in HEADING_TAGS:
        return block
    text = normalize_text(block.get_text())
    block.name = "p" if (text.startswith("-") or len(text) > 80) else "h2"
    return block


def to_markdown(fragment_html: str) -> str:
    md = pypandoc.convert_text(fragment_html, "gfm", format="html", extra_args=["--wrap=none"])
    md = re.sub(r"\n{3,}", "\n\n", md.replace("\r\n", "\n")).strip()
    return md + "\n"


@dataclass
class ImageStore:
    """Writes WebP copies of export images, one file per distinct image content."""

    src_dir: Path
    content_dir: Path
    seen: dict[str, str] = field(default_factory=dict)  # sha256 of source -> site path

    def add(self, src: str, page_id: str) -> str:
        data = (self.src_dir / src).read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest in self.seen:
            return self.seen[digest]
        img = Image.open(io.BytesIO(data))
        img.load()
        if img.mode not in ("RGB", "RGBA"):
            img = img.convert("RGBA" if "transparency" in img.info else "RGB")
        img.thumbnail((MAX_IMAGE_PX, MAX_IMAGE_PX))
        slug = page_id.split("/")[-1]
        site_path = f"/assets/sessions/{slug}/{digest[:12]}.webp"
        out = self.content_dir / site_path.lstrip("/")
        out.parent.mkdir(parents=True, exist_ok=True)
        buf = io.BytesIO()
        img.save(buf, "WEBP", quality=82, method=6)
        if not out.exists() or out.read_bytes() != buf.getvalue():
            out.write_bytes(buf.getvalue())
        self.seen[digest] = site_path
        return site_path
