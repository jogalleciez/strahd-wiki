# strahd-wiki

A public Quartz 5 wiki for the "The Yangonators vs. Strahd" campaign log, served at https://strahd.jtrain.games from Cloudflare Pages. The log is a link-shared Google Doc kept by a player. Its ID is never committed: it lives in `raw/doc-id.txt` (gitignored) or the `STRAHD_DOC_ID` environment variable. The log is the source of truth; this wiki is a derived, linked view of it. Players read and comment; only Jacob edits, usually through Claude Code.

## Rules

1. Never state a campaign fact that isn't in the log. Every summary sentence links its source session.
2. On existing pages, never edit sections other than `## Appearances`. Everything else (summary, `## Details`, frontmatter edits) belongs to Jacob.
3. Never merge entities or invent canonical spellings. Propose them in `data/entities.yaml` with `review: true`.
4. Run `uv run python -m tools.pipeline validate` before every commit. A failing validation blocks the PR.
5. Keep the author's log text verbatim apart from formatting cleanup. The only exception is a passage listed in `data/redactions.yaml`.

## Layout

- `content/` holds the site and doubles as an Obsidian vault. Folders: `sessions/`, `pcs/`, `npcs/`, `locations/`, `factions/`, `items/`, `lore/`, `meta/`, `assets/sessions/<id>/`.
- `data/log/` is the cleaned, verbatim log split into pages. Session pages in `content/sessions/` are rebuilt from it on every render.
- `data/entities.yaml` is the canonical entity and alias list. `data/sessions.json` lists every log page with a hash.
- `data/split-overrides.yaml` cuts the unmarked opening of the log into pages. `data/redactions.yaml` lists exact passages to drop.
- `data/summaries/` holds Claude's entity summaries and `data/summaries/sessions/` the session recaps.
- `tools/` is the Python pipeline, `tools/prompts/` its instructions for Claude, `tests/` its tests.
- `raw/` (gitignored) holds downloaded exports. `data/work/` (gitignored) holds batches, mention packs and reports.
- `quartz/`, `docs/` and most root files are upstream Quartz (remote `upstream`, tag v5.5.0). Avoid editing them.

## Page ownership

- Session pages: pipeline only. Fix them by changing `data/log` inputs (overrides, redactions) and rerendering, never by hand.
- Lore pages: written once by the pipeline, then Jacob's.
- Entity pages: created once from the template. After that the pipeline only rewrites `## Appearances` and the `aliases` frontmatter key. Later summary changes go to `data/work/summary-changes.md` for the PR description.
- Player-supplied details go under an entity page's `## Details`.

## Pipeline

`uv run python -m tools.pipeline import` runs every stage that's ready and stops with a NEXT line where someone has to act:

1. Export and split, then print the split report (`data/work/split-report.md`). Review it.
2. Discovery (Claude): one agent per `data/work/discover/batch-NN.md`, following `tools/prompts/discover.md`, writing `candidates-NN.json`. Rerun `import` to merge.
3. Alias review (Jacob): clear every `review: true` in `data/entities.yaml`. Set `ignore: true` on noise instead of deleting it. Only when Jacob asks, `pipeline triage` first clears plain spelling variants and initials, drops common-word aliases, and merges one-letter near-duplicates, recording each change in `note` and in `data/work/review.md`.
4. Summaries (Claude): one per pack in `data/work/entities/`, plus a recap per session, following `tools/prompts/summaries.md`.
5. Render and validate. Then branch, commit, and open a PR with the validation report.

`update` does the same from a fresh export, batching only new or changed sessions.

## Links and pages

- Use standard markdown links with absolute paths from the content root and no extension: `[Strahd](/npcs/strahd-von-zarovich)`. Never use `[[wikilinks]]`.
- Slugs: sessions are `YYYY-MM-DD` (with `-2` on a repeated date); entities are the kebab-case canonical name.
- Frontmatter keys: `title`, `description`, `tags` (type first, such as `npc`), `aliases`. Aliases become redirects at the site root (`/nac`), so every alias must be unique across the site.

## Commands

```
npm i                                        # Quartz dependencies
npx quartz build --serve                     # local preview at http://localhost:8080
uv run pytest                                # pipeline tests
uv run python -m tools.pipeline validate     # site checks, non-zero exit on failure
```

## Workflow

Every change goes through a branch and a PR. Cloudflare Pages builds a preview URL for each PR, and merging to `main` deploys to production.
