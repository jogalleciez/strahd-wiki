# strahd-wiki

A public Quartz 5 wiki for the "The Yangonators vs. Strahd" campaign log, served at https://strahd.jtrain.games from Cloudflare Pages. The log is a Google Doc kept by a player (doc id `10jccUqbxD1PGQ0Q3Fk3aeHDpodS8fjdmkFoWePBgKgk`). It is the source of truth; this wiki is a derived, linked view of it. Players read and comment; only Jacob edits, usually through Claude Code.

## Rules

1. Never state a campaign fact that isn't in the log. Every summary sentence links its source session.
2. On existing pages, never edit sections other than `## Appearances`. Everything else (summary, `## Details`, frontmatter edits) belongs to Jacob.
3. Never merge entities or invent canonical spellings. Propose them in `data/entities.yaml` with `review: true`.
4. Run `uv run python -m tools.pipeline validate` before every commit. A failing validation blocks the PR.
5. Keep the author's log text verbatim apart from formatting cleanup. The only exception is a passage listed in `data/redactions.yaml`.

## Layout

- `content/` holds the site and doubles as an Obsidian vault. Folders: `sessions/`, `pcs/`, `npcs/`, `locations/`, `factions/`, `items/`, `lore/`, `meta/`, `assets/sessions/<id>/`.
- `data/entities.yaml` is the canonical entity and alias list. `data/sessions.json` holds a hash per session.
- `tools/` is the Python import pipeline. `tests/` holds its tests.
- `raw/` (gitignored) holds downloaded exports. `data/work/` (gitignored) holds scratch files.
- `quartz/`, `docs/` and most root files are upstream Quartz (remote `upstream`, tag v5.5.0). Avoid editing them.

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
