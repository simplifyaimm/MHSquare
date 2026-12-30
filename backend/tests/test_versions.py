"""Hinglish versions: the English shot list re-timed to a Hinglish narration, its scenes re-rendered with no AI call."""

import json
import uuid

from app.core.db import get_sessionmaker
from app.llm import client
from app.models import Asset, AssetKind, Project, ProjectStatus, Transcript
from app.services import versions as V
from app.services.storage import get_storage
from tests.test_generation_flow import fakes, ready_project  # noqa: F401 (fixtures)

# the same three ideas, said in Hinglish with different timing (the middle one takes longer)
HI_WORDS = [("Ye", 0, 200), ("Robin", 250, 700), ("hai.", 750, 1100), ("Kafka", 1600, 2000), ("ek", 2050, 2200),
            ("log", 2250, 2600), ("hota", 2650, 3000), ("hai,", 3050, 3400), ("bas.", 3500, 4200),
            ("Bas", 5000, 5300), ("itna", 5350, 5700), ("hi.", 5750, 6200)]  # fmt: skip
HI_DURATION = 7000


def test_starts_are_cleaned_and_shared_phrases_are_split():
    assert V.clean_starts([3, 2, "x", 9], 5, 6) == [1, 2, 2, 6, 6]  # shot 1 at 1, never down, within range
    segs = [{"n": 1, "start_ms": 0}, {"n": 2, "start_ms": 2000}, {"n": 3, "start_ms": 6000}]
    words = [{"start_ms": t} for t in (0, 500, 2000, 3100, 4000, 6000)]
    times = V.shot_times([1, 2, 2, 3], segs, words, 8000)
    assert times == [(0, 2000), (2000, 4000), (4000, 6000), (6000, 8000)]  # the split snaps to a word start
    tight = V.shot_times([1, 1, 1], [{"n": 1, "start_ms": 0}], [], 2100)
    assert all(b - a >= V.MIN_SHOT_MS for a, b in tight) and tight[-1][1] == 2100


def test_hinglish_version_retimes_the_english_shots_without_ai(fakes, ready_project, monkeypatch):  # noqa: F811
    llm, rend = fakes
    c, csrf, pid = ready_project
    h = {"X-CSRF-Token": csrf}
    assert (
        c.post(f"/api/projects/{pid}/versions", json={}, headers=h).status_code == 409
    )  # plan English first
    c.post(f"/api/projects/{pid}/plan", headers=h)
    assert c.post(f"/api/projects/{pid}/generate", json={}, headers=h).json()["queued"] == 3
    en = c.get(f"/api/projects/{pid}/shots").json()["shots"]

    r = c.post(f"/api/projects/{pid}/versions", json={"language": "hinglish"}, headers=h)
    assert r.status_code == 201, r.text
    v = r.json()
    assert v["language"] == "hinglish" and v["source_project_id"] == pid and v["name"].endswith("· Hinglish")
    assert v["ingest_settings"]["language"] == "hi" and v["status"] == "draft"
    again = c.post(f"/api/projects/{pid}/versions", json={"language": "hinglish"}, headers=h).json()
    assert again["id"] == v["id"]  # one Hinglish version per video
    assert c.get(f"/api/projects/{pid}").json()["versions"] == {"hinglish": v["id"]}

    with get_sessionmaker()() as db:  # the version finished ingest (no script of its own: it is optional)
        vp = db.get(Project, uuid.UUID(v["id"]))
        key = get_storage().new_key(vp.id, "wav")
        db.add(Asset(project_id=vp.id, kind=AssetKind.audio_final, storage_key=key, sha256="x", size=1,
                     mime="audio/wav", meta={"duration_ms": HI_DURATION}))  # fmt: skip
        db.add(Transcript(project_id=vp.id, version=2, is_final=True, text="",
                          words=[{"w": w, "start_ms": s, "end_ms": e} for w, s, e in HI_WORDS]))  # fmt: skip
        vp.status = ProjectStatus.ready
        db.commit()

    asked = []

    def matcher(alias, messages, *, system=None, **kw):
        if "ON-SCREEN TEXT" in system:  # the Hinglish review keeps every English screen here
            return json.dumps({"shots": []}), client.CallResult(alias=alias, cost_usd=0.001)
        asked.append(messages[0]["content"])
        assert "line up two narrations" in system
        return json.dumps({"starts": [1, 2, 4]}), client.CallResult(alias=alias, cost_usd=0.002)

    monkeypatch.setattr(client, "chat", matcher)
    assert c.post(f"/api/projects/{v['id']}/plan", headers=h).status_code == 202
    data = c.get(f"/api/projects/{v['id']}/shots").json()
    assert data["status"] == "planned", data["error"]
    shots = data["shots"]
    assert "1. Meet Robin." in asked[0] and "2. [1.6s] Kafka ek log hota hai," in asked[0]
    assert [(s["start_ms"], s["end_ms"]) for s in shots] == [(0, 1600), (1600, 5000), (5000, 7000)]
    assert [s["prompt"] for s in shots] == [s["prompt"] for s in en]  # same visuals, English on screen
    assert shots[1]["transcript_text"] == "Kafka ek log hota hai, bas."

    n_render = len(rend.requests)
    monkeypatch.setattr(client, "chat", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no AI call")))
    assert c.post(f"/api/projects/{v['id']}/generate", json={}, headers=h).json()["queued"] == 3
    data = c.get(f"/api/projects/{v['id']}/shots").json()
    assert [s["state"] for s in data["shots"]] == ["review"] * 3, [s["error"] for s in data["shots"]]
    reqs = rend.requests[n_render:]
    # each English scene plays at its new length: 1.5 s → 1.6 s, 2 s → 3.4 s, 1.5 s → 2 s
    assert [r["duration_ms"] for r in reqs] == [1600, 3400, 2000]
    assert [r["time_scale"] for r in reqs] == [round(1500 / 1600, 4), round(2000 / 3400, 4), 0.75]
    assert all(t["takes"][-1]["cost_usd"] == 0 for t in data["shots"])
    assert reqs[1]["js"] == rend.requests[1]["js"]  # the English scene's own code

    # an edited shot is generated normally (here: the AI writes a new scene)
    monkeypatch.setattr(client, "chat", llm.chat)
    s1 = data["shots"][1]
    c.patch(f"/api/shots/{s1['id']}", json={"prompt": "Card 'Kafka' with eyebrow 'LOG HAI'"}, headers=h)
    c.post(f"/api/shots/{s1['id']}/regenerate", json={}, headers=h)
    last = c.get(f"/api/projects/{v['id']}/shots").json()["shots"][1]["takes"][-1]
    assert last["cost_usd"] > 0 and rend.requests[-1].get("time_scale", 1.0) == 1.0

    # YouTube details for the version: Hinglish, from the English script when it has none of its own
    with get_sessionmaker()() as db:
        assert V.script_text(db, db.get(Project, uuid.UUID(v["id"]))) == V.script_text(
            db, db.get(Project, uuid.UUID(pid))
        )


def test_scribe_transcribes_hinglish_and_falls_back_to_an_older_model(tmp_path, monkeypatch):
    import httpx

    from app.llm import settings_store
    from app.services.ingest import transcribe as TR

    audio = tmp_path / "a.wav"
    audio.write_bytes(b"RIFF")
    sent = []

    def post(url, *, headers, data, files, timeout):
        sent.append(data["model_id"])
        assert (
            url == TR.SCRIBE_URL
            and headers == {"xi-api-key": "k-123"}
            and data["timestamps_granularity"] == "word"
        )
        if data["model_id"] == "scribe_v2":
            return httpx.Response(422, json={"detail": "invalid model_id"})
        return httpx.Response(200, json={"language_code": "hin", "words": [
            {"text": "Robin", "start": 0.0, "end": 0.4, "type": "word"}, {"text": " ", "type": "spacing"},
            {"text": "ChatGPT", "start": 0.5, "end": 1.0, "type": "word"},
            {"text": "mein", "start": 1.1, "end": 1.3, "type": "word"}]})  # fmt: skip

    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(settings_store, "read_raw", lambda: {"ELEVENLABS_API_KEY": "k-123"})
    r = TR.ScribeTranscriber().transcribe(audio)
    assert sent == ["scribe_v2", "scribe_v1"] and r.meta["model"] == "scribe_v1" and r.language == "hin"
    assert [(w["w"], w["start_ms"], w["end_ms"]) for w in r.words] == [
        ("Robin", 0, 400), ("ChatGPT", 500, 1000), ("mein", 1100, 1300)]  # fmt: skip

    monkeypatch.setattr(settings_store, "read_raw", lambda: {})
    import pytest

    with pytest.raises(TR.ScribeError, match="ElevenLabs API key"):
        TR.ScribeTranscriber().transcribe(audio)


def test_a_hinglish_narration_is_sent_to_the_cloud_transcriber(monkeypatch):
    from app.services.ingest import pipeline

    calls = []
    monkeypatch.setitem(pipeline._dispatch, "transcribe", lambda pid, st: calls.append(("local", st)))
    monkeypatch.setitem(pipeline._dispatch, "transcribe_cloud", lambda pid, st: calls.append(("cloud", st)))
    with get_sessionmaker()() as db:
        en = Project(name="en", status=ProjectStatus.planned)
        db.add(en)
        db.commit()
        v = V.create(db, en, "hinglish")
        assert v.ingest_settings["engine"] == "scribe" and v.ingest_settings["language"] == "hi"
        ids = (str(en.id), str(v.id))
    pipeline._transcribe(ids[0], "raw")
    pipeline._transcribe(ids[1], "final")
    assert calls == [("local", "raw"), ("cloud", "final")]


def test_hindi_full_stop_ends_a_phrase():
    from app.services.planner import segment_words

    words = [{"w": w, "start_ms": i * 300, "end_ms": i * 300 + 250} for i, w in enumerate(
        ["ChatGPT", "search", "नहीं", "करता।", "वो", "answer", "बनाता", "है।"])]  # fmt: skip
    assert [s["text"] for s in segment_words(words)] == ["ChatGPT search नहीं करता।", "वो answer बनाता है।"]


def test_only_a_shot_that_should_follow_the_hinglish_gets_hinglish_text(monkeypatch):
    from types import SimpleNamespace

    from app.services.generation import templates as T

    tpl = T.to_prompt("stat", {"eyebrow": "SCALE", "value": "15,000", "label": "messages", "on": "messages"})
    shots = [
        SimpleNamespace(index=0, visual_type="code_animation", prompt="Card 'What if the server dies?'", notes="",
                        transcript_text="Server down ho gaya toh kya hoga?"),
        SimpleNamespace(index=1, visual_type="code_animation", prompt=tpl, notes="", transcript_text="15,000 messages"),
        SimpleNamespace(index=2, visual_type="code_animation", prompt='SCREEN[quotas] "Requests per minute"',
                        notes="", transcript_text="limit dekho"),
    ]  # fmt: skip
    english = [SimpleNamespace(index=s.index, transcript_text="en") for s in shots]
    answer = {"shots": [
        {"n": 1, "why": "the hook question is spoken", "prompt": "Card 'Server down ho gaya toh?'"},
        {"n": 2, "why": "bad", "prompt": "@template stat\n{not json"},  # broken template: dropped
        {"n": 3, "why": "bad", "prompt": 'SCREEN[quotas] "Limit"'},  # real-page text changed: dropped
    ]}  # fmt: skip

    class DB:
        def scalars(self, _q):
            return shots

    seen = {}

    def chat(alias, messages, *, system=None, **kw):
        seen["system"] = system
        return json.dumps(answer), client.CallResult(alias=alias, cost_usd=0.01)

    monkeypatch.setattr(V.llm, "chat", chat)
    changed, cost = V.localise(DB(), SimpleNamespace(id="v"), english)
    assert [c["index"] for c in changed] == [0] and cost == 0.01
    assert shots[0].prompt == "Card 'Server down ho gaya toh?'" and "Hinglish on screen" in shots[0].notes
    assert shots[1].prompt == tpl and shots[2].prompt == 'SCREEN[quotas] "Requests per minute"'
    assert "ROMAN Hinglish" in seen["system"]


def test_english_and_hinglish_scripts_are_told_apart():
    from app.services.ingest.pipeline import script_is_hinglish

    english = "When you press enter on ChatGPT, your message is split into tokens. " * 4
    roman = (
        "Jab aap ChatGPT pe enter dabate ho, toh aapka message tokens mein toot jaata hai. Kya hota hai phir? "
        * 3
    )
    deva = "मान लो आपके गाल पे एक छोटा सा तिल है। AI photo को पहले numbers में बदलते हैं।"
    assert not script_is_hinglish(english)
    assert script_is_hinglish(roman) and script_is_hinglish(deva)
