import datetime as dt
from pathlib import Path

from PIL import Image

from tools.convert import ImageStore, blocks, clean_html, style_flags, unwrap_google_redirect
from tools.split import load_overrides, parse_boundary, render_pages, report, split_blocks

FIX = Path(__file__).parent / "fixtures"


def make_pages(tmp_path, redactions=()):
    src = tmp_path / "raw"
    (src / "images").mkdir(parents=True)
    Image.new("RGB", (3200, 1600), "red").save(src / "images" / "image1.png")
    Image.new("RGB", (3200, 1600), "red").save(src / "images" / "image2.png")  # same pixels
    body = clean_html((FIX / "doc.html").read_text(encoding="utf-8"))
    pages = split_blocks(blocks(body), load_overrides(FIX / "split-overrides.yaml"))
    store = ImageStore(src, tmp_path / "content")
    warnings = render_pages(pages, store, list(redactions))
    return {p.id: p for p in pages}, warnings, tmp_path / "content"


def test_style_flags():
    f = style_flags(".c9{font-weight:700;text-decoration:underline}.c6{font-style:italic}.c2{font-weight:400}")
    assert f == {"c9": {"bold"}, "c6": {"italic"}}


def test_unwrap_google_redirect():
    href = "https://www.google.com/url?q=https://en.wikipedia.org/wiki/Mad_Men&sa=D&ust=1"
    assert unwrap_google_redirect(href) == "https://en.wikipedia.org/wiki/Mad_Men"
    assert unwrap_google_redirect("https://example.com/x") == "https://example.com/x"


def test_parse_boundary():
    b = parse_boundary("Curse of Strahd  November 6, 2022")
    assert b.date == dt.date(2022, 11, 6) and b.number is None
    b = parse_boundary("11.20.25 - JGees place- Session 48")
    assert (b.date, b.number, b.subtitle) == (dt.date(2025, 11, 20), 48, "JGees place")
    b = parse_boundary("8.21.25- Session 45: The triumphant return of Paul Featherstone:")
    assert b.subtitle == "The triumphant return of Paul Featherstone"
    b = parse_boundary("Session 56- Talk talk talkety talk and a scary dog")
    assert (b.date, b.number) == (None, 56)
    assert parse_boundary("5.22.25 - Episode 41").number == 41
    assert parse_boundary("3.20.25. Session 38").number == 38
    assert parse_boundary("2.22.26- session 52- return with a side of jet-pack").subtitle == "return with a side of jet-pack"
    assert parse_boundary("Session 65 - Fart of Sorrow -or- Death of a Sub-Baddie").subtitle == "Fart of Sorrow -or- Death of a Sub-Baddie"
    assert parse_boundary("4.1.25 to dos") is None
    assert parse_boundary("Ritual Incantation:") is None
    assert parse_boundary("Belat’s goals:") is None


def test_split_pages_and_ids(tmp_path):
    pages, warnings, _ = make_pages(tmp_path)
    assert not warnings
    assert list(pages) == [
        "sessions/2022-11-06",
        "lore/house-rules",
        "lore/backstories",
        "sessions/early-1-a-fork-in-the-road",
        "sessions/2023-07-13",
        "sessions/2025-04-01",
        "sessions/2025-08-21",
        "sessions/session-56",
        "sessions/2025-05-22",
        "sessions/2026-07-02",
        "sessions/2026-07-02-2",
    ]
    assert pages["sessions/2025-08-21"].title == "Session 45: The triumphant return of Paul Featherstone"
    assert pages["sessions/2023-07-13"].title == "July 13, 2023"
    assert pages["sessions/early-1-a-fork-in-the-road"].date is None


def test_override_resumes_and_precedes_session(tmp_path):
    pages, _, _ = make_pages(tmp_path)
    first = pages["sessions/2022-11-06"].markdown
    assert "Stanimir Kale" in first and "Torial" not in first
    assert "Torial" in pages["lore/backstories"].markdown
    ireena = pages["sessions/2023-07-13"].markdown
    assert ireena.startswith("## OPERATION IREENA EXTRACTION:") and "Ireena rides" in ireena


def test_formatting_and_headings(tmp_path):
    pages, _, _ = make_pages(tmp_path)
    rules = pages["lore/house-rules"].markdown
    assert rules.startswith("## Rules:")
    assert "\n-Potions can be used" in rules  # misused H1 demoted to a paragraph
    assert "**-Don’t track components under 10 GP**" in rules
    first = pages["sessions/2022-11-06"].markdown
    assert "*Strahd*" in first
    assert "~~crossed out card~~" in first
    assert "[Mad Men](https://en.wikipedia.org/wiki/Mad_Men)" in pages["sessions/early-1-a-fork-in-the-road"].markdown
    assert "4.1.25 to dos" in pages["sessions/2023-07-13"].markdown  # not a session, stays in place
    assert "## Ritual Incantation:" in pages["sessions/2025-04-01"].markdown


def test_images_webp_resized_and_deduped(tmp_path):
    pages, _, content = make_pages(tmp_path)
    files = list((content / "assets").rglob("*.webp"))
    assert len(files) == 1  # identical images stored once
    assert max(Image.open(files[0]).size) == 1600
    site = "/" + files[0].relative_to(content).as_posix()
    assert site.startswith("/assets/sessions/2022-11-06/")
    assert f"]({site})" in pages["sessions/2022-11-06"].markdown
    assert f"]({site})" in pages["sessions/early-1-a-fork-in-the-road"].markdown


def test_redactions(tmp_path):
    red = [{"page": "lore/backstories", "text": "Torial had been dark for a long time."},
           {"page": "lore/backstories", "text": "not there"}]
    pages, warnings, _ = make_pages(tmp_path, red)
    assert "Torial" not in pages["lore/backstories"].markdown
    assert warnings == ["lore/backstories: redaction not found: 'not there'"]


def test_report_flags(tmp_path):
    pages, _, _ = make_pages(tmp_path)
    text = report(list(pages.values()))
    assert "date out of order" in text  # Episode 41 after Session 56
    assert "no date" in text


def test_strip_links_by_host():
    from tools.split import strip_links
    md = ("[Tome-Chp1.pdf](https://drive.google.com/file/d/abc/view?usp=drivesdk)\n\n"
          "<https://docs.google.com/document/d/xyz/edit>\n\n[Mad Men](https://en.wikipedia.org/wiki/Mad_Men)\n")
    out, n = strip_links(md, ["drive.google.com", "docs.google.com"])
    assert n == 2
    assert out == "Tome-Chp1.pdf\n\n*(link not published)*\n\n[Mad Men](https://en.wikipedia.org/wiki/Mad_Men)\n"
