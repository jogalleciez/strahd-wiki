import json
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from tools import discover, entities as ent, generate, validate
from tools.common import Paths, dump_frontmatter, split_frontmatter
from tools.link import link_first_mentions
from tools.pipeline import main

FIX = Path(__file__).parent / "fixtures"


def knick(**kw):
    return ent.Entity(id="knick", type="pc", name="Knick", aliases=["Nac", "Knic", "Knick-Knac"], **kw)


# ---------- linking ----------

def test_link_first_mention_longest_alias_and_protected_spans():
    m = ent.Matcher([knick(), ent.Entity(id="strahd", type="npc", name="Strahd")])
    md = "## Knick arrives\n\nKnick-Knac waves. Knick again. `Strahd` code, [Strahd](/x), Strahd!\n"
    out = link_first_mentions(md, m)
    assert out.startswith("## Knick arrives\n")  # headings untouched
    assert "[Knick-Knac](/pcs/knick) waves. Knick again." in out  # longest alias, first mention only
    assert "`Strahd` code, [Strahd](/x), [Strahd](/npcs/strahd)!" in out


def test_link_respects_word_boundaries_and_self():
    m = ent.Matcher([ent.Entity(id="eva", type="npc", name="Eva")])
    assert link_first_mentions("Evangeline and Eva.", m) == "Evangeline and [Eva](/npcs/eva)."
    assert link_first_mentions("Eva.", m, self_path="/npcs/eva") == "Eva."


# ---------- entities and discovery ----------

def make_root(tmp_path):
    p = Paths(tmp_path)
    p.data.mkdir(parents=True)
    shutil.copy(FIX / "split-overrides.yaml", p.overrides)
    raw = p.raw / "2026-12-07"
    (raw / "images").mkdir(parents=True)
    shutil.copy(FIX / "doc.html", raw / "doc.html")
    for n in (1, 2):
        Image.new("RGB", (40, 20), "red").save(raw / "images" / f"image{n}.png")
    return p


def test_merge_flags_variants_types_and_similar_names(tmp_path):
    p = make_root(tmp_path)
    main(["--root", str(tmp_path), "split"])
    d = p.work / "discover"
    d.mkdir(parents=True)
    (d / "candidates-01.json").write_text(json.dumps([
        {"name": "Knick", "type": "pc", "variants": ["Nac", "Knic"], "sessions": ["2022-11-06"]},
        {"name": "Ireena", "type": "npc", "variants": [], "sessions": ["2023-07-13"]},
        {"name": "Vallaki", "type": "location", "variants": [], "sessions": ["early-1-a-fork-in-the-road"]},
        {"name": "Valaki", "type": "location", "variants": [], "sessions": ["early-1-a-fork-in-the-road"]},
    ]), encoding="utf-8")
    (d / "candidates-02.json").write_text(json.dumps([
        {"name": "ireena", "type": "faction", "variants": [], "sessions": ["2022-11-06"]},
    ]), encoding="utf-8")
    discover.merge(p)
    es = {e.id: e for e in ent.load(p.entities)}
    assert es["knick"].review and es["knick"].aliases == ["Knic", "Nac"]
    assert es["ireena"].review and "type unclear" in es["ireena"].note
    assert es["ireena"].first_seen == "2022-11-06"
    assert es["vallaki"].review and "similar name: valaki" in es["vallaki"].note
    # merging is recorded, so a rerun changes nothing
    assert discover.merge(p)["files"] == 0


def test_save_keeps_hand_comments(tmp_path):
    path = tmp_path / "entities.yaml"
    ent.save(path, [knick()])
    path.write_text(path.read_text(encoding="utf-8").replace("  name: Knick", "  name: Knick  # Jacob: canonical"), encoding="utf-8")
    es = ent.load(path)
    es[0].review = True
    ent.save(path, es)
    text = path.read_text(encoding="utf-8")
    assert "# Jacob: canonical" in text and "review: true" in text
    assert text.count("Canonical entities") == 1


# ---------- full pipeline on the fixture ----------

def run_import(tmp_path):
    p = make_root(tmp_path)
    assert main(["--root", str(tmp_path), "import"]) == 3  # stops for discovery
    batches = list((p.work / "discover").glob("batch-*.md"))
    assert batches and "<<<SESSION 2022-11-06" in batches[0].read_text(encoding="utf-8")
    (p.work / "discover" / "candidates-01.json").write_text(json.dumps([
        {"name": "Knick", "type": "pc", "variants": ["Nac", "Knic"], "sessions": ["2022-11-06", "2023-07-13"]},
        {"name": "Ireena", "type": "npc", "variants": [], "sessions": ["2023-07-13"]},
    ]), encoding="utf-8")
    assert main(["--root", str(tmp_path), "import"]) == 2  # stops for alias review
    es = ent.load(p.entities)
    for e in es:
        e.review, e.note = False, ""
    ent.save(p.entities, es)
    assert main(["--root", str(tmp_path), "import"]) == 3  # stops for summaries
    (p.summaries / "sessions").mkdir(parents=True)
    (p.summaries / "knick.md").write_text("Knick is a gnome ([November 6, 2022](/sessions/2022-11-06)).\n", encoding="utf-8")
    (p.summaries / "ireena.md").write_text("Ireena rode with Knick ([July 13, 2023](/sessions/2023-07-13)).\n", encoding="utf-8")
    for s in generate.load_sessions(p):
        (p.summaries / "sessions" / f"{s['slug']}.md").write_text("Things happened.\n", encoding="utf-8")
    return p


def test_import_end_to_end_and_idempotent(tmp_path):
    p = run_import(tmp_path)
    assert not (p.content / "pcs" / "knick.md").exists()  # nothing rendered before summaries exist
    assert main(["--root", str(tmp_path), "import"]) == 0
    page = p.content / "pcs" / "knick.md"
    meta, body = split_frontmatter(page.read_text(encoding="utf-8"))
    assert meta["aliases"] == ["Knic", "Nac"] and meta["tags"] == ["pc"]
    assert body.startswith("\nKnick is a gnome ([November 6, 2022](/sessions/2022-11-06)).")
    assert meta["description"] == "Knick is a gnome (November 6, 2022)."
    assert "- [November 6, 2022](/sessions/2022-11-06)" in body
    assert "- [July 13, 2023](/sessions/2023-07-13)" in body
    session = (p.content / "sessions" / "2022-11-06.md").read_text(encoding="utf-8")
    assert "> [!summary] AI summary" in session
    assert "We meet [Nac](/pcs/knick) at the gate. Knick waves." in session
    assert "Next: [A fork in the road](/sessions/early-1-a-fork-in-the-road)" in session
    assert (p.content / "lore" / "house-rules.md").exists()

    # hand edits outside Appearances survive, and a second render changes nothing
    page.write_text(page.read_text(encoding="utf-8").replace("## Details\n", "## Details\n\nJacob's note.\n"), encoding="utf-8")
    snapshot = {f: f.read_bytes() for f in p.content.rglob("*.md")}
    generate.render(p)
    generate.render(p)
    assert {f: f.read_bytes() for f in p.content.rglob("*.md")} == snapshot
    assert "Jacob's note." in page.read_text(encoding="utf-8")
    assert not (p.work / "summary-changes.md").exists()
    # a later summary change is proposed for the PR, never applied
    (p.summaries / "knick.md").write_text("Knick is a forest gnome.\n", encoding="utf-8")
    assert generate.render(p)["summary changes proposed"] == 1
    assert "Knick is a forest gnome." in (p.work / "summary-changes.md").read_text(encoding="utf-8")
    assert "Knick is a forest gnome." not in page.read_text(encoding="utf-8")


def test_replace_appearances_only_touches_its_section():
    body = "Lead.\n\n## Details\n\nMine.\n\n## Appearances\n\n- old\n\n## Notes\n\nKeep.\n"
    block = "## Appearances\n\n- new\n"
    out = generate.replace_appearances(body, block)
    assert out == "Lead.\n\n## Details\n\nMine.\n\n## Appearances\n\n- new\n\n## Notes\n\nKeep.\n"
    assert generate.replace_appearances(out, block) == out


# ---------- validation ----------

def write_page(p, rel, meta, body):
    f = p.content / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(dump_frontmatter(meta) + "\n" + body, encoding="utf-8")


def good_site(tmp_path):
    p = Paths(tmp_path)
    write_page(p, "index.md", {"title": "Home"}, "[Knick](/pcs/knick) and [old](/nac).\n")
    write_page(p, "sessions/2022-11-06.md", {"title": "S", "description": "d", "tags": ["session"]}, "Hi.\n")
    write_page(p, "pcs/knick.md", {"title": "Knick", "description": "d", "tags": ["pc"], "aliases": ["Nac"]},
               "Lead.\n\n## Appearances\n\n- [S](/sessions/2022-11-06)\n")
    return p


def test_validate_passes_clean_site(tmp_path):
    errors, _ = validate.run(good_site(tmp_path))
    assert errors == []


@pytest.mark.parametrize("rel,meta,body,expect", [
    ("sessions/x.md", {"title": "x", "description": "d", "tags": []}, "[gone](/npcs/nobody)\n", "broken link"),
    ("sessions/y.md", {"title": "y", "description": "d", "tags": []}, "See [[Strahd]].\n", "wikilink"),
    ("sessions/z.md", {"title": "z", "tags": []}, "x\n", "missing frontmatter key 'description'"),
    ("npcs/eva.md", {"title": "Eva", "description": "d", "tags": ["npc"], "aliases": []}, "## Appearances\n\nNone yet.\n", "no appearances"),
    ("npcs/nac.md", {"title": "Nac", "description": "d", "tags": ["npc"], "aliases": ["Nac"]}, "## Appearances\n\n- [S](/sessions/2022-11-06)\n", "also on"),
    ("sessions/r.md", {"title": "r", "description": "d", "tags": []}, "[rel](../pcs/knick)\n", "relative link"),
    ("sessions/k.md", {"title": "k", "description": "d", "tags": []}, "key " + "sk-" + "ant-" + "a" * 30 + "\n", "Anthropic key"),
])
def test_validate_catches(tmp_path, rel, meta, body, expect):
    p = good_site(tmp_path)
    write_page(p, rel, meta, body)
    errors, _ = validate.run(p)
    assert any(expect in e for e in errors), errors


def test_validate_big_file_and_tracked_export(tmp_path):
    p = good_site(tmp_path)
    big = p.content / "assets" / "big.webp"
    big.parent.mkdir(parents=True)
    with big.open("wb") as f:
        f.truncate(26 * 1024 * 1024)
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "doc.html").write_text("x", encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "add", "-f", "raw/doc.html"], check=True)
    errors, _ = validate.run(p)
    assert any("larger than 25 MiB" in e for e in errors)
    assert any("git tracks an export file: raw/doc.html" in e for e in errors)
    assert validate.main(p) == 1


def test_sessions_only_render_and_validate(tmp_path):
    p = make_root(tmp_path)
    main(["--root", str(tmp_path), "split"])
    ent.save(p.entities, [knick()])  # an active entity without a page
    assert main(["--root", str(tmp_path), "render", "--sessions-only"]) == 0
    session = (p.content / "sessions" / "2022-11-06.md").read_text(encoding="utf-8")
    assert "We meet Nac at the gate." in session  # no entity links
    assert not (p.content / "pcs").exists()
    assert (p.content / "lore" / "house-rules.md").exists()
    assert validate.main(p, sessions_only=True) == 0
    assert validate.main(p) == 1  # the full check wants the entity page


def test_redaction_with_replacement(tmp_path):
    from tools.split import Page, apply_redactions
    page = Page(id="sessions/x", markdown="See [Doc](https://docs.google.com/d/1) now.\n")
    assert apply_redactions(page, [{"page": "sessions/x", "text": "[Doc](https://docs.google.com/d/1)", "with": "Doc"}]) == []
    assert page.markdown == "See Doc now.\n"


def test_matcher_apostrophes_and_case():
    study = ent.Entity(id="kazans-study", type="location", name="Kazan's Study")
    pool = ent.Entity(id="seer-pool", type="location", name="Seer Pool")
    hold = ent.Entity(id="argynvostholt", type="location", name="Argynvostholt", aliases=["the Hold"])
    eva = ent.Entity(id="eva", type="npc", name="Eva")
    m = ent.Matcher([study, pool, hold, eva])
    found = [(x.group(0), e.id) for x, e in m.find("In Kazan’s Study by the seer pool. We reach the Hold. He breaks the hold. eva.")]
    assert found == [("Kazan’s Study", "kazans-study"), ("seer pool", "seer-pool"), ("the Hold", "argynvostholt")]
    assert link_first_mentions("Kazan’s Study.", m) == "[Kazan’s Study](/locations/kazans-study)."


def test_matcher_case_variants_and_connectors():
    vessel = ent.Entity(id="copper-vessel", type="item", name="Copper vessel", aliases=["copper vessel"])
    pond = ent.Entity(id="pond-of-light", type="location", name="Pond of Light")
    m = ent.Matcher([vessel, pond])
    found = [(x.group(0), e.id) for x, e in m.find("the copper vessel near the pond of Light")]
    assert found == [("copper vessel", "copper-vessel"), ("pond of Light", "pond-of-light")]


def test_escaped_bracket_before_link_is_not_a_wikilink(tmp_path):
    p = good_site(tmp_path)
    write_page(p, "sessions/b.md", {"title": "b", "description": "d", "tags": []}, "\[[Knick](/pcs/knick) is an ally\]\n")
    errors, _ = validate.run(p)
    assert not any("wikilink" in e for e in errors), errors
