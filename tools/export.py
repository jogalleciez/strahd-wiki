"""Download the log as a zipped HTML export from its link-share URL."""

from __future__ import annotations

import datetime as dt
import io
import zipfile
from pathlib import Path

import os

import httpx

# The log's Google Doc ID is not committed: the repo is public and the doc is link-shared.
# Set STRAHD_DOC_ID (CI) or put the ID in raw/doc-id.txt (local, gitignored).
EXPORT_URL = "https://docs.google.com/document/d/{doc_id}/export?format=zip"


def doc_id(raw_dir: Path) -> str:
    value = os.environ.get("STRAHD_DOC_ID", "").strip()
    f = raw_dir / "doc-id.txt"
    if not value and f.exists():
        value = f.read_text(encoding="utf-8").strip()
    if not value:
        raise DocUnreachable("no doc ID: set STRAHD_DOC_ID or write it to raw/doc-id.txt")
    return value


class DocUnreachable(RuntimeError):
    """The export didn't return a zip, usually because link sharing was turned off."""


def download(raw_dir: Path, url: str | None = None) -> Path:
    url = url or EXPORT_URL.format(doc_id=doc_id(raw_dir))
    resp = httpx.get(url, follow_redirects=True, timeout=180)
    if resp.status_code != 200 or not resp.content.startswith(b"PK"):
        raise DocUnreachable(f"export returned HTTP {resp.status_code} ({resp.headers.get('content-type')}), not a zip")
    out = raw_dir / dt.date.today().isoformat()
    out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(resp.content)) as z:
        for name in z.namelist():
            target = (out / name).resolve()
            if not target.is_relative_to(out.resolve()):
                raise DocUnreachable(f"unsafe path in export zip: {name}")
        z.extractall(out)
    return out


def latest(raw_dir: Path) -> Path | None:
    dirs = sorted(d for d in raw_dir.glob("*") if d.is_dir() and list(d.glob("*.html")))
    return dirs[-1] if dirs else None
