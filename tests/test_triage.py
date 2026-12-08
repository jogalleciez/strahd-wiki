from tools import entities as ent
from tools.common import Paths, write_json
from tools.triage import is_generic, is_variant, triage


def test_is_variant():
    krezk = ent.Entity(id="krezk", type="location", name="Krezk")
    assert is_variant("Krezck", krezk) and is_variant("KrezK", krezk)
    paul = ent.Entity(id="paul", type="pc", name="Paul")
    assert is_variant("Paul Featherstone", paul)
    abbey = ent.Entity(id="abbey", type="location", name="Abbey of St. Markovia")
    assert is_variant("Abbey in Krezk", abbey)
    mirial = ent.Entity(id="mirial", type="npc", name="Mirial")
    assert not is_variant("Raven Man", mirial)
    dimitri = ent.Entity(id="baron-dimitri", type="npc", name="Baron Dimitri")
    assert not is_variant("Baron Krezkov", dimitri)  # a shared title is not enough


def test_is_generic():
    knick = ent.Entity(id="knick", type="pc", name="Knick")
    assert is_generic("Knock", knick) and is_generic("Kick", knick) and not is_generic("Nick", knick)
    wand = ent.Entity(id="fey", type="item", name="Ancient fey artifact")
    assert is_generic("wand", wand)
    ireena = ent.Entity(id="ireena", type="npc", name="Ireena")
    assert not is_generic("ireena", ireena)  # a lowercase spelling, not a generic word


def test_triage_sorts_flags(tmp_path):
    p = Paths(tmp_path)
    (p.log / "sessions").mkdir(parents=True)
    (p.log / "sessions" / "a.md").write_text("Daggerford Daggerford Daggarford. Knick met Mirial, the Raven Man.\n", encoding="utf-8")
    write_json(p.sessions_json, [{"id": "sessions/a", "slug": "a", "kind": "session", "title": "A"}])
    ent.save(p.entities, [
        ent.Entity(id="knick", type="pc", name="Knick", aliases=["Knic", "Knock"], review=True,
                   note="spelling variants proposed as aliases"),
        ent.Entity(id="mirial", type="npc", name="Mirial", aliases=["Raven Man"], review=True,
                   note="spelling variants proposed as aliases"),
        ent.Entity(id="daggerford", type="location", name="Daggerford", review=True, note="similar name: daggarford"),
        ent.Entity(id="daggarford", type="location", name="Daggarford", review=True, note="similar name: daggerford"),
        ent.Entity(id="arokakra", type="npc", name="Arokakra", review=True, note="discovery was unsure about this one"),
    ])
    stats = triage(p)
    es = {e.id: e for e in ent.load(p.entities)}
    assert not es["knick"].review and es["knick"].aliases == ["Knic"]
    assert es["mirial"].review and "different names joined: Raven Man" in es["mirial"].note
    assert "daggarford" not in es and es["daggerford"].aliases == ["Daggarford"] and not es["daggerford"].review
    assert es["arokakra"].review
    assert stats["still flagged"] == 2
    sheet = (p.work / "review.md").read_text(encoding="utf-8")
    assert "| `mirial` |" in sheet and "merged Daggarford (1 mentions) into Daggerford (2)" in sheet


def test_nicknames_go_to_jacob_and_distinct_names_are_not_merged(tmp_path):
    hold = ent.Entity(id="argynvostholt", type="location", name="Argynvostholt")
    assert not is_generic("the Hold", hold) and not is_variant("the Hold", hold)
    study = ent.Entity(id="kazans-study", type="location", name="Kazan's Study")
    assert is_generic("the study", study)
    barovia = ent.Entity(id="barovia", type="location", name="Barovia")
    assert not is_generic("village of Barovia", barovia) and is_variant("village of Barovia", barovia)

    p = Paths(tmp_path)
    (p.log / "sessions").mkdir(parents=True)
    (p.log / "sessions" / "a.md").write_text("Baba Ysaga. Baba Ysaga. Baba Lysaga.\n", encoding="utf-8")
    write_json(p.sessions_json, [{"id": "sessions/a", "slug": "a", "kind": "session", "title": "A"}])
    ent.save(p.entities, [
        ent.Entity(id="baba-ysaga", type="npc", name="Baba Ysaga", review=True, note="similar name: baba-lysaga"),
        ent.Entity(id="baba-lysaga", type="npc", name="Baba Lysaga", aliases=["Madame Lysaga"], review=True,
                   note="similar name: baba-ysaga"),
    ])
    triage(p)
    assert {e.id for e in ent.load(p.entities)} == {"baba-ysaga", "baba-lysaga"}


def test_initials_are_variants():
    assert is_variant("CoG", ent.Entity(id="cog", type="faction", name="Church of Gnome"))
    assert is_variant("SotWS", ent.Entity(id="s", type="location", name="Spring of the White Sun"))
    assert is_variant("PW", ent.Entity(id="pitwick", type="npc", name="PitWick"))
    assert not is_variant("MF", ent.Entity(id="m", type="faction", name="Kavani"))
