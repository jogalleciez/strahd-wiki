"""One CLI for the import pipeline: `uv run python -m tools.pipeline <command>`.

`import` runs every deterministic stage that is ready and stops where a person
or Claude has to act (discovery, alias review, summaries), saying what's next.
Rerun it after each of those steps. `update` is the same, but downloads a fresh
export first and only batches new or changed sessions for discovery.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from tools import discover, entities as ent, export, generate, validate
from tools.common import Paths, read_json, write_json, write_text
from tools.convert import ImageStore, blocks, clean_html
from tools.split import load_overrides, load_redactions, render_pages, report, split_blocks


def cmd_export(p: Paths) -> Path:
    out = export.download(p.raw)
    print(f"Exported to {out.relative_to(p.root)}")
    return out


def cmd_split(p: Paths, raw: Path | None = None) -> dict:
    raw = raw or export.latest(p.raw)
    if raw is None:
        sys.exit("No export under raw/. Run `export` first, or unzip File > Download > Web page into raw/<date>/.")
    html = next(raw.glob("*.html"))
    body = clean_html(html.read_text(encoding="utf-8"))
    pages = split_blocks(blocks(body), load_overrides(p.overrides))
    warnings = render_pages(pages, ImageStore(raw, p.content), load_redactions(p.redactions))
    before = {s["id"]: s["sha256"] for s in read_json(p.sessions_json, [])}
    records = []
    for page in pages:
        write_text(p.log / f"{page.id}.md", page.markdown)
        records.append({"id": page.id, "slug": page.slug, "kind": page.kind, "title": page.title,
                        "date": page.date.isoformat() if page.date else None, "number": page.number,
                        "heading": page.heading, "words": page.words, "sha256": page.sha256})
    write_json(p.sessions_json, records)
    changes = {
        "new": [r["slug"] for r in records if r["id"] not in before],
        "changed": [r["slug"] for r in records if r["id"] in before and before[r["id"]] != r["sha256"]],
        "missing": sorted(set(before) - {r["id"] for r in records}),
    }
    text = report(pages)
    if warnings:
        text += "\n## Warnings\n\n" + "\n".join(f"- {w}" for w in warnings) + "\n"
    if before:
        text += "\n## Changes since last split\n\n" + "\n".join(
            f"- {k}: {', '.join(v) or 'none'}" for k, v in changes.items()) + "\n"
    write_text(p.work / "split-report.md", text)
    print(text)
    return changes


def cmd_review(p: Paths) -> bool:
    entities = ent.load(p.entities)
    print(discover.review_table(entities))
    return not any(e.review and not e.ignore for e in entities)


def cmd_import(p: Paths, only: list[str] | None = None, do_split: bool = True) -> int:
    if do_split:
        if export.latest(p.raw) is None:
            cmd_export(p)
        cmd_split(p)
    cand_dir = p.work / "discover"
    merged = set(read_json(cand_dir / "merged.json", []))
    unmerged = [f for f in cand_dir.glob("candidates-*.json") if f.name not in merged]
    batches = list(cand_dir.glob("batch-*.md"))
    if only and not unmerged:
        files = discover.write_batches(p, only)
        print(f"\nNEXT (Claude): run discovery on {len(files)} batch(es) of new or changed sessions in "
              "data/work/discover/, then rerun `import` to merge them.")
        return 3
    if not ent.load(p.entities) and not unmerged:
        if not batches:
            batches = discover.write_batches(p)
        print(f"\nNEXT (Claude): run discovery on {len(batches)} batches in data/work/discover/ "
              "following tools/prompts/discover.md, then rerun `import`.")
        return 3
    if unmerged:
        print("Merged candidates:", discover.merge(p))
        for f in cand_dir.glob("batch-*.md"):
            f.unlink()
    if not cmd_review(p):
        print("NEXT (Jacob): review data/entities.yaml. Merge duplicates, pick canonical names, set link: false or "
              "ignore: true, and clear every review flag. Then rerun `import`.")
        return 2
    todo = generate.write_context(p, ent.load(p.entities))
    recaps = generate.missing_session_recaps(p)
    if todo or recaps:  # render only once summaries exist, so new pages get them
        print(f"\nNEXT (Claude): write {len(todo)} entity summaries (packs in data/work/entities/) and "
              f"{len(recaps)} session recaps, following tools/prompts/summaries.md. Then rerun `import`.")
        return 3
    print("Rendered:", generate.render(p))
    return validate.main(p)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools.pipeline", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=None, help=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("import", help="run every stage that is ready, stop at the next human or Claude step")
    sub.add_parser("update", help="fresh export, then import with discovery limited to new or changed sessions")
    v = sub.add_parser("validate", help="site checks, non-zero exit on any error")
    v.add_argument("--sessions-only", action="store_true", help="skip entity checks (log published before entity review)")
    sub.add_parser("export", help="download the doc export into raw/<date>/")
    sp = sub.add_parser("split", help="convert and split the latest export into data/log/")
    sp.add_argument("--raw", type=Path, help="export folder (default: newest under raw/)")
    d = sub.add_parser("discover", help="discovery helpers")
    d.add_argument("action", choices=["batches", "merge"])
    sub.add_parser("review", help="list entities awaiting review; non-zero exit if any")
    sub.add_parser("triage", help="pre-sort review flags (only when Jacob asks); writes data/work/review.md")
    r = sub.add_parser("render", help="render session, lore and entity pages")
    r.add_argument("--sessions-only", action="store_true", help="session and lore pages only, no entity links or pages")
    args = ap.parse_args(argv)
    p = Paths(args.root) if args.root else Paths()

    if args.cmd == "import":
        return cmd_import(p)
    if args.cmd == "update":
        try:
            cmd_export(p)
        except export.DocUnreachable as exc:
            print(f"Strahd doc unreachable: {exc}", file=sys.stderr)
            return 4
        changes = cmd_split(p)
        return cmd_import(p, only=changes["new"] + changes["changed"], do_split=False)
    if args.cmd == "validate":
        return validate.main(p, args.sessions_only)
    if args.cmd == "export":
        cmd_export(p)
        return 0
    if args.cmd == "split":
        cmd_split(p, args.raw)
        return 0
    if args.cmd == "discover":
        if args.action == "batches":
            print([f.name for f in discover.write_batches(p)])
        else:
            print(discover.merge(p))
        return 0
    if args.cmd == "review":
        return 0 if cmd_review(p) else 2
    if args.cmd == "triage":
        from tools import triage
        print(triage.triage(p))
        print("Review sheet: data/work/review.md")
        return 0
    if args.cmd == "render":
        print(generate.render(p, sessions_only=args.sessions_only))
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
