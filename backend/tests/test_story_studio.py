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
    assert {c["slug"] for c in chars} >= {"dadi", "dadaji", "papa", "maa", "raju", "pinki"}
    speakers = [c["voice"]["speaker"] for c in chars]
    assert len(set(speakers)) == len(speakers)


def test_engine_bundle_is_served(api):
    r = api.get("/api/story/engine2d.js")
    assert r.status_code == 200 and "E2D" in r.text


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
