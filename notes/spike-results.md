# Phase 0 spike results

Run on 2026-12-07 against Quartz v5.5.0 (Node 24.22, npm 11.19) and the live log.

| # | Question | Answer |
|---|---|---|
| 1 | Does `export?format=zip` work without signing in? | **Yes.** HTTP 200, `application/zip`, 43.5 MB, 18 s. One HTML file (`TheYangonatorsvs.Strahd.html`) plus 49 images under `images/`. `export?format=txt` also works: 386 KB, 17 s, UTF-8 with BOM and CRLF. |
| 2 | Do extensionless `/npcs/x` links and image links resolve with the default shortest mode? | **Yes.** `[Knick](/npcs/knick)` renders as an internal link with backlinks on the target. `![map](/assets/sessions/<id>/test.png)` is copied to `public/` and rendered. |
| 3 | Does Obsidian follow the same links? | **Jacob to check by hand** (open `content/` as a vault). Quartz side is confirmed. |
| 4 | Does an `aliases` entry produce a working redirect? | **Yes, but at the site root.** `aliases: [Nac]` on `npcs/knick.md` emits `/nac`, not `/npcs/nac` as the design doc says. A relative alias (`./nac`) would resolve inside the folder. On Cloudflare Pages, `/nac` serves a redirect page to `/npcs/knick` (checked on the PR #1 preview). |
| 5 | Full build time on Pages? | 3 pages build locally in about 7 s. On Pages, the build step takes 23 s for a preview and 42 s for production, including `npm ci`. Check again after the import. |

## Findings that change the plan

**Aliases.** Keep plain aliases (Obsidian shows them as display names, and root URLs like `/nac` are fine). The validator must check that every alias and slug is unique across the whole site, since all aliases share the root. The plugin already skips an alias that matches a real page.

**The log is smaller than estimated.** About 67,500 words (the doc guessed 100k) and 49 images. The import should take well under the 1M-token estimate.

**Session boundaries don't match the doc's split rule.** Only one `Month D, YYYY` line exists (the very first line). The real markers:

- 50 headings from `7.13.23` to `11.19.26` in `M.D.YY` form, often followed by `Session N` (numbering appears at 33 on `10.17.24`). One is `Episode 41`.
- Sessions 56, 57, 58 and 65 have a `Session N` heading with no date.
- `4.1.25 to dos` is a dated heading that is not a session.
- The headings use h2, h3 and h5 interchangeably.
- The first ~6,700 words (Nov 6, 2022 to mid-2023) have no session markers at all. They hold house rules, Gunny's backstory, and named arcs ("The Orphanage", "Side quest: Bones of St Markovia", "Operation Ireena Extraction").

Proposed split rule: a session starts at a line matching `^\d{1,2}\.\d{1,2}\.\d{2}` or `^Session \d+` / `^Episode \d+`, excluding lines containing "to do". Session numbers come from the heading when present. The undated opening section needs a decision (see the open question in chat).

## Quartz 5.5.0 notes for Phase 1

- `npx quartz create -t default -X new -b strahd.jtrain.games -l shortest` runs without prompts.
- There is also a `ttrpg` template (Obsidian template plus a Leaflet maps plugin and a D&D theme). Not needed for v1.
- The default config already includes `alias-redirects`, `backlinks`, `graph`, `search`, `cname`, a `footer` plugin with static links, and `comments` (giscus, disabled).
- `npm i` warns that esbuild's install script was not approved. The build still works.

## Phase 1: Cloudflare Pages

- Project `strahd-wiki`, created through the API on 2026-12-08. `strahd-wiki.pages.dev` belongs to someone else, so this project is **`strahd-wiki-bzl.pages.dev`**. Previews are `<hash>.strahd-wiki-bzl.pages.dev`.
- Custom domain `strahd.jtrain.games`: a proxied CNAME to `strahd-wiki-bzl.pages.dev`. It overrides the zone's `*.jtrain.games` wildcard (Porkbun URL forwarding to linktr.ee).
- The build image installs Python dependencies when it sees `pyproject.toml` (`pip install .`), which fails. The site doesn't need Python, so the project sets `SKIP_DEPENDENCY_INSTALL=1`, and the build command installs npm packages itself:
  `npm ci && git fetch --unshallow && npx quartz plugin install && npx quartz build`, output `public`, `NODE_VERSION=24`.
