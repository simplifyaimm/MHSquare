"""Story Studio changes must never reach Tech or Kids: their prompts, stage lists and defaults are pinned here.

If you changed Tech or Kids ON PURPOSE, refresh the pins: UPDATE_PINS=1 pytest tests/test_story_isolation.py"""

import hashlib
import importlib
import inspect
import json
import os
from pathlib import Path

PINS = Path(__file__).parent / "fixtures" / "tech_kids_pins.json"
MODULES = [
    "app.services.planner.prompt",
    "app.services.generation.prompts",
    "app.services.direction",
    "app.kidsniche.prompts",
    "app.kidsniche.stages",
]


def _hash(x: str) -> str:
    return hashlib.sha256(x.encode()).hexdigest()[:16]


def current() -> dict[str, str]:
    out = {}
    for name in MODULES:
        mod = importlib.import_module(name)
        for k, v in sorted(vars(mod).items()):
            if k.startswith("__"):
                continue
            if isinstance(v, str | int | float | tuple | list | dict):
                try:
                    out[f"{name}.{k}"] = _hash(json.dumps(v, sort_keys=True, ensure_ascii=False))
                except TypeError:
                    continue
            elif inspect.isfunction(v) and v.__module__ == name:
                out[f"{name}.{k}()"] = _hash(inspect.getsource(v))
    for model, cols in (("app.models.project:Project", None), ("app.kidsniche.models:KidsEpisode", None)):
        m, c = model.split(":")
        table = getattr(importlib.import_module(m), c).__table__
        cols = {col.name: str(getattr(col.default, "arg", None)) for col in table.columns
                if col.default is not None and not callable(col.default.arg)}  # fmt: skip
        out[f"{model} defaults"] = _hash(json.dumps(cols, sort_keys=True))
    return out


def test_tech_and_kids_prompts_stages_and_defaults_are_unchanged():
    now = current()
    if os.environ.get("UPDATE_PINS"):
        PINS.parent.mkdir(exist_ok=True)
        PINS.write_text(json.dumps(now, indent=1, sort_keys=True) + "\n", "utf-8")
    pins = json.loads(PINS.read_text("utf-8"))
    changed = sorted(k for k in pins.keys() | now.keys() if pins.get(k) != now.get(k))
    assert not changed, f"Tech/Kids changed: {changed}"
    assert len(pins) > 40


def test_the_pins_notice_a_changed_tech_prompt(monkeypatch):
    from app.services.generation import prompts

    monkeypatch.setattr(prompts, "COMMON_RULES", prompts.COMMON_RULES + " ")
    assert (
        current()["app.services.generation.prompts.COMMON_RULES"]
        != json.loads(PINS.read_text("utf-8"))["app.services.generation.prompts.COMMON_RULES"]
    )
