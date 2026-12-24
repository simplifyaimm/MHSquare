"""Story Studio's own model routes, batches and the blind model test (decision #190). No paid calls: every provider
reply is faked."""

import base64
import io
import json
import uuid

import pytest
from PIL import Image

from app.core.db import get_sessionmaker
from app.llm import settings_store
from app.llm.errors import ErrorKind, LLMError
from app.services.storage import get_storage
from app.storystudio import blindtest, lint
from app.storystudio import illustrated as IL
from app.storystudio import pipeline as P
from app.storystudio import providers as SPV
from app.storystudio.models import Story

SETTINGS = lint.SETTINGS_KEY.format(channel="story")


@pytest.fixture
def clean():
    for k in (SETTINGS, blindtest.KEY.format(channel="story")):
        if get_storage().exists(k):
            get_storage().delete(k)
    SPV._DOWN.clear()
    yield
    SPV._DOWN.clear()
    for k in (SETTINGS, blindtest.KEY.format(channel="story")):
        if get_storage().exists(k):
            get_storage().delete(k)
    settings_store.update({"ANTHROPIC_API_KEY": None, "GEMINI_API_KEY": None})


def _story(db, **meta) -> Story:
    st = Story(channel="story", title="t", target_s=600, brief="", budget_usd=10, stages=P.initial_stages(),
               meta={"format": "first_person_mystery", **meta})  # fmt: skip
    db.add(st)
    db.commit()
    return st


def _png() -> bytes:
    im = Image.new("RGB", (300, 200))
    for x in range(300):
        for y in range(200):
            im.putpixel((x, y), ((x * 7) % 255, (y * 5) % 255, (x * y) % 255))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


# ------------------------------------------------------------------ settings


def test_default_routes_send_story_text_to_anthropic_and_pictures_to_gemini_in_batches(clean):
    m = lint.settings()["story.models"]
    assert all(m[s]["provider"] == "anthropic" for s in SPV.TEXT_STAGES)
    assert m["screenplay"]["model"] == "claude-opus-5-5"  # the writing stays on Opus
    assert (
        m["scene_plan"]["model"] == "claude-sonnet-5-5" and m["publish"]["model"] == "claude-haiku-5-5"
    )  # #191
    assert m["pictures"] == {"provider": "gemini", "model": "gemini-2.5-flash-image", "batch": True}
    assert not m["publish"]["batch"] and not m["screenplay"]["batch"]
    models = [x["model"] for x in lint.settings()["story.blind_test_models"]]
    assert "sarvam-105b" in models and "claude-haiku-5-5" in models


def test_saving_routes_checks_them_and_keeps_the_stages_not_given(clean):
    with pytest.raises(ValueError, match="provider must be"):
        lint.save_settings({"story.models": {"premise": {"provider": "nope", "model": "x"}}})
    with pytest.raises(ValueError, match="text batches need anthropic"):
        lint.save_settings({"story.models": {"premise": {"provider": "sarvam", "model": "sarvam-105b",
                                                         "batch": True}}})  # fmt: skip
    with pytest.raises(ValueError, match="pictures can use"):
        lint.save_settings(
            {"story.models": {"pictures": {"provider": "anthropic", "model": "claude-opus-5-5"}}}
        )
    out = lint.save_settings(
        {"story.models": {"premise": {"provider": "openrouter", "model": "", "batch": False}}}
    )
    assert out["story.models"]["premise"]["provider"] == "openrouter"
    assert out["story.models"]["pictures"]["provider"] == "gemini"  # untouched stages keep their defaults


def test_claude_requests_carry_no_temperature():
    body = SPV.anthropic_body("claude-opus-5-5", "sys", [{"role": "user", "content": "hi"}], 100)
    assert "temperature" not in body and body["system"] == "sys" and body["max_tokens"] == 100


def test_cost_is_worked_out_from_tokens_and_batches_are_half_price():
    assert SPV.text_usd("claude-opus-5-5", 1_000_000, 100_000) == pytest.approx(6.0)
    assert SPV.text_usd("claude-opus-5-5", 1_000_000, 100_000, batch=True) == pytest.approx(3.0)
    assert SPV.picture_usd("gemini-2.5-flash-image", batch=True) == pytest.approx(0.0195)


# ------------------------------------------------------------------ direct calls and the old route


def test_a_direct_provider_without_a_key_falls_back_to_the_old_route(clean, monkeypatch):
    monkeypatch.setattr(SPV, "_old_text", lambda *a: ("old", 0.5, "planner-llm"))
    r = {"provider": "anthropic", "model": "claude-opus-5-5", "batch": False}
    assert SPV.call_text(r, None, [{"role": "user", "content": "x"}]) == ("old", 0.5, "planner-llm")
    with pytest.raises(LLMError):
        SPV.call_text(r, None, [{"role": "user", "content": "x"}], fallback=False)


def test_anthropic_reply_is_read_and_priced(clean, monkeypatch):
    settings_store.update({"ANTHROPIC_API_KEY": "sk-ant-test-0123456789"})  # gitleaks:allow (test-only)
    seen = {}

    def post(provider, url, body, headers, timeout=900):
        seen.update(url=url, body=body, key=headers["x-api-key"])
        return {"content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": '{"a": 1}'}],
                "stop_reason": "end_turn", "usage": {"input_tokens": 1000, "output_tokens": 500}}  # fmt: skip

    monkeypatch.setattr(SPV, "_post", post)
    text, cost, used = SPV.call_text({"provider": "anthropic", "model": "claude-opus-5-5", "batch": False}, "s",
                                     [{"role": "user", "content": "x"}])  # fmt: skip
    assert text == '{"a": 1}' and used == "anthropic/claude-opus-5-5"
    assert cost == pytest.approx((1000 * 4 + 500 * 20) / 1e6)
    assert seen["url"].endswith("/v1/messages") and "temperature" not in seen["body"]


def test_gemini_picture_is_read_from_the_inline_data(clean, monkeypatch):
    settings_store.update({"GEMINI_API_KEY": "AIza-test-0123456789"})  # gitleaks:allow (test-only)
    img = _png()
    monkeypatch.setattr(SPV, "_post", lambda *a, **k: {"candidates": [{"content": {"parts": [
        {"inlineData": {"mimeType": "image/png", "data": base64.b64encode(img).decode()}}]}}]})  # fmt: skip
    got, cost = SPV.call_picture(
        {"provider": "gemini", "model": "gemini-2.5-flash-image", "batch": False}, "p", []
    )
    assert got == img and cost == pytest.approx(0.039)


def test_a_refused_gemini_picture_is_not_sent_to_the_old_route(clean, monkeypatch):
    from app.kidsniche import providers as X

    settings_store.update({"GEMINI_API_KEY": "AIza-test-0123456789"})  # gitleaks:allow (test-only)
    monkeypatch.setattr(SPV, "_post", lambda *a, **k: {"candidates": [{"finishReason": "SAFETY"}]})
    monkeypatch.setattr(X, "picture", lambda *a: pytest.fail("the refusal must reach the caller"))
    with pytest.raises(LLMError, match="filtered"):
        SPV.call_picture({"provider": "gemini", "model": "gemini-2.5-flash-image", "batch": False}, "p", [])


# ------------------------------------------------------------------ batches


def _batch_publish():
    lint.save_settings(
        {"story.models": {"publish": {"provider": "anthropic", "model": "claude-haiku-5-5", "batch": True}}}
    )


def test_no_batch_without_the_providers_key(clean):
    _batch_publish()
    with get_sessionmaker()() as db:
        st = _story(db)
        r = P.story_route(st, "publish")
        assert r["batch"] and not P.batch_on(st, "publish", r)


def test_a_batched_text_call_waits_then_uses_the_reply(clean, monkeypatch):
    settings_store.update({"ANTHROPIC_API_KEY": "sk-ant-test-0123456789"})  # gitleaks:allow (test-only)
    _batch_publish()
    sent = []
    monkeypatch.setattr(SPV, "submit_text_batch", lambda r, items: sent.append(items) or {
        "provider": "anthropic", "kind": "text", "id": "b1", "model": r["model"], "count": 1, "keys": list(items),
        "submitted_at": 0})  # fmt: skip
    with get_sessionmaker()() as db:
        st = _story(db)
        with pytest.raises(SPV.Batched) as e:
            P._llm(db, st, "publish", "make titles")
        job = {**e.value.job, "stage": "publish"}
        (h,) = job["keys"]
        P.take_batch(st, job, {h: {"ok": '{"titles": ["x"]}', "cost": 0.02, "cut": False}})
        assert st.cost_usd == pytest.approx(0.02)
        assert P._llm(db, st, "publish", "make titles") == {"titles": ["x"]}
        assert len(sent) == 1 and st.cost_usd == pytest.approx(0.02)  # the reply isn't paid for twice


def test_the_stage_waits_as_batched_and_a_finished_batch_resumes_it(clean, monkeypatch):
    from app.storystudio import tasks

    polls, runs = [], []
    monkeypatch.setattr(P, "schedule_poll", lambda sid, after: polls.append(after))
    monkeypatch.setattr(tasks.story_stage, "delay", lambda *a: runs.append(a))
    job = {"provider": "anthropic", "kind": "text", "id": "b1", "model": "claude-opus-5-5", "count": 1,
           "keys": ["k1"], "submitted_at": P._now(), "route": "publish"}  # fmt: skip

    def runner(db, st, only=None):
        raise SPV.Batched(job)

    monkeypatch.setitem(P.RUNNERS, "publish", runner)
    with get_sessionmaker()() as db:
        sid = str(_story(db).id)
    P.run_stage(sid, "publish")
    with get_sessionmaker()() as db:
        st = db.get(Story, uuid.UUID(sid))
        assert P.status(st, "publish") == "batched" and st.meta["batch"]["id"] == "b1" and polls == [120]
    monkeypatch.setattr(SPV, "poll", lambda j: None)
    P.poll_batch(sid)
    assert len(polls) == 2 and not runs  # still running: look again later
    monkeypatch.setattr(SPV, "poll", lambda j: {"k1": {"ok": "{}", "cost": 0.01}})
    P.poll_batch(sid)
    assert runs == [(sid, "publish", None, True)]
    with get_sessionmaker()() as db:
        st = db.get(Story, uuid.UUID(sid))
        assert st.meta["batch"] is None and st.meta["batch_rounds"]["publish"] == 1
        assert st.meta["batch_text"]["k1"] == {"ok": "{}"} and P.status(st, "publish") == "running"


def test_do_it_now_cancels_the_batch_and_turns_batching_off_for_that_run(clean, monkeypatch):
    cancelled = []
    monkeypatch.setattr(SPV, "cancel", lambda j: cancelled.append(j["id"]))
    with get_sessionmaker()() as db:
        st = _story(db, batch={"id": "g1", "provider": "gemini", "stage": "scenes", "route": "pictures"})
        P.mark(st, "scenes", "batched")
        assert P.batch_now(db, st) == "scenes"
        assert cancelled == ["g1"] and st.meta["batch_off"]["pictures"]
        assert not P.batch_on(st, "pictures", P.story_route(st, "pictures"))


def test_batch_pictures_go_into_their_shots_and_framed_ones_are_left_to_repaint(clean, monkeypatch):
    framed = Image.new("RGB", (300, 200), "white")
    framed.paste(Image.open(io.BytesIO(_png())).resize((200, 120)), (50, 40))
    buf = io.BytesIO()
    framed.save(buf, "PNG")
    with get_sessionmaker()() as db:
        st = _story(db, illustrated={"0": {"ids": ["a"], "shots": [{"picture": "x"}, {"picture": "y"}]}})
        IL.take_pictures(
            st, {"0:0": {"ok": _png(), "cost": 0.0195}, "0:1": {"ok": buf.getvalue(), "cost": 0.0195}}
        )
        shots = st.meta["illustrated"]["0"]["shots"]
        assert shots[0].get("key") and not shots[1].get("key")
        assert st.cost_usd == pytest.approx(0.039)  # both were paid for


def test_gemini_batch_results_are_read_from_the_results_file(clean, monkeypatch):
    settings_store.update({"GEMINI_API_KEY": "AIza-test-0123456789"})  # gitleaks:allow (test-only)
    img = base64.b64encode(_png()).decode()
    rows = [{"key": "0:0", "response": {"candidates": [{"content": {"parts": [{"inlineData": {"data": img}}]}}]}},
            {"key": "0:1", "error": {"code": 400}}]  # fmt: skip

    class R:
        def __init__(self, data=None, text=""):
            self._d, self.text = data, text

        def json(self):
            return self._d

    def get(url, headers):
        if url.endswith(":download?alt=media"):
            return R(text="\n".join(json.dumps(r) for r in rows))
        return R({"name": "batches/1", "metadata": {"state": "BATCH_STATE_SUCCEEDED"}, "done": True,
                  "response": {"responsesFile": "files/out"}})  # fmt: skip

    monkeypatch.setattr(SPV, "_get", get)
    out = SPV.poll(
        {"provider": "gemini", "kind": "pictures", "id": "batches/1", "model": "gemini-2.5-flash-image"}
    )
    assert out["0:0"]["ok"] == _png() and out["0:0"]["cost"] == pytest.approx(0.0195)
    assert "error" in out["0:1"]


def test_a_failed_gemini_batch_ends_with_every_picture_left_to_paint(clean, monkeypatch):
    settings_store.update({"GEMINI_API_KEY": "AIza-test-0123456789"})  # gitleaks:allow (test-only)

    class R:
        def json(self):
            return {"metadata": {"state": "JOB_STATE_FAILED"}, "done": True}

    monkeypatch.setattr(SPV, "_get", lambda url, headers: R())
    assert "error" in SPV.poll({"provider": "gemini", "id": "batches/1", "model": "m"})["*"]


# ------------------------------------------------------------------ blind test


def test_blind_test_hides_the_models_until_the_pick(clean, monkeypatch):
    def fake(r, system, messages, **k):
        if r["provider"] == "sarvam":
            raise LLMError(ErrorKind.invalid, "sarvam: no key")
        return f"answer from {r['model']}", 0.01, r["model"]

    monkeypatch.setattr(SPV, "call_text", fake)
    with get_sessionmaker()() as db:
        st = _story(db)
        with pytest.raises(ValueError, match="no premise prompt"):
            blindtest.start(st, "premise")
        st.meta = {**st.meta, "last_prompts": {"premise": "write premises"}}
        t = blindtest.start(st, "premise")
    blindtest.run("story", t["id"])
    (shown,) = blindtest.tests()
    assert shown["status"] == "done" and len(shown["answers"]) == 3
    assert all("model" not in a for a in shown["answers"])
    assert sum(1 for a in shown["answers"] if a["error"]) == 1  # sarvam failed and says so
    good = next(a["label"] for a in shown["answers"] if not a["error"])
    picked = blindtest.pick("story", t["id"], good)
    assert all("model" in a for a in picked["answers"]) and picked["picked"] == good


def test_out_of_quota_is_not_retried_and_the_provider_is_skipped_for_a_while(clean, monkeypatch):
    from app.kidsniche import providers as X

    settings_store.update({"GEMINI_API_KEY": "AIza-test-0123456789"})  # gitleaks:allow (test-only)
    calls = []

    class R:
        status_code, text = 429, '{"error": {"message": "You exceeded your current quota"}}'

        def json(self):
            return json.loads(self.text)

    monkeypatch.setattr(SPV.httpx, "post", lambda *a, **k: calls.append(1) or R())
    monkeypatch.setattr(SPV.time, "sleep", lambda s: pytest.fail("a quota error must not be waited on"))
    monkeypatch.setattr(X, "picture", lambda *a: (b"old", 0.04))
    r = {"provider": "gemini", "model": "gemini-2.5-flash-image", "batch": False}
    assert SPV.call_picture(r, "p", []) == (b"old", 0.04) and calls == [1]
    assert SPV.call_picture(r, "p", []) == (b"old", 0.04) and calls == [1]  # skipped: no second request
    assert SPV.is_down("gemini")


def test_a_refused_text_batch_is_answered_right_away(clean, monkeypatch):
    settings_store.update({"ANTHROPIC_API_KEY": "sk-ant-test-0123456789"})  # gitleaks:allow (test-only)

    def refuse(r, items):
        raise LLMError(ErrorKind.budget, "anthropic: billing")

    monkeypatch.setattr(SPV, "submit_text_batch", refuse)
    monkeypatch.setattr(SPV, "call_text", lambda r, *a, **k: ('{"titles": ["now"]}', 0.05, "x"))
    with get_sessionmaker()() as db:
        st = _story(db)
        assert P._llm(db, st, "publish", "make titles") == {"titles": ["now"]}
        assert st.cost_usd == pytest.approx(0.05) and P.status(st, "publish") != "batched"
