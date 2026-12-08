"""Site checks. Any error means a non-zero exit, which blocks the PR."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from urllib.parse import unquote

from tools import entities as ent
from tools.common import TYPE_FOLDERS, Paths, alias_slug, split_frontmatter, write_text

MAX_BYTES = 25 * 1024 * 1024
LINK = re.compile(r"!?\[[^\]\n]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
CODE = re.compile(r"```.*?```|`[^`\n]*`", re.S)
# [[Page]] or [[Page|text]], but not an escaped bracket before a link: \[[Izek](/npcs/izek)
WIKILINK = re.compile(r"(?<!\\)\[\[[^\[\]\n]+\]\]")
KEY_PATTERNS = {
    "Anthropic key": r"sk-ant-[A-Za-z0-9_-]{20,}",
    "GitHub token": r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}",
    "Google API key": r"\bAIza[0-9A-Za-z_-]{35}\b",
    "AWS key": r"\bAKIA[0-9A-Z]{16}\b",
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
}
SCAN_DIRS = ("content", "data", "tools", "tests", "notes")
TEXT_SUFFIXES = {".md", ".yaml", ".yml", ".json", ".py", ".txt", ".toml", ".ts", ".tsx", ".html", ".csv"}
ENTITY_FOLDERS = set(TYPE_FOLDERS.values())


def _git_files(root: Path, *args: str) -> list[str] | None:
    try:
        out = subprocess.run(["git", "-C", str(root), "ls-files", *args], capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return [ln for ln in out.stdout.splitlines() if ln]


def run(p: Paths, sessions_only: bool = False) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    pages = sorted(p.content.rglob("*.md")) if p.content.exists() else []
    pages = [f for f in pages if ".obsidian" not in f.parts]

    slugs: dict[str, Path] = {}
    alias_owner: dict[str, str] = {}
    metas: dict[Path, tuple[dict, str]] = {}
    for f in pages:
        rel = f.relative_to(p.content).with_suffix("").as_posix()
        slug = rel[: -len("/index")] if rel.endswith("/index") else ("" if rel == "index" else rel)
        key = slug.lower()
        if key in slugs:
            errors.append(f"duplicate slug: {f.relative_to(p.root)} and {slugs[key].relative_to(p.root)}")
        slugs[key] = f
        meta, body = split_frontmatter(f.read_text(encoding="utf-8"))
        metas[f] = (meta, body)

    for f, (meta, _) in metas.items():
        rel = f.relative_to(p.content).as_posix()
        for a in meta.get("aliases") or []:
            s = alias_slug(str(a))
            if s in slugs:
                errors.append(f"alias {a!r} on {rel} collides with page /{s}")
            elif s in alias_owner and alias_owner[s] != rel:
                errors.append(f"alias {a!r} on {rel} also on {alias_owner[s]}")
            alias_owner[s] = rel

    for f, (meta, body) in metas.items():
        rel = f.relative_to(p.content).as_posix()
        folder = rel.split("/")[0]
        required = ["title"] if rel == "index.md" or folder == "meta" else ["title", "description", "tags"]
        if folder in ENTITY_FOLDERS:
            required.append("aliases")
        for k in required:
            if k not in meta:
                errors.append(f"{rel}: missing frontmatter key {k!r}")
        if WIKILINK.search(CODE.sub("", body)):
            errors.append(f"{rel}: contains a [[wikilink]]")
        if folder in ENTITY_FOLDERS:
            m = re.search(r"^## Appearances[ \t]*\n(.*?)(?=^## |\Z)", body, re.S | re.M)
            if not m or not re.search(r"^- ", m[1], re.M):
                errors.append(f"{rel}: entity page with no appearances")
            if "_Summary pending._" in body:
                warnings.append(f"{rel}: summary pending")
        for target in LINK.findall(CODE.sub("", body)):
            if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I) or target.startswith("#"):
                continue
            if not target.startswith("/"):
                errors.append(f"{rel}: relative link {target!r} (use an absolute /path)")
                continue
            path = unquote(target.split("#")[0].split("?")[0]).strip("/")
            if (path.lower() in slugs or (p.content / path).exists() or path.lower() in alias_owner
                    or path.startswith("tags/") or (p.content / path).is_dir()):
                continue
            errors.append(f"{rel}: broken link {target}")

    if p.content.exists():
        for f in p.content.rglob("*"):
            if f.is_file() and f.stat().st_size > MAX_BYTES:
                errors.append(f"{f.relative_to(p.root)}: larger than 25 MiB")

    for e in ([] if sessions_only else ent.load(p.entities)):
        if e.ignore:
            continue
        if e.review:
            warnings.append(f"entities.yaml: {e.id} awaits review ({e.note})")
        elif not (p.content / e.page_file).exists():
            errors.append(f"entities.yaml: {e.id} has no page at content/{e.page_file}")

    tracked = _git_files(p.root)
    if tracked is not None:
        for t in tracked:
            if t.startswith("raw/") or t.endswith(".zip"):
                errors.append(f"git tracks an export file: {t}")
    candidates = _git_files(p.root, "--cached", "--others", "--exclude-standard", *SCAN_DIRS)
    files = [p.root / c for c in candidates] if candidates is not None else [
        f for d in SCAN_DIRS if (p.root / d).exists() for f in (p.root / d).rglob("*")]
    for f in files:
        if not f.is_file() or f.suffix.lower() not in TEXT_SUFFIXES:
            continue
        text = f.read_text(encoding="utf-8", errors="ignore")
        for label, pat in KEY_PATTERNS.items():
            if re.search(pat, text):
                errors.append(f"{f.relative_to(p.root).as_posix()}: looks like it contains a {label}")
    return errors, warnings


def report(errors: list[str], warnings: list[str]) -> str:
    lines = ["# Validation report", "", f"**{'FAILED' if errors else 'PASSED'}**: {len(errors)} errors, {len(warnings)} warnings.", ""]
    if errors:
        lines += ["## Errors", ""] + [f"- {e}" for e in errors] + [""]
    if warnings:
        lines += ["## Warnings", ""] + [f"- {w}" for w in warnings[:200]]
        if len(warnings) > 200:
            lines.append(f"- … and {len(warnings) - 200} more")
        lines.append("")
    return "\n".join(lines)


def main(p: Paths, sessions_only: bool = False) -> int:
    errors, warnings = run(p, sessions_only)
    text = report(errors, warnings)
    write_text(p.work / "validation.md", text)
    print(text)
    return 1 if errors else 0
