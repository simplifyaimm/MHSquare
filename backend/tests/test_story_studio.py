"""Story Studio: TTS adapter (fake Sarvam), scene validation, the auto director, originality, gates, API safety."""

import base64
import io
import json
import math
import wave

import httpx
import pytest

from app.core.db import get_sessionmaker
from app.llm import settings_store
from app.llm.tts import VoiceRef, cache_key, split_text
from app.llm.tts import sarvam as S
from app.storystudio import audio, library, originality, scene_check
from app.storystudio import pipeline as P
from app.storystudio.models import Story, StoryCharacter, StoryLine, TtsCache

KEY = "sk_sarvam_test_0123456789abcdef"  # gitleaks:allow (test-only)


def _wav(ms: int, freq: float = 180.0, rate: int = 22050, amp: float = 0.4) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        n = int(rate * ms / 1000)
        w.writeframes(b"".join(int(amp * 32767 * math.sin(2 * math.pi * freq * i / rate)).to_bytes(2, "little", signed=True)
                               for i in range(n)))  # fmt: skip
    return out.getvalue()


class FakeSarvam:
    """Enforces the 2,500-char limit and the auth header; can rate-limit the first N calls. 50 ms of audio/char."""

    def __init__(self, rate_limit_first: int = 0):
        self.calls: list[dict] = []
        self.rate_limit_first = rate_limit_first

    def __call__(self, url, json=None, headers=None, timeout=None):  # noqa: A002 - httpx.post signature
        self.calls.append(json)
        req = httpx.Request("POST", url)
        if headers.get("api-subscription-key") != KEY:
            return httpx.Response(403, json={"error": {"message": "invalid key"}}, request=req)
        if self.rate_limit_first:
            self.rate_limit_first -= 1
            return httpx.Response(429, json={"error": {"message": "slow down"}}, request=req)
        if len(json["text"]) > S.MAX_CHARS:
            return httpx.Response(400, json={"error": {"message": "text too long"}}, request=req)
        audio_b = _wav(min(4000, 50 * len(json["text"])), rate=json["speech_sample_rate"])
        return httpx.Response(
            200, json={"request_id": "r1", "audios": [base64.b64encode(audio_b).decode()]}, request=req
        )


@pytest.fixture
def fake(monkeypatch):
    settings_store.update({S.KEY_VAR: KEY})
    f = FakeSarvam()
    monkeypatch.setattr(S.httpx, "post", f)
    monkeypatch.setattr(S, "_sleep", lambda s: None)
    yield f
    settings_store.update({S.KEY_VAR: None})


class _Api:
    def __init__(self, client, csrf):
        self.c, self.h = client, {"X-CSRF-Token": csrf}

    def get(self, u, **k):
        return self.c.get(u, **k)

    def post(self, u, **k):
        return self.c.post(u, headers=self.h, **k)

    def put(self, u, **k):
        return self.c.put(u, headers=self.h, **k)

    def patch(self, u, **k):
        return self.c.patch(u, headers=self.h, **k)


@pytest.fixture
def api(logged_in):
    return _Api(*logged_in)


# ------------------------------------------------------------------ TTS adapter


def test_split_at_sentence_ends_never_mid_word():
    sent = "दादी ने कहा कि सच बोलना सबसे बड़ी ताकत है।"
    text = " ".join([sent] * 120)  # ~5,400 chars
    parts = split_text(text, 2500)
    assert len(parts) >= 3 and all(len(p) <= 2500 for p in parts)
    assert all(p.endswith("।") for p in parts)
    assert " ".join(parts).split() == text.split()  # nothing lost, no word cut


def test_cache_key_changes_with_voice_or_text():
    v = VoiceRef("sarvam", "shubh", "bulbul:v3", {"pace": 1.0})
    k = cache_key(v, "hi-IN", "नमस्ते")
    assert k == cache_key(v, "hi-IN", " नमस्ते ")
    assert k != cache_key(VoiceRef("sarvam", "priya", "bulbul:v3", {"pace": 1.0}), "hi-IN", "नमस्ते")
    assert k != cache_key(VoiceRef("sarvam", "shubh", "bulbul:v3", {"pace": 0.9}), "hi-IN", "नमस्ते")


def test_sarvam_long_line_is_split_and_joined(fake):
    text = " ".join(["यह एक लंबी लाइन है।"] * 200)  # > 2,500 chars
    res = S.SarvamProvider().synthesize(text, VoiceRef("sarvam", "shubh", "bulbul:v3"), "hi-IN")
    assert len(fake.calls) == 2 and all(len(c["text"]) <= 2500 for c in fake.calls)
    assert fake.calls[0]["language_code"] == "hi-IN" and fake.calls[0]["speaker"] == "shubh"
    assert res.duration_ms >= 7900  # two 4 s clips + a pause
    assert res.chars_billed == sum(len(c["text"]) for c in fake.calls)
    assert res.cost_usd == pytest.approx(res.chars_billed / 10_000 * 30 / 88, rel=1e-3)


def test_sarvam_retries_rate_limit_then_succeeds(fake):
    fake.rate_limit_first = 2
    S.SarvamProvider().synthesize("नमस्ते", VoiceRef("sarvam", "priya", "bulbul:v3"), "hi-IN")
    assert len(fake.calls) == 3


def test_sarvam_bad_key_is_not_retried(monkeypatch):
    settings_store.update({S.KEY_VAR: "sk_wrong_key_123456"})  # gitleaks:allow (test-only)
    f = FakeSarvam()
    monkeypatch.setattr(S.httpx, "post", f)
    with pytest.raises(S.TtsError) as e:
        S.SarvamProvider().synthesize("नमस्ते", VoiceRef("sarvam", "priya", "bulbul:v3"), "hi-IN")
    assert e.value.kind == "auth" and len(f.calls) == 1
    settings_store.update({S.KEY_VAR: None})


def test_envelope_follows_loudness():
    loud = audio.samples(_wav(400, rate=audio.RATE, amp=0.6))
    quiet = audio.samples(_wav(400, rate=audio.RATE, amp=0.0))
    env = audio.envelope(loud + quiet)
    assert len(env) == 20 and min(env[:9]) > 0.9 and max(env[11:]) == 0


def test_pitch_separates_low_and_high_voices():
    low = audio.pitch_hz(audio.samples(_wav(1200, freq=110, rate=audio.RATE)))
    high = audio.pitch_hz(audio.samples(_wav(1200, freq=240, rate=audio.RATE)))
    assert 100 < low < 125 and 220 < high < 260


# ------------------------------------------------------------------ scenes


def _lines(*specs):
    out = []
    for i, (spk, ms, emo, act) in enumerate(specs):
        out.append(StoryLine(key=f"s01_l{i + 1:02d}", scene_index=0, index=i, speaker=spk, text="…", emotion=emo,
                             action=act, duration_ms=ms, env=[0.5] * (ms // 40)))  # fmt: skip
    return out


SC = {"location": "living_room", "time": "evening", "cast": ["dadi", "raju"]}


def test_auto_director_scene_is_valid():
    lines = _lines(("dadi", 2400, "sad", "talk_gesture_1"), ("raju", 1800, "shocked", "shocked"),
                   ("dadi", 3000, "happy", "namaste"))  # fmt: skip
    scene = P.auto_scene(0, SC, lines, P._enum("pose"), P._enum("expression"))
    errs = scene_check.check_scene(scene, characters={"dadi", "raju"}, locations={"living_room"},
                                   lines={ln.key: ln.duration_ms for ln in lines})  # fmt: skip
    assert errs == []
    starts = [ev["t"] for ev in scene["timeline"] if "line" in ev]
    assert starts == sorted(starts) and scene["duration_ms"] > starts[-1] + 3000


def test_scene_check_catches_overlap_unknowns_and_bad_poses():
    lines = _lines(("dadi", 2000, "sad", "stand"), ("raju", 2000, "sad", "stand"))
    durs = {ln.key: ln.duration_ms for ln in lines}
    scene = P.auto_scene(0, SC, lines, P._enum("pose"), P._enum("expression"))
    ev = [e for e in scene["timeline"] if "line" in e]
    ev[1]["t"] = ev[0]["t"] + 500  # overlaps the first line
    errs = scene_check.check_scene(scene, characters={"dadi", "raju"}, locations={"living_room"}, lines=durs)
    assert any("overlap" in e for e in errs)
    bad = json.loads(json.dumps(scene))
    bad["cast"][0]["pose"] = "moonwalk"
    assert scene_check.check_scene(bad, characters={"dadi", "raju"}, locations={"living_room"}, lines=durs)
    assert any("unknown character" in e for e in
               scene_check.check_scene(scene, characters={"dadi"}, locations={"living_room"}, lines=durs))  # fmt: skip


def test_character_schema_rejects_unknown_outfit():
    t = dict(library.STARTER_CAST[0][2], name="Dadi")
    assert scene_check.check_character(t) == []
    assert scene_check.check_character({**t, "outfit": {**t["outfit"], "type": "spacesuit"}})


# ------------------------------------------------------------------ originality


def test_near_duplicate_premise_is_blocked_with_closest_match():
    past = [{"title": "सच्चाई की जीत", "premise_type": "lost wallet", "core_conflict": "honesty vs greed",
             "twist_type": "owner is the boss", "ending_type": "reward", "moral": "honesty pays",
             "logline": "A poor boy finds a wallet full of money and returns it to its owner, who is his father's boss."}]  # fmt: skip
    dup = {
        **past[0],
        "title": "x",
        "logline": "A poor girl finds a wallet full of money and returns it to the owner, her mother's boss.",
    }
    r = originality.check(dup, past)
    assert not r["ok"] and r["closest"] == "सच्चाई की जीत"
    fresh = {"premise_type": "festival", "core_conflict": "pride vs family", "twist_type": "secret gift",
             "ending_type": "reunion", "moral": "family first", "logline": "Two brothers stop talking before Diwali."}  # fmt: skip
    assert originality.check(fresh, past)["ok"]


def test_rotation_rule_blocks_recent_twist():
    past = [{"title": f"ep{i}", "twist_type": "x"} for i in range(6)]
    past[0]["twist_type"] = "it was a dream"
    assert not originality.check({"twist_type": "It was a dream"}, past)["ok"]
    past = [{"title": f"ep{i}", "twist_type": "other"} for i in range(5)] + [
        {"title": "old", "twist_type": "it was a dream"}
    ]
    assert originality.check({"twist_type": "it was a dream"}, past)["ok"]


# ------------------------------------------------------------------ pipeline + API


def test_voice_stage_caches_lines(fake, monkeypatch):
    with get_sessionmaker()() as db:
        library.seed(db)
        st = Story(title="t", target_s=30, stages=P.initial_stages(), meta={})
        st.screenplay = {"scenes": [{**SC, "lines": [
            {"speaker": "dadi", "text": "राजू, इधर आओ बेटा।", "emotion": "happy", "action": "wave"},
            {"speaker": "raju", "text": "आया दादी!", "emotion": "happy", "action": "stand"}]}]}  # fmt: skip
        db.add(st)
        db.flush()
        P.sync_lines(db, st)
        db.commit()
        P.run_voice(db, st)
        assert len(fake.calls) == 2 and st.cost_usd > 0
        lines = db.query(StoryLine).filter_by(story_id=st.id).all()
        assert all(ln.status == "done" and ln.duration_ms > 0 and ln.env for ln in lines)
        cost = st.cost_usd
        # an edit to one line re-voices only that line; unchanged lines are cache hits
        st.screenplay["scenes"][0]["lines"][1] = {
            **st.screenplay["scenes"][0]["lines"][1],
            "text": "आ रहा हूँ दादी!",
        }
        P.sync_lines(db, st)
        db.commit()
        P.run_voice(db, st)
        assert len(fake.calls) == 3 and st.cost_usd > cost
        assert db.query(TtsCache).count() == 3
        # a different story speaking the same line in the same voice pays nothing
        dadi = db.query(StoryCharacter).filter_by(slug="dadi").one()
        _, cached = P.speak(db, "राजू, इधर आओ बेटा।", P.voice_of(dadi), "hi-IN")
        assert cached and len(fake.calls) == 3


def test_api_never_returns_the_sarvam_key(api, fake):
    view = api.get("/api/settings/llm").json()
    assert KEY not in json.dumps(view, ensure_ascii=False)
    assert next(p for p in view["providers"] if p["id"] == "sarvam")["hint"] == "\u2026cdef"
    lib = api.get("/api/story/library").json()
    assert lib["sarvam_configured"] is True and KEY not in json.dumps(lib)


def test_story_gates(api, monkeypatch):
    from app.storystudio import tasks

    sent = []
    monkeypatch.setattr(tasks.story_stage, "delay", lambda *a: sent.append(a))
    api.post("/api/story/library/seed")
    sid = api.post("/api/story/stories", json={"target_s": 30, "brief": "a Diwali story"}).json()["id"]
    assert api.post(f"/api/story/stories/{sid}/stages/outline/run").status_code == 409
    assert api.post(f"/api/story/stories/{sid}/stages/premise/approve").status_code == 409
    r = api.post(
        f"/api/story/stories/{sid}/premise", json={"custom": "Raju breaks Dadi's diya before Diwali."}
    )
    assert r.status_code == 200 and r.json()["stages"]["premise"]["status"] == "review"
    assert (
        api.post(f"/api/story/stories/{sid}/stages/premise/approve").json()["stages"]["outline"]["status"]
        == "ready"
    )
    assert api.post(f"/api/story/stories/{sid}/stages/outline/run").status_code == 202
    assert sent == [(sid, "outline", None)]
    # voice needs the Sarvam key
    with get_sessionmaker()() as db:
        st = db.get(Story, __import__("uuid").UUID(sid))
        P.mark(st, "voice", "ready")
        P.mark(st, "outline", "review")
        db.commit()
    assert "Sarvam" in api.post(f"/api/story/stories/{sid}/stages/voice/run").json()["detail"]


def test_seeded_cast_has_distinct_voices(api):
    api.post("/api/story/library/seed")
    chars = api.get("/api/story/library").json()["characters"]
    assert {c["slug"] for c in chars} >= {"dadi", "dadaji", "papa", "maa", "raju", "pinki", "vikram", "kavya"}
    # one person in two looks (vikram / vikram_ceo) keeps one voice; everyone else sounds different
    people = {c["bible"].get("same_person_as", c["slug"]) if c["slug"].endswith("_ceo") else c["slug"]: c
              for c in chars}  # fmt: skip
    for period in (
        False,
        True,
    ):  # the 1920s family never meets the modern cast: voices are distinct per group
        speakers = [c["voice"]["speaker"] for c in people.values()
                    if ("history_life" in str(c["bible"].get("use", ""))) == period]  # fmt: skip
        assert len(set(speakers)) == len(speakers)
    assert {c["slug"]: c["voice"]["speaker"] for c in chars}["vikram_ceo"] == "kabir"


def test_engine_bundle_is_served(api):
    r = api.get("/api/story/engine2d.js")
    assert r.status_code == 200 and "E2D" in r.text


def test_a_hindi_title_downloads_with_its_name(api, tmp_path):
    from urllib.parse import unquote

    from app.storystudio import api as SA

    title = "100 साल पहले न रजाई थी, न हीटर?"
    src = tmp_path / "final.mp4"
    src.write_bytes(b"video-bytes")
    key = P._put("storystudio/test/final.mp4", src)
    name = SA._safe(title) + ".mp4"
    assert "रजाई" in name and "?" not in name  # vowel signs kept; only file-system-unsafe marks dropped
    r = api.get(SA.url(key, download=name))
    assert r.status_code == 200 and r.content == b"video-bytes"
    cd = r.headers["content-disposition"]
    assert 'filename="100.mp4"' in cd  # the ASCII fallback keeps the extension
    assert unquote(cd.split("filename*=UTF-8''")[1]) == name


def test_speaker_is_always_on_screen():
    lines = _lines(
        ("dadi", 2400, "sad", "stand"), ("raju", 1200, "shocked", "shocked"), ("dadi", 1500, "smug", "point")
    )
    scene = P.auto_scene(0, SC, lines, P._enum("pose"), P._enum("expression"))
    cur: dict = {}
    for ev in sorted(scene["timeline"], key=lambda e: e["t"]):
        if "camera" in ev:
            cur = ev["camera"]
        elif "line" in ev and cur.get("shot") in P.SINGLE:
            assert cur["target"] == ev["speaker"], (ev, cur)


# ------------------------------------------------------------------ narration + formats


def test_narrator_lines_play_over_the_focus_character():
    lines = _lines(("narrator", 6000, "sad", "think"), ("raju", 1500, "shocked", "shocked"),
                   ("narrator", 2500, "happy", "laugh"))  # fmt: skip
    sc = {**SC, "lines": [{"speaker": "narrator", "focus": "raju"}, {"speaker": "raju"},
                          {"speaker": "narrator", "focus": "dadi"}]}  # fmt: skip
    scene = P.auto_scene(0, sc, lines, P._enum("pose"), P._enum("expression"))
    errs = scene_check.check_scene(scene, characters={"dadi", "raju"}, locations={"living_room"},
                                   lines={ln.key: ln.duration_ms for ln in lines})  # fmt: skip
    assert errs == []
    tl = scene["timeline"]
    assert [e["speaker"] for e in tl if "line" in e] == ["narrator", "raju", "narrator"]
    acted = [e["pose"] for e in tl if isinstance(e.get("pose"), dict)]
    assert acted[0] == {"char": "raju", "pose": "think", "expression": "sad"}
    assert acted[1]["char"] == "dadi"
    assert all(e["camera"].get("target") in ("dadi", "raju") for e in tl if "camera" in e)


def test_screenplay_accepts_narration_but_not_unknown_speakers():
    ok = {"location": "living_room", "time": "night", "cast": ["raju"],
          "lines": [{"speaker": "narrator", "focus": "raju", "text": "x", "emotion": "sad", "action": "think"}]}  # fmt: skip
    args = ({"raju"}, {"living_room"}, P._enum("expression"), P._enum("pose"))
    assert P._scene_errors(ok, 0, *args) == []
    bad = json.loads(json.dumps(ok))
    bad["lines"][0]["focus"] = "dadi"
    assert any("focus" in e for e in P._scene_errors(bad, 0, *args))
    bad["lines"][0] = {**ok["lines"][0], "speaker": "ghost"}
    assert any("narrator" in e for e in P._scene_errors(bad, 0, *args))


def test_hidden_identity_format_rotates_its_axes_instead_of_blocking_the_formula():
    past = [{"title": "ep1", "format": "hidden_identity", "true_identity": "company owner", "bullies": "mother-in-law",
             "reveal_device": "staff bow", "setting": "wedding", "ending_type": "forgiveness",
             "premise_type": "hidden identity", "logline": "A billionaire in disguise is humiliated by his wife."}]  # fmt: skip
    new = {"title": "ep2", "true_identity": "army officer", "bullies": "brother-in-law", "reveal_device": "a convoy",
           "setting": "birthday party", "ending_type": "lesson taught", "premise_type": "hidden identity",
           "logline": "A decorated officer in disguise is mocked by his brother-in-law at a party."}  # fmt: skip
    assert originality.check(new, past, fmt="hidden_identity")["ok"]
    assert not originality.check(new, past, fmt="family")[
        "ok"
    ]  # outside the format the formula is still rationed
    same = {**new, "true_identity": "Company Owner"}
    r = originality.check(same, past, fmt="hidden_identity")
    assert not r["ok"] and any("true identity" in x for x in r["reasons"])


def test_narrator_voice_and_story_format_api(api, fake):
    lib = api.get("/api/story/library").json()
    assert (
        lib["narrator"]["speaker"] == "shubh_hi_stories_dramatic"
        and lib["default_format"] == "first_person_mystery"  # the channel mix (decision #189)
    )
    r = api.put("/api/story/narrator", json={"voice": {"model": "bulbul:v3", "speaker": "aditya"}})
    assert r.status_code == 200
    assert api.get("/api/story/library").json()["narrator"]["speaker"] == "aditya"
    assert (
        api.put(
            "/api/story/narrator", json={"voice": {"model": "bulbul:v3", "speaker": "nobody"}}
        ).status_code
        == 422
    )
    assert api.post("/api/story/characters/narrator/audition", json={}).status_code == 200
    bad = {"slug": "narrator", "name": "N", "traits": dict(library.STARTER_CAST[0][2])}
    assert api.put("/api/story/characters", json=bad).status_code == 422
    st = api.post("/api/story/stories", json={"target_s": 30}).json()
    assert st["format"] == "first_person_mystery"
    assert api.post("/api/story/stories", json={"target_s": 30, "format": "soap"}).status_code == 422
    r = api.patch(f"/api/story/stories/{st['id']}", json={"target_s": 30, "format": "family"})
    assert r.json()["format"] == "family"


def test_narration_that_says_someone_walks_in_stages_the_entrance():
    lines = _lines(("narrator", 3000, "neutral", "stand"), ("narrator", 4000, "neutral", "bow"),
                   ("raju", 1500, "shocked", "shocked"), ("narrator", 3000, "sad", "walk"))  # fmt: skip
    sc = {**SC, "lines": [{"speaker": "narrator", "focus": "dadi"}, {"speaker": "narrator", "focus": "raju", "enters": ["raju"]},
                          {"speaker": "raju"}, {"speaker": "narrator", "focus": "raju", "exits": ["raju"]}]}  # fmt: skip
    scene = P.auto_scene(0, sc, lines, P._enum("pose"), P._enum("expression"))
    durs = {ln.key: ln.duration_ms for ln in lines}
    assert (
        scene_check.check_scene(scene, characters={"dadi", "raju"}, locations={"living_room"}, lines=durs)
        == []
    )
    raju = next(e for e in scene["cast"] if e["char"] == "raju")
    second = next(e["t"] for e in scene["timeline"] if e.get("line") == "s01_l02")
    assert raju["enter"] in ("left", "right") and 0 < raju["enter_at"] <= second
    exits = [e for e in scene["timeline"] if "move" in e]
    assert len(exits) == 1 and not 0 <= exits[0]["move"]["to_x"] <= 1
    # an LLM director that forgets the entrance gets it back
    llm = json.loads(json.dumps(scene))
    for e in llm["cast"]:
        e.pop("enter", None), e.pop("enter_at", None)
    llm["timeline"] = [e for e in llm["timeline"] if "move" not in e]
    fixed = P.keep_staging(llm, scene)
    assert next(e for e in fixed["cast"] if e["char"] == "raju")["enter_at"] == raju["enter_at"]
    assert any("move" in e for e in fixed["timeline"])


def test_long_episodes_are_written_in_parts():
    beats = [{"name": f"b{i}", "seconds": 120} for i in range(10)]  # 20 minutes
    parts = P._parts(beats, 1200)
    assert len(parts) == 5 and sum(s for _, s in parts) == 1200
    assert sum(len(b) for b, _ in parts) == 10
    assert len(P._parts(beats[:2], 180)) == 1
    tail = P._parts([*beats[:4], {"name": "x", "seconds": 30}], 510)
    assert len(tail) == 2 and tail[-1][1] == 270


# ------------------------------------------------------------------ publish pack


def _published_story(db, tmp_path):
    """A 34-second 'final' episode: one scene, 10 lines of 3 s every 3.2 s (narrator and two characters)."""
    import subprocess

    from app.storystudio.models import StoryScene

    library.seed(db)
    speakers = [
        "narrator",
        "kamla",
        "narrator",
        "vikram",
        "narrator",
        "kamla",
        "narrator",
        "vikram",
        "narrator",
        "kamla",
    ]
    sc = {**SC, "cast": ["kamla", "vikram"], "lines": [
        {"speaker": s, "text": f"लाइन नंबर {i}", "emotion": "neutral", "action": "stand",
         **({"focus": "vikram"} if s == "narrator" else {})} for i, s in enumerate(speakers)]}  # fmt: skip
    st = Story(title="निकम्मा दामाद", target_s=34, stages=P.initial_stages(), meta={}, screenplay={"scenes": [sc]},
               premise={"title": "x", "logline": "y", "cast": ["kamla", "vikram"]})  # fmt: skip
    db.add(st)
    db.flush()
    P.sync_lines(db, st)
    for ln in db.query(StoryLine).filter_by(story_id=st.id):
        ln.duration_ms, ln.status = 3000, "done"
    tl = [{"t": i * 3200, "line": f"s01_l{i + 1:02d}", "speaker": s} for i, s in enumerate(speakers)]
    db.add(StoryScene(story_id=st.id, index=0, scene_json={"duration_ms": 34000, "timeline": tl}))
    video = tmp_path / "final.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=320x180:rate=10", "-f", "lavfi",
                    "-i", "sine=frequency=300", "-t", "34", "-shortest", "-c:v", "libx264", "-preset", "ultrafast",
                    "-c:a", "aac", str(video)], check=True)  # fmt: skip
    st.final_key = P._put(P._key(st, "final.mp4"), video)
    for s in P.STAGES[:-1]:
        P.mark(st, s, "approved")
    P.mark(st, "publish", "ready")
    db.commit()
    return st


PLAN = {
    "titles": [{"text": "जिसे निकम्मा कहा, वही निकला मालिक!", "ctr": 8, "why": "contrast"},
               {"text": "t2", "ctr": 7, "why": ""}, {"text": "t3", "ctr": 6, "why": ""}],
    "description": "सास ने दामाद को निकम्मा कहा…",
    "chapters": [{"line": 0, "title": "शुरुआत"}, {"line": 1, "title": "too close: dropped"},
                 {"line": 5, "title": "ताना"}],
    "tags": ["hindi kahani"], "hashtags": ["#hindikahani"],
    "thumbs": [{"idea": f"i{k}", "moment_line": k, "characters": ["vikram", "kamla"], "art": "a", "headline": "निकम्मा निकला मालिक!",
                "highlight": "मालिक!", "sub": "पूरी कंपनी उसकी!", "sub_side": "left"} for k in range(3)],
    "shorts": [{"from_line": 2, "to_line": 8, "title": "दामाद का सच #shorts", "hook": "सास के होश उड़े!"}],
}  # fmt: skip


def _fake_publish(monkeypatch, calls):
    import subprocess

    from app.kidsniche import providers as KX
    from app.storystudio import publish as PB

    def llm(db, st, stage, prompt, *, validate=None, **k):
        calls.append(prompt)
        if "Title to check" in prompt:
            return {
                "title_score": 6,
                "description_score": 5,
                "checks": [],
                "better_titles": ["b"],
                "description_fixes": [],
            }
        assert validate(PLAN) == []
        return json.loads(json.dumps(PLAN))

    def picture(prompt, refs, size="1536x1024"):
        calls.append(("image", len(refs)))
        return refs[0].read_bytes(), 0.04

    def still(page, w, h, out):
        calls.append(("still", w, h, page))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=red:s={w}x{h}", "-frames:v", "1",
                        str(out)], check=True)  # fmt: skip
        return out

    monkeypatch.setattr(P, "_llm", llm)
    monkeypatch.setattr(KX, "picture", picture)
    monkeypatch.setattr(PB, "_still", still)


def test_publish_pack_makes_titles_chapters_thumbnails_and_shorts(monkeypatch, tmp_path):
    import subprocess

    from app.storystudio import publish as PB

    calls: list = []
    _fake_publish(monkeypatch, calls)
    with get_sessionmaker()() as db:
        st = _published_story(db, tmp_path)
        tl, _ = PB.timeline(db, st)
        assert [ln["t"] for ln in tl[:3]] == [0.0, 3.2, 6.4] and tl[0]["speaker"] == "narrator"
        # a Short longer than a minute or shorter than 20 s is sent back
        assert PB.validate_plan({**PLAN, "shorts": [{"from_line": 0, "to_line": 2}]}, tl)
        P.run_publish(db, st)
        pub = st.meta["publish"]
        assert pub["title"] == PLAN["titles"][0]["text"] and len(pub["titles"]) == 3
        assert pub["chapters_text"].splitlines() == ["0:00 शुरुआत", "0:16 ताना"]  # first at 0:00, ≥10 s apart
        assert "⏱️ Chapters\n0:00" in PB.full_description(pub) and "#hindikahani" in PB.full_description(pub)
        assert len(pub["thumbs"]) == 3 and all(t["source"] == "ai" for t in pub["thumbs"])
        assert ("image", 3) in calls  # the moment + one close-up per character
        page = next(c[3] for c in calls if isinstance(c, tuple) and c[0] == "still" and c[1] == 1280)
        assert 'class="hl"' in page and "पूरी कंपनी उसकी!" in page
        assert st.meta["costs"]["publish"] == pytest.approx(0.12)
        (short,) = pub["shorts"]
        assert short["start"] == pytest.approx(6.1) and short["end"] - short["start"] <= PB.SHORT_MAX_S
        dims = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                               "-of", "csv=p=0", str(P._path(short["key"]))], capture_output=True, text=True).stdout  # fmt: skip
        assert dims.strip() == "1080,1920"
        # redoing only the thumbnails reuses the plan: no new planner call
        n = sum(isinstance(c, str) for c in calls)
        P.run_publish(db, st, only=["thumbs"])
        assert sum(isinstance(c, str) for c in calls) == n and len(st.meta["publish"]["thumbs"]) == 3


def test_publish_thumbnail_falls_back_to_the_video_frame(monkeypatch, tmp_path):
    from app.kidsniche import providers as KX
    from app.llm.errors import ErrorKind, LLMError

    calls: list = []
    _fake_publish(monkeypatch, calls)

    def broke(*a, **k):
        raise LLMError(ErrorKind.invalid, "the image model returned no picture (filtered)")

    monkeypatch.setattr(KX, "picture", broke)
    with get_sessionmaker()() as db:
        st = _published_story(db, tmp_path)
        P.run_publish(db, st, only=["text", "thumbs"])
        assert [t["source"] for t in st.meta["publish"]["thumbs"]] == ["frame"] * 3
        assert "shorts" not in st.meta["publish"]


def test_captions_for_a_short_are_clipped_to_its_window():
    from app.storystudio import publish as PB

    tl = [{"t": 0.0, "end": 3.0, "speaker": "narrator", "text": "एक {दिन}"},
          {"t": 3.2, "end": 6.2, "speaker": "kamla", "text": "निकम्मा!"},
          {"t": 9.0, "end": 12.0, "speaker": "narrator", "text": "बाहर"}]  # fmt: skip
    ass = PB.captions_ass(tl, 2.0, 8.0)
    ev = [ln for ln in ass.splitlines() if ln.startswith("Dialogue:")]
    assert ev == ["Dialogue: 0,0:00:00.00,0:00:01.00,N,,0,0,0,,एक (दिन)",
                  "Dialogue: 0,0:00:01.20,0:00:04.20,D,,0,0,0,,निकम्मा!"]  # fmt: skip


def test_publish_api_edits_and_checks(api, monkeypatch, tmp_path):
    calls: list = []
    _fake_publish(monkeypatch, calls)
    with get_sessionmaker()() as db:
        st = _published_story(db, tmp_path)
        sid = str(st.id)
        assert api.put(f"/api/story/stories/{sid}/publish", json={"title": "x"}).status_code == 409
        P.run_publish(db, st, only=["text", "thumbs"])
    out = api.get(f"/api/story/stories/{sid}").json()["publish"]
    assert out["title"] == PLAN["titles"][0]["text"] and out["thumbs"][0]["download"]
    assert out["full_description"].startswith(PLAN["description"])
    r = api.put(
        f"/api/story/stories/{sid}/publish", json={"title": "नया टाइटल", "thumb": 2, "tags": [" a ", ""]}
    )
    assert r.status_code == 200
    assert (r.json()["publish"]["title"], r.json()["publish"]["thumb"], r.json()["publish"]["tags"]) == (
        "नया टाइटल",
        2,
        ["a"],
    )
    assert api.put(f"/api/story/stories/{sid}/publish", json={"thumb": 2}).status_code == 200
    chk = api.post(
        f"/api/story/stories/{sid}/publish/check", json={"title": "नया टाइटल", "description": "d"}
    ).json()
    assert chk["title_score"] == 6 and chk["title"] == "नया टाइटल"
    assert api.get(f"/api/story/stories/{sid}").json()["publish"]["check"]["title_score"] == 6


# ------------------------------------------------------------------ painted characters (sprites)


def _figure_png(w=300, h=450, body=(180, 40, 50), shadow=True, mouth=None) -> bytes:
    """A flat green picture with a figure on it (and a green ground shadow under the feet, like the model draws)."""
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (w, h), (0, 255, 0))
    d = ImageDraw.Draw(im)
    if shadow:
        d.ellipse((80, 400, 220, 430), fill=(0, 190, 20))
    d.ellipse((120, 40, 180, 110), fill=(230, 180, 140))  # head
    d.rectangle((110, 110, 190, 420), fill=body)  # body to the feet
    if mouth:
        d.rectangle((140, 90, 160, 100), fill=mouth)
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


def test_sprite_keying_cuts_the_figure_and_drops_the_ground_shadow():
    from app.storystudio import sprites as SP

    fig, ax = SP.key_figure(_figure_png())
    assert fig.mode == "RGBA"
    assert abs(fig.width - 81) <= 4 and abs(fig.height - 381) <= 6  # the shadow's width is not part of it
    assert 0.4 < ax < 0.6
    assert fig.getpixel((2, fig.height - 3))[3] > 200  # the feet stay


def test_mouth_twin_patches_only_the_head_band():
    from app.storystudio import sprites as SP

    base, twin = _figure_png(), _figure_png(body=(20, 20, 200), mouth=(60, 0, 0))
    out = SP.patch_mouth(base, twin)
    assert out is not None
    cx = out.width // 2
    assert out.getpixel((cx, out.height - 20))[:3] == (180, 40, 50)  # the body is the base's
    assert any(out.getpixel((cx, y))[:3] == (60, 0, 0) for y in range(40, 70))  # the mouth is the twin's
    misaligned = _figure_png(w=300, h=450, body=(20, 20, 200))
    from PIL import Image

    big = Image.open(io.BytesIO(misaligned)).crop((0, 0, 300, 300)).resize((300, 450))
    buf = io.BytesIO()
    big.save(buf, "PNG")
    assert SP.patch_mouth(base, buf.getvalue()) is None


def test_scene_asks_for_the_poses_it_shows_and_falls_back_to_near_ones():
    from app.storystudio import sprites as SP

    sc = {"cast": [{"char": "kamla", "pose": "stand", "expression": "neutral", "enter": {"from": "left"}},
                   {"char": "raju", "pose": "stand", "expression": "sad"}],
          "timeline": [{"t": 0, "line": "l1", "speaker": "kamla", "expression": "angry"},
                       {"t": 900, "pose": {"char": "kamla", "pose": "point"}}]}  # fmt: skip
    k = SP.needed(sc, "kamla")
    assert {"stand", "angry", "angry_open", "point", "point_open", "walk1", "walk2"} <= k
    assert not any(x.endswith("_open") for x in SP.needed(sc, "raju"))  # raju never speaks
    assert SP.resolve({"stand", "angry", "angry_open"}, {"angry_open"}) == {"angry", "angry_open"}
    assert SP.resolve({"stand"}, {"laugh"}) == {"stand"}


class FakeArtist:
    def __init__(self, fail: set[str] = frozenset()):
        self.cost, self.calls, self.fail = 0.0, [], fail

    def draw_base(self, c, ref):
        self.calls.append((c.slug, "stand", ref))
        self.cost += 0.04
        return {"key": f"{c.slug}/stand.webp", "raw": f"{c.slug}/stand.png", "w": 10, "h": 30, "ax": 0.5}

    def draw_pose(self, slug, key, base_raw):
        if key in self.fail:
            raise RuntimeError("model down")
        self.calls.append((slug, key, None))
        self.cost += 0.04
        return {"key": f"{slug}/{key}.webp", "raw": f"{slug}/{key}.png", "w": 10, "h": 30, "ax": 0.5}

    def draw_open(self, slug, key, pose_raw):
        self.calls.append((slug, f"{key}_open", None))
        self.cost += 0.04
        return {"key": f"{slug}/{key}_open.webp", "w": 10, "h": 30, "ax": 0.5}

    def read(self, key):
        return key.encode()


def test_characters_are_drawn_once_and_a_second_look_is_drawn_from_its_person():
    from app.storystudio import sprites as SP

    a = StoryCharacter(slug="aryan", name="Aryan", traits={"gender": "male", "age": "adult"}, bible={})
    b = StoryCharacter(slug="aryan_rich", name="Aryan", traits={"gender": "male", "age": "adult"},
                       bible={"same_person_as": "aryan"})  # fmt: skip
    art = FakeArtist(fail={"laugh"})
    want = {"aryan": {"stand", "angry", "angry_open", "laugh"}, "aryan_rich": {"stand"}}
    out = SP.ensure([b, a], want, art, budget_left=4.0, workers=1)
    assert set(out["aryan"]["sprites"]) == {"stand", "angry", "angry_open"}  # laugh failed: falls back later
    assert [c for c in art.calls if c[0] == "aryan_rich"][0][2] == b"aryan/stand.png"  # drawn from aryan
    # a second run with the art saved draws nothing
    a.bible, b.bible = {"art": out["aryan"]}, {"same_person_as": "aryan", "art": out["aryan_rich"]}
    again = FakeArtist(fail={"laugh"})
    SP.ensure([a, b], {"aryan": {"stand", "angry", "angry_open"}}, again, budget_left=4.0, workers=1)
    assert again.calls == []


def test_sprite_drawing_respects_the_budget():
    from app.storystudio import sprites as SP

    a = StoryCharacter(slug="aryan", name="Aryan", traits={}, bible={})
    art = FakeArtist()
    out = SP.ensure(
        [a], {"aryan": {"stand", "angry", "point", "laugh", "sad"}}, art, budget_left=0.13, workers=1
    )
    assert art.cost <= 0.13 + 1e-9
    assert "stand" in out["aryan"]["sprites"]


def test_appearance_keeps_facial_hair_rules():
    from app.storystudio import sprites as SP

    c = StoryCharacter(slug="v", name="Vikram", traits={"gender": "male", "age": "adult", "face": {"moustache": True},
                                                        "outfit": {"type": "suit", "color": "#1c2433"}}, bible={})  # fmt: skip
    text = SP.appearance(c)
    assert "NO beard" in text and "navy blue" in text and "suit" in text


def test_old_stories_keep_the_drawn_look(monkeypatch):
    st = Story(channel="story", title="t", target_s=60, budget_usd=4, stages=P.initial_stages(), meta={})
    assert not P.painted(st)
    st.meta = {"art_style": P.ART_STYLE}
    assert P.painted(st)


def test_sprite_keying_clears_background_enclosed_by_the_figure():
    """The model paints a sage green, not pure green; a gap between a cane and a leg is not reachable by the fill."""
    from PIL import Image, ImageDraw

    from app.storystudio import sprites as SP

    sage = (148, 186, 124)
    im = Image.new("RGB", (300, 450), sage)
    d = ImageDraw.Draw(im)
    d.rectangle((100, 60, 220, 120), fill=(200, 120, 60))  # shoulders and an arm reaching to the cane
    d.rectangle((100, 120, 150, 420), fill=(240, 240, 230))  # the body
    d.rectangle((210, 120, 220, 420), fill=(90, 50, 30))  # the cane
    d.rectangle((100, 415, 220, 420), fill=(60, 40, 30))  # the floor line joins cane and feet: a closed hole
    buf = io.BytesIO()
    im.save(buf, "PNG")
    fig, _ = SP.key_figure(buf.getvalue())
    assert fig.getpixel((80, 150))[3] == 0  # inside the hole (x 180 in the picture)
    assert fig.getpixel((20, 150))[3] > 200  # the body stays


def test_painted_scenes_dissolve_and_a_new_place_opens_on_the_set():
    sc = {"scene_id": "s1", "location": {"asset": "mansion_hall", "time": "noon"}, "duration_ms": 5000,
          "cast": [{"char": "a", "x": 0.5, "facing": "left", "enter": "left"}],
          "timeline": [{"t": 0, "camera": {"shot": "medium"}}, {"t": 700, "line": "l1", "speaker": "a"},
                       {"t": 4600, "transition": "fade", "duration": 400}]}  # fmt: skip
    s = P.painted_staging(sc, establish=True)
    assert s["duration_ms"] == 5000 + P.LEAD_MS
    assert not any("transition" in e for e in s["timeline"])  # dissolves join the scenes instead
    assert s["timeline"][0]["camera"]["shot"] == "wide" and s["cast"][0]["enter_at"] == P.LEAD_MS
    assert next(e for e in s["timeline"] if "line" in e)["t"] == 700 + P.LEAD_MS
    assert P.painted_staging(sc, establish=False)["duration_ms"] == 5000
    st = Story(channel="story", title="t", target_s=60, budget_usd=4, stages=P.initial_stages(),
               meta={"art_style": "painted"})  # fmt: skip
    other = {**sc, "location": {"asset": "office", "time": "noon"}}
    assert P.scene_joins(st, [sc, sc, other]) == [0, P.JOIN_SAME, P.JOIN_NEW]
    assert P.scene_starts(st, [sc, sc, other]) == [0, 5000 - P.JOIN_SAME, 10000 - P.JOIN_SAME - P.JOIN_NEW]
    st.meta = {}
    assert P.scene_starts(st, [sc, sc, other]) == [0, 5000, 10000]


def test_extras_are_sent_only_when_drawn():
    from app.storystudio import sprites as SP
    from app.storystudio.models import StoryLocation

    loc = StoryLocation(slug="car_showroom", name="x", template="office", params={})
    plan = SP.extras_plan(loc)
    assert plan and any(e.get("speed") for e in plan)
    first = plan[0]["desc"]
    loc.params = {"extras_art": {first: {"stand": {"key": "k", "w": 10, "h": 30, "ax": 0.5}}}}
    out = SP.extras_assets(loc, lambda k: b"img")
    assert len(out) == 1 and set(out[0]["sprites"]) == {"stand"}
    loc.params = {"extras": False}
    assert SP.extras_plan(loc) == []


def test_budget_can_be_raised_for_one_episode(api):
    sid = api.post("/api/story/stories", json={"target_s": 60, "brief": "b"}).json()["id"]
    r = api.put(f"/api/story/stories/{sid}/budget", json={"budget_usd": 5})
    assert r.status_code == 200 and r.json()["budget_usd"] == 5
    assert api.put(f"/api/story/stories/{sid}/budget", json={"budget_usd": 0}).status_code == 422
    assert api.get(f"/api/story/stories/{sid}").json()["brief"] == "b"  # nothing else changes


def test_backdrop_letterbox_bars_are_trimmed():
    from PIL import Image, ImageDraw

    from app.storystudio import backdrops

    im = Image.new("RGB", (420, 180), (230, 220, 200))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, 419, 14), fill=(12, 12, 12))
    d.rectangle((0, 166, 419, 179), fill=(10, 10, 10))
    d.rectangle((150, 60, 260, 150), fill=(40, 60, 160))  # a dark-ish thing on the set stays
    buf = io.BytesIO()
    im.save(buf, "PNG")
    out = Image.open(io.BytesIO(backdrops.trim_bars(buf.getvalue())))
    assert out.width == 420 and 140 <= out.height <= 152
    assert min(out.convert("L").getpixel((5, 0)), out.convert("L").getpixel((5, out.height - 1))) > 100
    clean = io.BytesIO()
    Image.new("RGB", (420, 180), (230, 220, 200)).save(clean, "PNG")
    assert backdrops.trim_bars(clean.getvalue()) == clean.getvalue()


def test_hand_point_finds_the_outstretched_hand():
    from PIL import Image, ImageDraw

    from app.storystudio import sprites as SP

    im = Image.new("RGBA", (200, 400), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((40, 20, 100, 390), fill=(200, 100, 80, 255))  # the body
    d.rectangle((100, 170, 190, 185), fill=(220, 170, 140, 255))  # an arm held out to the right
    hx, hy = SP.hand_point(im)
    assert hx > 0.9 and 0.4 < hy < 0.48


def test_director_must_describe_the_painted_props_it_places():
    d = {
        "scene_id": "s1",
        "props": [{"asset": "white_car", "x": 0.3}, {"asset": "glass", "x": 0, "held_by": "a"}],
        "visuals": [{"line": "l1", "show": ["the car"]}],
        "new_props": {"glass": {"desc": "a glass of water"}},
    }
    errs = P.prop_errors(d, {"tea_stall"}, paint=True)
    assert len(errs) == 1 and "white_car" in errs[0]
    assert P.prop_errors(d, {"white_car"}, paint=True) == []
    scene, visuals, new = P.director_parts(d)
    assert "visuals" not in scene and "new_props" not in scene and visuals and "glass" in new
    assert P.prop_errors({"props": [{"asset": "glass", "x": 0}], "new_props": {"glass": {"desc": "g"}}},
                         {"chai_cup"}, paint=False)  # drawn stories: flat props only  # fmt: skip
    assert P.prop_errors({"new_props": {"Bad Name": {"desc": "x"}}}, set(), paint=True)


def test_new_props_join_the_library_and_are_drawn_once_within_budget(monkeypatch):
    from app.storystudio import sprites as SP
    from app.storystudio.models import StoryProp

    db = get_sessionmaker()()
    st = Story(channel="props-test", title="t", target_s=60, budget_usd=4, stages=P.initial_stages(),
               meta={"art_style": "painted"})  # fmt: skip
    db.add(st)
    db.flush()
    lib = {p.slug: p for p in P.props_of(db, st.channel)}
    P.add_props(db, st, {"white_car": {"desc": "a white sedan", "size": 9, "shape": "wide"},
                         "unused": {"desc": "never placed"}}, {"white_car"}, lib)  # fmt: skip
    rows = P.props_of(db, st.channel)
    assert (
        [p.slug for p in rows] == ["white_car"]
        and rows[0].size == SP.PROP_SIZE[1]
        and rows[0].shape == "wide"
    )

    class Art:
        def __init__(self):
            self.cost, self.calls = 0.0, []

        def draw_prop(self, slug, desc, shape):
            self.calls.append(slug)
            self.cost += 0.04
            return {"key": f"props/{slug}.webp", "w": 300, "h": 120, "ax": 0.5}

    a = Art()
    rows.append(StoryProp(channel=st.channel, slug="glass", desc="a glass", size=0.09, shape="tall", art={}))
    out = SP.ensure_props(rows, a, budget_left=0.05, workers=1)
    assert len(out) == 1 and a.cost <= 0.05  # only one fits
    rows[0].art = out.get("white_car") or out.get("glass")
    assets = SP.props_assets(rows, {"white_car", "glass"}, lambda k: b"img")
    assert len(assets) == 1 and next(iter(assets.values()))["size"] in (2.5, 0.09)
    db.rollback()
    db.close()


def test_painted_director_prompt_asks_to_show_what_is_said():
    sc = {"location": "car_showroom", "time": "noon", "cast": ["a"], "lines": []}
    painted = P.PR.scene_json(
        sc, [], {}, "stand", "neutral", "chai_cup", "", library="white_car: a white sedan (size 0.75)"
    )
    assert "SHOW WHAT IS SAID" in painted and "white_car" in painted and "new_props" in painted
    drawn = P.PR.scene_json(sc, [], {}, "stand", "neutral", "chai_cup", "")
    assert "SHOW WHAT IS SAID" not in drawn and "only these): chai_cup" in drawn


def test_prop_green_ground_shadow_is_cleared():
    from PIL import Image, ImageDraw

    from app.storystudio import sprites as SP

    im = Image.new("RGBA", (300, 200), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((40, 40, 260, 150), fill=(20, 20, 24, 255))  # a black car body
    d.ellipse((20, 140, 280, 190), fill=(45, 70, 42, 255))  # the dark green shadow under it
    d.rectangle((40, 140, 260, 150), fill=(20, 20, 24, 255))
    out = SP.drop_green(im)
    assert out.height <= 115  # the shadow is gone and the picture cropped to the car
    assert out.getpixel((out.width // 2, 50))[3] == 255


# ------------------------------------------------------------------ hero moments (no paid calls: the model is faked)


class _Ln:
    def __init__(self, key, speaker, ms, text="..."):
        self.key, self.speaker, self.duration_ms, self.text = key, speaker, ms, text


def _hero_scenes():
    return [
        {"timeline": [{"t": 0, "line": "a"}, {"t": 7000, "line": "b"}, {"t": 9000, "camera": {"shot": "close"}},
                      {"t": 20000, "line": "c"}]},
        {"timeline": [{"t": 500, "line": "d"}]},
    ]  # fmt: skip


def _hero_lines():
    return {"a": _Ln("a", "narrator", 6000), "b": _Ln("b", "narrator", 8000), "c": _Ln("c", "aryan", 9000),
            "d": _Ln("d", "narrator", 7000)}  # fmt: skip


def test_hero_candidates_are_long_narration_lines_without_a_camera_move():
    from app.storystudio import hero as H

    got = [c["id"] for c in H.candidates(_hero_scenes(), _hero_lines())]
    assert got == ["a", "d"]  # b: a camera move under the clip; c: dialogue (lip-sync)


def test_hero_plan_is_checked():
    from app.storystudio import hero as H

    ok = {"moments": [{"line": "a", "prompt": "slow push in", "big": True}, {"line": "d", "prompt": "x"}]}
    assert H.check_plan(ok, {"a", "d"}, 6) == []
    bad = {"moments": [{"line": "zz", "prompt": "p", "big": True}, {"line": "a", "prompt": "", "big": True}]}
    errs = H.check_plan(bad, {"a"}, 1)
    assert any("at most 1" in e for e in errs) and any("candidate" in e for e in errs)
    assert any("prompt" in e for e in errs) and any("one moment may be big" in e for e in errs)


def test_hero_moments_are_drawn_once_within_budget_and_spliced(tmp_path, monkeypatch):
    from app.storystudio import hero as H

    class Row:
        def __init__(self, i, sc):
            self.index, self.scene_json, self.final_key = i, sc, f"s{i}/final.mp4"

    class St:
        meta, cost_usd, budget_usd = {}, 1.0, 1.4

    rows = [Row(i, sc) for i, sc in enumerate(_hero_scenes())]
    store, made, spliced, spent, plans = {}, [], [], [], []
    monkeypatch.setattr(H, "make_clip", lambda frame, prompt, big: made.append((prompt, big)) or b"mp4")

    def put(k, p):
        store[k] = p.read_bytes()
        return k

    def record(c):
        spent.append(c)
        st.cost_usd += c

    def plan(cands, n):
        plans.append(n)
        return [{"line": "a", "prompt": "tears", "big": True}, {"line": "d", "prompt": "smile", "big": False}]

    st = St()
    kw = {
        "path": lambda k: tmp_path / k.replace("/", "_"),
        "put": put,
        "key": lambda *p: "/".join(p),
        "ffmpeg": None,
        "frame_at": lambda v, t: b"jpg",
        "plan": plan,
        "record": record,
    }
    monkeypatch.setattr(
        H, "splice", lambda v, clips, out, ff: spliced.append((v.name, clips)) or out.write_bytes(b"v")
    )
    path = kw["path"]
    for r in rows:
        path(r.final_key).write_bytes(b"render")
    H.apply(st, rows, _hero_lines(), **kw)
    assert made == [("tears", True)]  # Kling $0.35 fits; the second ($0.18) would pass the $1.40 budget
    assert spent == [H.usd(True)] and len(spliced) == 1
    assert H.final_for(st.meta, 0, "s0/final.mp4", path) == "scene01/final-hero.mp4"
    assert H.final_for(st.meta, 1, "s1/final.mp4", path) == "s1/final.mp4"

    st.budget_usd = 2.0  # raised: only the missing clip is made; the plan is not asked for again
    H.apply(st, rows, _hero_lines(), **kw)
    assert made == [("tears", True), ("smile", False)] and plans == [6] and len(spliced) == 2
    H.apply(st, rows, _hero_lines(), **kw)  # nothing new: no clip, no splice
    assert len(made) == 2 and len(spliced) == 2

    import os

    p0 = path("s0/final.mp4")  # scene 1 is rendered again under the same key: its clip and splice are redone
    os.utime(p0, ns=(p0.stat().st_atime_ns, p0.stat().st_mtime_ns + 10**9))
    assert H.final_for(st.meta, 0, "s0/final.mp4", path) == "s0/final.mp4"
    st.budget_usd = 3.0
    H.apply(st, rows, _hero_lines(), **kw)
    assert made[-1] == ("tears", True) and len(made) == 3 and len(spliced) == 3
    assert H.final_for(st.meta, 0, "s0/final.mp4", path) == "scene01/final-hero.mp4"


def test_hero_splice_overlays_the_clip_and_keeps_the_audio(tmp_path):
    import subprocess

    from app.storystudio import hero as H

    def ff(*a):
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *a], check=True)  # noqa: S603, S607

    base, clip, out = tmp_path / "b.mp4", tmp_path / "c.mp4", tmp_path / "o.mp4"
    ff("-f", "lavfi", "-i", "color=c=blue:s=1920x1080:r=30:d=8", "-f", "lavfi", "-i", "sine=d=8",
       "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(base))  # fmt: skip
    ff(
        "-f",
        "lavfi",
        "-i",
        "color=c=red:s=1280x720:r=24:d=5",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        str(clip),
    )
    H.splice(base, [(clip, 1.0)], out, ff)

    def px(t):
        r = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", str(t), "-i", str(out), "-frames:v", "1",  # noqa: S603, S607
                            "-vf", "scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True)  # fmt: skip
        return tuple(r.stdout[:3])

    assert px(0.5)[2] > 150 and px(3.0)[0] > 150 and px(7.5)[2] > 150  # blue, red clip, blue again
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(out)],  # noqa: S603, S607
                           capture_output=True, text=True, check=True).stdout.split()  # fmt: skip
    assert probe.count("audio") == 1


def test_director_prompt_does_not_repeat_the_spoken_words():
    sc = {
        "location": "showroom",
        "lines": [{"speaker": "narrator", "text": "बहुत लंबी बात", "focus": "dadaji"}],
    }
    b = P._compact(P._brief(sc))
    assert "बहुत" not in b and '"focus":"dadaji"' in b and sc["lines"][0]["text"]


def test_painted_props_are_things_without_writing_and_never_float():
    def errs(new, props, sizes=None):
        return P.prop_errors({"new_props": new, "props": props}, {"counter", "files"}, True, sizes or {})

    sizes = {"counter": 0.6, "files": 0.06}
    person = {"tea_stall": {"desc": "a tea stall with a thin tea seller pouring chai", "size": 1.2}}
    assert any("never a person" in e for e in errs(person, [{"asset": "tea_stall", "x": 0.5}]))
    sign = {"bank_door": {"desc": "a glass door with a sign reading BANK", "size": 1.2}}
    assert any("no writing" in e for e in errs(sign, [{"asset": "bank_door", "x": 0.5}]))
    ok = {"tea_stall": {"desc": "a roadside tea stall with a kettle and glasses", "size": 1.2}}
    assert errs(ok, [{"asset": "tea_stall", "x": 0.5}]) == []
    floating = [{"asset": "counter", "x": 0.5}, {"asset": "files", "x": 0.5, "y": 0.7}]
    assert any("float" in e for e in errs({}, floating, sizes))
    resting = [{"asset": "counter", "x": 0.5}, {"asset": "files", "x": 0.5, "on": "counter"}]
    assert errs({}, resting, sizes) == []
    assert any(
        "'on'" in e for e in errs({}, [{"asset": "files", "x": 0.5, "on": "counter"}], sizes)
    )  # no counter
    wall = [{"asset": "files", "x": 0.5, "y": 0.3}]
    assert errs({}, wall, sizes) == []


def test_illustrated_storyboard_covers_every_line_in_order_and_times_the_shots():
    from app.storystudio import illustrated as IL

    ids, ms = ["a", "b", "c"], {"a": 4000, "b": 9000, "c": 5000}
    ok = {"shots": [{"lines": ["a"], "characters": ["vikram"], "camera": "wide", "picture": "queue turns to look"},
                    {"lines": ["b", "c"], "characters": [], "camera": "close", "picture": "inside the cabin"}]}  # fmt: skip
    assert IL.check_shots(ok, ids, {"vikram"}, {"a": 4000, "b": 5000, "c": 5000}) == []
    errs = IL.check_shots(ok, ids, {"vikram"}, ms)
    assert any("too long" in e for e in errs)  # b + c = 14 s
    bad = {"shots": [{"lines": ["b"], "characters": ["teller"], "camera": "pan", "picture": ""}]}
    errs = IL.check_shots(bad, ids, {"vikram"}, ms)
    assert any("unknown characters" in e for e in errs) and any("camera" in e for e in errs)
    assert any("picture" in e for e in errs) and any("exactly one shot" in e for e in errs)
    span = IL.timing(ok["shots"], {"a": 2500, "b": 9000, "c": 18000}, 25000)
    assert span == [(0, 9000), (9000, 25000)]  # the first shot opens the scene; the last runs to its end


def test_illustrated_picture_prompt_names_references_and_forbids_text():
    from app.storystudio import illustrated as IL

    shot = {
        "characters": ["vikram", "aryan"],
        "camera": "medium",
        "picture": "Aryan flicks a coin at Vikram.",
    }
    p = IL.picture_prompt(
        shot, {"vikram": "Vikram", "aryan": "Aryan"}, {"vikram": "grey shirt"}, "a bank hall", True
    )
    assert "Vikram = reference 1" in p and "Aryan = reference 2" in p and "grey shirt" in p
    assert "last reference picture (a bank hall)" in p and "No text" in p


def test_illustrated_flashback_asks_for_the_younger_look_not_todays_clothes():
    from app.storystudio import illustrated as IL

    shot = {"characters": ["vikram"], "camera": "wide", "flashback": True,
            "picture": "Vikram at 20, slim, in a worn shirt, gathers his papers."}  # fmt: skip
    p = IL.picture_prompt(shot, {"vikram": "Vikram"}, {"vikram": "navy suit"}, "a street", False)
    assert "FLASHBACK" in p and "navy suit" not in p and "age and clothes as described" in p
    shot["flashback"] = False
    assert "FLASHBACK" not in IL.picture_prompt(
        shot, {"vikram": "Vikram"}, {"vikram": "navy suit"}, "", False
    )


def test_illustrated_today_shot_is_drawn_as_the_present_day():
    from app.storystudio import illustrated as IL

    shot = {
        "characters": [],
        "camera": "wide",
        "today": True,
        "picture": "A child asleep under a quilt by a heater.",
    }
    p = IL.picture_prompt(shot, {}, {}, "1920 courtyard", False)
    assert "PRESENT-DAY" in p and "FLASHBACK" not in p and "1920 courtyard" not in p
    assert "PRESENT-DAY" not in IL.picture_prompt({**shot, "today": False}, {}, {}, "", False)


def test_a_picture_inside_a_blank_border_is_caught():
    from PIL import Image, ImageDraw

    from app.storystudio import illustrated as IL

    def jpg(im):
        buf = io.BytesIO()
        im.save(buf, "JPEG")
        return buf.getvalue()

    scene = (
        Image.effect_noise((48, 32), 80).convert("RGB").resize((1536, 1024), Image.NEAREST)
    )  # coarse detail
    framed = Image.new("RGB", (1536, 1024), "white")
    framed.paste(scene.resize((1300, 700)), (118, 160))
    lines = scene.copy()
    ImageDraw.Draw(lines).rectangle((0, 0, 1536, 40), fill="navy")  # a flat sky on top only is not a border
    assert IL.boxed(jpg(framed))
    assert not IL.boxed(jpg(scene)) and not IL.boxed(jpg(lines))


def test_new_stories_are_illustrated_and_still_use_painted_art():
    from types import SimpleNamespace

    st = SimpleNamespace(meta={"art_style": P.ART_STYLE})
    assert P.ART_STYLE == "illustrated" and P.illustrated(st) and P.painted(st)
    assert not P.illustrated(SimpleNamespace(meta={"art_style": "painted"}))


def test_illustrated_storyboard_may_draw_either_look_of_a_person():
    from app.storystudio import illustrated as IL

    chars = {"vikram": 1, "vikram_ceo": 2, "aryan": 3, "assistant": 4}
    assert IL.with_looks(["vikram_ceo", "assistant"], chars) == ["vikram_ceo", "assistant", "vikram"]
    assert IL.with_looks(["aryan"], chars) == ["aryan"]


def test_purana_zamana_stories_use_only_their_period_cast_and_sets():
    from types import SimpleNamespace

    from app.storystudio.models import StoryCharacter, StoryLocation

    baba = StoryCharacter(slug="bhola_baba", bible={"use": "only in purana-zamana (history_life) episodes"})
    vikram = StoryCharacter(slug="vikram", bible={})
    hut, bank = StoryLocation(slug="mud_hut_1920"), StoryLocation(slug="bank_hall")
    old = SimpleNamespace(meta={"format": "history_life"})
    drama = SimpleNamespace(meta={"format": "hidden_identity"})
    assert P.for_story(old, [baba, vikram]) == [baba] and P.for_story(old, [hut, bank]) == [hut]
    assert P.for_story(drama, [baba, vikram]) == [vikram] and P.for_story(drama, [hut, bank]) == [bank]


def test_purana_zamana_prompts_ask_for_era_and_subject_and_judge_curiosity_not_twist():
    from app.storystudio import originality

    assert "history_life" in originality.FORMATS
    p = P.PR.premise(4, 600, "", "- bhola_baba", "", "", "history_life")
    assert '"era"' in p and '"subject"' in p and "purana zamana" in p and "Rotate genres" not in p
    assert "CURIOSITY" in P.PR.judge({}, 600, "history_life") and "CURIOSITY" not in P.PR.judge({}, 600)


def test_family_justice_format_rotates_its_own_axes_and_is_not_a_secret_owner_story():
    from app.storystudio import originality

    f = originality.FORMATS["family_justice"]
    assert f["allows"] == []  # the disguised-rich formula stays rare here
    p = P.PR.premise(4, 600, "", "- vikram", "", "", "family_justice")
    for axis in ("sub_type", "victim", "wrongdoers", "setting", "turning_point"):
        assert f'"{axis}"' in p
    assert "NOT a secret-owner story" in p and "Rotate genres" not in p
    past = [{"format": "family_justice", "victim": "poor widowed mother", "title": "x"}]
    r = originality.check({"victim": "poor widowed mother"}, past, fmt="family_justice")
    assert not r["ok"] and any("victim" in x for x in r["reasons"])


def test_thumbnail_rules_forbid_faceless_silhouettes():
    from app.storystudio import publish as PUB

    assert "never a silhouette" in P.PR.CTR_RULES
    assert "never a" in PUB.art_prompt({"art": "x"}, "a") and "silhouette" in PUB.art_prompt(
        {"art": "x"}, "a"
    )


def test_varied_pacing_keeps_hook_and_climax_fast_and_lets_the_middle_hold_longer():
    from app.storystudio import illustrated as IL

    total = 960_000
    assert IL.pace_of(300_000, total, None) == "fast"  # default: unchanged behaviour
    assert IL.pace_of(60_000, total, "varied") == "fast"  # the hook
    assert IL.pace_of(400_000, total, "varied") == "slow"  # the middle
    assert IL.pace_of(800_000, total, "varied") == "fast"  # the climax
    assert IL.pace_of(920_000, total, "varied") == "slow"  # the closing minute (moral/epilogue)
    shots = {"shots": [{"lines": ["a", "b"], "characters": [], "picture": "p", "camera": "wide"}]}
    ms = {"a": 7000, "b": 7000}
    assert IL.check_shots(shots, ["a", "b"], set(), ms) != []  # 14 s is too long at the fast pace
    assert IL.check_shots(shots, ["a", "b"], set(), ms, "slow") == []
    p = P.PR.illustrated_shots("t", "x", "-", "a [narrator, 7s] ...", 1, IL.PACES["slow"])
    assert "1-4" in p and "about 15 seconds" in p


def test_hero_moments_are_kept_for_the_climax():
    from app.storystudio import illustrated as IL

    total = 900_000
    assert IL.hero_room(30_000, total, 6, 0) == 2  # the hook may use two
    assert IL.hero_room(300_000, total, 4, 2) == 0  # the middle: early share used up
    assert IL.hero_room(700_000, total, 4, 2) == 4  # the climax gets the rest


def test_a_wedding_outfit_replaces_the_usual_clothes_in_its_scenes_only(monkeypatch):
    from types import SimpleNamespace

    from app.storystudio import illustrated as IL
    from app.storystudio import pipeline as PL

    outfits = [{"char": "vikram", "scenes": [6, 7], "look": "a cream sherwani", "key": "out.png"}]
    art = {"sprites": {"stand": {"raw": "stand.png"}}}
    chars = {s: SimpleNamespace(name=s.title()) for s in ("vikram", "vikram_ceo", "amma")}
    monkeypatch.setattr(IL.SP, "art_of", lambda c: art)
    monkeypatch.setattr(
        IL.SP, "appearance", lambda c: f"{c.name}: a man, wearing a grey shirt. Personality (x): calm"
    )
    monkeypatch.setattr(PL, "_path", lambda k: k)
    shot = {"characters": ["vikram_ceo", "vikram", "amma"]}
    refs, _, looks = IL.shot_people(shot, 6, chars, outfits)
    assert shot["characters"] == ["vikram", "amma"]  # one person, one look: no business suit at the wedding
    assert refs == ["out.png", "stand.png"]
    assert "cream sherwani" in looks["vikram"] and "grey shirt" not in looks["vikram"]
    assert "Personality" in looks["vikram"] and "grey shirt" in looks["amma"]
    assert IL.shot_people({"characters": ["vikram"]}, 3, chars, outfits)[0] == ["stand.png"]  # another scene
    back = {"characters": ["vikram"], "flashback": True}
    assert IL.shot_people(back, 6, chars, outfits)[0] == ["stand.png"]  # years earlier


def test_outfit_plan_is_checked():
    from app.storystudio import illustrated as IL

    ok = {"outfits": [{"char": "ananya", "scenes": [1, 2], "look": "a red bridal lehenga"}]}
    assert IL.check_outfits(ok, {"ananya"}, 3) == [] and IL.check_outfits({"outfits": []}, set(), 3) == []
    assert IL.check_outfits(ok, {"vikram"}, 3) and IL.check_outfits(ok, {"ananya"}, 2)
    assert IL.check_outfits({"outfits": ok["outfits"] * 2}, {"ananya"}, 3)  # two outfits in one scene
    assert "bride" in P.PR.story_outfits("t", "- a", "Scene 0: x")


def test_thumbnail_art_sits_below_the_banner():
    from app.storystudio import publish as PUB

    page = PUB.thumb_html("QQ==", "ये मेरी माँ हैं!", "माँ", "घमंड टूटा", "left")
    assert f"top:{PUB.HEAD_SHIFT}px" in page and 'class="back"' in page
    assert "exactly two arms" in PUB.art_prompt({"art": "x"}, "a")


def test_an_illustrated_story_speaks_at_once():
    sc = {"scene_id": "s1", "location": {"asset": "mansion_hall", "time": "noon"}, "duration_ms": 5000, "cast": [],
          "timeline": [{"t": 0, "camera": {"shot": "medium"}}, {"t": 700, "line": "l1", "speaker": "a"}]}  # fmt: skip
    s = P.painted_staging(sc, True, P.PICTURE_LEAD_MS)
    assert (
        next(e for e in s["timeline"] if "line" in e)["t"] <= 1200
        and s["duration_ms"] == 5000 + P.PICTURE_LEAD_MS
    )


def test_three_big_words_and_a_note_fit_the_evidence_thumbnail():
    import re

    from app.storystudio import publish as PB

    page = PB.evidence_html("", "असली चोर अपना", "अपना", "गुलाबी पर्ची", "right")
    size = int(re.search(r"font:900 (\d+)px", page).group(1))
    assert size * 1.2 * 3 + 110 <= PB.THUMB_H - 40
