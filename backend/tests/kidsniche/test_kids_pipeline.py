"""Kids pipeline with every provider mocked (no paid calls)."""

import uuid

import pytest
from sqlalchemy import select

from app.core.db import get_sessionmaker
from app.kidsniche import media as KM
from app.kidsniche import pipeline as KP
from app.kidsniche import providers as X
from app.kidsniche.models import KidsCharacter, KidsEpisode, KidsLine, KidsShot

IDEAS = {
    "ideas": [
        {
            "title_en": "Pree Won't Brush!",
            "title_hi": "प्री ब्रश नहीं करेगा!",
            "lesson": "Brush twice a day",
            "theme": "health_habits",
            "setting": "home bathroom",
            "cast": ["sister", "brother"],
            "hook": "x",
        }
    ]
}
OUTLINE = {
    "scenes": [
        {"act": "setup", "location": "Bathroom", "characters": ["sister", "brother"], "summary": "a"},
        {"act": "recap", "location": "Bathroom", "characters": ["sister", "brother"], "summary": "b"},
    ],
    "key_words": ["brush", "bubbles"],
}
SCRIPT = {
    "scenes": [
        {
            "scene": 1,
            "lines": [
                {"speaker": "narrator", "delivery": "warm", "en": "Hello!", "hi": "नमस्ते!"},
                {"speaker": "brother", "delivery": "sulky", "en": "No!", "hi": "नहीं!"},
                {"speaker": "ghost", "delivery": "", "en": "Boo", "hi": "भू"},
            ],
        },
        {"scene": 2, "lines": [{"speaker": "sister", "delivery": "proud", "en": "Brush!", "hi": "ब्रश!"}]},
    ]
}
SHOTS = {
    "shots": [
        {
            "scene": 1,
            "lines": [1, 2],
            "type": "still",
            "camera": "wide",
            "characters": ["sister", "brother"],
            "picture": "p1",
            "motion": "",
        },
        {
            "scene": 2,
            "lines": [4],
            "type": "motion",
            "camera": "medium",
            "characters": ["sister", "brother"],
            "picture": "p2",
            "motion": "m2",
        },
    ]
}


@pytest.fixture
def episode(logged_in):
    client, csrf = logged_in
    h = {"X-CSRF-Token": csrf}
    s = client.post("/api/kids/series", json={"name": "Pahi & Pree", "budget_usd": 1}, headers=h).json()
    with get_sessionmaker()() as db:  # cast voices so they can speak
        for c in db.scalars(select(KidsCharacter)):
            c.voices = {"en": {"voice": "v-en"}, "hi": {"voice": "v-hi"}}
        db.commit()
    e = client.post(f"/api/kids/series/{s['id']}/episodes", json={"topic": "brushing"}, headers=h).json()
    return client, h, e["id"]


def _fake_chat(monkeypatch):
    calls = []

    def fake(system, user, *, alias=X.PLANNER, max_tokens=16000):
        calls.append(user)
        if "Propose 5 episode ideas" in user:
            return IDEAS, 0.1, alias
        if "story outline" in user:
            return OUTLINE, 0.1, alias
        if "dialogue script" in user:
            return SCRIPT, 0.2, alias
        if "Break the episode into shots" in user:
            return SHOTS, 0.2, alias
        if "Pick the ONE idea" in user:
            return {"index": 0, "reason": "best search demand", "improve": "add a song"}, 0.05, alias
        return {"ok": True, "flags": []}, 0.01, alias

    monkeypatch.setattr(X, "chat_json", fake)
    return calls


def test_text_stages_end_to_end(episode, monkeypatch):
    client, h, eid = episode
    _fake_chat(monkeypatch)
    KP.run_stage(eid, "idea")
    d = client.get(f"/api/kids/episodes/{eid}/detail").json()
    assert d["stages"]["idea"]["status"] == "review" and len(d["outputs"]["idea"]["ideas"]) == 1
    assert d["outputs"]["idea"]["chosen"] == 0 and d["outputs"]["idea"]["pick"]["reason"]  # strategist picked
    assert d["title_en"] == "Pree Won't Brush!"
    assert client.post(f"/api/kids/episodes/{eid}/idea/choose", json={"index": 0}, headers=h).json()[
        "title_en"
    ]
    assert client.post(f"/api/kids/episodes/{eid}/stages/idea/approve", headers=h).status_code == 200
    for stage in ("outline", "script", "shots"):
        KP.run_stage(eid, stage)
        assert (
            client.post(f"/api/kids/episodes/{eid}/stages/{stage}/approve", headers=h).status_code == 200
        ), stage
    d = client.get(f"/api/kids/episodes/{eid}/detail").json()
    assert [ln["speaker"] for ln in d["lines"]] == [
        "narrator",
        "brother",
        "narrator",
        "sister",
    ]  # unknown → narrator
    assert all(ln["shot_id"] for ln in d["lines"])  # the skipped line 3 joins the shot before it
    assert [s["type"] for s in d["shots"]] == ["still_pan", "motion"]
    assert d["outputs"]["script"]["safety"]["ok"] is True
    assert d["cost_usd"] == pytest.approx(
        0.66
    )  # ideas .1 + pick .05 + outline .1 + script .2 + safety .01 + shots .2


def test_voice_timings_use_the_longer_language(episode, monkeypatch):
    _, _, eid = episode
    _fake_chat(monkeypatch)
    for st in ("idea", "outline", "script", "shots"):
        KP.run_stage(eid, st)
    with get_sessionmaker()() as db:
        for ln in db.scalars(select(KidsLine)):
            ln.audio = {"en": {"key": "k", "ms": 1000}, "hi": {"key": "k", "ms": 1500}}
        db.commit()
        ep = db.get(KidsEpisode, uuid.UUID(eid))
        KP._fit_timings(KP.Ctx(db, ep))
        shots = db.scalars(select(KidsShot).order_by(KidsShot.order)).all()
        # shot 1 has 3 lines of 1.5 s: lead .35 + 3×1.5 + 2 gaps .3 + tail .5
        assert shots[0].duration_ms == 350 + 4500 + 600 + 500
        assert [st for _, st in shots[0].meta["starts"]] == [350, 2150, 3950]


def test_provider_out_of_credit_pauses_the_stage(episode, monkeypatch):
    client, _, eid = episode

    def broke(*a, **k):
        raise X.ProviderPaused("fal.ai: balance exhausted")

    monkeypatch.setattr(X, "chat_json", broke)
    KP.run_stage(eid, "idea")
    d = client.get(f"/api/kids/episodes/{eid}").json()
    assert d["stages"]["idea"]["status"] == "paused" and "resumes" in d["paused"]


def test_run_checks_budget_before_queueing(episode, monkeypatch):
    client, h, eid = episode
    monkeypatch.setattr(KP, "estimate", lambda db, ep, stage: 5.0)  # budget is $1
    r = client.post(f"/api/kids/episodes/{eid}/stages/idea/run", json={}, headers=h)
    assert r.status_code == 402 and "budget" in r.json()["detail"]
    assert client.post(f"/api/kids/episodes/{eid}/stages/outline/run", json={}, headers=h).status_code == 409


def test_signed_kids_media_links(client):
    from app.services.storage import get_storage

    key = "kidsniche/test/pic.jpg"
    p = get_storage().path(key)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"\xff\xd8jpegdata")
    u = KM.url(key)
    assert client.get(u).content == b"\xff\xd8jpegdata"
    assert client.get(u.replace("sig=", "sig=x")).status_code == 403
    assert client.get(u.replace("k=kidsniche/test", "k=secret/test")).status_code == 403


def test_editing_a_line_flags_the_other_language(episode, monkeypatch):
    client, h, eid = episode
    _fake_chat(monkeypatch)
    for st in ("idea", "outline", "script"):
        KP.run_stage(eid, st)
    ln = client.get(f"/api/kids/episodes/{eid}/detail").json()["lines"][1]
    r = client.patch(f"/api/kids/lines/{ln['id']}", json={"en": "No no no!"}, headers=h)
    assert r.json()["needs_sync"] == "hi"
    r = client.patch(f"/api/kids/lines/{ln['id']}", json={"hi": "नहीं नहीं!"}, headers=h)
    assert r.json()["needs_sync"] is None


def test_shorts_need_an_assembled_episode(episode):
    client, h, eid = episode
    assert client.post(f"/api/kids/episodes/{eid}/shorts", headers=h).status_code == 409


def test_flagged_script_gets_one_revision_round(episode, monkeypatch):
    client, _, eid = episode
    _fake_chat(monkeypatch)
    for st in ("idea", "outline"):
        KP.run_stage(eid, st)
    verdicts = iter(
        [
            {"ok": False, "flags": [{"line": 2, "issue": "too harsh", "fix": "softer"}]},
            {"ok": True, "flags": []},
        ]
    )
    base = X.chat_json

    def fake(system, user, *, alias=X.PLANNER, max_tokens=16000):
        if system == KP.P.SAFETY_SYSTEM:
            return next(verdicts), 0.01, alias
        if "reviewer flagged" in user:
            return {"lines": [{"line": 2, "en": "Not now, please!", "hi": "अभी नहीं, प्लीज़!"}]}, 0.02, alias
        return base(system, user, alias=alias, max_tokens=max_tokens)

    monkeypatch.setattr(X, "chat_json", fake)
    KP.run_stage(eid, "script")
    d = client.get(f"/api/kids/episodes/{eid}/detail").json()
    assert d["lines"][1]["en"] == "Not now, please!"
    assert d["outputs"]["script"]["safety"]["ok"] is True
    assert d["outputs"]["script"]["safety"]["revised"]["flags_before"][0]["issue"] == "too harsh"


def test_picture_waits_out_rate_limits_and_pauses_when_out_of_credit(monkeypatch, tmp_path):
    from app.llm.errors import ErrorKind, LLMError

    ref = tmp_path / "r.jpg"
    ref.write_bytes(b"x")
    monkeypatch.setattr(X.time, "sleep", lambda s: None)
    replies = iter(
        [LLMError(ErrorKind.rate_limit, "Rate limit exceeded: new-account-rpm", 429), (b"img", 0.14)]
    )

    def edit(*a, **k):
        r = next(replies)
        if isinstance(r, Exception):
            raise r
        return r[0], type("R", (), {"cost_usd": r[1]})()

    monkeypatch.setattr(X.llm, "edit_image", edit)
    assert X.picture("p", [ref]) == (b"img", 0.14)

    def broke(*a, **k):
        raise LLMError(
            ErrorKind.transient,
            "This request would exceed your available credits given your current in-flight requests",
            500,
        )

    monkeypatch.setattr(X.llm, "edit_image", broke)
    with pytest.raises(X.ProviderPaused):
        X.picture("p", [ref])


def test_a_picture_without_references_is_generated_from_the_prompt(monkeypatch):
    calls = []

    def gen(alias, prompt, **k):
        calls.append(prompt)
        return b"img", type("R", (), {"cost_usd": 0.04})()

    def edit(*a, **k):
        raise AssertionError("an edit needs at least one image")

    monkeypatch.setattr(X.llm, "generate_image", gen)
    monkeypatch.setattr(X.llm, "edit_image", edit)
    assert X.picture("a modern bedroom", []) == (b"img", 0.04) and calls == ["a modern bedroom"]


def test_calm_shots_reuse_the_previous_picture():
    sc1, sc2 = uuid.uuid4(), uuid.uuid4()

    def shot(n, scene, kind, chars=("sister", "brother"), cam="medium"):
        return KidsShot(
            id=uuid.uuid4(), order=n, scene_id=scene, shot_type=kind, characters=list(chars), camera=cam
        )

    s = [shot(1, sc1, "motion"), shot(2, sc1, "still_pan"), shot(3, sc1, "still_pan"), shot(4, sc2, "still_pan"),
         shot(5, sc2, "still_pan", cam="close"), shot(6, sc2, "still_pan", chars=("sister",))]  # fmt: skip
    reuse = KP._plan_reuse(s, s)
    assert reuse == {
        s[1].id: s[0].id
    }  # 3 starts a new chain? no: max two in a row share; 5 is close; 6 differs


def test_title_card_text_drops_series_name_and_search_tag():
    t = "Pahi & Prish: My Turn, Your Turn! | Sharing Is Caring Story"
    assert KP.card_title(t, "Pahi & Prish") == "My Turn, Your Turn!"
    assert KP.card_title("पाही और प्रिश: मेरी बारी! | कहानी", "Pahi & Prish", "पाही और प्रिश") == "मेरी बारी!"


def test_long_shots_get_several_clips_instead_of_a_frozen_tail():
    assert KP.pieces(4000) == [5]
    assert KP.pieces(5200) == [5]
    assert KP.pieces(9000) == [10]
    assert KP.pieces(16400) == [10, 10]  # was one 10 s clip + 6.4 s frozen frame
    assert KP.pieces(12000) == [10, 5]
    s = KidsShot(shot_type="still_pan", duration_ms=12000, media={"clips": ["a"]})
    assert KP._clips(s) == ["a"] and KP.KIND[s.shot_type] == "calm"


def test_names_map_to_slugs_and_mentioned_cast_gets_sheets(episode):
    _, _, eid = episode
    with get_sessionmaker()() as db:
        for c in db.scalars(select(KidsCharacter)):
            c.name_en = {"sister": "Pahi", "brother": "Prish"}.get(c.slug, c.name_en)
        db.add(KidsCharacter(series_id=db.scalars(select(KidsCharacter)).first().series_id, slug="mumma", name_en="Mumma",
                             role="supporting", traits=[], catchphrases=[], outfits=[], design={}, voices={}))  # fmt: skip
        db.commit()
        cx = KP.Ctx(db, db.get(KidsEpisode, uuid.UUID(eid)))
        assert [cx.slug_of(n) for n in ("Pahi", "prish", "sister", "MUMMA", "ghost")] == [
            "sister", "brother", "sister", "mumma", "ghost"]  # fmt: skip
        assert cx.mentioned("Mumma and Papa sip tea while Pahi draws; the narrator smiles") == [
            "sister",
            "mumma",
        ]


def test_choosing_a_thumbnail_sets_it_for_both_languages(episode):
    from app.kidsniche import stages as G
    from app.kidsniche.models import KidsRender

    client, h, eid = episode
    with get_sessionmaker()() as db:
        ep = db.get(KidsEpisode, uuid.UUID(eid))
        for lg in ("en", "hi"):
            db.add(
                KidsRender(episode_id=ep.id, language=lg, titles=[], tags=[], chapters=[], thumb_key="old")
            )
        G.mark(ep, "packaging", "review", output={"thumbs": [
            {"idea": "a", "text_en": "MINE!", "text_hi": "मेरा!", "en": "kidsniche/x/a-en.png", "hi": "kidsniche/x/a-hi.png"},
            {"idea": "b", "text_en": "OOPS!", "text_hi": "उफ़!", "en": "kidsniche/x/b-en.png", "hi": "kidsniche/x/b-hi.png"}]})  # fmt: skip
        db.commit()
    assert (
        client.post(f"/api/kids/episodes/{eid}/thumbnails/choose", json={"index": 1}, headers=h).status_code
        == 200
    )
    d = client.get(f"/api/kids/episodes/{eid}/detail").json()
    assert d["thumbs"]["chosen"] == 1 and len(d["thumbs"]["options"]) == 2
    with get_sessionmaker()() as db:
        keys = {r.language: r.thumb_key for r in db.scalars(select(KidsRender))}
    assert keys == {"en": "kidsniche/x/b-en.png", "hi": "kidsniche/x/b-hi.png"}
    assert (
        client.post(f"/api/kids/episodes/{eid}/thumbnails/choose", json={"index": 5}, headers=h).status_code
        == 404
    )


def test_thumbnail_title_splits_into_two_banner_lines():
    assert KP._two_lines("My Turn, Your Turn!") == ("My Turn,", "Your Turn!")
    assert KP._two_lines("अब मेरी बारी, तुम्हारी बारी!") == ("अब मेरी बारी,", "तुम्हारी बारी!")
    assert KP._two_lines("Whose Turn Is It?") == ("Whose Turn", "Is It?")
    assert KP._two_lines("MINE!") == ("", "MINE!")


def test_motion_budget_moves_as_many_shots_as_it_can():
    from types import SimpleNamespace as NS

    def shot(order, kind, ms, clips=0):
        media = {"clips": [f"k{i}" for i in range(clips)]} if clips else {}
        return NS(order=order, shot_type=kind, duration_ms=ms, media=media, meta={}, action="", characters=[])

    def run(cap, full=False):
        cut, softer = KP.motion_cut(action + calm, cap=cap, full=full)
        return sorted(s.order for s in cut), [s.order for s in softer]

    # calm model: 5 s $0.18, 10 s $0.36; action model: 5 s $0.35, 10 s $0.70
    action = [shot(0, "motion", 5000), shot(5, "motion", 9000)]
    calm = [shot(1, "still_pan", 4000), shot(2, "still_pan", 9000), shot(3, "still_pan", 4000, clips=1)]
    # all move at the calm price ($1.08); the $0.22 left upgrades shot 0 (+$0.17) but not shot 5 (+$0.34)
    assert run(1.3) == ([], [5])
    assert run(1.3, full=True) == ([], [0, 5])  # redo: the made clip costs again, nothing left to upgrade
    assert run(0.3) == ([1, 2, 5], [0])  # shot 0 at the calm price, shot 3 already made
