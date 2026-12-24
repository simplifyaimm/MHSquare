"""Blind model test (decision #190): the same Story task, word for word, on several models; the answers are shown as
A, B, C in a random order, and which model wrote which is told only after the pick. The task is the last real prompt a
story's stage sent (kept in meta.last_prompts), so a cheaper model is judged on the actual work.

A picture A/B (#191) paints the same planned shots with two picture models, shown side by side as A and B.

Costs are real (a few cents to about $1.50) and are not charged to the story: they count apart, as an experiment."""

from __future__ import annotations

import io
import json
import random
import time
import uuid

from app.services.storage import get_storage
from app.storystudio import lint
from app.storystudio import prompts as PR
from app.storystudio import providers as SPV

KEY = "storystudio/{channel}/blindtests.json"
KEEP = 50
STAGES = ("premise", "outline", "screenplay", "scene_plan", "illustrate", "publish")
AB_PLAN = [
    {"provider": "anthropic", "model": "claude-opus-5-5"},
    {"provider": "anthropic", "model": "claude-sonnet-5-5"},
]
PICS = "storystudio/{channel}/blindtests/{id}/{label}-{n:02d}.jpg"


def _load(channel: str) -> list[dict]:
    st, key = get_storage(), KEY.format(channel=channel)
    if not st.exists(key):
        return []
    with st.open(key) as f:
        return json.load(f)


def _save(channel: str, tests: list[dict]) -> None:
    get_storage().put_stream(KEY.format(channel=channel),
                             io.BytesIO(json.dumps(tests[:KEEP], ensure_ascii=False).encode()))  # fmt: skip


def public(t: dict) -> dict:
    """What the page may show: model names only after the pick."""
    from app.storystudio.api import url

    out = {k: t[k] for k in ("id", "story_id", "story_title", "stage", "status", "created_at", "picked", "error",
                             "kind", "shots") if k in t}  # fmt: skip
    out["answers"] = [{"label": a["label"], "text": a.get("text", ""), "error": a.get("error"),
                       "pictures": [url(k) if k else None for k in a.get("pictures") or []],
                       **({"model": a["model"], "cost_usd": a.get("cost_usd", 0)} if t.get("picked") else {})}
                      for a in t.get("answers", [])]  # fmt: skip
    return out


def tests(channel: str = "story") -> list[dict]:
    return [public(t) for t in _load(channel)]


def start(st, stage: str, models: list[dict] | None = None) -> dict:
    """Queue a test of this story's last prompt for the stage → the test (status "running"). The scene plan's A/B
    (#191) compares Opus and Sonnet on the same act, with the same cached cast and rules."""
    if stage not in STAGES:
        raise ValueError(f"the blind test covers {', '.join(STAGES)}")
    prompt = ((st.meta or {}).get("last_prompts") or {}).get(stage)
    if not prompt:
        raise ValueError(f"this story has no {stage} prompt yet: run that stage once first")
    models = models or (
        AB_PLAN if stage == "scene_plan" else lint.settings(st.channel)["story.blind_test_models"]
    )
    if not 2 <= len(models) <= 4:
        raise ValueError("pick 2 to 4 models for the blind test (Settings → Story)")
    labels = list("ABCD"[: len(models)])
    random.shuffle(labels)
    t = {"id": uuid.uuid4().hex[:10], "story_id": str(st.id), "story_title": st.title, "stage": stage,
         "status": "running", "created_at": time.time(), "picked": None, "prompt": prompt, "kind": "text",
         "prefix": ((st.meta or {}).get("last_prefixes") or {}).get(stage) or None,
         "answers": sorted([{"label": lab, "model": f"{m['provider']}/{m['model']}", "route": m}
                            for lab, m in zip(labels, models, strict=True)], key=lambda a: a["label"])}  # fmt: skip
    _save(st.channel, [t, *_load(st.channel)])
    return public(t)


def run(channel: str, test_id: str) -> None:
    """Ask every model (one after another; a model that fails shows its error instead of an answer)."""
    t = next((x for x in _load(channel) if x["id"] == test_id), None)
    if t is None:
        return
    if t.get("kind") == "pictures":
        _run_pictures(channel, t)
    for a in t["answers"] if t.get("kind") != "pictures" else []:
        try:
            text, cost, _ = SPV.call_text({**a["route"], "batch": False}, PR.SYSTEM,
                                          [{"role": "user", "content": t["prompt"]}], max_tokens=16000,
                                          temperature=0.7, fallback=False, prefix=t.get("prefix"))  # fmt: skip
            a.update(text=text, cost_usd=round(cost, 4))
        except Exception as e:  # noqa: BLE001 — shown on the page
            a.update(error=str(e)[:500], cost_usd=0.0)
    all_tests = _load(channel)
    for i, x in enumerate(all_tests):
        if x["id"] == test_id:
            all_tests[i] = {**t, "status": "done"}
    _save(channel, all_tests)


def pick(channel: str, test_id: str, label: str) -> dict:
    all_tests = _load(channel)
    for x in all_tests:
        if x["id"] == test_id:
            if x["status"] != "done":
                raise ValueError("the answers aren't all in yet")
            if label not in {a["label"] for a in x["answers"]}:
                raise ValueError("unknown answer")
            x["picked"] = label
            _save(channel, all_tests)
            return public(x)
    raise ValueError("no such test")


def start_pictures(db, st) -> dict:
    """Queue a picture A/B: the same planned shots (spread over the episode) painted by each of two picture models."""
    from app.storystudio import illustrated as IL

    cfg = lint.settings(st.channel)
    models = cfg["story.ab_picture_models"]
    if len(models) != 2:
        raise ValueError("the picture A/B needs exactly two models (Settings → Story)")
    shots = IL.ab_requests(db, st, cfg["story.ab_keyframes"])
    if not shots:
        raise ValueError("plan this story's shot list first (run the scenes stage once)")
    labels = ["A", "B"]
    random.shuffle(labels)
    t = {"id": uuid.uuid4().hex[:10], "story_id": str(st.id), "story_title": st.title, "stage": "pictures",
         "kind": "pictures", "status": "running", "created_at": time.time(), "picked": None, "prompt": "",
         "shots": [{"ref": x["ref"], "picture": x["picture"]} for x in shots], "requests": shots,
         "answers": sorted([{"label": lab, "model": f"{m['provider']}/{m['model']}", "route": m}
                            for lab, m in zip(labels, models, strict=True)], key=lambda a: a["label"])}  # fmt: skip
    _save(st.channel, [t, *_load(st.channel)])
    return public(t)


def _run_pictures(channel: str, t: dict) -> None:
    import tempfile
    from pathlib import Path

    store = get_storage()
    for a in t["answers"]:
        a["pictures"], cost, errs = [], 0.0, []
        for n, req in enumerate(t["requests"]):
            try:
                img, c = SPV.call_picture({**a["route"], "batch": False}, req["prompt"],
                                          [Path(p) for p in req["refs"]])  # fmt: skip
                cost += c or 0.0
                key = PICS.format(channel=channel, id=t["id"], label=a["label"], n=n)
                with tempfile.TemporaryDirectory() as td:
                    p = Path(td) / "x.jpg"
                    p.write_bytes(img)
                    with p.open("rb") as f:
                        store.put_stream(key, f)
                a["pictures"].append(key)
            except Exception as e:  # noqa: BLE001 — that picture shows as missing
                a["pictures"].append(None)
                errs.append(str(e)[:200])
        a["cost_usd"] = round(cost, 4)
        if errs:
            a["error"] = f"{len(errs)} picture(s) failed: {errs[0]}"
