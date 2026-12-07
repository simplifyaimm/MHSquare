"""Validate a Scene JSON before it reaches the renderer: the engine2d JSON Schema (generated from the engine's
own lists), then cross-references the schema can't express (cast, lines, timing, assets)."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator

from app.core.config import get_settings

NARRATOR = "narrator"


def engine_dir() -> Path:
    """The engine2d bundle + schema: baked into the image; in a source checkout, the repo's engine2d/."""
    d = Path(get_settings().engine2d_dir)
    if (d / "schema").exists():
        return d
    repo = Path(__file__).resolve().parents[3] / "engine2d"
    return repo


@lru_cache
def _validator(name: str) -> Draft202012Validator:
    schema = json.loads((engine_dir() / "schema" / f"{name}.schema.json").read_text("utf-8"))
    return Draft202012Validator(schema)


def schema(name: str) -> dict:
    return _validator(name).schema


def _schema_errors(name: str, doc: dict) -> list[str]:
    out = []
    for e in sorted(_validator(name).iter_errors(doc), key=lambda e: list(e.absolute_path)):
        where = "/".join(str(p) for p in e.absolute_path) or "(root)"
        msg = e.message
        if e.validator == "oneOf":
            msg = "not a valid timeline event (camera, line, pose, move, face, sfx, transition or crowd)"
        out.append(f"{where}: {msg[:200]}")
    return out[:25]


def check_character(traits: dict) -> list[str]:
    return _schema_errors("character", traits)


def check_scene(
    scene: dict, *, characters: set[str], locations: set[str], lines: dict[str, int]
) -> list[str]:
    """`lines`: line id → audio duration (ms). Returns human-readable errors ([] = valid)."""
    errs = _schema_errors("scene", scene)
    if errs:
        return errs
    cast = [c["char"] for c in scene["cast"]]
    dur = scene["duration_ms"]
    if len(set(cast)) != len(cast):
        errs.append("cast: a character is listed twice")
    for c in cast:
        if c not in characters:
            errs.append(f"cast: unknown character {c!r} (known: {', '.join(sorted(characters))})")
    if scene["location"]["asset"] not in locations:
        errs.append(f"location: unknown location {scene['location']['asset']!r}")
    for i, p in enumerate(scene.get("props", [])):
        if p.get("held_by") and p["held_by"] not in cast:
            errs.append(f"props/{i}: held_by {p['held_by']!r} is not in the cast")
    spans: list[tuple[int, int, str]] = []
    seen: set[str] = set()
    for i, ev in enumerate(scene["timeline"]):
        t = ev["t"]
        if t > dur:
            errs.append(f"timeline/{i}: t={t} is after the scene ends ({dur} ms)")
        speaker = (
            ev.get("speaker") if ev.get("speaker") != NARRATOR else None
        )  # the narrator is a voice, not cast
        who = speaker or (ev.get("camera") or {}).get("target") or ev.get("look_at")
        for key in ("pose", "move", "face"):
            if isinstance(ev.get(key), dict):
                who = ev[key]["char"]
        if who and who not in cast:
            errs.append(f"timeline/{i}: {who!r} is not in the cast")
        if "line" in ev:
            lid = ev["line"]
            if lid not in lines:
                errs.append(f"timeline/{i}: unknown line {lid!r}")
                continue
            if lid in seen:
                errs.append(f"timeline/{i}: line {lid!r} is played twice")
            seen.add(lid)
            spans.append((t, t + lines[lid], lid))
            if t + lines[lid] > dur:
                errs.append(f"timeline/{i}: line {lid!r} runs past the end of the scene")
    spans.sort()
    for (_a0, a1, a), (b0, _, b) in zip(spans, spans[1:], strict=False):
        if b0 < a1:
            errs.append(f"lines overlap: {b!r} starts at {b0} ms before {a!r} ends at {a1} ms")
    missing = set(lines) - seen
    if missing:
        errs.append(f"lines never played: {', '.join(sorted(missing))}")
    return errs[:25]
