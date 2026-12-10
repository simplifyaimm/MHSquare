"""Good Habit vs Bad Habit episodes (format=habits) with every provider mocked (no paid calls)."""

import subprocess
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select

from app.core.db import get_sessionmaker
from app.kidsniche import pipeline as KP
from app.kidsniche import providers as X
from app.kidsniche.models import KidsCharacter, KidsEpisode, KidsSeries, KidsShot

IDEAS = {"ideas": [{"title_en": "Good Habits vs Bad Habits: Morning", "title_hi": "अच्छी आदतें बुरी आदतें: सुबह",
                    "lesson": "Small habits make a happy morning", "theme": "health_habits", "setting": "home",
                    "cast": ["sister", "brother"], "habits": [{"en": "Brushing teeth", "hi": "दाँत ब्रश करना"},
                                                             {"en": "Washing hands", "hi": "हाथ धोना"}]}]}  # fmt: skip
OUTLINE = {"scenes": [
    {"act": "intro", "location": "Living room", "characters": ["sister", "brother"], "summary": "hi"},
    {"act": "round", "location": "Bathroom", "characters": ["Pahi", "Prish"], "habit": {"en": "Brushing teeth",
     "hi": "दाँत ब्रश करना"}, "good": "Pahi", "bad": "Prish", "outfits": {"Pahi": "blue pyjamas"}, "summary": "r1"},
    {"act": "recap", "location": "Living room", "characters": ["sister", "brother"], "summary": "bye"}],
    "key_words": ["brush"]}  # fmt: skip
SCRIPT = {"scenes": [
    {"scene": 1, "lines": [{"speaker": "narrator", "en": "Good habit or bad habit?", "hi": "अच्छी या बुरी?"}]},
    {"scene": 2, "lines": [{"speaker": "narrator", "en": "Habit one: brushing!", "hi": "पहली आदत: ब्रश!"},
                           {"speaker": "sister", "en": "Scrub scrub!", "hi": "घिस घिस!"},
                           {"speaker": "brother", "en": "Later!", "hi": "बाद में!"}]},
    {"scene": 3, "lines": [{"speaker": "narrator", "en": "Bye!", "hi": "बाय!"}]}]}  # fmt: skip
SHOTS = {"shots": [
    {"scene": 1, "lines": [1], "layout": "full", "type": "still", "camera": "wide", "characters": ["sister", "brother"],
     "picture": "both wave"},
    {"scene": 2, "lines": [2], "layout": "card", "type": "motion", "card": {"en": "Brushing Teeth"}},
    {"scene": 2, "lines": [3, 4], "layout": "split", "type": "motion", "camera": "medium",
     "good": {"characters": ["Pahi"], "picture": "Pahi brushes", "motion": "she scrubs"},
     "bad": {"characters": ["Prish"], "picture": "Prish yawns", "motion": "he waves the brush away"}},
    {"scene": 3, "lines": [5], "layout": "full", "type": "still", "characters": ["sister", "brother"],
     "picture": "high five"}]}  # fmt: skip


@pytest.fixture
def habits_episode(logged_in, monkeypatch):
    client, csrf = logged_in
    h = {"X-CSRF-Token": csrf}
    s = client.post("/api/kids/series", json={"name": "Pahi & Prish", "budget_usd": 1}, headers=h).json()
    with get_sessionmaker()() as db:
        for c in db.scalars(select(KidsCharacter)):
            c.voices = {"en": {"voice": "v-en"}, "hi": {"voice": "v-hi"}}
            c.name_en = {"sister": "Pahi", "brother": "Prish"}.get(c.slug, c.name_en)
            key = f"kidsniche/test/sheet-{uuid.uuid4().hex}.jpg"  # a character sheet, so it is drawn
            KP._path(key).parent.mkdir(parents=True, exist_ok=True)
            KP._path(key).write_bytes(b"x")
            c.design = {"sheet": key}
        db.commit()
    e = client.post(
        f"/api/kids/series/{s['id']}/episodes", json={"topic": "", "format": "habits"}, headers=h
    ).json()
    assert e["format"] == "habits"
    seen = []

    def fake(system, user, *, alias=X.PLANNER, max_tokens=16000):
        seen.append((system, user))
        if 'Good Habit vs Bad Habit" episodes' in user:
            return IDEAS, 0.1, alias
        if "Pick the ONE idea" in user:
            return {"index": 0, "reason": "r", "improve": ""}, 0.05, alias
        if "episode outline" in user:
            return OUTLINE, 0.1, alias
        if "dialogue script" in user:
            return SCRIPT, 0.2, alias
        if "Break the episode into shots" in user:
            return SHOTS, 0.2, alias
        return {"ok": True, "flags": []}, 0.01, alias

    monkeypatch.setattr(X, "chat_json", fake)
    for st in ("idea", "outline", "script", "shots"):
        KP.run_stage(e["id"], st)
    return client, h, e["id"], seen


def test_habits_episode_plans_rounds_with_split_and_card_shots(habits_episode):
    client, _, eid, seen = habits_episode
    systems = {sys for sys, _ in seen if sys not in (KP.P.SAFETY_SYSTEM, KP.P.PICK_SYSTEM)}
    assert systems == {KP.P.HABITS_RULES}  # every planning call uses the habits format rules
    outline_user = next(u for _, u in seen if "episode outline" in u)
    assert "Brushing teeth / दाँत ब्रश करना; Washing hands / हाथ धोना" in outline_user
    assert any(KP.P.HABITS_SCRIPT_NOTE in u for _, u in seen)
    shots_user = next(u for _, u in seen if "Break the episode into shots" in u)
    assert "2: Brushing teeth — good sister / bad brother" in shots_user  # names mapped to slugs
    d = client.get(f"/api/kids/episodes/{eid}/detail").json()
    assert [s["layout"] for s in d["shots"]] == ["full", "card", "split", "full"]
    card, split = d["shots"][1], d["shots"][2]
    assert card["card"] == {
        "en": "Brushing Teeth",
        "hi": "दाँत ब्रश करना",
    }  # Hindi filled from the round's habit
    assert card["type"] == "still_pan"  # a card is rendered text: never a paid clip
    assert split["characters"] == ["sister"] and split["bad"]["characters"] == ["brother"]
    assert split["picture_prompt"] == "Pahi brushes" and split["bad"]["picture_prompt"] == "Prish yawns"
    with get_sessionmaker()() as db:
        ep = db.get(KidsEpisode, uuid.UUID(eid))
        # pictures: full 1 + split 2 + full 1 (the card needs none)
        assert KP.estimate(db, ep, "scenes") == round(4 * X.PICTURE_USD, 2)
        shots = db.scalars(
            select(KidsShot).where(KidsShot.episode_id == ep.id).order_by(KidsShot.order)
        ).all()
        assert [len(KP.views(s)) for s in shots] == [1, 0, 2, 1]


def _jpeg(path: Path, color: str) -> bytes:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c={color}:s=640x360",  # noqa: S603, S607
                    "-frames:v", "1", str(path)], check=True)  # fmt: skip
    return path.read_bytes()


def test_split_halves_get_their_own_pictures_and_one_child_each(habits_episode, monkeypatch, tmp_path):
    _, _, eid, _ = habits_episode
    prompts = []
    img = _busy(
        tmp_path / "p.jpg"
    )  # a real-looking picture (a flat colour would count as side bars and be redrawn)

    def picture(prompt, refs):
        prompts.append(prompt)
        return img, 0.04

    monkeypatch.setattr(X, "picture", picture)
    KP.run_stage(eid, "scenes")
    with get_sessionmaker()() as db:
        q = select(KidsShot).where(KidsShot.episode_id == uuid.UUID(eid)).order_by(KidsShot.order)
        shots = db.scalars(q).all()
        assert shots[2].media.get("picture") and shots[2].media.get("picture_b")
        assert not shots[1].media.get("picture")  # the title card needs no picture
    sets = [p for p in prompts if KP.EMPTY_SET in p]
    prompts = [p for p in prompts if KP.EMPTY_SET not in p]
    halves = [p for p in prompts if KP.HALF_FRAME in p]
    assert len(prompts) == 4 and len(halves) == 2
    with get_sessionmaker()() as db:  # each new place's reference is drawn once, without its people
        series = db.get(KidsSeries, db.get(KidsEpisode, uuid.UUID(eid)).series_id)
        assert len(sets) == len(series.meta["locations"]) >= 1
        assert all("/pic/set-" in k for k in series.meta["locations"].values())
    assert all("Exactly 1 people" in p for p in halves)  # one child per half, the other lead is not added
    assert "Pahi = reference 1" in halves[0] and "Prish = reference 1" in halves[1]
    assert all("Exactly 2 people" in p for p in prompts if KP.HALF_FRAME not in p)
    assert all("must match reference" not in p for p in halves)  # no room picture full of family members


def test_split_screen_track_is_two_halves_under_the_label_bars(monkeypatch, tmp_path):
    keys = {}
    for name, color in (("l", "green"), ("r", "red")):
        keys[name] = f"kidsniche/test/{uuid.uuid4().hex}.jpg"
        dst = KP._path(keys[name])
        dst.parent.mkdir(parents=True, exist_ok=True)
        _jpeg(dst, color)

    def strip(
        lg, out
    ):  # the real one is rendered by Chromium; a plain blue bar stands in — at HALF size, so the
        # split must still stretch it across the full width (a half-size still once covered only the GOOD side)
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",  # noqa: S603, S607
                        f"color=c=blue:s={KP.W // 2}x{KP.LABEL_H // 2}", "-frames:v", "1", str(out)], check=True)  # fmt: skip
        return out

    monkeypatch.setattr(KP, "_label_strip", strip)
    monkeypatch.setattr(KP, "W", 640)
    monkeypatch.setattr(KP, "H", 360)
    monkeypatch.setattr(KP, "LABEL_H", 40)
    s = KidsShot(id=uuid.uuid4(), order=3, shot_type="still_pan", duration_ms=1000, characters=["sister"],
                 media={"picture": keys["l"], "picture_b": keys["r"]}, meta={"layout": "split", "bad": {}})  # fmt: skip
    out = KP._segment_lang(s, "hi", tmp_path, None)
    raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(out), "-frames:v", "1", "-f", "rawvideo",  # noqa: S603, S607
                          "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout  # fmt: skip

    def px(x, y):
        i = (y * 640 + x) * 3
        return tuple(raw[i : i + 3])

    assert px(160, 200)[1] > 90 and px(160, 200)[0] < 60  # left half: the GOOD picture (green)
    assert px(480, 200)[0] > 150 and px(480, 200)[1] < 60  # right half: the BAD picture (red)
    assert min(px(320, 200)) > 200  # white divider
    for x, y in (
        (100, 10),
        (540, 10),
        (540, 34),
    ):  # label bars across the full width and height of the top band
        assert px(x, y)[2] > 150 and px(x, y)[0] < 60
    assert px(540, 50)[0] > 150  # below the band: the BAD picture again


def _padded(
    path: Path,
) -> bytes:  # a busy picture in the middle, flat grey side bars (what the model sometimes returns)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=360x360",  # noqa: S603, S607
                    "-vf", "pad=640:360:140:0:gray", "-frames:v", "1", str(path)], check=True)  # fmt: skip
    return path.read_bytes()


def _busy(path: Path) -> bytes:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360",  # noqa: S603, S607
                    "-frames:v", "1", str(path)], check=True)  # fmt: skip
    return path.read_bytes()


def test_side_bars_are_detected(tmp_path):
    assert KP._side_bars(_padded(tmp_path / "a.jpg"))
    assert not KP._side_bars(_busy(tmp_path / "b.jpg"))
    assert not KP._side_bars(b"not a picture")  # unreadable: never blocks a picture


def test_a_padded_picture_is_redrawn_once_and_old_clips_are_dropped(habits_episode, monkeypatch, tmp_path):
    _, _, eid, _ = habits_episode
    padded, busy = _padded(tmp_path / "p.jpg"), _busy(tmp_path / "b.jpg")
    prompts = []

    def picture(prompt, refs):
        prompts.append(prompt)
        return (
            busy if prompt.endswith(KP.FILL_FRAME) else padded
        ), 0.04  # padded first, fills when told again

    monkeypatch.setattr(X, "picture", picture)
    with get_sessionmaker()() as db:
        s = db.scalars(
            select(KidsShot).where(KidsShot.episode_id == uuid.UUID(eid)).order_by(KidsShot.order)
        ).first()
        s.media = {**s.media, "clips": ["kidsniche/test/old.mp4"], "clip": "kidsniche/test/old.mp4"}
        db.commit()
        sid = str(s.id)
    with get_sessionmaker()() as db:
        ep = db.get(KidsEpisode, uuid.UUID(eid))
        cx = KP.Ctx(db, ep)
        KP.run_scenes(cx, True, [sid])
        db.commit()
        s = db.get(KidsShot, uuid.UUID(sid))
        assert KP._clips(s) == []  # the new picture is animated afresh, not covered by the old clip
        assert not KP._side_bars(KP._path(s.media["picture"]).read_bytes())
        assert s.cost_usd >= 0.08  # both tries are paid for
    prompts = [p for p in prompts if KP.EMPTY_SET not in p]
    assert prompts[-1].endswith(KP.FILL_FRAME) and not prompts[-2].endswith(KP.FILL_FRAME)
