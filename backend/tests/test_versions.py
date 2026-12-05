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
