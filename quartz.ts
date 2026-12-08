import { existsSync, readFileSync } from "fs"
import { componentRegistry } from "./quartz/components/registry"
import { loadQuartzConfig, loadQuartzLayout } from "./quartz/plugins/loader/config-loader"

// Campaign order for the log's pages. data/sessions.json (written by the import
// pipeline) lists every session and lore page in the order the log tells them.
// Some sessions have no date in the log, so sorting by date can't place them.
const records: { id: string }[] = existsSync("data/sessions.json")
  ? JSON.parse(readFileSync("data/sessions.json", "utf-8"))
  : []
const campaignOrder: Record<string, number> = Object.fromEntries(records.map((r, i) => [r.id, i]))

// Folder listings (/sessions, /lore): log pages in campaign order, anything else by title after them.
componentRegistry.setOptionOverrides("@quartz-community/folder-page", {
  sort: (a: { slug?: string; frontmatter?: { title?: string } }, b: typeof a) => {
    const x = campaignOrder[a.slug ?? ""]
    const y = campaignOrder[b.slug ?? ""]
    if (x !== undefined && y !== undefined) return x - y
    if (x !== undefined) return -1
    if (y !== undefined) return 1
    return (a.frontmatter?.title ?? "").localeCompare(b.frontmatter?.title ?? "", undefined, {
      numeric: true,
      sensitivity: "base",
    })
  },
})

// Sidebar explorer: same order. Its sort runs in the browser, so the function is
// built from source with the order map inlined (closures don't survive serialization).
componentRegistry.setOptionOverrides("@quartz-community/explorer", {
  sortFn: new Function(
    "a",
    "b",
    `const o = ${JSON.stringify(campaignOrder)};
    if (a.isFolder !== b.isFolder) return a.isFolder ? -1 : 1;
    const x = o[a.slug], y = o[b.slug];
    if (x !== undefined && y !== undefined) return x - y;
    if (x !== undefined) return -1;
    if (y !== undefined) return 1;
    return a.displayName.localeCompare(b.displayName, undefined, { numeric: true, sensitivity: "base" });`,
  ),
})

const config = await loadQuartzConfig()
export default config
export const layout = await loadQuartzLayout()
