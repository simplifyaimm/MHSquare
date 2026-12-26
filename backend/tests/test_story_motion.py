"""Free camera movement for Story stills (#192): eased moves by framing, lamp flicker, held pictures merged."""

from app.storystudio import illustrated as IL


def test_each_framing_gets_its_own_eased_move():
    z, x, y = IL.move_for({"camera": "wide"}, 0, 6)
    assert z == "1.10" and "cos(PI*on/180)" in x and y == "ih/2-(ih/zoom/2)"  # a pan across the place
    z2, x2, _ = IL.move_for({"camera": "wide"}, 1, 6)
    assert x2 != x  # the next wide shot pans the other way
    zc, xc, yc = IL.move_for({"camera": "close"}, 0, 4)
    assert (
        zc.startswith("1+") and "cos" in zc and xc == "iw/2-(iw/zoom/2)" and "0.42" in yc
    )  # push in on the face
    zc2, _, _ = IL.move_for({"camera": "close"}, 1, 4)
    assert "(1-" in zc2  # ...or ease back
    zm, xm, _ = IL.move_for({"camera": "medium"}, 0, 4)
    assert "cos" in zm and "cos" in xm  # push in while drifting to one side


def test_short_shots_move_less_than_long_holds():
    short = float(IL.move_for({"camera": "close"}, 0, 1.5)[0].split("*")[0][2:])
    long_ = float(IL.move_for({"camera": "close"}, 0, 12)[0].split("*")[0][2:])
    assert 0.04 <= short < long_ <= 0.12


def test_lamp_and_fire_shots_flicker():
    assert IL.lit({"picture": "Jeevan lights the brass diya before the Shivling"})
    assert IL.lit({"picture": "चार लालटेनें, चार लाठियाँ"})
    assert not IL.lit({"picture": "Morning market, sacks of potatoes"})
    assert not IL.lit(None)


def test_back_to_back_holds_of_one_picture_become_one_move():
    segs = [
        {"clip": None, "pic": "a.jpg", "ms": 3000, "k": 0, "shot": {}, "past": False},
        {"clip": None, "pic": "a.jpg", "ms": 2000, "k": 1, "shot": {}, "past": False},
        {"clip": "c.mp4", "pic": "a.jpg", "ms": 4000, "k": 2, "shot": {}, "past": False},
        {"clip": None, "pic": "a.jpg", "ms": 1000, "k": 3, "shot": {}, "past": False},
        {"clip": None, "pic": "b.jpg", "ms": 1500, "k": 4, "shot": {}, "past": False},
        {"clip": None, "pic": "b.jpg", "ms": 1500, "k": 5, "shot": {}, "past": True},
    ]
    out = IL.merge_holds(segs)
    assert [(g["pic"], g["ms"], bool(g["clip"])) for g in out] == [
        ("a.jpg", 5000, False),
        ("a.jpg", 4000, True),
        ("a.jpg", 1000, False),
        ("b.jpg", 1500, False),
        ("b.jpg", 1500, False),
    ]
    assert sum(g["ms"] for g in out) == sum(g["ms"] for g in segs)  # the voice stays in sync
    assert segs[0]["ms"] == 3000  # the input is left alone


# ------------------------------------------------------------------ small-movement clips (#193)


def _cache():
    def sc(*shots):
        return {"shots": [dict(s) for s in shots]}

    plain = {"picture": "a village lane", "camera": "close", "lines": ["a"]}
    lamp = {"picture": "Jeevan beside the brass diya", "camera": "medium", "lines": ["a", "b"]}
    return {
        "0": sc({**plain, "hero": True}),
        "1": sc(plain, lamp),
        "2": sc(plain, {**plain, "same_as": 0}),
        "3": sc({**plain, "flashback": True}, {**plain, "camera": "wide"}),
        "4": sc(plain),
        "5": sc({**plain, "hero": True}),
    }


def test_small_movements_spread_through_the_middle_and_skip_clip_scenes():
    cache, at = _cache(), [0, 100, 200, 300, 400, 500]
    IL.pick_subtle(cache, 3, at, 600)
    got = {(int(i), j) for i, sc in cache.items() for j, s in enumerate(sc["shots"]) if s.get("subtle")}
    assert len(got) == 3 and not {i for i, _ in got} & {0, 5}  # not where the hook or climax clip is
    assert (1, 1) in got  # the lamp-lit shot is picked first in its scene
    assert (3, 1) in got  # not the flashback; the wide shot
    assert all(not cache[str(i)]["shots"][j].get("same_as") for i, j in got)  # never a repeat


def test_picking_again_keeps_made_clips_and_drops_the_rest():
    cache, at = _cache(), [0, 100, 200, 300, 400, 500]
    IL.pick_subtle(cache, 3, at, 600)
    made = next((i, j) for i, sc in cache.items() for j, s in enumerate(sc["shots"]) if s.get("subtle"))
    cache[made[0]]["shots"][made[1]]["clip"] = "c.mp4"
    IL.pick_subtle(cache, 1, at, 600)
    left = [(i, j) for i, sc in cache.items() for j, s in enumerate(sc["shots"]) if s.get("subtle")]
    assert left == [made]
    IL.pick_subtle(cache, 0, at, 600)
    assert [(i, j) for i, sc in cache.items() for j, s in enumerate(sc["shots"]) if s.get("subtle")] == [made]


def test_the_small_movement_prompt_keeps_people_still_and_lamps_alive():
    p = IL.subtle_prompt({"picture": "the diya before the Shivling"})
    assert "flame flickers" in p and "Camera locked" in p and "No new people" in p
    assert "flame" not in IL.subtle_prompt({"picture": "a market"})


# ------------------------------------------------------------------ a cut-off reply is paid for (#193)


def test_a_cut_off_reply_is_counted_and_effort_is_sent(monkeypatch):
    import pytest

    from app.core.db import get_sessionmaker
    from app.llm.errors import LLMError
    from app.storystudio import pipeline as P
    from app.storystudio import providers as SPV
    from app.storystudio.models import Story

    sent = []

    def post(provider, url, body, headers, timeout=900):
        sent.append(body)
        return {
            "content": [],
            "stop_reason": "max_tokens",
            "usage": {"input_tokens": 1000, "output_tokens": 16000},
        }

    monkeypatch.setattr(SPV, "_post", post)
    monkeypatch.setattr(SPV, "key", lambda p: "k")
    with pytest.raises(LLMError) as e:
        SPV._anthropic("claude-sonnet-5-5", None, [{"role": "user", "content": "x"}], 16000, effort="medium")
    assert [b["max_tokens"] for b in sent] == [16000, 32000] and sent[0]["output_config"] == {
        "effort": "medium"
    }
    assert e.value.cost_usd == pytest.approx(2 * SPV.text_usd("claude-sonnet-5-5", 1000, 16000))
    with get_sessionmaker()() as db:
        st = Story(channel="story", title="t", target_s=600, brief="", budget_usd=10, stages=P.initial_stages(),
                   meta={}, cost_usd=1.0)  # fmt: skip
        db.add(st)
        db.commit()
        with pytest.raises(LLMError):
            P._llm(db, st, "scene_plan", "plan", max_tokens=16000)
        assert st.cost_usd == pytest.approx(1.0 + e.value.cost_usd)  # the budget saw the failed call
        assert P.worst_usd(P.story_route(st, "scene_plan"), 0, 16000) == pytest.approx(
            SPV.text_usd("claude-sonnet-5-5", 0, 48000)
        )  # the roomier retry is in the worst case


def test_shot_planning_runs_sonnet_without_hidden_thinking():
    from app.storystudio import lint
    from app.storystudio import providers as SPV

    r = lint.DEFAULTS["story.models"]["scene_plan"]
    assert r["thinking"] == "off" and r["effort"] == "medium"
    body = SPV.anthropic_body("claude-sonnet-5-5", "s", [], 100, effort="medium", thinking="off")
    assert body["thinking"] == {"type": "between_tools"} and body["output_config"] == {"effort": "medium"}
    assert "thinking" not in SPV.anthropic_body(
        "claude-opus-5-5", "s", [], 100, thinking="off"
    )  # only Sonnet 5.5
    assert SPV.route_errors({"scene_plan": {**r, "thinking": "on"}})


def test_saved_routes_keep_new_default_fields_only_on_the_same_model():
    from app.storystudio import lint

    m = lint.merge_models(
        {"scene_plan": {"provider": "anthropic", "model": "claude-sonnet-5-5", "batch": False}}
    )
    assert m["scene_plan"]["thinking"] == "off" and m["scene_plan"]["effort"] == "medium"
    m = lint.merge_models(
        {"scene_plan": {"provider": "anthropic", "model": "claude-opus-5-5", "batch": False}}
    )
    assert (
        "thinking" not in m["scene_plan"] and "effort" not in m["scene_plan"]
    )  # your own pick stays as you set it
    assert m["publish"] == lint.DEFAULTS["story.models"]["publish"]


def test_the_shot_planning_call_really_sends_effort_and_thinking_off(monkeypatch):
    """End to end: settings → story route → the request body (the route once dropped these, #193)."""
    from app.core.db import get_sessionmaker
    from app.storystudio import pipeline as P
    from app.storystudio import providers as SPV
    from app.storystudio.models import Story

    sent = []

    def post(provider, url, body, headers, timeout=900):
        sent.append(body)
        return {"content": [{"type": "text", "text": "{}"}], "stop_reason": "end_turn", "usage": {}}

    monkeypatch.setattr(SPV, "_post", post)
    monkeypatch.setattr(SPV, "key", lambda p: "k")
    with get_sessionmaker()() as db:
        st = Story(channel="story", title="t", target_s=600, brief="", budget_usd=10, stages=P.initial_stages(),
                   meta={}, cost_usd=0)  # fmt: skip
        db.add(st)
        db.commit()
        assert P._llm(db, st, "scene_plan", "plan", max_tokens=16000) == {}
    assert sent[0]["thinking"] == {"type": "between_tools"} and sent[0]["output_config"] == {
        "effort": "medium"
    }


def test_too_many_new_pictures_are_cut_back_in_code():
    from app.storystudio import illustrated as IL

    who = ["a", "a", "b", "a", "b", "a", "c", "b", "a", "b", "a", "b", "a", "b"]
    shots = [{"lines": [f"l{k}"], "characters": [c], "camera": "medium", "picture": f"p{k}", "same_as": None,
              "hero": k == 9} for k, c in enumerate(who)]  # fmt: skip
    ms = {f"l{k}": 3000 for k in range(14)}
    changed = IL.fit_new(shots, 5)
    fresh = [k for k, s in enumerate(shots) if s.get("same_as") is None]
    assert changed == 14 - len(fresh) and len(fresh) <= 6
    assert {0, 9, 2, 6} <= set(fresh)  # the opening, the animated shot, each newcomer
    assert IL.check_shots({"shots": shots}, list(ms), {"a", "b", "c"}, ms, "slow", 5) == []
    for k, s in enumerate(shots):
        if s.get("same_as") is not None:
            assert set(shots[s["same_as"]]["characters"]) == set(s["characters"]) or k < 3
    assert IL.fit_new(shots, 5) == 0  # already fits


def test_scenes_owed_a_clip_get_one_when_the_storyboard_marked_none():
    from app.storystudio import illustrated as IL

    cache = _cache()
    cache["0"]["shots"][0]["hero"] = False
    assert IL.fill_heroes(cache, {0: 1, 1: 1}) == 2
    assert cache["0"]["shots"][0]["hero"] and cache["1"]["shots"][1]["hero"]  # scene 1: the lamp-lit shot
    assert IL.fill_heroes(cache, {0: 1, 1: 1}) == 0


def test_only_new_pictures_count_as_unpainted_for_the_clip_budget():
    cache = {
        "0": {"shots": [{"key": "a.jpg"}, {"same_as": 0}, {}]},
        "1": {"shots": [{}, {"same_as": 0}, {"same_as": 0, "key": "a.jpg"}]},
    }
    assert IL.unpainted_new(cache) == 2  # the two new pictures with no file; reused shots are free
