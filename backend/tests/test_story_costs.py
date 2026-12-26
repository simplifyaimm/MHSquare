"""Story cost cuts (decision #191): act-level scene plans on Sonnet with a cached prefix, packaging on Haiku, the
shot-list approval before painting, the repaint cap, the wording check, clips at hook/turn/climax, cost lines and the
A/B tests. No paid calls: every provider reply is faked."""

from types import SimpleNamespace

import pytest

from app.core.db import get_sessionmaker
from app.services.storage import get_storage
from app.storystudio import api, blindtest, lint
from app.storystudio import illustrated as IL
from app.storystudio import pipeline as P
from app.storystudio import providers as SPV
from app.storystudio.models import Story, StoryScene

SETTINGS = lint.SETTINGS_KEY.format(channel="story")


@pytest.fixture
def clean():
    keys = (SETTINGS, blindtest.KEY.format(channel="story"), "storystudio/story/outfit_library.json")
    for k in keys:
        if get_storage().exists(k):
            get_storage().delete(k)
    SPV._DOWN.clear()
    yield
    for k in keys:
        if get_storage().exists(k):
            get_storage().delete(k)


# ------------------------------------------------------------------ providers


def test_cached_prefix_is_marked_and_priced_apart():
    body = SPV.anthropic_body(
        "claude-sonnet-5-5", "sys", [{"role": "user", "content": "x"}], 100, prefix="cast"
    )
    assert body["system"][0] == {"type": "text", "text": "cast", "cache_control": {"type": "ephemeral"}}
    assert body["system"][1]["text"] == "sys"
    assert SPV.anthropic_body("claude-sonnet-5-5", "sys", [], 100)["system"] == "sys"
    full = SPV.text_usd("claude-sonnet-5-5", 10_000, 0)
    read = SPV.text_usd("claude-sonnet-5-5", 0, 0, cache_read=10_000)
    write = SPV.text_usd("claude-sonnet-5-5", 0, 0, cache_write=10_000)
    assert read == pytest.approx(full * 0.05) and write == pytest.approx(full * 1.25)
    assert SPV.text_usd("claude-haiku-5-5", 0, 0, cache_read=10_000) == pytest.approx(
        SPV.text_usd("claude-haiku-5-5", 10_000, 0) * 0.1
    )


def test_sonnet_asks_for_anthropics_fallback_but_haiku_and_batches_dont(monkeypatch):
    sent = []

    def post(provider, url, body, headers, timeout=900):
        sent.append((body, headers))
        return {"content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn", "usage": {}}

    monkeypatch.setattr(SPV, "_post", post)
    monkeypatch.setattr(SPV, "key", lambda p: "k")
    SPV._anthropic("claude-sonnet-5-5", None, [{"role": "user", "content": "x"}], 100)
    assert sent[-1][0]["fallbacks"] == "default"
    assert sent[-1][1]["anthropic-beta"] == "server-side-fallback-2026-07-01"
    SPV._anthropic("claude-haiku-5-5", None, [{"role": "user", "content": "x"}], 100)
    assert "fallbacks" not in sent[-1][0] and "anthropic-beta" not in sent[-1][1]
    assert not SPV.server_fallback("claude-haiku-5-5")


def test_a_sonnet_refusal_gets_one_try_on_opus(monkeypatch):
    calls = []

    def anthropic(model, system, messages, max_tokens, prefix=None, effort=None, thinking=None):
        calls.append(model)
        if model == "claude-sonnet-5-5":
            raise SPV.LLMError(SPV.ErrorKind.invalid, "anthropic: the model declined this request (refusal)")
        return "plan", 0.5, f"anthropic/{model}"

    monkeypatch.setattr(SPV, "_anthropic", anthropic)
    text, cost, used = SPV.call_text({"provider": "anthropic", "model": "claude-sonnet-5-5"}, None, [])
    assert calls == ["claude-sonnet-5-5", "claude-opus-5-5"] and used == "anthropic/claude-opus-5-5"


def test_a_prefix_goes_first_in_the_system_prompt_elsewhere(monkeypatch):
    seen = {}
    monkeypatch.setattr(SPV, "_gemini_text", lambda m, s, msgs, mt, t: seen.update(system=s) or ("x", 0, "g"))
    SPV.call_text({"provider": "gemini", "model": "gemini-2.5-flash"}, "rules", [], prefix="cast")
    assert seen["system"] == "cast\n\nrules"


def test_picture_routes_may_use_openrouter_directly_but_text_may_not():
    assert not SPV.route_errors(
        {"pictures": {"provider": "openrouter_direct", "model": "google/gemini-3-pro-image"}}
    )
    assert SPV.route_errors({"publish": {"provider": "openrouter_direct", "model": "x/y"}})


# ------------------------------------------------------------------ settings


def test_new_settings_have_defaults_limits_and_merge_over_older_saved_models(clean):
    cfg = lint.settings()
    assert cfg["story.images.keyframe_mode"] == "batch" and cfg["story.clips_per_episode"] == 3
    assert cfg["story.max_repaints"] == 2
    with pytest.raises(ValueError):
        lint.save_settings({"story.images.keyframe_mode": "sometimes"})
    with pytest.raises(ValueError):
        lint.save_settings({"story.clips_per_episode": 9})
    lint.save_settings(
        {"story.models": {"screenplay": {"provider": "anthropic", "model": "claude-opus-5-6"}}}
    )
    m = lint.settings()["story.models"]
    assert m["screenplay"]["model"] == "claude-opus-5-6" and m["scene_plan"]["model"] == "claude-sonnet-5-5"


# ------------------------------------------------------------------ acts, clips, wording


def test_scenes_are_planned_in_three_or_four_acts():
    at = [i * 60_000 for i in range(15)]
    groups = IL.act_groups(at, 15 * 60_000)
    assert len(groups) == 4 and sum(groups, []) == list(range(15))
    assert len(IL.act_groups(at[:5], 5 * 60_000)) == 3


def test_three_clips_land_on_the_hook_the_turn_and_the_climax():
    at = [i * 60_000 for i in range(15)]
    plan = IL.clip_plan(at, 15 * 60_000, 3)
    assert plan == {0: 1, 8: 1, 12: 1}
    assert IL.clip_plan(at, 15 * 60_000, 0) == {} and sum(IL.clip_plan(at, 15 * 60_000, 5).values()) == 5
    cache = {
        "0": {"shots": [{"hero": True}]},
        "8": {"shots": [{"hero": True}]},
        "12": {"shots": [{"hero": True}]},
    }
    IL.limit_clips(cache, 1, at, 15 * 60_000)
    assert [cache[k]["shots"][0]["hero"] for k in ("0", "8", "12")] == [
        False,
        False,
        True,
    ]  # the climax stays


def test_likely_refused_wording_is_rewritten_before_painting():
    text, changes = IL.safe_wording("Draw her as she was then, a slap on his cheek, a bloody cloth.")
    assert "slap" not in text and "bloody" not in text and "as she was then" not in text
    assert len(changes) == 3
    assert IL.safe_wording("A heartbeat in the quiet room.") == ("A heartbeat in the quiet room.", [])


# ------------------------------------------------------------------ the shot list


def _scene_story(db, **meta):
    st = Story(channel="story", title="t", target_s=600, brief="", budget_usd=10, stages=P.initial_stages(),
               meta={"format": "first_person_mystery", **meta},
               screenplay={"scenes": [{"time": "night"} for _ in range(4)]})  # fmt: skip
    db.add(st)
    db.commit()
    for i in range(4):
        db.add(StoryScene(story_id=st.id, index=i, source="ai", status="ok",
                          scene_json={"location": {"asset": ""}, "duration_ms": 8000, "cast": [],
                                      "timeline": [{"line": f"s{i}_a", "t": 0}, {"line": f"s{i}_b", "t": 4000}]}))  # fmt: skip
    db.commit()
    return st


def _fake_world(monkeypatch, calls):
    lines = {f"s{i}_{x}": SimpleNamespace(speaker="narrator", text="...", duration_ms=4000)
             for i in range(4) for x in "ab"}  # fmt: skip
    monkeypatch.setattr(P, "cast_of", lambda db, ch: [])
    monkeypatch.setattr(P, "locations_of", lambda db, ch: [])
    monkeypatch.setattr(P, "scene_starts", lambda st, scs: [i * 8000 for i in range(len(scs))])
    monkeypatch.setattr(IL, "plan_outfits", lambda db, st, chars, scenes: [])
    monkeypatch.setattr(
        IL.X, "video_submit", lambda *a: (_ for _ in ()).throw(RuntimeError("no clips in tests"))
    )

    def fake_lines(db, st):
        return {0: [SimpleNamespace(key=k, **vars(v)) for k, v in lines.items()]}

    monkeypatch.setattr(P, "_lines_by_scene", fake_lines)

    def llm(db, st, stage, prompt, **kw):
        calls.append((stage, kw.get("prefix")))
        todo = [int(x.split()[1]) for x in prompt.split("=== ")[1:]]
        d = {"scenes": [{"scene": i, "shots": [{"lines": [f"s{i}_a", f"s{i}_b"], "characters": [], "camera": "wide",
                                                "picture": "a room", "hero": True}]} for i in todo]}  # fmt: skip
        assert not kw["validate"](d)
        return d

    monkeypatch.setattr(P, "_llm", llm)


def test_scenes_stop_at_the_shot_list_until_you_approve_it(clean, monkeypatch):
    calls, painted = [], []
    _fake_world(monkeypatch, calls)
    monkeypatch.setattr(SPV, "call_picture", lambda *a, **k: painted.append(a) or (b"", 0.04))
    with get_sessionmaker()() as db:
        st = _scene_story(db)
        assert IL.render(db, st) is None
        assert st.meta["shotlist_pending"] and not painted
        assert len(calls) == 3 and all(
            s == "scene_plan" and p for s, p in calls
        )  # one call per act, cached prefix
        heroes = [k for k, sc in st.meta["illustrated"].items() for s in sc["shots"] if s["hero"]]
        assert len(heroes) <= 3
        with pytest.raises(P.GateError):
            P.mark(st, "scenes", "review")
            P.approve(st, "scenes")
        out = api._shotlist_out(st)
        assert [x["scene"] for x in out] == [0, 1, 2, 3] and out[0]["shots"][0]["picture"] == "a room"


def test_a_shot_at_its_repaint_cap_keeps_a_picture_instead_of_painting_again(clean, monkeypatch):
    calls = []
    _fake_world(monkeypatch, calls)
    with get_sessionmaker()() as db:
        st = _scene_story(db)
        IL.render(db, st)
        cache = st.meta["illustrated"]
        cache["0"]["shots"][0]["key"] = "old.jpg"
        cache["1"]["shots"][0]["paints"] = 3  # painted three times already: the cap (1 + 2 repaints)
        IL._save(st, illustrated=cache, shotlist_approved=True)
        db.commit()
        painted = []
        monkeypatch.setattr(SPV, "call_picture", lambda r, p, refs, *a: painted.append(p) or (b"img", 0.04))
        monkeypatch.setattr(IL, "to_frame", lambda b: b)
        monkeypatch.setattr(IL, "boxed", lambda b: False)
        monkeypatch.setattr(IL, "still_track", lambda *a: None)
        monkeypatch.setattr(IL, "_ffmpeg", lambda *a: None)
        monkeypatch.setattr(P, "_put", lambda key, f: key)
        monkeypatch.setattr(P, "_path", lambda k: k)
        monkeypatch.setattr(P, "dissolve_join", lambda *a: None)
        monkeypatch.setattr(P, "_duration_ms", lambda p: 1000)
        monkeypatch.setattr(P, "scene_joins", lambda st, s: [])
        lint.save_settings({"story.images.keyframe_mode": "live"})
        monkeypatch.setattr(
            IL.SPV, "call_picture", lambda r, p, refs, *a: painted.append(p) or (b"img", 0.04)
        )
        IL.render(db, st)
        shots = st.meta["illustrated"]
        assert shots["1"]["shots"][0]["key"] == "old.jpg" and shots["1"]["shots"][0]["reused"]
        assert len(painted) == 2  # scenes 2 and 3 only
        assert st.meta["costs"]["pictures"] == pytest.approx(0.08)


# ------------------------------------------------------------------ costs and A/B


def test_costs_show_in_lines_and_old_episodes_keep_their_combined_line():
    lines = api.cost_lines({"premise": 0.1, "screenplay": 1.0, "voice": 0.3, "scene_plan": 0.6, "pictures": 2.0,
                            "clips": 0.5, "publish": 0.05, "art": 0.4})  # fmt: skip
    assert lines == {"script": 1.1, "voice": 0.3, "art": 0.4, "scene_plan": 0.6, "pictures": 2.0, "clips": 0.5,
                     "packaging": 0.05}  # fmt: skip
    assert api.cost_lines({"illustrate": 7.27, "scenes": 0.39}) == {"art": 0.39, "illustrate": 7.27}


def test_the_scene_plan_ab_compares_opus_and_sonnet_on_the_same_cached_act(clean):
    with get_sessionmaker()() as db:
        st = Story(channel="story", title="t", target_s=600, brief="", budget_usd=10, stages=P.initial_stages(),
                   meta={"last_prompts": {"scene_plan": "act"}, "last_prefixes": {"scene_plan": "cast"}})  # fmt: skip
        db.add(st)
        db.commit()
        t = blindtest.start(st, "scene_plan")
        raw = blindtest._load("story")[0]
        assert sorted(a["route"]["model"] for a in raw["answers"]) == ["claude-opus-5-5", "claude-sonnet-5-5"]
        assert raw["prefix"] == "cast" and "model" not in t["answers"][0]  # hidden until the pick
        with pytest.raises(ValueError):
            blindtest.start_pictures(db, st)  # no shot list yet


def test_a_reused_outfit_is_not_painted_again(clean, monkeypatch):
    painted = []
    art = {"sprites": {"stand": {"raw": "stand.png"}}}
    monkeypatch.setattr(IL.SP, "art_of", lambda c: art)
    monkeypatch.setattr(IL.SPV, "call_picture", lambda *a: painted.append(1) or (b"img", 0.04))
    monkeypatch.setattr(P, "_path", lambda k: k)
    monkeypatch.setattr(P, "_put", lambda key, f: "outfit.png")
    chars = {"dadi": SimpleNamespace(name="Dadi")}
    with get_sessionmaker()() as db:
        one = Story(channel="story", title="a", target_s=600, brief="", budget_usd=10, stages=P.initial_stages(),
                    meta={"outfits": [{"char": "dadi", "scenes": [1], "look": "a white saree"}]})  # fmt: skip
        two = Story(channel="story", title="b", target_s=600, brief="", budget_usd=10, stages=P.initial_stages(),
                    meta={"outfits": [{"char": "dadi", "scenes": [4], "look": "a  White saree"}]})  # fmt: skip
        db.add_all([one, two])
        db.commit()
        IL.paint_outfits(db, one, chars)
        real = P.get_storage()
        monkeypatch.setattr(P, "get_storage", lambda: SimpleNamespace(
            exists=lambda k: True, open=real.open, put_stream=real.put_stream))  # fmt: skip
        IL.paint_outfits(db, two, chars)
    assert len(painted) == 1 and two.meta["outfits"][0]["key"] == "outfit.png"


def test_the_hard_cap_holds_before_a_call_and_painting_leaves_the_packaging_reserve(clean, monkeypatch):
    called = []
    monkeypatch.setattr(SPV, "call_text", lambda *a, **k: called.append(1) or ("{}", 0.01, "x"))
    with get_sessionmaker()() as db:
        st = Story(channel="story", title="t", target_s=600, brief="", budget_usd=10, stages=P.initial_stages(),
                   meta={}, cost_usd=9.60)  # fmt: skip
        db.add(st)
        db.commit()
        assert P.spend_limit(st) == pytest.approx(9.70) and P.spend_limit(st, "publish") == 10
        with pytest.raises(P.Paused):  # Sonnet's worst case (16k tokens out) doesn't fit under the reserve
            P._llm(db, st, "scene_plan", "plan", max_tokens=16000)
        assert (
            P._llm(db, st, "publish", "titles", max_tokens=8000) == {}
        )  # Haiku's worst case fits in the cap
        st.cost_usd = 9.999
        with pytest.raises(P.Paused):
            P._llm(db, st, "publish", "titles", max_tokens=8000)
    assert len(called) == 1
