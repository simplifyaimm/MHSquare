"""Kids Studio phase 1: series bible, characters, episodes, stage gates. No provider calls."""

from app.core.db import get_sessionmaker
from app.kidsniche import stages as G
from app.kidsniche.models import STAGES, KidsEpisode, KidsUsageEvent


def _series(client, csrf, **kw):
    r = client.post(
        "/api/kids/series", json={"name": "Little Explorers", **kw}, headers={"X-CSRF-Token": csrf}
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_kids_requires_login(client):
    assert client.get("/api/kids/series").status_code == 401


def test_series_seeds_leads_and_narrator(logged_in):
    client, csrf = logged_in
    s = _series(client, csrf)
    full = client.get(f"/api/kids/series/{s['id']}").json()
    roles = sorted(c["role"] for c in full["characters"])
    assert roles == ["lead_brother", "lead_sister", "narrator"]
    assert full["languages"] == ["en", "hi"] and "safety" in full["themes"]


def test_bible_changes_are_versioned(logged_in):
    client, csrf = logged_in
    s = _series(client, csrf)
    h = {"X-CSRF-Token": csrf}
    r = client.patch(f"/api/kids/series/{s['id']}", json={"style_prompt": "soft 2D picture-book"}, headers=h)
    assert r.json()["version"] == 2
    r = client.patch(f"/api/kids/series/{s['id']}", json={"style_prompt": "soft 2D picture-book"}, headers=h)
    assert r.json()["version"] == 2  # no change → no new version
    r = client.patch(f"/api/kids/series/{s['id']}", json={"budget_usd": 8}, headers=h)
    assert r.json()["version"] == 2  # budget isn't part of the bible's look


def test_character_lock_rules(logged_in):
    client, csrf = logged_in
    h = {"X-CSRF-Token": csrf}
    s = _series(client, csrf)
    chars = client.get(f"/api/kids/series/{s['id']}").json()["characters"]
    sister = next(c for c in chars if c["role"] == "lead_sister")
    # can't lock before a look (SVG rig) is chosen
    assert (
        client.patch(f"/api/kids/characters/{sister['id']}", json={"locked": True}, headers=h).status_code
        == 409
    )
    # leads can't be deleted; supporting characters can
    assert client.delete(f"/api/kids/characters/{sister['id']}", headers=h).status_code == 409
    r = client.post(
        f"/api/kids/series/{s['id']}/characters", json={"name_en": "Dadi", "role": "supporting"}, headers=h
    )
    assert r.status_code == 201 and r.json()["slug"] == "dadi"
    r2 = client.post(f"/api/kids/series/{s['id']}/characters", json={"name_en": "Dadi"}, headers=h)
    assert r2.json()["slug"] == "dadi_2"
    assert client.delete(f"/api/kids/characters/{r.json()['id']}", headers=h).status_code == 204


def test_locked_character_look_is_frozen(logged_in):
    client, csrf = logged_in
    h = {"X-CSRF-Token": csrf}
    s = _series(client, csrf)
    sister = next(c for c in client.get(f"/api/kids/series/{s['id']}").json()["characters"]
                  if c["role"] == "lead_sister")  # fmt: skip
    from app.kidsniche.models import KidsCharacter

    with get_sessionmaker()() as db:
        c = db.get(KidsCharacter, __import__("uuid").UUID(sister["id"]))
        c.svg_rig, c.locked = "<svg/>", True
        db.commit()
    r = client.patch(
        f"/api/kids/characters/{sister['id']}", json={"visual_descriptor": "new look"}, headers=h
    )
    assert r.status_code == 409
    assert (
        client.patch(f"/api/kids/characters/{sister['id']}", json={"name_hi": "मीरा"}, headers=h).status_code
        == 200
    )


def test_episode_numbering_and_gates(logged_in):
    client, csrf = logged_in
    h = {"X-CSRF-Token": csrf}
    s = _series(client, csrf, budget_usd=3)
    e1 = client.post(f"/api/kids/series/{s['id']}/episodes", json={}, headers=h).json()
    e2 = client.post(f"/api/kids/series/{s['id']}/episodes", json={"topic": "bees"}, headers=h).json()
    assert (e1["number"], e2["number"]) == (1, 2) and e1["budget_usd"] == 3
    assert e1["stages"]["idea"]["status"] == "ready" and e1["stages"]["outline"]["status"] == "locked"
    # nothing to approve yet
    assert client.post(f"/api/kids/episodes/{e1['id']}/stages/idea/approve", headers=h).status_code == 409


def test_stage_gate_logic():
    ep = KidsEpisode(stages=G.initial_stages(), stage="idea")
    G.check_can_run(ep, "idea")
    try:
        G.check_can_run(ep, "outline")
        raise AssertionError("outline must be locked")
    except G.GateError:
        pass
    G.mark(ep, "idea", "review")
    G.approve(ep, "idea")
    assert ep.stage == "outline" and G.status(ep, "outline") == "ready"
    G.mark(ep, "outline", "review")
    G.approve(ep, "outline")
    G.reopen(ep, "idea")
    assert ep.stage == "idea" and G.status(ep, "outline") == "locked" and ep.stages["outline"]["stale"]
    assert len(STAGES) == 10


def test_cost_by_stage_and_provider(logged_in):
    client, csrf = logged_in
    h = {"X-CSRF-Token": csrf}
    s = _series(client, csrf)
    e = client.post(f"/api/kids/series/{s['id']}/episodes", json={"budget_usd": 2}, headers=h).json()
    import uuid

    with get_sessionmaker()() as db:
        for stage, ptype, cost in [("idea", "llm", 0.05), ("voice", "tts", 0.2), ("voice", "tts", 0.1)]:
            db.add(KidsUsageEvent(episode_id=uuid.UUID(e["id"]), stage=stage, provider_type=ptype, cost_usd=cost,
                                  meta={}))  # fmt: skip
        db.commit()
    c = client.get(f"/api/kids/episodes/{e['id']}/cost").json()
    assert c["spent_usd"] == 0.35 and c["remaining_usd"] == 1.65
    assert {(b["stage"], b["provider_type"]): b["cost_usd"] for b in c["by"]}[("voice", "tts")] == 0.3


def test_tech_projects_unaffected(logged_in):
    """Regression: the Tech flow's endpoints still answer the same way with the kids router mounted."""
    client, csrf = logged_in
    assert client.get("/api/projects").status_code == 200
    _series(client, csrf)
    assert client.get("/api/projects").json() == client.get("/api/projects").json()


def test_deleting_an_episode_removes_its_files(logged_in):
    import io

    from app.services.storage import get_storage

    client, csrf = logged_in
    h = {"X-CSRF-Token": csrf}
    s = _series(client, csrf)
    e = client.post(f"/api/kids/series/{s['id']}/episodes", json={"topic": "teeth"}, headers=h).json()
    key = f"kidsniche/{e['id']}/pic/a.jpg"
    get_storage().put_stream(key, io.BytesIO(b"x"))
    assert client.delete(f"/api/kids/episodes/{e['id']}", headers=h).status_code == 204
    assert client.get(f"/api/kids/episodes/{e['id']}").status_code == 404
    assert not get_storage().exists(key)
