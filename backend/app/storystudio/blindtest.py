"""Blind model test (decision #190): the same Story task, word for word, on several models; the answers are shown as
A, B, C in a random order, and which model wrote which is told only after the pick. The task is the last real prompt a
story's stage sent (kept in meta.last_prompts), so a cheaper model is judged on the actual work.

Costs are real (a few cents to about $1 for a long screenplay prompt) and are not charged to the story."""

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
STAGES = ("premise", "outline", "screenplay", "illustrate", "publish")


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
    out = {k: t[k] for k in ("id", "story_id", "story_title", "stage", "status", "created_at", "picked", "error")
           if k in t}  # fmt: skip
    out["answers"] = [{"label": a["label"], "text": a.get("text", ""), "error": a.get("error"),
                       **({"model": a["model"], "cost_usd": a["cost_usd"]} if t.get("picked") else {})}
                      for a in t.get("answers", [])]  # fmt: skip
    return out


def tests(channel: str = "story") -> list[dict]:
    return [public(t) for t in _load(channel)]


def start(st, stage: str) -> dict:
    """Queue a test of this story's last prompt for the stage → the test (status "running")."""
    if stage not in STAGES:
        raise ValueError(f"the blind test covers {', '.join(STAGES)}")
    prompt = ((st.meta or {}).get("last_prompts") or {}).get(stage)
    if not prompt:
        raise ValueError(f"this story has no {stage} prompt yet: run that stage once first")
    models = lint.settings(st.channel)["story.blind_test_models"]
    if not 2 <= len(models) <= 4:
        raise ValueError("pick 2 to 4 models for the blind test (Settings → Story)")
    labels = list("ABCD"[: len(models)])
    random.shuffle(labels)
    t = {"id": uuid.uuid4().hex[:10], "story_id": str(st.id), "story_title": st.title, "stage": stage,
         "status": "running", "created_at": time.time(), "picked": None, "prompt": prompt,
         "answers": sorted([{"label": lab, "model": f"{m['provider']}/{m['model']}", "route": m}
                            for lab, m in zip(labels, models, strict=True)], key=lambda a: a["label"])}  # fmt: skip
    _save(st.channel, [t, *_load(st.channel)])
    return public(t)


def run(channel: str, test_id: str) -> None:
    """Ask every model (one after another; a model that fails shows its error instead of an answer)."""
    t = next((x for x in _load(channel) if x["id"] == test_id), None)
    if t is None:
        return
    for a in t["answers"]:
        try:
            text, cost, _ = SPV.call_text({**a["route"], "batch": False}, PR.SYSTEM,
                                          [{"role": "user", "content": t["prompt"]}], max_tokens=16000,
                                          temperature=0.7, fallback=False)  # fmt: skip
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
