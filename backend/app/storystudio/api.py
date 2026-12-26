"""Story Studio API: cast & locations library, voice casting/audition, stories and their review-gated stages."""

from __future__ import annotations

import base64
import copy
import hashlib
import hmac
import mimetypes
import re
import time
import uuid
from datetime import date
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.media import parse_range
from app.core.config import get_settings
from app.core.db import get_db
from app.core.deps import get_current_user
from app.llm import settings_store
from app.llm.tts import TtsError, VoiceRef, sarvam
from app.services.storage import get_storage
from app.storystudio import casting, library, lint, originality, plot, scene_check, strategy
from app.storystudio import pipeline as P
from app.storystudio.models import STAGES, Story, StoryCharacter, StoryLine, StoryLocation, StoryScene

router = APIRouter(prefix="/story", tags=["story"], dependencies=[Depends(get_current_user)])
media_router = APIRouter(prefix="/story", tags=["story-media"])  # signed links, no session (like /media)
PREFIX = "storystudio/"
SLUG = r"^[a-z][a-z0-9_]{0,39}$"


# ------------------------------------------------------------------ signed media


def _sig(key: str, exp: int) -> str:
    mac = hmac.new(get_settings().secret_key.encode(), f"story:{key}:{exp}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac[:24]).decode().rstrip("=")


def url(key: str | None, download: str | None = None) -> str | None:
    if not key:
        return None
    exp = int(time.time()) + get_settings().media_url_ttl_s
    u = f"/api/story/media?k={quote(key)}&exp={exp}&sig={_sig(key, exp)}"
    return u + (f"&dl={quote(download)}" if download else "")


SAFE_NAME = r'^[^\\/:*?"<>|\x00-\x1f\x7f]+$'  # any language, but nothing a file system or a header rejects


def disposition(dl: str | None) -> str:
    """Headers are Latin-1: a Hindi title goes in filename* (RFC 6266), with an ASCII fallback for old clients."""
    if not dl:
        return "inline"
    m = re.search(r"(\.[a-z]{2})?\.[A-Za-z0-9]+$", dl)  # ".mp4", ".hi.srt"
    ext = m.group(0) if m else ""
    stem = re.sub(r"[^A-Za-z0-9 .()&_-]", "", dl[: len(dl) - len(ext)]).strip(" .") or "story"
    return f"attachment; filename=\"{stem}{ext}\"; filename*=UTF-8''{quote(dl, safe='')}"


@media_router.get("/media")
def get_media(request: Request, k: str = Query(..., max_length=300), exp: int = Query(...),
              sig: str = Query(..., max_length=64),
              dl: str | None = Query(None, max_length=200, pattern=SAFE_NAME)):  # fmt: skip
    if (
        not k.startswith(PREFIX)
        or ".." in k
        or exp < time.time()
        or not hmac.compare_digest(_sig(k, exp), sig)
    ):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Invalid or expired media link")
    storage = get_storage()
    if not storage.exists(k):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    size = storage.size(k)
    mime = mimetypes.guess_type(k)[0] or "application/octet-stream"
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff",
               "Content-Disposition": disposition(dl)}  # fmt: skip
    try:
        rng = parse_range(request.headers.get("range"), size)
    except ValueError:
        return Response(status_code=416, headers={**headers, "Content-Range": f"bytes */{size}"})
    start, end = rng or (0, size - 1)
    return StreamingResponse(storage.iter_range(k, start, end), status_code=206 if rng else 200, media_type=mime,
                             headers={**headers, "Content-Length": str(end - start + 1),
                                      **({"Content-Range": f"bytes {start}-{end}/{size}"} if rng else {})})  # fmt: skip


# ------------------------------------------------------------------ library


def _char_out(c: StoryCharacter) -> dict:
    return {"id": str(c.id), "slug": c.slug, "name": c.name, "traits": c.traits, "voice": c.voice, "bible": c.bible,
            "locked": c.locked, "version": c.version}  # fmt: skip


def _loc_out(loc: StoryLocation) -> dict:
    return {
        "id": str(loc.id),
        "slug": loc.slug,
        "name": loc.name,
        "template": loc.template,
        "params": loc.params,
    }


@router.get("/library")
def library_view(db: Session = Depends(get_db)):
    sch = scene_check.schema("scene")
    cfg = lint.settings("story")
    plan = strategy.mix_status(db, "story", cfg, originality.FORMATS)
    picker = [k for k in plan["mix"] if k in originality.FORMATS] or list(originality.FORMATS)
    return {
        "characters": [_char_out(c) for c in P.cast_of(db, "story")],
        "locations": [_loc_out(loc) for loc in P.locations_of(db, "story")],
        "sarvam_configured": sarvam.configured(),
        "voices": sarvam.SarvamProvider().list_voices("hi-IN"),
        "survey": casting.survey_data(),
        "templates": sch.get("x-location-templates", []),
        "character_schema": scene_check.schema("character"),
        "narrator": casting.narrator_voice("story"),
        "formats": {
            k: originality.FORMATS[k]["label"] for k in picker
        },  # the channel's format mix (decision #189)
        "default_format": plan["default"],
        "format_plan": plan,
        "lengths": {k: cfg["story.lengths"].get(k) for k in picker if cfg["story.lengths"].get(k)},
        "default_length": {k: v for k, v in cfg["story.default_length"].items() if k in picker},
    }


# ------------------------------------------------------------------ channel settings (decision #189)


def _settings_out() -> dict:
    cfg = lint.settings("story")
    from app.storystudio import providers as SPV

    keys = {p: bool(settings_store.read_raw().get(v)) for p, v in SPV.KEYS.items()}
    keys[SPV.OLD] = bool(settings_store.read_raw().get("OPENROUTER_API_KEY"))
    return {"values": {k: cfg[k] for k in lint.EDITABLE}, "keys": keys,
            "providers": list(SPV.PROVIDERS), "route_stages": [*SPV.TEXT_STAGES, *SPV.PICTURE_STAGES],
            "labels": {**{k: f["label"] for k, f in originality.FORMATS.items()}, **strategy.LABELS}}  # fmt: skip


class SettingsBody(BaseModel):
    values: dict


@router.get("/settings")
def get_story_settings():
    return _settings_out()


@router.put("/settings")
def put_story_settings(body: SettingsBody):
    v = body.values
    mix = v.get("story.format_mix")
    if mix is not None:
        known = set(originality.FORMATS) | set(strategy.LABELS)
        if not isinstance(mix, dict) or any(
            k not in known or not isinstance(n, int | float) or n < 0 for k, n in mix.items()
        ):
            raise HTTPException(422, "format mix: known formats with a share of 0 or more")
        if not sum(n for k, n in mix.items() if k in originality.FORMATS):
            raise HTTPException(422, "format mix: at least one format needs a share above 0")
    if "story.default_format" in v and v["story.default_format"] not in originality.FORMATS:
        raise HTTPException(422, "unknown default format")
    for f in v.get("story.festivals") or []:
        try:
            ok = bool(str(f["name"]).strip()) and bool(date.fromisoformat(str(f["date"])))
        except (KeyError, TypeError, ValueError):
            ok = False
        if not ok:
            raise HTTPException(422, "each festival needs a name and a date (YYYY-MM-DD)")
    titles = v.get("story.competitor_titles")
    if titles is not None:
        if not isinstance(titles, list) or len(titles) > 2000:
            raise HTTPException(422, "competitor titles: a list of at most 2000 titles")
        v["story.competitor_titles"] = [str(t).strip()[:300] for t in titles if str(t).strip()]
    try:
        lint.save_settings(v, "story")
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return _settings_out()


@router.get("/engine2d.js")
def engine_bundle():
    return Response(
        P.bundle_js(), media_type="application/javascript", headers={"Cache-Control": "private, max-age=300"}
    )


@router.post("/library/seed")
def seed(db: Session = Depends(get_db)):
    return {"added": library.seed(db)}


class CharacterBody(BaseModel):
    slug: str = Field(pattern=SLUG)
    name: str = Field(min_length=1, max_length=40)
    traits: dict
    voice: dict = Field(default_factory=dict)
    bible: dict = Field(default_factory=dict)
    locked: bool = False


def _check_voice(v: dict) -> dict:
    if not v:
        return {}
    if v.get("provider", "sarvam") != "sarvam":
        raise HTTPException(422, "only Sarvam voices are enabled")
    known = {(x["model"], x["speaker"]) for x in sarvam.SarvamProvider().list_voices()}
    if (v.get("model"), v.get("speaker")) not in known:
        raise HTTPException(422, f"unknown voice {v.get('model')} / {v.get('speaker')}")
    s = {
        k: float(x)
        for k, x in (v.get("settings") or {}).items()
        if k in ("pitch", "pace", "loudness", "temperature")
    }
    return {"provider": "sarvam", "model": v["model"], "speaker": v["speaker"], "settings": s}


@router.put("/characters")
def save_character(body: CharacterBody, db: Session = Depends(get_db)):
    if body.slug == casting.NARRATOR_SLUG:
        raise HTTPException(422, "“narrator” is reserved for the storyteller's voice")
    traits = {**body.traits, "name": body.name}
    errs = scene_check.check_character(traits)
    if errs:
        raise HTTPException(422, "; ".join(errs[:5]))
    c = db.scalar(select(StoryCharacter).where(StoryCharacter.slug == body.slug))
    if c is None:
        c = StoryCharacter(channel="story", slug=body.slug)
        db.add(c)
    elif c.locked and (c.traits != traits) and body.locked:
        raise HTTPException(409, f"{c.name} is locked: unlock to change the look")
    elif c.traits != traits:
        c.version = (c.version or 1) + 1
    bible = dict(body.bible or {})
    art = (c.bible or {}).get("art")
    if art and c.traits == traits and "art" not in bible:
        bible["art"] = art  # the pictures stay while the look stays; a new look is drawn again
    elif c.traits != traits:
        bible.pop("art", None)
    c.name, c.traits, c.voice, c.bible, c.locked = (
        body.name,
        traits,
        _check_voice(body.voice),
        bible,
        body.locked,
    )
    db.commit()
    return _char_out(c)


@router.delete("/characters/{slug}", status_code=204)
def delete_character(slug: str, db: Session = Depends(get_db)):
    c = db.scalar(select(StoryCharacter).where(StoryCharacter.slug == slug))
    if c is None:
        raise HTTPException(404, "Not found")
    if c.locked:
        raise HTTPException(409, "unlock the character first")
    db.delete(c)
    db.commit()


class LocationBody(BaseModel):
    slug: str = Field(pattern=SLUG)
    name: str = Field(min_length=1, max_length=80)
    template: str
    params: dict = Field(default_factory=dict)


@router.put("/locations")
def save_location(body: LocationBody, db: Session = Depends(get_db)):
    if body.template not in scene_check.schema("scene").get("x-location-templates", []):
        raise HTTPException(422, f"unknown template {body.template}")
    loc = db.scalar(select(StoryLocation).where(StoryLocation.slug == body.slug))
    if loc is None:
        loc = StoryLocation(channel="story", slug=body.slug)
        db.add(loc)
    loc.name, loc.template, loc.params = body.name, body.template, body.params
    db.commit()
    return _loc_out(loc)


# ------------------------------------------------------------------ voices


class AuditionBody(BaseModel):
    text: str = Field("", max_length=400)
    voice: dict | None = None  # try a voice before saving it


@router.post("/characters/{slug}/audition")
def audition(slug: str, body: AuditionBody, db: Session = Depends(get_db)):
    """Speak a line in the character's (or a candidate) voice. Cached: the same line + voice is free."""
    if slug == casting.NARRATOR_SLUG:
        own = casting.narrator_voice("story")
    else:
        c = db.scalar(select(StoryCharacter).where(StoryCharacter.slug == slug))
        if c is None:
            raise HTTPException(404, "Not found")
        own = c.voice
    v = _check_voice(body.voice) if body.voice else own
    if not v:
        raise HTTPException(422, "no voice to audition")
    text = body.text.strip() or casting.TEST_LINE
    try:
        row, cached = P.speak(
            db, text, VoiceRef("sarvam", v["speaker"], v["model"], v.get("settings") or {}), "hi-IN"
        )
    except TtsError as e:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY if e.kind != "needs_edit" else 422, str(e)) from e
    db.commit()
    return {"url": url(row.audio_key), "cached": cached, "cost_usd": 0.0 if cached else row.cost_usd}


class NarratorBody(BaseModel):
    voice: dict


@router.put("/narrator")
def save_narrator(body: NarratorBody):
    """The storyteller's voice for every story on the channel (narration lines are re-voiced on the next Voice run)."""
    v = _check_voice(body.voice)
    if not v:
        raise HTTPException(422, "choose a voice")
    casting.save_narrator_voice(v, "story")
    return {"narrator": v}


@router.post("/casting/survey", status_code=202)
def run_survey():
    """Measure every candidate voice's pitch once (≈₹8 for all), so auto-cast can pick by register."""
    from app.storystudio import tasks

    if not sarvam.configured():
        raise HTTPException(409, "Add the Sarvam API key in Settings → AI providers first")
    tasks.story_survey.delay()
    return {"status": "running"}


@router.post("/casting/auto")
def auto_cast(force: bool = False, db: Session = Depends(get_db)):
    chars = [c for c in P.cast_of(db, "story") if force or not (c.voice or {}).get("speaker")]
    chars = [c for c in chars if not c.locked or not (c.voice or {}).get("speaker")]
    voices = casting.auto_cast([{"slug": c.slug, "traits": c.traits, "voice": {}} for c in chars])
    for c in chars:
        if c.slug in voices:
            c.voice = voices[c.slug]
    db.commit()
    return {"cast": {c.slug: c.voice for c in chars}}


# ------------------------------------------------------------------ stories


class StoryBody(BaseModel):
    title: str = Field("", max_length=160)
    target_s: int = Field(720, ge=20, le=3600)
    brief: str = Field("", max_length=2000)
    budget_usd: float = Field(4.0, gt=0, le=50)
    format: str | None = None  # originality.FORMATS; new stories default to the setting story.default_format


def _format(v: str | None) -> str | None:
    if v is not None and v not in originality.FORMATS:
        raise HTTPException(422, f"unknown format {v!r}")
    return v


def _get(db: Session, story_id: uuid.UUID) -> Story:
    st = db.get(Story, story_id)
    if st is None:
        raise HTTPException(404, "Story not found")
    return st


COST_LINES = [("script", "Script", ("premise", "outline", "screenplay")), ("voice", "Voice", ("voice",)),
              ("art", "Characters and sets", ("art", "scenes")), ("scene_plan", "Scene plans", ("scene_plan",)),
              ("pictures", "Pictures", ("pictures",)), ("clips", "Animated clips", ("clips", "hero")),
              ("illustrate", "Plans, pictures and clips (older episodes)", ("illustrate",)),
              ("packaging", "Titles, description and thumbnails", ("publish",))]  # fmt: skip


def cost_lines(costs: dict) -> dict[str, float]:
    """A story's recorded costs in the page's lines (#191); a line with nothing in it is left out."""
    out = {key: round(sum(costs.get(k, 0) for k in keys), 4) for key, _, keys in COST_LINES}
    known = {k for _, _, keys in COST_LINES for k in keys}
    rest = round(sum(v for k, v in costs.items() if k not in known), 4)
    if rest:
        out["other"] = rest
    return {k: v for k, v in out.items() if v}


def _cost_out(db: Session, st: Story) -> dict:
    prev = db.scalar(select(Story).where(Story.channel == st.channel, Story.id != st.id,
                                         Story.created_at < st.created_at, Story.cost_usd > 0)
                     .order_by(Story.created_at.desc()).limit(1))  # fmt: skip
    return {"labels": {k: label for k, label, _ in COST_LINES} | {"other": "Other"},
            "lines": cost_lines((st.meta or {}).get("costs") or {}),
            "previous": {"title": prev.title, "total": round(prev.cost_usd or 0, 4),
                         "lines": cost_lines((prev.meta or {}).get("costs") or {})} if prev else None}  # fmt: skip


def _shotlist_out(st: Story) -> list[dict]:
    cache = (st.meta or {}).get("illustrated") or {}
    return [{"scene": int(i), "shots": [{"k": k, **{f: s.get(f) for f in ("lines", "characters", "camera", "picture",
                                                                      "hero", "subtle", "same_as", "flashback", "paints",
                                                                      "safe_changes", "reused")},
                                          "url": url(s.get("key")), "clip_url": url(s.get("clip"))}
                                         for k, s in enumerate(sc.get("shots", []))]}
            for i, sc in sorted(cache.items(), key=lambda x: int(x[0]))]  # fmt: skip


def _story_out(db: Session, st: Story, full: bool = True) -> dict:
    out = {"id": str(st.id), "title": st.title, "target_s": st.target_s, "brief": st.brief, "stage": st.stage,
           "stages": st.stages, "cost_usd": round(st.cost_usd or 0, 4), "budget_usd": st.budget_usd,
           "finished": st.finished, "created_at": st.created_at.isoformat() if st.created_at else None,
           "final_url": url(st.final_key), "animatic_url": url(st.animatic_key), "format": P.fmt_of(st),
           "batch": {k: v for k, v in ((st.meta or {}).get("batch") or {}).items()
                     if k in ("provider", "kind", "count", "submitted_at", "stage")} or None}  # fmt: skip
    if not full:
        return out
    lines = db.scalars(
        select(StoryLine).where(StoryLine.story_id == st.id).order_by(StoryLine.scene_index, StoryLine.index)
    )
    scenes = db.scalars(select(StoryScene).where(StoryScene.story_id == st.id).order_by(StoryScene.index))
    out.update(
        premises=st.premises, premise=st.premise, outline=st.outline, screenplay=st.screenplay, judge=st.judge,
        fingerprint=st.fingerprint, meta=st.meta,
        final_download=url(st.final_key, download=f"{_safe(st.title)}.mp4"),
        srt_url=url(st.srt_key, download=f"{_safe(st.title)}.hi.srt"),
        lines=[{"key": ln.key, "scene": ln.scene_index, "speaker": ln.speaker, "text": ln.text, "emotion": ln.emotion,
                "action": ln.action, "status": ln.status, "error": ln.error, "duration_ms": ln.duration_ms,
                "url": url(ln.audio_key)} for ln in lines],
        scenes=[{"index": s.index, "source": s.source, "errors": s.errors, "note": s.note, "status": s.status,
                 "duration_ms": (s.scene_json or {}).get("duration_ms", 0), "scene_json": s.scene_json,
                 "animatic_url": url(s.animatic_key), "final_url": url(s.final_key)} for s in scenes],
        estimates={stg: P.estimate_usd(db, st, stg) for stg in STAGES},
        publish=_publish_out(st),
        costs=_cost_out(db, st),
        shotlist=_shotlist_out(st),
        shotlist_pending=bool((st.meta or {}).get("shotlist_pending")),
        clips_per_episode=_clips(st),
        subtle_clips=_subtle(st),
    )  # fmt: skip
    return out


def _publish_out(st: Story) -> dict | None:
    from app.storystudio import publish as PB

    pub = (st.meta or {}).get("publish")
    if not pub:
        return None
    name = _safe(st.title)
    return {k: pub.get(k) for k in ("titles", "title", "description", "chapters_text", "tags", "hashtags", "thumb",
                                    "made_for_kids", "source",
                                    "check")} | {  # fmt: skip
        "full_description": PB.full_description(pub),
        "thumbs": [{**{k: t.get(k) for k in ("idea", "headline", "sub", "source", "layout")}, "url": url(t["key"]),
                    "download": url(t["key"], download=f"{name}-thumb{i + 1}.jpg")}
                   for i, t in enumerate(pub.get("thumbs") or [])],
        "shorts": [{**{k: x.get(k) for k in ("n", "title", "hook", "start", "end")}, "url": url(x["key"]),
                    "download": url(x["key"], download=f"{name}-short{x['n']}.mp4")}
                   for x in pub.get("shorts") or []],
    }  # fmt: skip


def _safe(title: str) -> str:
    return re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]', "", title or "story")[:80].strip(" .") or "story"


@router.get("/stories")
def list_stories(db: Session = Depends(get_db)):
    rows = db.scalars(select(Story).order_by(Story.created_at.desc()).limit(200)).all()
    try:
        P.revive_polls(db)  # a batch check lost to a worker restart starts again
    except Exception:  # noqa: BLE001, S110 — never block the list
        pass
    return [_story_out(db, st, full=False) for st in rows]


@router.post("/stories", status_code=201)
def create_story(body: StoryBody, db: Session = Depends(get_db)):
    st = Story(channel="story", title=body.title, target_s=body.target_s, brief=body.brief,
               budget_usd=body.budget_usd, stages=P.initial_stages(),
               meta={"format": _format(body.format) or lint.settings("story")["story.default_format"],
                     "art_style": P.ART_STYLE})  # fmt: skip
    db.add(st)
    db.commit()
    return _story_out(db, st)


@router.get("/stories/{story_id}")
def get_story(story_id: uuid.UUID, db: Session = Depends(get_db)):
    return _story_out(db, _get(db, story_id))


class BudgetBody(BaseModel):
    budget_usd: float = Field(gt=0, le=50)


@router.put("/stories/{story_id}/budget")
def set_budget(story_id: uuid.UUID, body: BudgetBody, db: Session = Depends(get_db)):
    """Raise (or lower) one episode's spending cap; a paused stage can then be run again."""
    st = _get(db, story_id)
    st.budget_usd = round(body.budget_usd, 2)
    db.commit()
    return _story_out(db, st)


@router.patch("/stories/{story_id}")
def update_story(story_id: uuid.UUID, body: StoryBody, db: Session = Depends(get_db)):
    st = _get(db, story_id)
    st.title, st.target_s, st.brief, st.budget_usd = (
        body.title or st.title,
        body.target_s,
        body.brief,
        body.budget_usd,
    )
    if _format(body.format) and body.format != P.fmt_of(st):
        if P.status(st, "premise") == "approved":
            raise HTTPException(409, "the premise is approved: re-open it to change the format")
        st.meta = {**(st.meta or {}), "format": body.format}
    db.commit()
    return _story_out(db, st)


@router.delete("/stories/{story_id}", status_code=204)
def delete_story(story_id: uuid.UUID, db: Session = Depends(get_db)):
    st = _get(db, story_id)
    if any(P.status(st, s) == "running" for s in STAGES):
        raise HTTPException(409, "a stage is running")
    if (st.meta or {}).get("batch"):
        from app.storystudio import providers as SPV

        SPV.cancel(st.meta["batch"])
    P.cleanup_story(st)
    db.delete(st)
    db.commit()


class RunBody(BaseModel):
    only: list[str] | None = Field(None, max_length=500)


@router.post("/stories/{story_id}/stages/{stage}/run", status_code=202)
def run_stage(story_id: uuid.UUID, stage: str, body: RunBody | None = None, db: Session = Depends(get_db)):
    from app.storystudio import tasks

    st = _get(db, story_id)
    try:
        P.check_can_run(st, stage)
    except P.GateError as e:
        raise HTTPException(409, str(e)) from e
    if stage == "voice" and not sarvam.configured():
        raise HTTPException(409, "Add the Sarvam API key in Settings → AI providers first")
    if any(P.status(st, s) in ("running", "batched") for s in STAGES):
        raise HTTPException(409, "another stage of this story is running or waiting for a batch")
    P.mark(st, stage, "running", error=None)
    st.stage = stage
    db.commit()
    tasks.story_stage.delay(str(st.id), stage, (body or RunBody()).only)
    return {"status": "running"}


@router.post("/stories/{story_id}/batch/now", status_code=202)
def batch_now(story_id: uuid.UUID, db: Session = Depends(get_db)):
    """Stop waiting for a batch: cancel it and do the work right away (full price)."""
    from app.storystudio import tasks

    st = _get(db, story_id)
    only = ((st.meta or {}).get("batch") or {}).get("only")
    try:
        stage = P.batch_now(db, st)
    except P.GateError as e:
        raise HTTPException(409, str(e)) from e
    tasks.story_stage.delay(str(st.id), stage, only, True)
    return {"status": "running"}


def _clips(st: Story) -> int:
    from app.storystudio import illustrated as IL
    from app.storystudio import lint

    return IL.clips_wanted(st, lint.settings(st.channel))


def _subtle(st: Story) -> int:
    from app.storystudio import illustrated as IL
    from app.storystudio import lint

    return IL.subtle_wanted(st, lint.settings(st.channel))


def _start_scenes(db: Session, st: Story) -> None:
    from app.storystudio import tasks

    try:
        P.check_can_run(st, "scenes")
    except P.GateError as e:
        raise HTTPException(409, str(e)) from e
    if any(P.status(st, s) in ("running", "batched") for s in STAGES):
        raise HTTPException(409, "another stage of this story is running or waiting for a batch")
    P.mark(st, "scenes", "running", error=None)
    st.stage = "scenes"
    db.commit()
    tasks.story_stage.delay(str(st.id), "scenes")


@router.post("/stories/{story_id}/shotlist/approve", status_code=202)
def approve_shotlist(story_id: uuid.UUID, db: Session = Depends(get_db)):
    """You've read the shot list: paint its pictures (one batch, or right away; Settings → Story)."""
    st = _get(db, story_id)
    if not (st.meta or {}).get("shotlist_pending"):
        raise HTTPException(409, "there is no shot list waiting for approval")
    st.meta = {**(st.meta or {}), "shotlist_approved": True}
    _start_scenes(db, st)
    return {"status": "running"}


class ClipsBody(BaseModel):
    clips: int = Field(ge=0, le=6)
    subtle: int | None = Field(default=None, ge=0, le=10)  # small-movement clips (#193)


@router.post("/stories/{story_id}/clips")
def set_clips(story_id: uuid.UUID, body: ClipsBody, db: Session = Depends(get_db)):
    """This episode's number of animated clips (hook, turn, climax first). Fewer than planned drops the extras; more
    than planned needs the shot list planned again."""
    st = _get(db, story_id)
    st.meta = {**(st.meta or {}), "clips_per_episode": body.clips,
               **({"subtle_clips": body.subtle} if body.subtle is not None else {})}  # fmt: skip
    db.commit()
    return _story_out(db, st)


class RepaintBody(BaseModel):
    shots: list[str] = Field(min_length=1, max_length=40)  # "scene:shot"
    note: str = Field(default="", max_length=400)


@router.post("/stories/{story_id}/shots/repaint")
def repaint(story_id: uuid.UUID, body: RepaintBody, db: Session = Depends(get_db)):
    """Mark shots to paint again (with an optional note added to the picture). A shot already painted
    1 + story.max_repaints times keeps its picture (#191). Run the scenes stage afterwards."""
    from sqlalchemy.orm.attributes import flag_modified

    from app.storystudio import lint

    st = _get(db, story_id)
    if P.status(st, "scenes") == "approved":
        raise HTTPException(409, "re-open the scenes stage first")
    cap = 1 + int(lint.settings(st.channel)["story.max_repaints"])
    cache = copy.deepcopy((st.meta or {}).get("illustrated") or {})
    done, capped = [], []
    for ref in body.shots:
        i, _, k = ref.partition(":")
        shots = (cache.get(i) or {}).get("shots") or []
        if not k.isdigit() or int(k) >= len(shots) or shots[int(k)].get("same_as") is not None:
            raise HTTPException(422, f"no such new-picture shot: {ref}")
        s = shots[int(k)]
        if s.get("paints", 0) >= cap:
            capped.append(ref)
            continue
        s.pop("key", None)
        s.pop("clip", None)
        s.pop("reused", None)
        if body.note:
            s["picture"] = f"{s.get('picture', '')} {body.note}".strip()
        done.append(ref)
    st.meta = {**(st.meta or {}), "illustrated": cache}
    flag_modified(st, "meta")
    db.commit()
    return {"marked": done, "capped": capped, "cap": cap}


class BlindBody(BaseModel):
    story_id: uuid.UUID
    stage: str


@router.get("/blind-tests")
def blind_tests():
    from app.storystudio import blindtest

    return blindtest.tests("story")


@router.post("/blind-tests", status_code=202)
def start_blind_test(body: BlindBody, db: Session = Depends(get_db)):
    from app.storystudio import blindtest, tasks

    st = _get(db, body.story_id)
    try:
        t = blindtest.start_pictures(db, st) if body.stage == "pictures" else blindtest.start(st, body.stage)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    tasks.story_blind_test.delay(st.channel, t["id"])
    return t


class PickBody(BaseModel):
    label: str = Field(min_length=1, max_length=1)


@router.post("/blind-tests/{test_id}/pick")
def pick_blind_test(test_id: str, body: PickBody):
    from app.storystudio import blindtest

    try:
        return blindtest.pick("story", test_id, body.label)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e


@router.post("/stories/{story_id}/stages/{stage}/approve")
def approve(story_id: uuid.UUID, stage: str, db: Session = Depends(get_db)):
    st = _get(db, story_id)
    try:
        P.approve(st, stage)
    except P.GateError as e:
        raise HTTPException(409, str(e)) from e
    db.commit()
    return _story_out(db, st)


@router.post("/stories/{story_id}/stages/{stage}/reopen")
def reopen(story_id: uuid.UUID, stage: str, db: Session = Depends(get_db)):
    st = _get(db, story_id)
    try:
        P.reopen(st, stage)
    except P.GateError as e:
        raise HTTPException(409, str(e)) from e
    db.commit()
    return _story_out(db, st)


class ChooseBody(BaseModel):
    index: int | None = Field(None, ge=0, le=9)
    custom: str | None = Field(None, max_length=2000)


@router.post("/stories/{story_id}/premise")
def choose(story_id: uuid.UUID, body: ChooseBody, db: Session = Depends(get_db)):
    st = _get(db, story_id)
    if P.status(st, "premise") not in ("review", "ready", "failed"):
        raise HTTPException(409, "re-open the premise stage first")
    try:
        P.choose_premise(st, body.index, body.custom)
    except P.GateError as e:
        raise HTTPException(422, str(e)) from e
    if P.status(st, "premise") != "review":
        P.mark(st, "premise", "review", error=None)
    db.commit()
    return _story_out(db, st)


class PlotEdit(BaseModel):
    secret: str | None = Field(None, max_length=1000)
    scheme: str | None = Field(None, max_length=1000)
    deadline: str | None = Field(None, max_length=300)
    beats: dict[int, str] = Field(default_factory=dict)  # beat number → new summary


@router.put("/stories/{story_id}/outline")
def edit_outline(story_id: uuid.UUID, body: PlotEdit, db: Session = Depends(get_db)):
    """Edit the plot of a plot-driven story before its script is written."""
    st = _get(db, story_id)
    if P.fmt_of(st) not in plot.FORMATS or P.status(st, "outline") != "review":
        raise HTTPException(409, "the outline is not open for editing")
    out = copy.deepcopy(st.outline)
    for k in ("secret", "scheme", "deadline"):
        if getattr(body, k) is not None:
            out["plot"][k] = getattr(body, k).strip()
    for i, text in body.beats.items():
        if not 0 <= i < len(out["beats"]) or not text.strip():
            raise HTTPException(422, f"beat {i}: no such beat, or empty")
        out["beats"][i]["summary"] = text.strip()[:2000]
    st.outline = out
    db.commit()
    return _story_out(db, st)


class LineEdit(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    emotion: str | None = None
    action: str | None = None


@router.put("/stories/{story_id}/lines/{key}")
def edit_line(story_id: uuid.UUID, key: str, body: LineEdit, db: Session = Depends(get_db)):
    """Edit one line (screenplay review, or after audition). Its audio is redone on the next Voice run."""
    st = _get(db, story_id)
    if P.status(st, "screenplay") == "approved" and P.status(st, "voice") == "approved":
        raise HTTPException(409, "re-open Voice to edit lines")
    m = re.fullmatch(r"s(\d{2})_l(\d{2})", key)
    if not m:
        raise HTTPException(404, "Not found")
    i, j = int(m.group(1)) - 1, int(m.group(2)) - 1
    sp = dict(st.screenplay)
    try:
        ln = dict(sp["scenes"][i]["lines"][j])
    except (KeyError, IndexError) as e:
        raise HTTPException(404, "Not found") from e
    ln["text"] = body.text.strip()
    if body.emotion:
        if body.emotion not in P._enum("expression"):
            raise HTTPException(422, "unknown emotion")
        ln["emotion"] = body.emotion
    if body.action:
        if body.action not in P._enum("pose"):
            raise HTTPException(422, "unknown action")
        ln["action"] = body.action
    scenes = [dict(s) for s in sp["scenes"]]
    scenes[i]["lines"] = [*scenes[i]["lines"][:j], ln, *scenes[i]["lines"][j + 1 :]]
    sp["scenes"] = scenes
    st.screenplay = sp
    P.sync_lines(db, st)
    if P.fmt_of(st) in plot.FORMATS:
        plot.recheck(db, st)
    db.commit()
    return _story_out(db, st)


class NoteBody(BaseModel):
    note: str = Field("", max_length=1000)


@router.post("/stories/{story_id}/scenes/{index}/redo")
def redo_scene(story_id: uuid.UUID, index: int, body: NoteBody, db: Session = Depends(get_db)):
    """Mark a scene for re-staging with a director's note; run Scenes with only=[sNN] to redo just it."""
    st = _get(db, story_id)
    sid = f"s{index + 1:02d}"
    meta = dict(st.meta or {})
    notes = dict(meta.get("scene_notes", {}))
    notes[sid] = body.note.strip()
    meta["scene_notes"] = notes
    st.meta = meta
    db.commit()
    return {"scene": sid, "note": notes[sid]}


class PublishEdit(BaseModel):
    title: str | None = Field(None, max_length=100)
    description: str | None = Field(None, max_length=4500)
    tags: list[str] | None = Field(None, max_length=40)
    thumb: int | None = Field(None, ge=0, le=2)


@router.put("/stories/{story_id}/publish")
def edit_publish(story_id: uuid.UUID, body: PublishEdit, db: Session = Depends(get_db)):
    """Pick/edit the title, description, tags and thumbnail of the publish pack."""
    st = _get(db, story_id)
    pub = copy.deepcopy((st.meta or {}).get("publish") or {})
    if not pub:
        raise HTTPException(409, "run Publish first")
    if body.title is not None:
        pub["title"] = body.title.strip()
    if body.description is not None:
        pub["description"] = body.description.strip()
    if body.tags is not None:
        pub["tags"] = [t.strip()[:60] for t in body.tags if t.strip()]
    if body.thumb is not None:
        if body.thumb >= len(pub.get("thumbs") or []):
            raise HTTPException(422, "no such thumbnail")
        pub["thumb"] = body.thumb
    meta = dict(st.meta or {})
    meta["publish"] = pub
    st.meta = meta
    db.commit()
    return _story_out(db, st)


class CheckBody(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    description: str = Field("", max_length=5000)


@router.post("/stories/{story_id}/publish/check")
def check_publish(story_id: uuid.UUID, body: CheckBody, db: Session = Depends(get_db)):
    """Score a title + description for click-through (one planner call, a few cents)."""
    st = _get(db, story_id)
    try:
        return P.check_publish(db, st, body.title.strip(), body.description.strip())
    except P.Paused as e:
        raise HTTPException(409, str(e)) from e
    except ValueError as e:
        raise HTTPException(502, str(e)) from e
