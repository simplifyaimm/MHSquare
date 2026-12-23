"""The Stories channel strategy (decision #189): format mix, devotional katha, a safer village mystery, competitor
premises, festival calendar and mystery packaging. No paid calls."""

import copy
from datetime import UTC, date, datetime, timedelta

import pytest

from app.core.db import get_sessionmaker
from app.services.storage import get_storage
from app.storystudio import illustrated as IL
from app.storystudio import lint, originality, plot, strategy
from app.storystudio import pipeline as P
from app.storystudio import plot_prompts as PP
from app.storystudio import prompts as PR
from app.storystudio import publish as PB
from app.storystudio.models import Story

CFG = dict(lint.DEFAULTS)
MYSTERY, KATHA = "first_person_mystery", "devotional_katha"
WORD = "क ख ग घ च छ ज झ ट ठ ड ढ त थ द ध न प फ ब भ म य र ल व श ष स ह".split()


def filler(seed: int, n: int = 12) -> str:
    return " ".join(f"{WORD[(seed * 7 + i * (seed % 5 + 1)) % len(WORD)]}{seed}" for i in range(n))


def say(who, text, **k):
    return {"speaker": who, "text": text, "emotion": "neutral", "action": "stand", **k}


def script(last: str, first: str = "", n: int = 10) -> dict:
    scenes = []
    for i in range(n):
        text = first if i == 0 and first else last if i == n - 1 else f"संदूक {filler(40 + i)}"
        scenes.append({"location": "x", "time": "night", "cast": ["golu"], "lines": [say("narrator", text)]})
    return {"scenes": scenes}


def checks(sp, outline, fmt):
    return {x["check"] for x in lint.check(sp, outline, fmt, {"narrator": "n"}, CFG)}


@pytest.fixture
def clean_settings():
    key = lint.SETTINGS_KEY.format(channel="story")
    get_storage().delete(key) if get_storage().exists(key) else None
    yield
    if get_storage().exists(key):
        get_storage().delete(key)


# ------------------------------------------------------------------ village mystery: ending and content


def test_a_mystery_must_end_in_grief_guilt_or_kindness_not_fright():
    o = {"plot": {"object_words": ["संदूक"]}, "beats": []}
    scary = script("संदूक के पास फिर वही चीख, वही परछाई, और मैं डर से काँप गया।")
    kind = script("संदूक खोला तो दादी की चिट्ठी मिली; माफ़ी माँगी, आँसू बहे, और हमने उन्हें याद किया।")
    assert "ending_horror" in checks(scary, o, MYSTERY)
    assert "ending_horror" not in checks(kind, o, MYSTERY)
    # a surname is not a feeling: शर्मा / यादव don't count as शर्म / याद
    assert lint.hits("शर्मा जी और यादव जी", CFG["story.lint.feeling_words"]) == 0


def test_gore_possession_and_harm_to_children_fail_the_mystery_lint():
    o = {"plot": {"object_words": ["संदूक"]}, "beats": []}
    sp = script("संदूक के पास दादी की याद आई, हमने माफ़ी माँगी और आँसू बहे।")
    sp["scenes"][3]["lines"][0]["text"] = "संदूक खोलते ही उस पर भूत सवार हो गया"
    sp["scenes"][5]["lines"][0]["text"] = "संदूक के पीछे वह ख़ून से लथपथ पड़ा था"
    issues = [x for x in lint.check(sp, o, MYSTERY, {"narrator": "n"}, CFG) if x["check"] == "not_allowed"]
    assert issues and set(issues[0]["scenes"]) == {3, 5}
    assert "not_allowed" not in checks(sp, o, "dialogue_drama")  # the drama format's checks are unchanged


def test_the_mystery_outline_names_its_ending_feeling():
    d = {"archetype": "sacrifice_discovered", "plot": {}, "cast": [], "beats": []}
    errs = " ".join(plot.outline_errors(d, MYSTERY, 600, set(), set(), CFG))
    assert "ending_feeling" in errs
    d["plot"]["ending_feeling"] = "grief"
    assert "ending_feeling" not in " ".join(plot.outline_errors(d, MYSTERY, 600, set(), set(), CFG))


def test_the_editor_saying_pure_horror_fails_the_script():
    sp = {"scenes": [{}, {}, {}]}
    assert plot.judged({"ending_feeling": "horror"}, sp)[0]["scenes"] == [2]
    assert plot.judged({"ending_feeling": "grief"}, sp) == [] and plot.judged({}, sp) == []
    assert "ending_feeling" in PP.judge(MYSTERY, {}, "s", "") and "ending_feeling" not in PP.judge("dialogue_drama", {}, "s", "")  # fmt: skip


def test_mystery_pictures_are_guarded_and_checked_before_painting():
    shot = {"camera": "medium", "picture": "a boy by the trunk", "characters": []}
    assert IL.picture_prompt(shot, {}, {}, "p", False) + " " + strategy.picture_guard(MYSTERY) == IL.picture_prompt(
        shot, {}, {}, "p", False, strategy.picture_guard(MYSTERY)
    )
    assert strategy.picture_guard("dialogue_drama") == ""
    bad = [{"picture": "the old man's corpse beside the trunk"}, {"picture": "a girl holding the trunk's possessions"}]
    errs = strategy.picture_errors(MYSTERY, bad, CFG)
    assert len(errs) == 1 and "corpse" in errs[0]  # "possessions" (belongings) is fine
    assert strategy.picture_errors("dialogue_drama", bad, CFG) == []
    t = {"layout": "fear_object", "art": "a", "sub_side": "left"}
    assert "child's frightened face" in PB.art_prompt(t, "w") and PB.art_prompt(t, "w", "G").endswith(" G")


# ------------------------------------------------------------------ devotional katha


def katha(**plot_over) -> dict:
    def person(slug, role, age="adult"):
        return {"slug": slug, "name": slug.title(), "name_hi": "क", "role": role, "gender": "female", "age": age,
                "look": f"{slug}, slim, wearing a cotton saree"}  # fmt: skip

    beats = [{"kind": k, "seconds": 60, "location": "temple", "characters": ["sudama"]}
             for k in ("fact", "test", "test", "setback", "test", "faith", "payoff")]  # fmt: skip
    p = {"contradiction": "दो पैसे ने वो किया जो सोना नहीं कर सका", "opening_words": ["दो पैसे"], "devotee": "sudama",
         "deity": "Krishna", "source": {"name": "Bhagavata Purana", "type": "scripture", "reference": "Book 10"},
         "historical_figure": "", "tests": ["a"], "cost": "c", "faith_kept": "f", "payoff": "p", **plot_over}  # fmt: skip
    return {"title": "दो पैसे", "archetype": "small_offering", "plot": p,
            "cast": [person("sudama", "victim"), person("raghu", "other"), person("leela", "helper", "elder")],
            "beats": beats}  # fmt: skip


def test_a_katha_names_its_source_and_tells_real_saints_only_as_folk_tradition():
    def errs(d):
        return " ".join(plot.outline_errors(d, KATHA, 420, {"temple"}, set(), CFG))

    assert errs(katha()) == ""
    assert "plot.source.name" in errs(katha(source={"type": "scripture"}))
    assert "source.type" in errs(katha(source={"name": "x", "type": "story"}))
    saint = errs(katha(faith_kept="Kabir keeps weaving for the poor"))
    assert "real saint (kabir)" in saint and "historical_figure" in saint
    assert errs(katha(historical_figure="Kabir", source={"name": "Kashi folk tradition", "type": "folk_tradition"})) == ""  # fmt: skip
    d = katha()
    d["beats"][2]["kind"] = "faith"
    assert "exactly one beat" in errs(d)
    d = katha()
    d["cast"][1]["slug"] = "kabir"  # an ordinary boy called Kabir is not the saint
    d["cast"][1]["name"] = "Kabir"
    assert errs(d) == ""


def test_the_katha_script_answers_its_opening_tells_legends_as_legends_and_never_compares_faiths():
    o = {"plot": katha()["plot"], "beats": []}
    good = script("और उन्हीं दो पैसे से पूरे गाँव का भंडारा हुआ।", first="दो पैसे ने वो किया जो सोना नहीं कर सका।")
    assert checks(good, o, KATHA) == set()
    bad = copy.deepcopy(good)
    bad["scenes"][-1]["lines"][0]["text"] = "और फिर सब अपने घर चले गए।"
    bad["scenes"][4]["lines"][0]["text"] = "हमारा भगवान उनके भगवान से बड़ा भगवान है"
    assert {"ending", "compares_faiths"} <= checks(bad, o, KATHA)
    folk = {"plot": katha(source={"name": "Braj folk tradition", "type": "folk_tradition"})["plot"], "beats": []}
    assert "legend" in checks(good, folk, KATHA)
    told = copy.deepcopy(good)
    told["scenes"][1]["lines"][0]["text"] = "कहते हैं, ब्रज के एक गाँव में " + filler(3)
    assert "legend" not in checks(told, folk, KATHA)


def test_the_katha_source_goes_into_the_description():
    line = strategy.source_line(katha(source={"name": "Braj folk tradition", "type": "folk_tradition"}))
    assert line == "📖 कथा का स्रोत: Braj folk tradition (लोक परंपरा)"
    assert strategy.source_line(katha()) == "📖 कथा का स्रोत: Bhagavata Purana, Book 10"
    pub = {"description": "d", "chapters_text": "0:00 a", "hashtags": ["#a"]}
    assert PB.full_description({**pub, "source": line}) == f"d\n\n{line}\n\n⏱️ Chapters\n0:00 a\n\n#a"
    assert PB.full_description(pub) == "d\n\n⏱️ Chapters\n0:00 a\n\n#a"  # other formats: as before


def test_katha_prompts_have_their_own_beats_narrator_and_archetypes():
    o = PP.outline(KATHA, {}, 1080, (13, 20), "a", "l", 6)
    assert '"faith"' in o and "small_offering" in o and "accusation_cleared" not in o
    assert "kathavachak" in PP.screenplay(KATHA, {}, "c", {"n": 1, "of": 1, "beats": [], "words": 1, "so_far": ""}, "e", "a", "x")  # fmt: skip
    assert "accusation_cleared" in PP.outline("dialogue_drama", {}, 900, (10, 16), "a", "l", 6)
    assert KATHA in originality.FORMATS and KATHA in plot.FORMATS


# ------------------------------------------------------------------ competitor premises


def test_a_near_copy_of_a_competitor_premise_fails():
    titles = ["गरीब बहू ने सास को सिखाया सबक, अमीर ससुराल रह गया हैरान", "Haunted Well of Rampur | Horror Story"]
    copy_ = {"title": "गरीब बहू ने सिखाया सास को सबक", "title_en": "x"}
    fresh = {"title": "तीन बच्चे, चार जोड़ी पैर | रजाई का रहस्य", "title_en": "Three kids, four pairs of feet"}
    assert strategy.originality(copy_, {**CFG, "story.competitor_titles": titles})["ok"] is False
    assert strategy.originality(fresh, {**CFG, "story.competitor_titles": titles})["ok"] is True
    assert strategy.originality({"title_en": "The haunted well of Rampur"}, {**CFG, "story.competitor_titles": titles})["ok"] is False  # fmt: skip
    assert strategy.originality(copy_, CFG)["ok"] is True  # no titles saved yet


def test_choosing_a_premise_that_copies_a_competitor_is_refused(clean_settings):
    lint.save_settings({"story.competitor_titles": ["गरीब बहू ने सास को सिखाया सबक, अमीर ससुराल रह गया हैरान"]})
    st = Story(channel="story", meta={"format": MYSTERY}, premises=[{"title": "गरीब बहू ने सास को सिखाया सबक"}])
    with pytest.raises(P.GateError, match="competitor"):
        P.choose_premise(st, 0, None)
    with pytest.raises(P.GateError, match="competitor"):
        P.choose_premise(st, None, "गरीब बहू ने सास को सिखाया सबक, ससुराल हैरान")
    P.choose_premise(st, None, "तीन बच्चे थे पर रजाई में चार जोड़ी पैर")
    assert st.premise["custom"]
    old = Story(channel="story", meta={"format": "hidden_identity"}, premises=[{"title": "गरीब बहू ने सास को सिखाया सबक"}])  # fmt: skip
    P.choose_premise(old, 0, None)  # older formats: unchanged


# ------------------------------------------------------------------ packaging


def test_mystery_titles_lead_with_a_count_and_end_with_the_object_mystery():
    assert strategy.title_errors("तीन बच्चे सोए, सुबह चार जोड़ी पैर 😨 | पुरानी रजाई का रहस्य") == []
    assert strategy.title_errors("7 बाल्टी पानी रोज़ गायब | कुएँ की रस्सी का रहस्य") == []
    errs = " ".join(strategy.title_errors("रजाई में कुछ था 😨😱 | रजाई"))
    assert "का रहस्य" in errs and "countable" in errs and "one emoji" in errs


def test_the_mystery_publish_plan_prefers_a_childs_frightened_face_with_three_to_five_words():
    good = {"titles": [{"text": "तीन बच्चे, चार जोड़ी पैर | रजाई का रहस्य"}],
            "thumbs": [{"layout": "fear_object", "characters": ["golu"], "headline": "रजाई में कौन", "sub": "था?"},
                       {"layout": "evidence", "characters": ["dadi"], "headline": "दादी का राज़", "sub": ""}]}  # fmt: skip
    assert strategy.plan_errors(MYSTERY, good, {"golu"}) == []
    bad = copy.deepcopy(good)
    bad["thumbs"][0].update(layout="evidence")
    bad["thumbs"][1].update(layout="fear_object", headline="डर")
    errs = " ".join(strategy.plan_errors(MYSTERY, bad, {"golu"}))
    assert "thumbs[0].layout" in errs and "3–5 words" in errs and "name a child" in errs
    assert strategy.plan_errors("dialogue_drama", bad, {"golu"}) == []
    assert "का रहस्य" in PR.publish("t", {}, "c", "tl", "sc", 800, fmt=MYSTERY)
    assert PR.publish("t", {}, "c", "tl", "sc", 800) == PR.publish("t", {}, "c", "tl", "sc", 800, fmt="dialogue_drama")
    assert PB.thumb_html("x", "रजाई में कौन", "कौन", "था", "left", layout="fear_object") == PB.thumb_html(
        "x", "रजाई में कौन", "कौन", "था", "left", layout="evidence"
    )


# ------------------------------------------------------------------ format mix and festival calendar


def add(db, fmt, days_ago=0):
    st = Story(channel="story", stages=P.initial_stages(), meta={"format": fmt},
               created_at=datetime.now(UTC) - timedelta(days=days_ago))  # fmt: skip
    db.add(st)
    db.commit()


def test_the_planner_suggests_the_format_furthest_behind_its_share_and_warns_against_the_mix():
    with get_sessionmaker()() as db:
        plan = strategy.mix_status(db, "story", CFG, originality.FORMATS)
        assert plan["suggested"] == MYSTERY and plan["default"] == MYSTERY
        assert plan["mix"] == {MYSTERY: 65, KATHA: 25, "dialogue_drama": 10}  # case_study is disabled
        assert "not in this channel's format mix" in plan["warnings"]["hidden_identity"]
        for i in range(6):
            add(db, MYSTERY, i)
        plan = strategy.mix_status(db, "story", CFG, originality.FORMATS)
        assert plan["suggested"] == KATHA
        assert "would make 7 of the last 7" in plan["warnings"][MYSTERY]
        assert KATHA not in plan["warnings"]


def test_festivals_flag_a_devotional_episode_two_to_three_weeks_ahead():
    today = date(2027, 10, 1)
    cfg = {**CFG, "story.festivals": [{"name": "दिवाली", "date": "2027-10-20"}, {"name": "होली", "date": "2028-03-11"},
                                      {"name": "old", "date": "2027-01-01"}]}  # fmt: skip
    a = strategy.festival_alerts(cfg, today)
    assert [(x["name"], x["status"], x["from"], x["to"]) for x in a] == [
        ("दिवाली", "due", "2027-09-29", "2027-10-06"), ("होली", "later", "2028-02-19", "2028-02-26")]  # fmt: skip
    assert strategy.festival_alerts(cfg, date(2027, 10, 10))[0]["status"] == "late"
    assert strategy.festival_alerts(cfg, date(2027, 9, 5))[0]["status"] == "soon"


def test_a_coming_festival_makes_the_katha_the_suggestion_until_one_is_planned():
    soon = (date.today() + timedelta(days=18)).isoformat()
    cfg = {**CFG, "story.festivals": [{"name": "नवरात्रि", "date": soon}]}
    with get_sessionmaker()() as db:
        add(db, KATHA, 30)  # started 48 days before the festival: it is planned
        plan = strategy.mix_status(db, "story", cfg, originality.FORMATS)
        assert plan["festivals"][0]["status"] == "due" and plan["festivals"][0]["planned"] is True
        assert plan["suggested"] == MYSTERY
    with get_sessionmaker()() as db:
        for r in db.query(Story).all():
            db.delete(r)
        db.commit()
        add(db, MYSTERY)
        plan = strategy.mix_status(db, "story", cfg, originality.FORMATS)
        assert plan["suggested"] == KATHA and plan["why"] == "a festival is coming"


# ------------------------------------------------------------------ settings and the new-story form


def test_story_settings_are_edited_through_the_api(logged_in, clean_settings):
    c, csrf = logged_in
    h = {"X-CSRF-Token": csrf}
    r = c.get("/api/story/settings")
    assert r.status_code == 200 and r.json()["values"]["story.format_mix"][MYSTERY] == 65
    mix = {MYSTERY: 50, KATHA: 40, "dialogue_drama": 10, "case_study": 0}
    r = c.put("/api/story/settings", json={"values": {"story.format_mix": mix,
              "story.festivals": [{"name": "दिवाली", "date": "2027-10-29"}],
              "story.competitor_titles": ["  a title  ", ""]}}, headers=h)  # fmt: skip
    assert r.status_code == 200, r.text
    v = r.json()["values"]
    assert v["story.format_mix"][KATHA] == 40 and v["story.competitor_titles"] == ["a title"]
    assert lint.settings()["story.festivals"][0]["name"] == "दिवाली"
    bad = [{"story.max_locations": 9}, {"story.format_mix": {"tarot": 5}}, {"story.format_mix": {MYSTERY: 0}},
           {"story.festivals": [{"name": "x", "date": "soon"}]}, {"story.default_format": "tarot"},
           {"story.mix_window": "20"}]  # fmt: skip
    for values in bad:
        assert c.put("/api/story/settings", json={"values": values}, headers=h).status_code == 422, values


def test_new_stories_default_to_the_mystery_and_the_picker_shows_only_the_mix(logged_in, clean_settings):
    c, csrf = logged_in
    lib = c.get("/api/story/library").json()
    assert set(lib["formats"]) == {MYSTERY, KATHA, "dialogue_drama"} and lib["default_format"] == MYSTERY
    assert lib["lengths"][KATHA] == [720, 1080, 1500] and lib["default_length"][KATHA] == 1080
    assert lib["format_plan"]["suggested"] == MYSTERY
    r = c.post("/api/story/stories", json={"brief": "", "target_s": 900, "budget_usd": 10}, headers={"X-CSRF-Token": csrf})  # fmt: skip
    assert r.status_code == 201 and r.json()["format"] == MYSTERY
    r = c.post("/api/story/stories", json={"target_s": 1080, "budget_usd": 10, "format": KATHA}, headers={"X-CSRF-Token": csrf})  # fmt: skip
    assert r.json()["format"] == KATHA


def test_the_publish_kit_marks_mysteries_not_made_for_kids():
    assert CFG["story.made_for_kids"] == {MYSTERY: False}
    st = Story(channel="story", title="t", meta={"publish": {"made_for_kids": False, "source": None}})
    from app.storystudio import api

    assert api._publish_out(st)["made_for_kids"] is False
