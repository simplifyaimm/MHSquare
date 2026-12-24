"""The plot-driven story formats: script checks (Devanagari), ledger, outline rules, new cast, picture reuse."""

import copy

import pytest

from app.core.db import get_sessionmaker
from app.storystudio import illustrated as IL
from app.storystudio import library, lint, plot
from app.storystudio import pipeline as P
from app.storystudio import prompts as PR
from app.storystudio import publish as PB
from app.storystudio.models import Story, StoryCharacter, StoryLocation

CFG = dict(lint.DEFAULTS)
WORD = "क ख ग घ च छ ज झ ट ठ ड ढ त थ द ध न प फ ब भ म य र ल व श ष स ह".split()


def say(who, text, **k):
    return {"speaker": who, "text": text, "emotion": "neutral", "action": "stand", **k}


def filler(seed: int, n: int = 12) -> str:
    """A sentence that shares no four words in a row with any other seed."""
    return " ".join(f"{WORD[(seed * 7 + i * (seed % 5 + 1)) % len(WORD)]}{seed}" for i in range(n))


def drama() -> tuple[dict, dict]:
    outline = {"plot": {"audience_knowledge": "dramatic_irony"}, "beats": [{"kind": "fact"}] * 3}
    scenes = [
        {"location": "hall", "time": "noon", "cast": ["meera", "kusum"],
         "lines": [say("meera", "चोर! मेरा हार निकाल अभी, सबके सामने निकाल!", beat=0),
                   say("kusum", filler(1), beat=1, secret=True), say("meera", filler(2))]},
        {"location": "hall", "time": "night", "cast": ["meera", "kusum"],
         "lines": [say("narrator", "अगली सुबह।"), say("kusum", filler(3), beat=2), say("meera", filler(4))]},
    ]  # fmt: skip
    return {"scenes": scenes}, outline


VOICES = {"meera": "a", "kusum": "b", "narrator": "n"}


def checks(sp, outline, fmt="dialogue_drama", voices=VOICES):
    return {x["check"] for x in lint.check(sp, outline, fmt, voices, CFG)}


def test_devanagari_is_folded_before_matching():
    assert lint.norm("पैरों तले ज़मीन, खिसक!") == lint.norm("पैरों तले जमीन खिसक")
    assert lint.norm("माँ") == lint.norm("मां") and "मा" != lint.norm("माँ")
    assert lint.norm("क्\u200dया") == lint.norm("क्या")  # a joiner is invisible: same word


def test_a_clean_drama_script_passes():
    assert checks(*drama()) == set()


def test_drama_must_open_on_dialogue_and_keep_narration_low():
    sp, o = drama()
    sp["scenes"][0]["lines"].insert(0, say("narrator", filler(9, 20)))
    assert {"opening", "narration"} <= checks(sp, o)


def test_replayed_opening_repeats_and_crutch_phrases_fail_with_their_lines():
    sp, o = drama()
    sp["scenes"][1]["lines"].append(say("meera", "चोर! मेरा हार निकाल अभी, सबके सामने निकाल!"))
    sp["scenes"][0]["lines"].append(say("kusum", "किसी को नहीं पता था कि वो कौन है"))
    sp["scenes"][1]["lines"].append(say("kusum", "और किसी को नही पता था, सच क्या है"))
    issues = {x["check"]: x for x in lint.check(sp, o, "dialogue_drama", VOICES, CFG)}
    assert issues["opening_replayed"]["lines"] == ["s02_l04"]
    # "नहीं" / "नही" differ by a nasal mark only: still the writer's crutch when spelled the same way
    sp["scenes"][1]["lines"][-1]["text"] = "और किसी को नहीं पता था, सच क्या है"
    assert "crutch_phrase" in checks(sp, o)


def test_secret_beats_and_slow_stretches_are_checked():
    sp, o = drama()
    for ln in sp["scenes"][0]["lines"]:
        ln.pop("secret", None)
    del sp["scenes"][1]["lines"][1]["beat"]
    assert {"secret", "beats_missing"} <= checks(sp, o)
    sp, o = drama()
    sp["scenes"][1]["lines"] += [say("kusum", filler(20 + i, 24)) for i in range(16)]
    assert "slow_stretch" in checks(sp, o)


def test_two_people_in_a_scene_never_share_a_voice():
    assert "voice_shared" in checks(*drama(), voices={**VOICES, "kusum": "a"})


def test_mystery_keeps_its_object_and_turns_in_the_middle():
    beats = [{"kind": "attempt"}, {"kind": "turn"}, {"kind": "payoff"}]
    o = {"plot": {"object": "trunk", "object_words": ["संदूक"]}, "beats": beats}

    def scenes(turn_at):
        return {"scenes": [{"location": "x", "time": "night", "cast": ["golu"], "lines": [
            say("narrator", f"संदूक {filler(30 + i)}" + (" हमने माफ़ी माँगी, आँसू बहे" if i == 9 else ""),  # grief (#189)
                **({"beat": 0} if i == 0 else {"beat": 1} if i == turn_at else
                                                         {"beat": 2} if i == 9 else {}))]} for i in range(10)]}  # fmt: skip

    v = {"narrator": "n"}
    assert checks(scenes(5), o, "first_person_mystery", v) == set()
    assert "turn" in checks(scenes(8), o, "first_person_mystery", v)
    bad = scenes(5)
    for sc in bad["scenes"][5:]:
        sc["lines"][0]["text"] = sc["lines"][0]["text"].replace("संदूक", "")
    assert {"object", "ending"} <= checks(bad, o, "first_person_mystery", v)


def outline_reply(**over) -> dict:
    def person(slug, role, gender="female", age="adult"):
        return {"slug": slug, "name": slug.title(), "name_hi": "क", "role": role, "gender": gender, "age": age,
                "look": f"a person called {slug}, slim, wearing a green saree", "problem": "money", "settled": "paid"}  # fmt: skip

    d = {
        "title": "हार", "archetype": "accusation_cleared",
        "plot": {"audience_knowledge": "dramatic_irony", "secret": "s", "scheme": "s", "deadline": "6 pm",
                 "plan": [{"step": "a", "outcome": "works"}, {"step": "b", "outcome": "fails"}, {"step": "c", "outcome": "works"}],
                 "ladder": ["x"], "object": "receipt", "payoffs": [{"who": "tanuj", "kind": "consequence", "what": "x"},
                                                                    {"who": "imli", "kind": "reward", "what": "y"}]},
        "cast": [person("kusum", "victim"), person("tanuj", "wrongdoer", "male"), person("imli", "helper", age="elder")],
        "sets": [{"slug": "pawn_shop", "name": "Shop", "desc": "a small pawn shop with a counter"}],
        "beats": [{"name": str(i), "kind": "fact", "summary": "s", "seconds": 60,
                   "location": "pawn_shop" if i % 2 else "living_room", "characters": ["kusum"]} for i in range(6)],
        "fingerprint": {"setting": "rich family bungalow", "scheme": "pawned necklace", "resolution": "pawn receipt"},
    }  # fmt: skip
    return {**d, **over}


def test_outline_rules():
    def errs(d):
        return " ".join(plot.outline_errors(d, "dialogue_drama", 360, {"living_room"}, {"kavya"}, CFG))

    assert errs(outline_reply()) == ""
    d = outline_reply()
    d["plot"] = {**d["plot"], "deadline": "", "payoffs": [], "plan": d["plot"]["plan"][:1]}
    assert all(x in errs(d) for x in ("plot.deadline", "nothing for tanuj", "nothing for imli", "plan:"))
    d = copy.deepcopy(outline_reply())
    d["cast"][0]["slug"] = "kavya"
    d["beats"][0]["location"] = "moon"
    assert "taken" in errs(d) and "'moon'" in errs(d)


def test_ledger_bans_recent_names_settings_and_overused_archetypes():
    past = [{"title": "old", "names": ["kusum"], "logline": "", "archetype": "accusation_cleared", "setting":
             "a rich bungalow", "scheme": "", "resolution": "", "ending_type": ""}] * 2  # fmt: skip
    errs = " ".join(plot.ledger_errors(outline_reply(), past, CFG))
    assert "name Kusum" in errs and "setting" in errs and "archetype" in errs
    assert plot.ledger_errors(outline_reply(), [], CFG) == []


def test_everyone_gets_an_own_voice_and_misheard_male_voices_are_not_given_to_women():
    survey = {f"bulbul:v3:{n}": {"f0": f, "gender": "female"} for n, f in (("dev", 205), ("roopa", 210), ("neha", 178), ("kavya", 242))}  # fmt: skip
    cast = [
        {"slug": s, "gender": "female", "age": a} for s, a in (("a", "elder"), ("b", "adult"), ("c", "teen"))
    ]
    v = plot.voices_for(cast, survey, "neha")
    spk = [x["speaker"] for x in v.values()]
    assert len(set(spk)) == 3 and "dev" not in spk and "neha" not in spk


@pytest.fixture
def story(logged_in):
    with get_sessionmaker()() as db:
        library.seed(db)
        st = Story(channel="story", title="", target_s=360, budget_usd=10.0, stages=P.initial_stages(),
                   premise={"logline": "x"}, meta={"format": "dialogue_drama", "art_style": "illustrated"})  # fmt: skip
        db.add(st)
        db.commit()
        yield db, st


def test_outline_and_screenplay_run_end_to_end_with_a_new_cast(story, monkeypatch):
    db, st = story
    prompts = []

    def fake(db, st, stage, prompt, **k):
        prompts.append(prompt)
        if stage == "outline":
            d = outline_reply()
        elif "strict script editor" in prompt:
            d = {"scores": {"opening": 8}, "weak_scenes": [], "undelivered_payoffs": []}
        else:
            first = len([p for p in prompts if "ONLY these beats" in p]) == 1
            n = 0 if first else 3
            lines = [say(("kusum", "imli")[i % 2], filler(n * 10 + i + 1), beat=n + i, **({"secret": True} if first and i == 1 else {}))
                     for i in range(3)]  # fmt: skip
            d = {
                "scenes": [
                    {"location": "pawn_shop", "time": "noon", "cast": ["kusum", "imli"], "lines": lines}
                ]
            }
        errs = k["validate"](d)
        assert errs == [], errs
        return d

    monkeypatch.setattr(P, "_llm", fake)
    monkeypatch.setattr(P, "PART_S", 180)
    P.run_outline(db, st)
    mine = {c.slug for c in db.query(StoryCharacter) if plot.owner(c) == plot.own(st)}
    assert mine == {"kusum", "tanuj", "imli"}
    assert sum(b["seconds"] for b in st.outline["beats"]) == 360
    P.run_outline(db, st)  # again: the same people, not twice
    assert db.query(StoryLocation).filter_by(slug="pawn_shop").count() == 1
    P.run_screenplay(db, st)
    parts = [p for p in prompts if "ONLY these beats" in p]
    assert len(parts) == 2 and filler(1) in parts[1]  # part 2 is written with part 1 in view
    assert st.judge["lint"] == [] and st.fingerprint["names"] == ["kusum", "tanuj", "imli"]
    # another story's writers never see these people or places
    other = Story(channel="story", meta={"format": "family_justice"})
    assert not mine & {c.slug for c in P.for_story(other, P.cast_of(db, "story"))}
    assert "pawn_shop" not in {x.slug for x in P.for_story(other, P.locations_of(db, "story"))}


def test_two_styles_of_one_voice_actor_count_as_the_same_voice():
    survey = {k: {"f0": f, "gender": "female"} for k, f in (("bulbul:v3:simran", 205), ("bulbul:v4-flash:simran_hi_latenight", 190),
                                                             ("bulbul:v3:roopa", 210), ("bulbul:v3:neha", 178))}  # fmt: skip
    cast = [{"slug": s, "gender": "female", "age": "elder"} for s in "abc"]
    names = [v["speaker"].split("_")[0] for v in plot.voices_for(cast, survey, "shubh").values()]
    assert len(set(names)) == 3


def test_failed_checks_and_missing_payoffs_become_scene_repairs():
    issues = [{"level": "fail", "check": "x", "detail": "too slow", "lines": [], "scenes": [2]},
              {"level": "warn", "check": "y", "detail": "meh", "lines": [], "scenes": [1]}]  # fmt: skip
    r = plot.repairs(issues, {"scores": {"a": 6}, "weak_scenes": [{"index": 0, "why": "flat"}],
                              "undelivered_payoffs": ["Imli"]}, 5)  # fmt: skip
    assert r == {2: "too slow", 4: "show these payoffs: Imli", 0: "flat"}


def shot(line, **k):
    return {"lines": [line], "characters": [], "camera": "close", "picture": "p", **k}


def test_talk_cuts_back_to_earlier_pictures_within_the_scene_budget():
    ids = list("abcd")
    ms = dict.fromkeys(ids, 3000)
    ok = [
        shot("a", picture="A", hero=True),
        shot("b"),
        {"lines": ["c"], "same_as": 0},
        {"lines": ["d"], "same_as": 1},
    ]
    assert IL.check_shots({"shots": ok}, ids, set(), ms, new=2) == []
    IL.cut_back(ok)
    assert ok[2]["picture"] == "A" and ok[2]["hero"] is False
    twice = [shot("a"), {"lines": ["b"], "same_as": 0}, shot("c"), shot("d")]
    assert "twice in a row" in " ".join(IL.check_shots({"shots": twice}, ids, set(), ms, new=3))
    many = [shot(i) for i in ids]
    assert "new pictures" in " ".join(IL.check_shots({"shots": many}, ids, set(), ms, new=2))
    assert IL.check_shots({"shots": many}, ids, set(), ms) == []  # older formats: no limit
    assert IL.new_pictures(110_000, 11) == 10


def test_older_formats_get_the_same_storyboard_prompt_and_thumbnail_as_before():
    assert "same_as" not in PR.illustrated_shots("t", "p", "c", "l", 1)
    assert "same_as" in PR.illustrated_shots("t", "p", "c", "l", 1, None, 8)
    assert PB.thumb_html("x", "चोर कौन", "चोर", "सच", "left") == PB.thumb_html("x", "चोर कौन", "चोर", "सच", "left", layout="confrontation")  # fmt: skip
    assert 'class="banner"' not in PB.thumb_html("x", "चोर कौन", "चोर", "", "left", layout="evidence")


def test_plot_can_be_edited_only_while_the_outline_is_open(story, logged_in):
    db, st = story
    st.outline = outline_reply()
    P.mark(st, "outline", "review")
    db.commit()
    c, csrf = logged_in
    u, h = f"/api/story/stories/{st.id}/outline", {"X-CSRF-Token": csrf}
    r = c.put(u, json={"deadline": "8 pm", "beats": {"1": "new"}}, headers=h)
    assert r.status_code == 200 and r.json()["outline"]["plot"]["deadline"] == "8 pm"
    assert r.json()["outline"]["beats"][1]["summary"] == "new"
    assert c.put(u, json={"beats": {"99": "x"}}, headers=h).status_code == 422
    db.expire_all()
    P.mark(st, "outline", "approved")
    db.commit()
    assert c.put(u, json={"deadline": "x"}, headers=h).status_code == 409


def test_split_long_breaks_an_overlong_shot_and_keeps_same_as():
    ms = {"a": 5000, "b": 5000, "c": 5000, "d": 3000}
    d = {"shots": [{"lines": ["a", "b", "c"], "picture": "p", "camera": "wide", "hero": True},
                   {"lines": ["d"], "same_as": 0}]}  # fmt: skip
    IL.split_long(d, ms, "fast")
    assert [s["lines"] for s in d["shots"]] == [["a", "b"], ["c"], ["d"]]
    assert d["shots"][1]["hero"] is False and d["shots"][1]["camera"] == "close"
    assert d["shots"][2]["same_as"] == 0
    assert IL.check_shots(d, ["a", "b", "c", "d"], set(), ms, new=3) == []
