"""Story Studio pipeline: premise → outline → screenplay (judged) → voice → scenes (+ animatic) → final.

Text goes through LiteLLM (the planner chain); voices through the TTS adapter (Sarvam), cached per line;
pictures are drawn by engine2d in the sandboxed motion renderer, so a re-render costs nothing."""

from __future__ import annotations

import copy
import json
import logging
import re
import shutil
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.db import get_sessionmaker
from app.llm.errors import ErrorKind, LLMError
from app.llm.tts import TtsError, VoiceRef, cache_key, sarvam
from app.services.generation import renderer
from app.services.planner import extract_json
from app.services.storage import get_storage
from app.storystudio import audio, backdrops, casting, hero, lint, originality, scene_check
from app.storystudio import prompts as PR
from app.storystudio import providers as SPV
from app.storystudio import sprites as SP
from app.storystudio import strategy as ST
from app.storystudio.models import (
    STAGES,
    Story,
    StoryCharacter,
    StoryLine,
    StoryLocation,
    StoryProp,
    StoryScene,
    TtsCache,
)

log = logging.getLogger(__name__)

OPEN = {"ready", "running", "review", "failed", "paused"}
JUDGE_MIN = 7
ANIMATIC = (854, 480, 24)  # the renderer takes 24/25/30/50/60 fps
CHUNK_MS = 110_000  # the renderer caps one job at 120 s: longer scenes render in chunks
FINAL = (1920, 1080, 30)
FIRST_LINE_MS, GAP_MS, TURN_MS, TAIL_MS = 700, 300, 450, 1100


class GateError(ValueError):
    pass


class Paused(RuntimeError):
    """A provider is out of credit / over budget: resumable."""


# ------------------------------------------------------------------ stage gates


def initial_stages() -> dict:
    return {s: {"status": "ready" if i == 0 else "locked"} for i, s in enumerate(STAGES)}


def status(st: Story, stage: str) -> str:
    return (st.stages or {}).get(stage, {}).get("status", "locked")


def mark(st: Story, stage: str, new_status: str, **extra) -> None:
    s = {k: dict(v) for k, v in (st.stages or initial_stages()).items()}
    s.setdefault(stage, {}).update(status=new_status, **extra)
    st.stages = s


def check_can_run(st: Story, stage: str) -> None:
    if stage not in STAGES:
        raise GateError(f"unknown stage {stage}")
    if status(st, stage) == "locked":
        raise GateError(f"approve “{STAGES[STAGES.index(stage) - 1]}” first")
    if status(st, stage) == "running":
        raise GateError(f"“{stage}” is already running")
    if status(st, stage) == "batched":
        raise GateError(f"“{stage}” is waiting for a batch: choose “Do it now” to stop waiting")
    if status(st, stage) == "approved":
        raise GateError(f"“{stage}” is approved: re-open it to run it again")


def approve(st: Story, stage: str) -> None:
    if status(st, stage) != "review":
        raise GateError(f"“{stage}” has nothing to approve (status: {status(st, stage)})")
    if stage == "premise" and not st.premise:
        raise GateError("pick a premise first")
    if stage == "scenes" and (st.meta or {}).get("shotlist_pending"):
        raise GateError("approve the shot list first: its pictures aren't painted yet")
    mark(st, stage, "approved", approved_at=datetime.now(UTC).isoformat())
    i = STAGES.index(stage)
    if stage == "final":  # the episode exists: it counts for originality (Publish is packaging only)
        st.finished = True
    if i + 1 < len(STAGES):
        if status(st, STAGES[i + 1]) == "locked":
            mark(st, STAGES[i + 1], "ready")
        st.stage = STAGES[i + 1]
    else:
        st.finished = True


def reopen(st: Story, stage: str) -> None:
    if status(st, stage) != "approved":
        raise GateError(f"“{stage}” is not approved")
    mark(st, stage, "review")
    for later in STAGES[STAGES.index(stage) + 1 :]:
        if status(st, later) != "locked":
            mark(st, later, "locked", stale=True)
    st.stage = stage
    if STAGES.index(stage) <= STAGES.index("final"):
        st.finished = False


# ------------------------------------------------------------------ helpers


def _key(st: Story, *parts: str) -> str:
    return "/".join(["storystudio", str(st.id), *parts])


def _put(key: str, src: Path) -> str:
    get_storage().put_file(key, src)
    return key


def _path(key: str) -> Path:
    return get_storage().path(key)


def _enum(name: str) -> list[str]:
    s = scene_check.schema("scene")
    return s["properties"]["cast"]["items"]["properties"][name]["enum"]


def cast_of(db: Session, channel: str) -> list[StoryCharacter]:
    return list(
        db.scalars(
            select(StoryCharacter).where(StoryCharacter.channel == channel).order_by(StoryCharacter.slug)
        )
    )


def locations_of(db: Session, channel: str) -> list[StoryLocation]:
    return list(
        db.scalars(select(StoryLocation).where(StoryLocation.channel == channel).order_by(StoryLocation.slug))
    )


NARRATOR = PR.NARRATOR


def fmt_of(st: Story) -> str:
    """The story's series format (originality.FORMATS); stories made before formats existed are "family"."""
    return (st.meta or {}).get("format", "family")


def _period(x) -> bool:
    """A purana-zamana (history_life) character or set: the 1920s village family and village sets."""
    if isinstance(x, StoryCharacter):
        return "history_life" in str((x.bible or {}).get("use", ""))
    return x.slug.endswith("_1920")


def for_story(st: Story, items: list) -> list:
    """The characters / locations a story's writers may use: a purana-zamana episode only its period ones, every
    other story everything else."""
    from app.storystudio import plot

    old = fmt_of(st) == "history_life"
    return [x for x in items if _period(x) == old and plot.owner(x) in (None, plot.own(st))]


def _cast_text(chars: list[StoryCharacter]) -> str:
    return "\n".join(
        f"- {c.slug}: {c.name}, {c.traits.get('gender')} {c.traits.get('age')}; {c.bible.get('personality', '')}"
        for c in chars
    )


def _past(db: Session, st: Story) -> list[dict]:
    rows = db.scalars(select(Story).where(Story.channel == st.channel, Story.finished.is_(True), Story.id != st.id)
                      .order_by(Story.updated_at.desc()).limit(originality.RECENT))  # fmt: skip
    return [{**r.fingerprint, "title": r.title, "logline": r.premise.get("logline", ""), "format": fmt_of(r)}
            for r in rows]  # fmt: skip


def _record(st: Story, stage: str, cost: float) -> None:
    st.cost_usd = round((st.cost_usd or 0) + cost, 6)
    meta = dict(st.meta or {})
    costs = dict(meta.get("costs", {}))
    costs[stage] = round(costs.get(stage, 0) + cost, 6)
    meta["costs"] = costs
    st.meta = meta


def spend_limit(st: Story, stage: str = "") -> float:
    """What a stage may spend up to: the story budget, less a reserve kept for titles and thumbnail art (#191), so
    painting can't leave the packaging without money and the episode never goes over its hard cap."""
    if stage == "publish":
        return st.budget_usd
    return st.budget_usd - float(lint.settings(st.channel)["story.packaging_reserve_usd"])


def worst_usd(r: dict, chars: int, max_tokens: int) -> float:
    """The most one text call can cost: its prompt (about 2 characters a token, Hindi included) and a full reply.
    Anthropic retries a cut-off reply once with twice the room, so its worst case is both replies (#193)."""
    model = r["model"] if r["provider"] != SPV.OLD else "claude-opus-5-5"
    if r["provider"] == "anthropic" and not r.get("batch"):
        return SPV.text_usd(model, chars // 2, min(64000, max_tokens * 3))
    return SPV.text_usd(model, chars // 2, max_tokens)


def story_route(st: Story, stage: str) -> dict:
    """The provider/model/batch chosen for this stage (Settings → Story → Models, decision #190)."""
    return SPV.route({"story.models": lint.settings(st.channel).get("story.models") or {}}, stage)


def batch_on(st: Story, stage: str, r: dict) -> bool:
    """Batch this stage's work now? Only with the provider's key saved, and once per run of the stage: whatever a
    batch didn't deliver is then done right away (so a stage never waits twice)."""
    meta = st.meta or {}
    if not r["batch"] or r["provider"] not in SPV.BATCH_OK or meta.get("batch_off", {}).get(stage):
        return False
    if SPV.is_down(r["provider"]):
        return False
    if (meta.get("batch_rounds") or {}).get(stage, 0) >= (6 if stage in SPV.TEXT_STAGES else 1):
        return False
    try:
        SPV.key(r["provider"])
    except LLMError:
        return False
    return True


def _hash(*parts) -> str:
    import hashlib

    return hashlib.sha256(json.dumps(parts, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:20]


def _batched_text(st: Story, stage: str, r: dict, msgs: list[dict], max_tokens: int,
                  prefix: str | None = None) -> tuple[str, float]:  # fmt: skip
    """A reply that came back from a batch (its cost was counted when it arrived); otherwise send this call as a batch
    and wait. A reply the batch couldn't give (error, cut off) is made right away."""
    h = _hash(
        r["model"], PR.SYSTEM, msgs, max_tokens, *([prefix] if prefix else [])
    )  # same key as before for no prefix
    got = dict((st.meta or {}).get("batch_text") or {})
    if h in got:
        res = got.pop(h)
        st.meta = {**(st.meta or {}), "batch_text": got}
        if "ok" in res:
            return res["ok"], 0.0
        text, cost, _ = SPV.call_text(
            {**r, "batch": False}, PR.SYSTEM, msgs, max_tokens=max_tokens, prefix=prefix
        )
        return text, cost
    try:
        job = SPV.submit_text_batch(
            r, {h: {"system": PR.SYSTEM, "messages": msgs, "max_tokens": max_tokens, "prefix": prefix}}
        )
    except LLMError as e:  # the account can't batch right now: answer now instead
        log.warning("story %s: %s batch refused (%s); asking now", st.id, stage, str(e)[:200])
        text, cost, _ = SPV.call_text(
            {**r, "batch": False}, PR.SYSTEM, msgs, max_tokens=max_tokens, prefix=prefix
        )
        return text, cost
    raise SPV.Batched({**job, "route": stage})


def _llm(db: Session, st: Story, stage: str, prompt: str, *, max_tokens: int = 8000, temperature: float = 0.8,
         validate=None, prefix: str | None = None) -> dict:  # fmt: skip
    """One JSON reply; on a parse/validation error, one retry with the errors."""
    r = story_route(st, stage)
    worst = worst_usd(r, len(prompt) + len(prefix or "") + len(PR.SYSTEM), max_tokens)
    if (st.cost_usd or 0) + worst > spend_limit(
        st, stage
    ):  # the hard cap holds before the call, not after (#191)
        raise Paused(
            f"the story budget (${st.budget_usd:.2f}) can't cover this {stage} call (up to ${worst:.2f}) — "
            "raise it to continue"
        )
    msgs = [{"role": "user", "content": prompt}]
    kept = {**((st.meta or {}).get("last_prompts") or {}), stage: prompt}  # for the blind model test (#190)
    kept_prefix = {**((st.meta or {}).get("last_prefixes") or {}), stage: prefix or ""}
    st.meta = {**(st.meta or {}), "last_prompts": kept, "last_prefixes": kept_prefix}
    for attempt in range(2):
        try:
            if batch_on(st, stage, r):
                text, cost = _batched_text(st, stage, r, msgs, max_tokens, prefix)
            else:
                text, cost, _ = SPV.call_text(
                    r, PR.SYSTEM, msgs, max_tokens=max_tokens, temperature=temperature, prefix=prefix
                )
        except LLMError as e:
            if getattr(e, "cost_usd", 0):  # billed even though it failed (a cut-off or refused reply)
                _record(st, stage, e.cost_usd)
                db.commit()
            if e.kind == ErrorKind.budget:
                raise Paused(str(e)) from e
            raise
        _record(st, stage, cost)
        db.commit()
        try:
            data = extract_json(text)
            errs = validate(data) if validate else []
        except (ValueError, KeyError, TypeError) as e:
            data, errs = None, [f"not valid JSON: {e}"]
        if not errs:
            return data
        log.warning(
            "story %s %s reply failed its checks (%d): %s", st.id, stage, len(errs), "; ".join(errs[:8])
        )
        if attempt == 0:
            msgs += [{"role": "assistant", "content": text}, {"role": "user", "content": PR.fix(errs)}]
    raise ValueError("the model's reply was still invalid: " + "; ".join(errs[:5]))


# ------------------------------------------------------------------ text stages


def run_premise(db: Session, st: Story) -> None:
    from app.storystudio import plot

    if fmt_of(st) in plot.FORMATS:
        return plot.run_premise(db, st)
    chars = for_story(st, cast_of(db, st.channel))
    past = _past(db, st)
    recent = "\n".join(f"- {p['title']}: {p.get('logline', '')} [twist: {p.get('twist_type')}, ending: "
                       f"{p.get('ending_type')}]" for p in past[:12])  # fmt: skip
    fmt = fmt_of(st)
    allowed = originality.FORMATS.get(fmt, originality.FORMATS["family"])["allows"]
    overused = [f["about"] for f in originality.FORMULAS if f["id"] not in allowed]
    banned = (
        ("Overused formulas (avoid unless the angle is genuinely new): " + "; ".join(overused))
        if overused
        else ""
    )
    n = 6 if st.target_s <= 90 else 10
    data = _llm(db, st, "premise", PR.premise(n, st.target_s, st.brief, _cast_text(chars), recent, banned, fmt),
                validate=lambda d: [] if d.get("premises") else ["no premises"])  # fmt: skip
    out = []
    for p in data["premises"][:10]:
        p["originality"] = originality.check(p, past, fmt=fmt)
        out.append(p)
    st.premises = out


def choose_premise(st: Story, index: int | None, custom: str | None) -> None:
    from app.storystudio import plot

    if custom:
        premise = {"title": "", "logline": custom.strip(), "custom": True}
    else:
        if index is None or not (0 <= index < len(st.premises or [])):
            raise GateError("no such premise")
        premise = dict(st.premises[index])
    if fmt_of(st) in plot.FORMATS:  # never a near-copy of a competitor's video (decision #189)
        found = ST.originality(premise, lint.settings(st.channel))
        if not found["ok"]:
            raise GateError(found["reasons"][0] + ": change it or choose another")
    st.premise = premise
    st.title = st.premise.get("title") or st.title


def _words(bible: dict) -> dict:
    """The bible as the writers see it (the stored character pictures are not for prompts)."""
    return {k: v for k, v in bible.items() if k != "art"}


def run_outline(db: Session, st: Story) -> None:
    from app.storystudio import plot

    if fmt_of(st) in plot.FORMATS:
        return plot.run_outline(db, st)
    chars, locs = for_story(st, cast_of(db, st.channel)), for_story(st, locations_of(db, st.channel))
    slugs, lslugs = {c.slug for c in chars}, {loc.slug for loc in locs}
    bible = "; ".join(
        f"{c.slug}: {json.dumps(_words(c.bible), ensure_ascii=False)}" for c in chars if c.bible
    )

    def valid(d):
        errs = []
        for i, b in enumerate(d.get("beats") or []):
            if b.get("location") not in lslugs:
                errs.append(f"beat {i}: unknown location {b.get('location')!r}")
            errs += [f"beat {i}: unknown character {c!r}" for c in b.get("characters", []) if c not in slugs]
        return errs or ([] if d.get("beats") else ["no beats"])

    st.outline = _llm(db, st, "outline", PR.outline(st.premise, st.target_s, _cast_text(chars), ", ".join(sorted(lslugs)),
                                                    bible, fmt_of(st)), validate=valid)  # fmt: skip
    st.title = st.outline.get("title") or st.title


def _screenplay_errors(
    d: dict, slugs: set[str], lslugs: set[str], emotions: list[str], actions: list[str]
) -> list[str]:
    errs = []
    scenes = d.get("scenes") or []
    if not scenes:
        return ["no scenes"]
    for i, sc in enumerate(scenes):
        errs += _scene_errors(sc, i, slugs, lslugs, emotions, actions)
    return errs[:20]


def _scene_errors(sc: dict, i: int, slugs, lslugs, emotions, actions, max_cast: int = 4) -> list[str]:
    errs = []
    if sc.get("location") not in lslugs:
        errs.append(f"scene {i}: unknown location {sc.get('location')!r}")
    if sc.get("time") not in ("morning", "noon", "evening", "night"):
        errs.append(f"scene {i}: time must be morning|noon|evening|night")
    cast = sc.get("cast") or []
    if not 1 <= len(cast) <= max_cast:
        errs.append(f"scene {i}: 1–{max_cast} characters")
    errs += [f"scene {i}: unknown character {c!r}" for c in cast if c not in slugs]
    if not sc.get("lines"):
        errs.append(f"scene {i}: no lines")
    for j, ln in enumerate(sc.get("lines") or []):
        if ln.get("speaker") == NARRATOR:
            if ln.get("focus") and ln["focus"] not in cast:
                errs.append(f"scene {i} line {j}: focus {ln['focus']!r} is not in the scene's cast")
        elif ln.get("speaker") not in cast:
            errs.append(f"scene {i} line {j}: speaker {ln.get('speaker')!r} is not in the scene's cast "
                        f"(use \"narrator\" for narration)")  # fmt: skip
        for k in ("enters", "exits"):
            errs += [
                f"scene {i} line {j}: {k} {c!r} is not in the scene's cast"
                for c in ln.get(k) or []
                if c not in cast
            ]
        if not str(ln.get("text", "")).strip():
            errs.append(f"scene {i} line {j}: empty text")
        if ln.get("emotion") not in emotions:
            errs.append(f"scene {i} line {j}: emotion must be one of {', '.join(emotions)}")
        if ln.get("action") not in actions:
            errs.append(f"scene {i} line {j}: action must be one of {', '.join(actions)}")
    return errs


def run_screenplay(db: Session, st: Story) -> None:
    from app.storystudio import plot

    if fmt_of(st) in plot.FORMATS:
        return plot.run_screenplay(db, st)
    chars, locs = for_story(st, cast_of(db, st.channel)), for_story(st, locations_of(db, st.channel))
    slugs, lslugs = {c.slug for c in chars}, {loc.slug for loc in locs}
    emotions, actions = _enum("expression"), _enum("pose")

    def write(part: dict | None) -> dict:
        return _llm(db, st, "screenplay",
                    PR.screenplay(st.premise, st.outline, st.target_s, _cast_text(chars), ", ".join(sorted(lslugs)),
                                  ", ".join(emotions), ", ".join(actions), fmt_of(st), part),
                    max_tokens=16000, validate=lambda d: _screenplay_errors(d, slugs, lslugs, emotions, actions))  # fmt: skip

    parts = _parts(st.outline.get("beats") or [], st.target_s)
    if len(parts) <= 1:
        sp = write(None)
    else:  # long episodes: one call per few minutes of story, each continuing the last
        sp = {}
        for n, (beats, secs) in enumerate(parts, 1):
            so_far = _so_far(sp)
            piece = write({"n": n, "of": len(parts), "beats": beats, "seconds": secs, "so_far": so_far})
            sp = {**piece, "scenes": [*sp.get("scenes", []), *piece.get("scenes", [])],
                  "title": sp.get("title") or piece.get("title"), "title_en": sp.get("title_en") or piece.get("title_en")}  # fmt: skip
    judge = _llm(db, st, "screenplay", PR.judge(sp, st.target_s, fmt_of(st)), temperature=0.2,
                 validate=lambda d: [] if isinstance(d.get("scores"), dict) else ["missing scores"])  # fmt: skip
    rewrites = 0
    if min(judge["scores"].values(), default=10) < JUDGE_MIN:
        for w in judge.get("weak_scenes") or []:
            i = w.get("index")
            if not isinstance(i, int) or not 0 <= i < len(sp["scenes"]) or rewrites >= 3:
                continue
            try:
                new = _llm(db, st, "screenplay", PR.rewrite_scene(sp, i, w.get("why", ""), ", ".join(emotions), ", ".join(actions),
                                                                  ", ".join(sorted(lslugs)), fmt_of(st)),
                           validate=lambda d, i=i: _scene_errors(d, i, slugs, lslugs, emotions, actions))  # fmt: skip
            except ValueError:  # a rewrite that stays invalid keeps the (valid) original scene
                log.warning("story %s: rewrite of scene %s stayed invalid; kept the original", st.id, i)
                continue
            sp["scenes"][i] = new
            rewrites += 1
        if rewrites:
            judge = _llm(db, st, "screenplay", PR.judge(sp, st.target_s, fmt_of(st)), temperature=0.2,
                         validate=lambda d: [] if isinstance(d.get("scores"), dict) else ["missing scores"])  # fmt: skip
    judge["rewrites"] = rewrites
    st.screenplay, st.judge = sp, judge
    st.title = sp.get("title") or st.title
    st.fingerprint = {
        **(sp.get("fingerprint") or {}),
        "logline": st.premise.get("logline", ""),
        "format": fmt_of(st),
    }
    sync_lines(db, st)


PART_S = 240  # a screenplay part: ~4 minutes of story (≈500 Hindi words) fits one reply comfortably


def _parts(beats: list[dict], target_s: int) -> list[tuple[list[dict], int]]:
    """Group outline beats into parts of about PART_S seconds (one part for short episodes)."""
    if target_s <= PART_S * 1.5 or len(beats) < 2:
        return [(beats, target_s)]
    out: list[tuple[list[dict], int]] = []
    cur: list[dict] = []
    secs = 0
    for b in beats:
        cur.append(b)
        secs += int(b.get("seconds") or 0)
        if secs >= PART_S:
            out.append((cur, secs))
            cur, secs = [], 0
    if cur:
        if out and secs < PART_S / 3:  # a short tail joins the last part
            prev, ps = out.pop()
            cur, secs = prev + cur, ps + secs
        out.append((cur, secs))
    return out


def _so_far(sp: dict) -> str:
    """A compact recap for the next part: every scene's place and who's in it, plus the last scene's lines."""
    scenes = sp.get("scenes") or []
    if not scenes:
        return ""
    recap = " | ".join(
        f"scene {i + 1} at {s.get('location')}: {', '.join(s.get('cast', []))}" for i, s in enumerate(scenes)
    )
    last = " / ".join(f"{ln.get('speaker')}: {ln.get('text')}" for ln in scenes[-1].get("lines", []))
    return f"{recap}. Last scene's lines: {last}"[:6000]


def sync_lines(db: Session, st: Story) -> None:
    """(Re)build StoryLine rows from the screenplay, keeping audio for lines whose speaker+text are unchanged."""
    old = {
        (ln.speaker, ln.text): ln for ln in db.scalars(select(StoryLine).where(StoryLine.story_id == st.id))
    }
    db.execute(delete(StoryLine).where(StoryLine.story_id == st.id))
    for i, sc in enumerate(st.screenplay.get("scenes", [])):
        for j, ln in enumerate(sc.get("lines", [])):
            prev = old.get((ln["speaker"], ln["text"].strip()))
            row = StoryLine(story_id=st.id, key=f"s{i + 1:02d}_l{j + 1:02d}", scene_index=i, index=j, speaker=ln["speaker"],
                            text=ln["text"].strip(), emotion=ln.get("emotion", "neutral"), action=ln.get("action", ""))  # fmt: skip
            if prev and prev.status == "done":
                for f in ("status", "cache_key", "audio_key", "duration_ms", "env"):
                    setattr(row, f, getattr(prev, f))
            db.add(row)
    db.flush()


# ------------------------------------------------------------------ voice


def voice_of(c: StoryCharacter | None, channel: str = "story") -> VoiceRef:
    """A character's voice; None = the narrator (the channel's narrator voice)."""
    v = casting.narrator_voice(channel) if c is None else (c.voice or {})
    if not v.get("speaker"):
        raise TtsError(
            "needs_edit", f"{c.name if c else 'The narrator'} has no voice yet — cast one in the Cast tab"
        )
    return VoiceRef(
        v.get("provider", "sarvam"),
        v["speaker"],
        v.get("model") or sarvam.DEFAULT_MODEL,
        v.get("settings") or {},
    )


def speak(db: Session, text: str, voice: VoiceRef, language: str) -> tuple[TtsCache, bool]:
    """Synthesize (or reuse) one line → (cache row, was_cached). Audio is normalised 24 kHz mono WAV."""
    ck = cache_key(voice, language, text)
    hit = db.get(TtsCache, ck)
    if hit and get_storage().exists(hit.audio_key):
        return hit, True
    res = sarvam.provider(voice.provider).synthesize(text, voice, language)
    with tempfile.TemporaryDirectory() as td:
        raw, norm = Path(td) / "raw.wav", Path(td) / "line.wav"
        raw.write_bytes(res.audio)
        audio.normalise(raw, norm)
        key = f"storystudio/tts/{ck}.wav"
        dur = audio_ms(norm)
        _put(key, norm)  # moves the file
    row = hit or TtsCache(cache_key=ck)
    row.audio_key, row.duration_ms, row.chars, row.cost_usd = key, dur, res.chars_billed, res.cost_usd
    db.merge(row)
    db.flush()
    return db.get(TtsCache, ck), False


def audio_ms(p: Path) -> int:
    import wave

    with wave.open(str(p)) as w:
        return round(w.getnframes() * 1000 / w.getframerate())


def run_voice(db: Session, st: Story, only: list[str] | None = None) -> None:
    chars = {c.slug: c for c in cast_of(db, st.channel)}
    lines = db.scalars(
        select(StoryLine).where(StoryLine.story_id == st.id).order_by(StoryLine.scene_index, StoryLine.index)
    ).all()
    failed = []
    for ln in lines:
        if only and ln.key not in only:
            continue
        try:
            c = chars.get(ln.speaker)
            if c is None and ln.speaker != NARRATOR:
                raise TtsError("needs_edit", f"unknown speaker {ln.speaker}")
            voice = voice_of(c, st.channel)
            ck = cache_key(voice, st.language, ln.text)
            if ln.status == "done" and ln.cache_key == ck and not only:
                continue
            if (st.cost_usd or 0) + sarvam.cost_usd(len(ln.text), voice.model) > st.budget_usd:
                raise Paused(f"the story budget (${st.budget_usd:.2f}) is used up — raise it to continue")
            row, cached = speak(db, ln.text, voice, st.language)
            if not cached:
                _record(st, "voice", row.cost_usd)
                ln.cost_usd = row.cost_usd
            ln.cache_key, ln.audio_key, ln.duration_ms = row.cache_key, row.audio_key, row.duration_ms
            ln.env = audio.envelope(audio.samples(_path(row.audio_key).read_bytes()))
            ln.status, ln.error = "done", None
        except TtsError as e:
            if e.kind in ("quota", "auth"):
                db.commit()
                raise Paused(str(e)) from e
            ln.status = "needs_edit" if e.kind == "needs_edit" else "needs_voice"
            ln.error = str(e)[:500]
            failed.append(ln.key)
        db.commit()
    if failed:
        raise RuntimeError(f"{len(failed)} line(s) need attention: {', '.join(failed[:8])}")


# ------------------------------------------------------------------ scenes


def _lines_by_scene(db: Session, st: Story) -> dict[int, list[StoryLine]]:
    out: dict[int, list[StoryLine]] = {}
    for ln in db.scalars(
        select(StoryLine).where(StoryLine.story_id == st.id).order_by(StoryLine.scene_index, StoryLine.index)
    ):
        out.setdefault(ln.scene_index, []).append(ln)
    return out


SINGLE = {"closeup", "medium", "reaction"}  # shots that frame one character


def frame_speakers(scene: dict) -> dict:
    """Whoever speaks must be on screen: if a line starts while the camera holds a single shot of someone else,
    cut to the speaker (or re-aim a camera event placed just before the line). Applied to LLM and auto scenes."""
    tl = sorted(scene["timeline"], key=lambda e: e["t"])
    out: list[dict] = []
    cur: dict = {}
    for ev in tl:
        if "camera" in ev:
            cur = ev["camera"]
        elif ("line" in ev and ev["speaker"] != NARRATOR and cur.get("shot") in SINGLE
              and cur.get("target") != ev["speaker"]):  # fmt: skip
            recent = next((e for e in reversed(out) if "camera" in e and ev["t"] - e["t"] < 1200), None)
            if recent is not None:
                recent["camera"] = {**recent["camera"], "target": ev["speaker"], "shot": "medium"}
                recent["camera"].pop("move", None)
                cur = recent["camera"]
            else:
                cam = {"t": max(0, ev["t"] - 120), "camera": {"shot": "medium", "target": ev["speaker"]}}
                out.append(cam)
                cur = cam["camera"]
        out.append(ev)
    scene["timeline"] = sorted(out, key=lambda e: e["t"])
    return scene


def auto_scene(i: int, sc: dict, lines: list[StoryLine], poses: list[str], expressions: list[str]) -> dict:
    """The deterministic director: a valid, decent Scene JSON from the screenplay and the audio lengths."""
    cast = list(dict.fromkeys(sc["cast"]))
    n = len(cast)
    span = {1: (0.5, 0.5), 2: (0.38, 0.62), 3: (0.3, 0.7)}.get(n, (0.2, 0.8))
    xs = [span[0] + (span[1] - span[0]) * k / max(1, n - 1) for k in range(n)]
    entries = [{"char": c, "x": round(xs[k], 3), "facing": "right" if xs[k] < 0.5 or n == 1 else "left",
                "pose": "stand", "expression": "neutral"} for k, c in enumerate(cast)]  # fmt: skip
    opening = "two_shot" if n == 2 else "wide" if n > 2 else "medium"
    tl: list[dict] = [
        {"t": 0, "camera": {"shot": opening, "target": cast[0], "move": "push_in", "duration": 2600}}
    ]
    t, last_cam, prev = FIRST_LINE_MS, 0, None
    talk = ["talk_gesture_1", "talk_gesture_2"]
    for k, ln in enumerate(lines):
        if prev is not None:
            t += TURN_MS if ln.speaker != prev else GAP_MS
        strong = ln.emotion in ("sad", "angry", "shocked", "crying", "worried", "laughing")
        _entrances(_spec(sc, ln), entries, tl, t)
        if ln.speaker == NARRATOR:
            t, last_cam = _narrate(
                tl, ln, _spec(sc, ln), cast, opening, t, last_cam, k, strong, poses, expressions
            )
            prev = ln.speaker
            continue
        if k and t - last_cam >= 2500:
            shot = "closeup" if strong else ("medium" if n == 1 or k % 3 else opening)
            tl.append({"t": max(0, t - 150), "camera": {"shot": shot, "target": ln.speaker}})
            last_cam = t
        pose = ln.action if ln.action in poses else talk[k % 2]
        expr = ln.emotion if ln.emotion in expressions else "neutral"
        others = [c for c in cast if c != ln.speaker]
        ev = {"t": t, "line": ln.key, "speaker": ln.speaker, "pose": pose, "expression": expr}
        if others:
            ev["look_at"] = others[0]
        tl.append(ev)
        if strong and others and ln.duration_ms > 1800 and t + ln.duration_ms - last_cam >= 2500:
            tl.append({"t": t + ln.duration_ms - 600, "camera": {"shot": "reaction", "target": others[0]}})
            last_cam = t + ln.duration_ms - 600
        t += ln.duration_ms
        prev = ln.speaker
    dur = t + TAIL_MS
    tl.append({"t": dur - 450, "transition": "fade", "duration": 400})
    scene = {"scene_id": f"s{i + 1:02d}", "location": {"asset": sc["location"], "time": sc["time"]},
             "duration_ms": dur, "cast": entries, "props": [], "timeline": tl}  # fmt: skip
    return frame_speakers(scene)


def _entrances(spec: dict, entries: list[dict], tl: list[dict], t: int) -> None:
    """The screenplay says who walks in / out on a line: stage it (off-stage until then, walking in from the
    nearer side; an exit walks off the nearer side)."""
    by = {e["char"]: e for e in entries}
    for c in spec.get("enters") or []:
        e = by.get(c)
        if e and "enter_at" not in e:
            e["enter"], e["enter_at"] = ("left" if e["x"] < 0.5 else "right"), max(0, t - 300)
    for c in spec.get("exits") or []:
        e = by.get(c)
        if e:
            tl.append({"t": t + 400, "move": {"char": c, "to_x": -0.15 if e["x"] < 0.5 else 1.15, "walk": True,
                                              "duration": 2400}})  # fmt: skip


def keep_staging(scene: dict, draft: dict) -> dict:
    """The LLM director may drop entrances/exits the screenplay asked for: put the draft's back."""
    mine = {e["char"]: e for e in scene.get("cast", [])}
    for e in draft["cast"]:
        if "enter_at" in e and e["char"] in mine and "enter_at" not in mine[e["char"]]:
            mine[e["char"]].update(enter=e["enter"], enter_at=e["enter_at"])
    movers = {ev["move"]["char"] for ev in scene.get("timeline", []) if "move" in ev}
    for ev in draft["timeline"]:
        if "move" in ev and not 0 <= ev["move"]["to_x"] <= 1 and ev["move"]["char"] not in movers:
            scene["timeline"].append(ev)
    scene["timeline"].sort(key=lambda e: e["t"])
    return scene


def _spec(sc: dict, ln: StoryLine) -> dict:
    """The screenplay entry for a line (narration lines carry their `focus` there)."""
    src = sc.get("lines") or []
    return src[ln.index] if ln.index < len(src) else {}


def _narrate(tl: list[dict], ln: StoryLine, spec: dict, cast: list[str], opening: str, t: int, last_cam: int, k: int,
             strong: bool, poses: list[str], expressions: list[str]) -> tuple[int, int]:  # fmt: skip
    """A narrator line: the voice plays over the focus character acting it out. Returns (t after the line, last cut)."""
    focus = spec.get("focus") if spec.get("focus") in cast else cast[0]
    if k and t - last_cam >= 2500:
        shot = "closeup" if strong else ("medium" if k % 2 else opening)
        tl.append({"t": max(0, t - 150), "camera": {"shot": shot, "target": focus,
                                                    **({"move": "push_in", "duration": 2600} if shot != "closeup" else {})}})  # fmt: skip
        last_cam = t
    pose = ln.action if ln.action in poses else ("think" if not strong else "stand")
    expr = ln.emotion if ln.emotion in expressions else "neutral"
    tl.append({"t": t, "pose": {"char": focus, "pose": pose, "expression": expr}})
    tl.append({"t": t, "line": ln.key, "speaker": NARRATOR})
    others = [c for c in cast if c != focus]
    if ln.duration_ms > 5200 and others:  # a long narration: show how the others take it, half-way through
        mid = t + ln.duration_ms // 2
        tl.append({"t": mid, "camera": {"shot": "reaction" if strong else opening, "target": others[0]}})
        last_cam = mid
    return t + ln.duration_ms, last_cam


ART_STYLE = "illustrated"  # new stories: a painted picture per beat (illustrated.py); "painted" = the puppet engine on
# painted sets; older stories (no art_style) stay drawn


def _compact(d) -> str:
    return json.dumps(d, ensure_ascii=False, separators=(",", ":"))


def _brief(sc: dict) -> dict:
    """The screenplay scene for the director without the spoken words: the voice lines list already carries them."""
    out = {k: v for k, v in sc.items() if k != "lines"}
    if sc.get("lines"):
        out["lines"] = [
            {k: v for k, v in ln.items() if k != "text"} for ln in sc["lines"] if isinstance(ln, dict)
        ]
    return out


def painted(st: Story) -> bool:
    """Painted sets and character art (both the painted puppet and the illustrated styles)."""
    return (st.meta or {}).get("art_style") in ("painted", "illustrated")


def illustrated(st: Story) -> bool:
    return (st.meta or {}).get("art_style") == "illustrated"


def _loc_spec(loc: StoryLocation, time: str, paint: bool = True) -> dict:
    """The engine's LocationSpec: the drawn template, or the painted backdrop when there is one."""
    p = {k: v for k, v in (loc.params or {}).items() if k in ("palette", "variant")}
    spec = {"name": loc.name, "template": loc.template, **p}
    key = backdrops.key_of(loc, backdrops.lighting(time)) if paint and backdrops.wanted(loc) else None
    if key and _path(key).exists():
        spec.update(image=backdrops.data_uri(_path(key)), floor=backdrops.FLOOR)
        extras = SP.extras_assets(loc, lambda k: _path(k).read_bytes())
        if extras:
            spec["extras"] = extras
    return spec


def ensure_extras(db: Session, st: Story, scenes: list[dict]) -> None:
    """Draw the background people of the painted locations these scenes use (once per location). After the cast:
    the characters come first when the budget is short."""
    if not painted(st):
        return
    used = {sc["location"]["asset"] for sc in scenes}
    with tempfile.TemporaryDirectory() as td:
        artist = SP.Artist(_put, lambda k: _path(k).read_bytes(), Path(td))
        for loc in locations_of(db, st.channel):
            if loc.slug not in used or not backdrops.wanted(loc):
                continue
            left = max(0.0, st.budget_usd - (st.cost_usd or 0) - artist.cost)
            art = SP.ensure_extras(loc, artist, left)
            if art is not None:
                loc.params = {**(loc.params or {}), "extras_art": art}
    if artist.cost:
        _record(st, "art", artist.cost)
    db.commit()


LEAD_MS = 1800  # a new place or time opens on the set for a moment before anyone speaks
PICTURE_LEAD_MS = 500  # illustrated stories: the picture already shows the moment, so the voice comes quickly
JOIN_SAME, JOIN_NEW = 500, 900  # dissolves between scenes: same place / a new place or time


def _place(sc: dict) -> tuple:
    loc = sc.get("location")
    return (loc.get("asset"), loc.get("time")) if isinstance(loc, dict) else (loc, sc.get("time"))


def painted_staging(scene: dict, establish: bool, lead: int = LEAD_MS) -> dict:
    """Painted episodes are joined by dissolves, so a scene doesn't fade to black itself; a scene in a new place
    opens on a wide, slowly moving look at the set (the lines start after it)."""
    s = json.loads(json.dumps(scene))
    end = s["duration_ms"]
    s["timeline"] = [e for e in s["timeline"] if not ("transition" in e and e["t"] >= end - 1200)]
    if establish:
        for e in s["timeline"]:
            e["t"] += lead
        for c in s["cast"]:
            if c.get("enter"):
                c["enter_at"] = c.get("enter_at", 0) + lead
        s["timeline"].insert(
            0, {"t": 0, "camera": {"shot": "wide", "move": "pan_right", "duration": lead + 1200}}
        )
        s["duration_ms"] = end + lead
    return s


def scene_joins(st: Story, scenes: list[dict]) -> list[int]:
    """The dissolve (ms) into each scene of the episode (0 for the first, and for every scene of a drawn story)."""
    if not painted(st):
        return [0] * len(scenes)
    return [0] + [
        JOIN_SAME if _place(a) == _place(b) else JOIN_NEW for a, b in zip(scenes, scenes[1:], strict=False)
    ]


def scene_starts(st: Story, scenes: list[dict]) -> list[int]:
    """Where each scene starts in the final video (ms): the dissolves overlap neighbours."""
    joins, out, t = scene_joins(st, scenes), [], 0
    for k, sc in enumerate(scenes):
        t -= joins[k]
        out.append(t)
        t += sc["duration_ms"]
    return out


def ensure_backdrops(db: Session, st: Story) -> None:
    """Paint every location × lighting the screenplay uses that has no painting yet (once per channel, reused by
    every episode). A failure leaves the drawn template: the episode still renders."""
    if not painted(st):
        return
    locs = {loc.slug: loc for loc in locations_of(db, st.channel)}
    need = {
        (sc.get("location"), backdrops.lighting(sc.get("time", "noon")))
        for sc in (st.screenplay or {}).get("scenes", [])
    }
    for slug, light in sorted(n for n in need if n[0] in locs):
        loc = locs[slug]
        if not backdrops.wanted(loc) or backdrops.key_of(loc, light):
            continue
        if (st.cost_usd or 0) + backdrops.USD > st.budget_usd:
            log.warning("no budget left to paint %s/%s: the drawn set is used", slug, light)
            continue
        try:
            cost = backdrops.paint(loc, light, _put)
        except Exception as e:  # noqa: BLE001
            log.warning("painting %s/%s failed (%s): the drawn set is used", slug, light, e)
            continue
        _record(st, "art", cost)
        db.commit()


def ensure_sprites(db: Session, st: Story, scenes: list[dict]) -> None:
    """Draw the character pictures these scenes need that don't exist yet (once per character, reused by every
    episode). Whatever fails or doesn't fit the budget falls back to a near pose, or to the drawn puppet."""
    if not painted(st):
        return
    tb = SP.table()
    chars = cast_of(db, st.channel)
    want: dict[str, set[str]] = {}
    for sc in scenes:
        for e in sc.get("cast", []):
            want.setdefault(e["char"], set()).update(
                {"stand"} if illustrated(st) else SP.needed(sc, e["char"], tb)
            )
    with tempfile.TemporaryDirectory() as td:
        artist = SP.Artist(_put, lambda k: _path(k).read_bytes(), Path(td))
        left = max(0.0, st.budget_usd - (st.cost_usd or 0))
        arts = SP.ensure([c for c in chars if c.slug in want], want, artist, left)
    for c in chars:
        if c.slug in arts and arts[c.slug] != SP.art_of(c):
            c.bible = {**(c.bible or {}), "art": arts[c.slug]}
    if artist.cost:
        _record(st, "art", artist.cost)
    db.commit()


def scene_assets(db: Session, st: Story, scene: dict, lines: list[StoryLine]) -> dict:
    paint = painted(st)
    chars = {}
    for c in cast_of(db, st.channel):
        if c.slug not in {e["char"] for e in scene["cast"]}:
            continue
        tr = dict(c.traits or {})
        if paint and SP.art_of(c).get("sprites", {}).get("stand"):
            tr["sprites"] = SP.assets(c, SP.needed(scene, c.slug), lambda k: _path(k).read_bytes())
        chars[c.slug] = tr
    locs = {loc.slug: _loc_spec(loc, scene["location"].get("time", "noon"), paint) for loc in locations_of(db, st.channel)
            if loc.slug == scene["location"]["asset"]}  # fmt: skip
    starts = {ev["line"]: ev["t"] for ev in scene["timeline"] if "line" in ev}
    placed = {p["asset"] for p in scene.get("props", [])}
    props = (
        SP.props_assets(props_of(db, st.channel), placed, lambda k: _path(k).read_bytes()) if paint else {}
    )
    return {"characters": chars, "locations": locs, **({"props": props} if props else {}),
            "lines": {ln.key: {"start_ms": starts.get(ln.key, 0), "duration_ms": ln.duration_ms, "env": ln.env} for ln in lines},
            "subtitles": {ln.key: ln.text for ln in lines}}  # fmt: skip


def build_scene(
    db: Session, st: Story, i: int, sc: dict, lines: list[StoryLine], note: str = ""
) -> StoryScene:
    poses, expressions = _enum("pose"), _enum("expression")
    chars = {c.slug for c in cast_of(db, st.channel)}
    loc_rows = {loc.slug: loc for loc in locations_of(db, st.channel)}
    locs = set(loc_rows)
    here = loc_rows.get(sc.get("location", ""))
    durs = {ln.key: ln.duration_ms for ln in lines}
    draft = auto_scene(i, sc, lines, poses, expressions)
    source, scene, errs = "auto", draft, []
    paint = painted(st)
    library = {p.slug: p for p in props_of(db, st.channel) if not retired(p)} if paint else {}
    known = set(library) if paint else set(_props())
    sizes = {k: p.size for k, p in library.items()}
    if (note or st.meta.get("llm_scenes", True)) and not illustrated(st):  # illustrated: the timing is enough
        try:
            sj = _llm(db, st, "scenes",
                      PR.scene_json(_compact(_brief(sc)), [{"id": ln.key, "speaker": ln.speaker, "ms": ln.duration_ms, "text": ln.text,
                                         **({"focus": _spec(sc, ln).get("focus")} if ln.speaker == NARRATOR else {})}
                                        for ln in lines],
                                    _compact(draft), ", ".join(poses), ", ".join(expressions), ", ".join(_props()), note,
                                    library=_library_text(library.values()) if paint else None,
                                    set_desc=backdrops.describe(here) if paint and here else ""),
                      max_tokens=12000, temperature=0.4,
                      validate=lambda d: scene_check.check_scene(director_parts(d)[0], characters=chars, locations=locs,
                                                                 lines=durs) + prop_errors(d, known, paint, sizes))  # fmt: skip
            sj, visuals, new = director_parts(sj)
            scene, source = frame_speakers(keep_staging(sj, draft)), "llm"
            if paint:
                add_props(db, st, new, {p["asset"] for p in scene.get("props", [])}, library)
                meta = dict(st.meta or {})
                meta["visuals"] = {**meta.get("visuals", {}), f"s{i + 1:02d}": visuals}
                st.meta = meta
        except Paused:
            raise
        except Exception as e:  # noqa: BLE001 - the deterministic director always works
            errs = [f"LLM scene fell back to the auto director: {e}"[:300]]
    if painted(st):
        prev = st.screenplay["scenes"][i - 1] if i else None
        # an illustrated story starts talking at once: 2.5 s of silence at the start loses viewers
        new_place = _place(prev) != _place(sc) if prev else not illustrated(st)
        scene = painted_staging(scene, new_place, PICTURE_LEAD_MS if illustrated(st) else LEAD_MS)
    final_errs = scene_check.check_scene(scene, characters=chars, locations=locs, lines=durs)
    if final_errs:
        raise ValueError(f"scene {i + 1}: " + "; ".join(final_errs[:5]))
    row = db.scalar(select(StoryScene).where(StoryScene.story_id == st.id, StoryScene.index == i))
    if row is None:
        row = StoryScene(story_id=st.id, index=i)
        db.add(row)
    row.scene_json, row.errors, row.source, row.note, row.status = scene, errs, source, note, "built"
    row.animatic_key = row.final_key = None
    # the scene's dialogue track
    placements = [(next(ev["t"] for ev in scene["timeline"] if ev.get("line") == ln.key), _path(ln.audio_key).read_bytes())
                  for ln in lines]  # fmt: skip
    with tempfile.TemporaryDirectory() as td:
        track = Path(td) / "track.wav"
        audio.mix_track(placements, scene["duration_ms"], track)
        row.audio_key = _put(_key(st, f"scene{i + 1:02d}", "track.wav"), track)
    db.flush()
    return row


def _props() -> list[str]:
    """The engine's flat prop drawings (drawn stories)."""
    return scene_check.schema("scene")["x-props"]


# ------------------------------------------------------------------ painted props (painted stories)

DIRECTOR_EXTRA = ("visuals", "new_props")
PROP_NAME = re.compile(r"^[a-z][a-z0-9_]{0,39}$")


def props_of(db: Session, channel: str) -> list[StoryProp]:
    return list(db.scalars(select(StoryProp).where(StoryProp.channel == channel).order_by(StoryProp.slug)))


def retired(p: StoryProp) -> bool:
    """Props drawn before the things-only, no-writing rule (decision 172): kept for old renders, not offered again."""
    return bool(PERSON.search(p.desc) or WRITING.search(p.desc))


def _library_text(props) -> str:
    return "; ".join(f"{p.slug}: {p.desc} (size {p.size:g})" for p in props) or "(empty)"


def director_parts(d: dict) -> tuple[dict, list, dict]:
    """The director's reply: the Scene JSON, its per-line "visuals" checklist and the "new_props" it asks for."""
    scene = {k: v for k, v in d.items() if k not in DIRECTOR_EXTRA}
    new = d.get("new_props") or {}
    return scene, d.get("visuals") or [], new if isinstance(new, dict) else {}


PERSON = re.compile(
    r"\b(man|men|woman|women|boy|girl|child|children|kid|person|people|lady|gentleman|uncle|aunty|seller|vendor|"
    r"shopkeeper|customer|driver|officer|manager|clerk|teller|guard|waiter|staff|worker|employee|owner|crowd|he|she|"
    r"his|her|wearing)\b",
    re.I,
)
WRITING = re.compile(
    r"\b(reading|reads|written|says|sign|signs|signboard|nameplate|name plate|label|labels|logo|logos|text|letters|"
    r"lettering|words|banner|caption|number plate)\b",
    re.I,
)
SMALL = 0.35  # props shorter than this (relative to an adult) can't stand on the floor by themselves


def prop_errors(d: dict, known: set[str], paint: bool, sizes: dict[str, float] | None = None) -> list[str]:
    """Every placed prop must be one the engine can draw: a flat drawing (drawn stories), or a painted prop from the
    library or described in new_props (painted stories). Painted props are things (no people), carry no writing, and
    a small thing nobody holds rests "on" a table or counter of the scene or hangs on a wall (never mid-air)."""
    if not isinstance(d, dict):
        return ["the reply must be a JSON object"]
    new = d.get("new_props") or {}
    if not isinstance(new, dict):
        return ["new_props must be an object {name: {desc, size, shape}}"]
    errs = []
    size = dict(sizes or {})
    for name, spec in new.items():
        if (
            not PROP_NAME.match(str(name))
            or not isinstance(spec, dict)
            or not str(spec.get("desc", "")).strip()
        ):
            errs.append(f"new_props/{name}: needs a snake_case name and a desc")
            continue
        desc = str(spec["desc"])
        if PERSON.search(desc):
            errs.append(f"new_props/{name}: a prop is a thing, never a person — put people in the cast")
        if WRITING.search(desc):
            errs.append(
                f"new_props/{name}: no writing in props (signs, labels, letters) — describe it plainly"
            )
        try:
            size[name] = float(spec.get("size", 1))
        except (TypeError, ValueError):
            errs.append(f"new_props/{name}: size must be a number")
    props = [p for p in d.get("props") or [] if isinstance(p, dict)]
    surfaces = {
        p.get("asset") for p in props if not p.get("held_by") and not p.get("on") and p.get("y") is None
    }
    for i, p in enumerate(props):
        a = p.get("asset")
        if a not in known and not (paint and a in new):
            errs.append(
                f"props/{i}: {a!r} is not in the prop library" + (" and not in new_props" if paint else "")
            )
            continue
        if not paint:
            continue
        if p.get("on") is not None:
            if p["on"] not in surfaces or size.get(p["on"], 1) < SMALL:
                errs.append(
                    f"props/{i}: 'on' must name a table, counter or stall standing on the floor in this scene"
                )
        elif not p.get("held_by") and size.get(a, 1) < SMALL and p.get("y") is not None and p["y"] > 0.45:
            errs.append(f"props/{i}: {a} would float in the air — rest it 'on' a table/counter of the scene, hang it "
                        "on a wall (y 0.25-0.4), give it to someone, or leave it out")  # fmt: skip
    return errs


def add_props(db: Session, st: Story, new: dict, used: set[str], library: dict[str, StoryProp]) -> None:
    """Add the props the director described (only those it placed) to the channel's library, to be drawn once."""
    for name, spec in new.items():
        if name not in used or name in library:
            continue
        size = spec.get("size", 0.5)
        size = min(
            max(float(size) if isinstance(size, int | float) else 0.5, SP.PROP_SIZE[0]), SP.PROP_SIZE[1]
        )
        shape = spec.get("shape") if spec.get("shape") in SP.SHAPES else "square"
        desc = str(spec["desc"]).strip()[:600]
        p = db.scalar(select(StoryProp).where(StoryProp.channel == st.channel, StoryProp.slug == name))
        if p is not None:  # a retired prop (a person or writing in it): redrawn from the new description
            p.desc, p.size, p.shape, p.art = desc, size, shape, {}
        else:
            p = StoryProp(channel=st.channel, slug=name, desc=desc, size=size, shape=shape, art={})
            db.add(p)
        library[name] = p
    db.flush()


def ensure_props(db: Session, st: Story, scenes: list[dict]) -> None:
    """Draw the painted props these scenes place that have no picture yet (once per channel, reused)."""
    if not painted(st):
        return
    used = {p["asset"] for sc in scenes for p in sc.get("props", [])}
    props = [p for p in props_of(db, st.channel) if p.slug in used]
    with tempfile.TemporaryDirectory() as td:
        artist = SP.Artist(_put, lambda k: _path(k).read_bytes(), Path(td))
        left = max(0.0, st.budget_usd - (st.cost_usd or 0))
        arts = SP.ensure_props(props, artist, left)
    for p in props:
        if p.slug in arts:
            p.art = arts[p.slug]
    if artist.cost:
        _record(st, "art", artist.cost)
    db.commit()


def bundle_js() -> str:
    d = scene_check.engine_dir()
    p = d / "engine2d.js" if (d / "engine2d.js").exists() else d / "dist" / "engine2d.js"
    return p.read_text("utf-8")


def scene_js(scene: dict, assets: dict, w: int, h: int, fade_in_ms: int = 300, offset_ms: int = 0) -> str:
    """Mount the scene; `offset_ms` shifts the clock so a chunk of a long scene starts mid-way."""
    play = (f"E2D.play(document.getElementById('stage'), {json.dumps(scene, ensure_ascii=False)}, "
            f"{json.dumps(assets, ensure_ascii=False)}, {w}, {h}, false, {fade_in_ms})")  # fmt: skip
    if not offset_ms:
        return f"{bundle_js()}\nwindow.__scene = {play};"
    off = offset_ms / 1000
    return (f"{bundle_js()}\nconst __e2d = {play};\n"
            f"window.__scene = {{seek: (s) => __e2d.seek(s + {off}), pause: () => __e2d.pause(), "
            f"duration: () => __e2d.duration() - {off}}};")  # fmt: skip


def render_scene(db: Session, st: Story, row: StoryScene, lines: list[StoryLine], quality: str) -> str:
    w, h, fps = ANIMATIC if quality == "animatic" else FINAL
    scene = row.scene_json
    assets = scene_assets(db, st, scene, lines)
    total = scene["duration_ms"]
    with tempfile.TemporaryDirectory() as td:
        parts = []
        for n, start in enumerate(range(0, total, CHUNK_MS)):
            dur = min(CHUNK_MS, total - start)
            fade = (600 if row.index == 0 else 0) if painted(st) else 300
            js = scene_js(scene, assets, w, h, fade_in_ms=fade if start == 0 else 0, offset_ms=start)
            res = renderer.render(
                html="", css="", js=js, theme_css="", width=w, height=h, fps=fps, duration_ms=dur
            )
            d = Path(td) / f"c{n}"
            d.mkdir()
            parts.append(renderer.collect(res, d)[0])
        video = parts[0]
        if len(parts) > 1:
            lst = Path(td) / "parts.txt"
            lst.write_text("".join(f"file '{p}'\n" for p in parts), "utf-8")
            video = Path(td) / "joined.mp4"
            audio._ffmpeg("-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(video))
        out = Path(td) / "out.mp4"
        audio._ffmpeg("-i", str(video), "-i", str(_path(row.audio_key)), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                      "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest", str(out))  # fmt: skip
        key = _put(_key(st, f"scene{row.index + 1:02d}", f"{quality}.mp4"), out)
    if quality == "animatic":
        row.animatic_key = key
    else:
        row.final_key = key
    db.commit()
    return key


def assemble(db: Session, st: Story, quality: str) -> str:
    rows = db.scalars(select(StoryScene).where(StoryScene.story_id == st.id).order_by(StoryScene.index)).all()
    if quality == "animatic":
        keys = [r.animatic_key for r in rows]
    else:
        keys = [hero.final_for(st.meta or {}, r.index, r.final_key, _path) for r in rows]
    if not keys or not all(keys):
        raise ValueError("some scenes have no render")
    joins = scene_joins(st, [r.scene_json for r in rows])
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "episode.mp4"
        if any(joins):
            dissolve_join([_path(k) for k in keys], [_duration_ms(_path(k)) for k in keys], joins, out)
        else:
            lst = Path(td) / "list.txt"
            lst.write_text("".join(f"file '{_path(k)}'\n" for k in keys), "utf-8")
            audio._ffmpeg("-f", "concat", "-safe", "0", "-i", str(lst), "-c:v", "copy",
                          "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                          "-movflags", "+faststart", str(out))  # fmt: skip
        key = _put(_key(st, f"{quality}.mp4"), out)
        if quality == "final":
            srt = Path(td) / "episode.srt"
            srt.write_text(make_srt(db, st, rows), "utf-8")
            st.srt_key = _put(_key(st, "episode.hi.srt"), srt)
    if quality == "animatic":
        st.animatic_key = key
    else:
        st.final_key = key
    return key


def _duration_ms(p: Path) -> int:
    """A rendered file's real length (a few ms off the scene's duration_ms after frame rounding)."""
    import subprocess

    cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)]
    r = subprocess.run(cmd, capture_output=True, text=True, check=True)  # noqa: S603
    return int(float(r.stdout.strip()) * 1000)


def dissolve_join(paths: list[Path], durs_ms: list[int], joins: list[int], out: Path) -> None:
    """Join scene videos with dissolves, piece by piece so memory stays flat for a 20-minute episode: each scene's
    body (without the overlaps) and each short dissolve are encoded on their own and concatenated; the audio is
    cross-faded in one light audio-only pass, loudness-normalised, and muxed."""
    n = len(paths)
    joins = [0, *[max(1, j) for j in joins[1:]]] + [0]  # joins[k]: into scene k; a 0 after the last scene
    venc = ("-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", "-r", "30")
    with tempfile.TemporaryDirectory() as td:
        pieces = []
        for k in range(n):
            if k:
                j = joins[k]
                tr = Path(td) / f"t{k:02d}.mp4"
                audio._ffmpeg("-ss", f"{(durs_ms[k - 1] - j) / 1000:.3f}", "-t", f"{j / 1000:.3f}", "-i", str(paths[k - 1]),
                              "-t", f"{j / 1000:.3f}", "-i", str(paths[k]), "-filter_complex",
                              f"[0:v]setpts=PTS-STARTPTS,format=yuv420p,fps=30[a];[1:v]setpts=PTS-STARTPTS,format=yuv420p,fps=30[b];"
                              f"[a][b]xfade=transition=fade:duration={j / 1000:.3f}:offset=0[v]",
                              "-map", "[v]", *venc, str(tr))  # fmt: skip
                pieces.append(tr)
            a, b = joins[k], durs_ms[k] - joins[k + 1]
            body = Path(td) / f"b{k:02d}.mp4"
            audio._ffmpeg(
                "-ss", f"{a / 1000:.3f}", "-t", f"{(b - a) / 1000:.3f}", "-i", str(paths[k]), *venc, str(body)
            )
            pieces.append(body)
        lst = Path(td) / "pieces.txt"
        lst.write_text("".join(f"file '{p}'\n" for p in pieces), "utf-8")
        video = Path(td) / "video.mp4"
        audio._ffmpeg("-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(video))
        inputs, fa, a = [], [], "[0:a]"
        for p in paths:
            inputs += ["-i", str(p)]
        for k in range(1, n):
            fa.append(f"{a}[{k}:a]acrossfade=d={joins[k] / 1000:.3f}:c1=tri:c2=tri[a{k}]")
            a = f"[a{k}]"
        fa.append(f"{a}loudnorm=I=-16:TP=-1.5:LRA=11[aout]")
        sound = Path(td) / "sound.m4a"
        audio._ffmpeg(*inputs, "-filter_complex", ";".join(fa), "-map", "[aout]", "-vn",
                      "-c:a", "aac", "-b:a", "192k", "-ar", "48000", str(sound))  # fmt: skip
        audio._ffmpeg("-i", str(video), "-i", str(sound), "-map", "0:v", "-map", "1:a", "-c", "copy", "-shortest",
                      "-movflags", "+faststart", str(out))  # fmt: skip


def _ts(ms: int) -> str:
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def make_srt(db: Session, st: Story, rows: list[StoryScene]) -> str:
    lines = {ln.key: ln for ln in db.scalars(select(StoryLine).where(StoryLine.story_id == st.id))}
    out, n = [], 1
    for r, offset in zip(rows, scene_starts(st, [r.scene_json for r in rows]), strict=True):
        for ev in r.scene_json["timeline"]:
            ln = lines.get(ev.get("line", ""))
            if ln:
                a = offset + ev["t"]
                out.append(f"{n}\n{_ts(a)} --> {_ts(a + ln.duration_ms)}\n{ln.text}\n")
                n += 1
    return "\n".join(out)


def run_scenes(db: Session, st: Story, only: list[str] | None = None) -> None:
    by = _lines_by_scene(db, st)
    bad = [ln.key for ls in by.values() for ln in ls if ln.status != "done"]
    if bad:
        raise GateError(f"lines without audio: {', '.join(bad[:8])} — run Voice first")
    ensure_backdrops(db, st)
    notes = (st.meta or {}).get("scene_notes", {})
    todo = []
    for i, sc in enumerate(st.screenplay["scenes"]):
        sid = f"s{i + 1:02d}"
        row = db.scalar(select(StoryScene).where(StoryScene.story_id == st.id, StoryScene.index == i))
        if row and row.animatic_key and (not only or sid not in only):
            continue
        row = build_scene(db, st, i, sc, by.get(i, []), notes.get(sid, ""))
        db.commit()
        todo.append(row)
    ensure_sprites(db, st, [r.scene_json for r in todo])  # all scenes first: the poses are drawn in one batch
    if illustrated(
        st
    ):  # one painted picture per beat instead of the puppet render; this is also the final video
        from app.storystudio import illustrated as IL

        db.execute(delete(StoryScene).where(StoryScene.story_id == st.id,
                                            StoryScene.index >= len(st.screenplay["scenes"])))  # fmt: skip
        key = IL.render(db, st)
        if key:  # None: the shot list waits for your approval before any picture is painted (#191)
            st.animatic_key = key
        return
    ensure_extras(db, st, [r.scene_json for r in todo])
    ensure_props(db, st, [r.scene_json for r in todo])
    for row in todo:
        render_scene(db, st, row, by.get(row.index, []), "animatic")
    db.execute(
        delete(StoryScene).where(
            StoryScene.story_id == st.id, StoryScene.index >= len(st.screenplay["scenes"])
        )
    )
    assemble(db, st, "animatic")


def run_final(db: Session, st: Story) -> None:
    by = _lines_by_scene(db, st)
    rows = db.scalars(select(StoryScene).where(StoryScene.story_id == st.id).order_by(StoryScene.index)).all()
    if illustrated(st):
        from app.storystudio import illustrated as IL

        st.final_key = (st.meta or {}).get("illustrated_key") or IL.render(db, st)  # made by the Scenes stage
        with tempfile.TemporaryDirectory() as td:
            srt = Path(td) / "episode.srt"
            srt.write_text(make_srt(db, st, list(rows)), "utf-8")
            st.srt_key = _put(_key(st, "episode.hi.srt"), srt)
        return
    for row in rows:  # one at a time: 1080p renders share the renderer with everything else
        if not row.final_key:
            render_scene(db, st, row, by.get(row.index, []), "final")
    if painted(st):
        run_heroes(db, st, list(rows))
    assemble(db, st, "final")


def _frame_at(video: Path, t_s: float) -> bytes:
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "f.jpg"
        audio._ffmpeg("-ss", f"{t_s:.3f}", "-i", str(video), "-frames:v", "1", "-q:v", "2", str(out))
        return out.read_bytes()


def run_heroes(db: Session, st: Story, rows: list[StoryScene]) -> None:
    """Animate the episode's few strongest narration beats with a video model (hero.py), within the budget."""
    lines = {ln.key: ln for ln in db.scalars(select(StoryLine).where(StoryLine.story_id == st.id))}

    def plan(cands: list[dict], n: int) -> list[dict]:
        ids = {c["id"] for c in cands}
        prompt = PR.hero_moments(st.title, str((st.premise or {}).get("logline", "")), cands, n)
        d = _llm(db, st, "hero", prompt, max_tokens=3000, temperature=0.5,
                 validate=lambda d: hero.check_plan(d, ids, n))  # fmt: skip
        return d["moments"]

    def record(cost: float) -> None:
        _record(st, "hero", cost)
        db.commit()

    try:
        hero.apply(st, rows, lines, path=_path, put=_put, key=lambda *p: _key(st, *p), ffmpeg=audio._ffmpeg,
                   frame_at=_frame_at, plan=plan, record=record)  # fmt: skip
    except (Paused, ValueError) as e:
        log.warning("hero moments skipped: %s", e)
    db.commit()


# ------------------------------------------------------------------ publish pack


def _publish(st: Story) -> dict:
    return copy.deepcopy((st.meta or {}).get("publish") or {})


def _save_publish(st: Story, pub: dict) -> None:
    meta = dict(st.meta or {})
    meta["publish"] = copy.deepcopy(pub)  # a fresh object: the JSON column only saves what it sees change
    st.meta = meta


def run_publish(db: Session, st: Story, only: list[str] | None = None) -> None:
    """Titles, description, chapters, tags (one planner call), then 3 thumbnails and 3 Shorts. only=[text|thumbs|
    shorts] redoes one part; thumbs/shorts reuse the saved plan."""
    from app.storystudio import publish as PB

    if not st.final_key:
        raise GateError("render the final video first")
    parts = [p for p in (only or PB.PARTS) if p in PB.PARTS] or list(PB.PARTS)
    tl, scenes = PB.timeline(db, st)
    if not tl:
        raise GateError("the episode has no timed lines")
    pub = _publish(st)
    if "text" in parts or not pub.get("plan"):
        chars = {c.slug: c for c in cast_of(db, st.channel)}
        cast = "; ".join(f"{s}: {chars[s].name} — {(chars[s].bible or {}).get('personality', '')[:80]}"
                         for s in {ln["speaker"] for ln in tl} | set(st.premise.get("cast") or []) if s in chars)  # fmt: skip
        lines = "\n".join(
            f"{ln['i']} [{ln['t']:.0f}-{ln['end']:.0f}] {ln['speaker']}: {ln['text']}" for ln in tl
        )
        sc = "; ".join(f"{s['index']} @ {PB._mmss(s['t'])} {s['location']}" for s in scenes)
        prem = {
            k: st.premise.get(k)
            for k in ("title", "logline", "true_identity", "bullies", "reveal_device", "moral")
        }
        fmt, cfg = fmt_of(st), lint.settings(st.channel)
        src = ST.source_line(st.outline) if fmt == ST.KATHA else ""
        if src:
            prem["source"] = src
        children = {c["slug"] for c in (st.outline or {}).get("cast") or [] if c.get("age") == "child"}
        plan = _llm(db, st, "publish", PR.publish(st.title, prem, cast, lines, sc, int(tl[-1]["end"]), fmt=fmt),
                    max_tokens=6000, temperature=0.7,
                    validate=lambda d: PB.validate_plan(d, tl) + ST.plan_errors(fmt, d, children))  # fmt: skip
        titles = plan["titles"][:5]
        pub = {**pub, "plan": plan, "titles": titles, "title": titles[0]["text"],
               "description": plan["description"].strip(), "chapters_text": PB.chapters_text(plan.get("chapters") or [], tl),
               "tags": plan.get("tags") or [], "hashtags": plan.get("hashtags") or [], "check": None}  # fmt: skip
        if src:  # the katha's source goes in the description automatically (decision #189)
            pub["source"] = src
        audience = (cfg.get("story.made_for_kids") or {}).get(fmt)
        if audience is not None:
            pub["made_for_kids"] = bool(audience)
        _save_publish(st, pub)
        db.commit()
    plan = pub["plan"]
    video = _path(st.final_key)
    work = PB.make_tmp()
    try:
        if "thumbs" in parts:
            pub["thumbs"] = _publish_thumbs(db, st, plan, tl, video, work)
            pub["thumb"] = 0
            _save_publish(st, pub)
            db.commit()
        if "shorts" in parts:
            pub["shorts"] = _publish_shorts(st, plan, tl, video, work)
            _save_publish(st, pub)
            db.commit()
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _publish_thumbs(
    db: Session, st: Story, plan: dict, tl: list[dict], video: Path, work: Path
) -> list[dict]:
    import base64

    from app.storystudio import publish as PB

    chars = {c.slug: c for c in cast_of(db, st.channel)}
    out = []
    for n, t in enumerate(plan.get("thumbs", [])[:3], 1):
        ln = tl[t["moment_line"]]
        refs = [PB._frame(video, (ln["t"] + ln["end"]) / 2, work / f"m{n}.jpg")]
        who = []
        for slug in [s for s in t.get("characters") or [] if s in chars][:2]:
            stand = SP.art_of(chars[slug]).get("sprites", {}).get("stand") if illustrated(st) else None
            if stand:  # their own portrait: a frame of the video may show the person they talk to
                refs.append(_path(stand["raw"]))
                who.append(f"{chars[slug].name} = reference {len(refs)} (same face, hair and clothes)")
                continue
            at = PB._character_time(tl, slug, st.screenplay or {})
            if at is not None:
                refs.append(PB._frame(video, at, work / f"c{n}-{slug}.jpg"))
                who.append(f"{chars[slug].name} = reference {len(refs)}")
        who_txt = "; ".join(who) or "the characters in reference 1"
        art, source = work / f"art{n}.jpg", "ai"
        try:
            if (st.cost_usd or 0) + SPV.picture_usd(story_route(st, "thumbnails")["model"]) > st.budget_usd:
                raise Paused("budget")
            img, cost = SPV.call_picture(
                story_route(st, "thumbnails"),
                PB.art_prompt(
                    t, who_txt + "; reference 1 shows the moment", guard=ST.picture_guard(fmt_of(st))
                ),
                refs,
            )
            _record(st, "publish", cost)
            db.commit()
            raw = work / f"raw{n}.img"
            raw.write_bytes(img)
            audio._ffmpeg("-i", str(raw), "-vf", f"crop=iw:min(ih\\,iw*9/16),scale={PB.THUMB_W}:{PB.THUMB_H}",
                          "-q:v", "2", str(art))  # fmt: skip
        except Exception as e:  # noqa: BLE001 — the video frame still makes a thumbnail
            log.warning("thumbnail art %d: %s — using the video frame", n, e)
            audio._ffmpeg(
                "-i", str(refs[0]), "-vf", f"scale={PB.THUMB_W}:{PB.THUMB_H}", "-q:v", "2", str(art)
            )
            source = "frame"
        page = PB.thumb_html(base64.b64encode(art.read_bytes()).decode(), t["headline"], t.get("highlight", ""),
                             t.get("sub", ""), t.get("sub_side", "left"), seed=n, layout=t.get("layout", ""))  # fmt: skip
        png = PB._still(page, PB.THUMB_W, PB.THUMB_H, work / f"thumb{n}.png")
        jpg = work / f"thumb{n}.jpg"
        audio._ffmpeg("-i", str(png), "-q:v", "2", str(jpg))
        stamp = uuid.uuid4().hex[:8]
        out.append({"idea": t.get("idea", ""), "headline": t["headline"], "sub": t.get("sub", ""), "source": source,
                    "layout": t.get("layout", ""),
                    "key": _put(_key(st, "publish", f"thumb{n}-{stamp}.jpg"), jpg),
                    "art_key": _put(_key(st, "publish", f"art{n}-{stamp}.jpg"), art)})  # fmt: skip
    return out


def _publish_shorts(st: Story, plan: dict, tl: list[dict], video: Path, work: Path) -> list[dict]:
    from app.storystudio import publish as PB

    out = []
    for n, s in enumerate(plan.get("shorts", [])[:3], 1):
        start, end = PB.short_window(tl, s["from_line"], s["to_line"])
        ass = work / f"short{n}.ass"
        ass.write_text(PB.captions_ass(tl, start, end), "utf-8")
        frame = PB._still(
            PB.short_frame_html(s.get("hook") or st.title), PB.SW, PB.SH, work / f"frame{n}.png"
        )
        mp4 = work / f"short{n}.mp4"
        PB.cut_short(video, frame, ass, start, end, mp4)
        out.append({"n": n, "title": s.get("title", ""), "hook": s.get("hook", ""), "start": round(start, 2),
                    "end": round(end, 2),
                    "key": _put(_key(st, "publish", f"short{n}-{uuid.uuid4().hex[:8]}.mp4"), mp4)})  # fmt: skip
    return out


def check_publish(db: Session, st: Story, title: str, description: str) -> dict:
    """Score a title + description against the channel's CTR rules (one planner call)."""
    prem = {k: st.premise.get(k) for k in ("title", "logline", "true_identity", "reveal_device")}
    res = _llm(db, st, "publish", PR.publish_check(title, description, prem), max_tokens=2500, temperature=0.3,
               validate=lambda d: [] if isinstance(d.get("title_score"), int | float) else ["title_score missing"])  # fmt: skip
    pub = _publish(st)
    pub["check"] = {**res, "title": title}
    _save_publish(st, pub)
    db.commit()
    return pub["check"]


RUNNERS = {"premise": run_premise, "outline": run_outline, "screenplay": run_screenplay, "voice": run_voice,
           "scenes": run_scenes, "final": run_final, "publish": run_publish}  # fmt: skip
ITEM_STAGES = {"voice", "scenes", "publish"}


def run_stage(story_id: str, stage: str, only: list[str] | None = None, resume: bool = False) -> None:
    with get_sessionmaker()() as db:
        st = db.get(Story, uuid.UUID(story_id))
        if st is None:
            return
        if not resume:  # a new run of the stage may batch again
            meta = dict(st.meta or {})
            for k in ("batch_rounds", "batch_off"):
                meta[k] = {s: n for s, n in (meta.get(k) or {}).items() if s not in (stage, "pictures")}
            st.meta = meta
            db.commit()
        try:
            if stage in ITEM_STAGES:
                RUNNERS[stage](db, st, only)
            else:
                RUNNERS[stage](db, st)
            mark(st, stage, "review", error=None)
            db.commit()
        except SPV.Batched as e:  # the work went to a half-price batch: wait, then carry on by itself (#190)
            job = {**e.job, "stage": stage, "only": only, "polled_at": _now()}
            st.meta = {**(st.meta or {}), "batch": job}
            mark(st, stage, "batched", error=None)
            db.commit()
            schedule_poll(story_id, 120)
        except Paused as e:
            db.rollback()
            st = db.get(Story, uuid.UUID(story_id))
            mark(st, stage, "paused", error=str(e)[:1000])
            db.commit()
        except Exception as e:  # noqa: BLE001
            log.exception("story stage %s failed", stage)
            db.rollback()
            st = db.get(Story, uuid.UUID(story_id))
            mark(st, stage, "failed", error=f"{e}"[:2000])
            db.commit()


# ------------------------------------------------------------------ batches (decision #190)


def _now() -> float:
    import time

    return time.time()


def schedule_poll(story_id: str, after_s: int) -> None:
    from app.storystudio import tasks

    tasks.story_batch_poll.apply_async((story_id,), countdown=after_s)


def poll_batch(story_id: str) -> None:
    """Check a batched stage's job: still running → look again later; ended → keep its results and run the stage
    again, which uses them and does anything they lack right away."""
    with get_sessionmaker()() as db:
        st = db.get(Story, uuid.UUID(story_id))
        job = (st.meta or {}).get("batch") if st else None
        if not job or status(st, job["stage"]) != "batched":
            return
        waited_h = (_now() - job["submitted_at"]) / 3600
        try:
            results = SPV.poll(job)
        except Exception as e:  # noqa: BLE001 — a failed look is retried; the job is still there
            log.warning("story %s: batch check failed: %s", story_id, e)
            results = None
        if results is None and waited_h < lint.settings(st.channel)["story.batch_max_wait_h"]:
            st.meta = {**st.meta, "batch": {**job, "polled_at": _now()}}
            db.commit()
            schedule_poll(story_id, 180 if waited_h < 1 else 600)
            return
        if results is None:
            SPV.cancel(job)
            results = {"*": {"error": "the batch took too long"}}
        take_batch(st, job, results)
        route = job.get("route") or job["stage"]
        meta = dict(st.meta)
        meta["batch"] = None
        meta["batch_rounds"] = {**(meta.get("batch_rounds") or {}),
                                route: (meta.get("batch_rounds") or {}).get(route, 0) + 1}  # fmt: skip
        st.meta = meta
        mark(st, job["stage"], "running", error=None)
        db.commit()
    from app.storystudio import tasks

    tasks.story_stage.delay(story_id, job["stage"], job.get("only"), True)


def take_batch(st: Story, job: dict, results: dict) -> None:
    """Keep what a batch returned: replies for the text cache, pictures straight into the storyboard."""
    if job["kind"] == "pictures":
        from app.storystudio import illustrated as IL

        IL.take_pictures(st, results)
        return
    got = dict((st.meta or {}).get("batch_text") or {})
    for k in job.get("keys") or []:
        res = results.get(k) or results.get("*") or {"error": "missing from the batch"}
        if "ok" in res:
            _record(st, job["stage"], res["cost"])
        got[k] = (
            {"ok": res["ok"]}
            if "ok" in res and not res.get("cut")
            else {"error": res.get("error", "cut off")}
        )
    st.meta = {**(st.meta or {}), "batch_text": got}


def batch_now(db: Session, st: Story) -> str:
    """The user doesn't want to wait: cancel the batch and do the work right away (full price)."""
    job = (st.meta or {}).get("batch")
    if not job or status(st, job["stage"]) != "batched":
        raise GateError("nothing is waiting for a batch")
    SPV.cancel(job)
    route = job.get("route") or job["stage"]
    st.meta = {**st.meta, "batch": None, "batch_off": {**(st.meta.get("batch_off") or {}), route: True}}
    mark(st, job["stage"], "running", error=None)
    db.commit()
    return job["stage"]


def revive_polls(db: Session) -> None:
    """A poll lost to a worker restart: start it again (called when the story list is read)."""
    for st in db.scalars(select(Story)).all():
        job = (st.meta or {}).get("batch")
        if job and status(st, job.get("stage", "")) == "batched" and _now() - job.get("polled_at", 0) > 1500:
            st.meta = {**st.meta, "batch": {**job, "polled_at": _now()}}
            db.commit()
            schedule_poll(str(st.id), 5)


def estimate_usd(db: Session, st: Story, stage: str) -> float:
    if stage == "voice":
        chars = {c.slug: c for c in cast_of(db, st.channel)}
        lines = db.scalars(
            select(StoryLine).where(StoryLine.story_id == st.id, StoryLine.status != "done")
        ).all()
        narr = casting.narrator_voice(st.channel)
        model = {**{s: (c.voice or {}).get("model", sarvam.DEFAULT_MODEL) for s, c in chars.items()},
                 NARRATOR: narr.get("model", sarvam.DEFAULT_MODEL)}  # fmt: skip
        return round(
            sum(sarvam.cost_usd(len(ln.text), model[ln.speaker]) for ln in lines if ln.speaker in model), 4
        )
    per_min = st.target_s / 60
    return round({"premise": 0.08, "outline": 0.06, "screenplay": 0.15 * max(1, per_min) + 0.1,
                  "scenes": (0.6 * max(1, per_min) + 1.1) if illustrated(st) else 0.04 * max(1, per_min * 2), "final": 0.0, "publish": 0.3}.get(stage, 0.0), 2)  # fmt: skip


def cleanup_story(st: Story) -> None:
    root = get_storage().path(f"storystudio/{st.id}")
    shutil.rmtree(root, ignore_errors=True)
