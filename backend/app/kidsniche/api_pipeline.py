"""Kids Studio pipeline API: run stages, choose the idea, review/edit items, Shorts."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user
from app.kidsniche import media as KM
from app.kidsniche import pipeline as KP
from app.kidsniche import stages as G
from app.kidsniche.api import _episode_out, _get
from app.kidsniche.models import STAGES, KidsEpisode, KidsLine, KidsRender, KidsScene, KidsShot

router = APIRouter(prefix="/kids", tags=["kids"], dependencies=[Depends(get_current_user)])


class RunBody(BaseModel):
    redo: bool = False
    only: list[str] | None = Field(None, max_length=200)  # shot / line ids to redo
    override_budget: bool = False


@router.get("/episodes/{episode_id}/estimate/{stage}")
def stage_estimate(episode_id: uuid.UUID, stage: str, db: Session = Depends(get_db)):
    ep = _get(db, KidsEpisode, episode_id, "Episode")
    return {"stage": stage, "estimate_usd": KP.estimate(db, ep, stage)}


@router.post("/episodes/{episode_id}/stages/{stage}/run", status_code=status.HTTP_202_ACCEPTED)
def run_stage(episode_id: uuid.UUID, stage: str, body: RunBody | None = None, db: Session = Depends(get_db)):
    from app.kidsniche import tasks

    ep = _get(db, KidsEpisode, episode_id, "Episode")
    body = body or RunBody()
    try:
        G.check_can_run(ep, stage)
    except G.GateError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
    if G.status(ep, stage) == "approved":
        raise HTTPException(status.HTTP_409_CONFLICT, "Re-open the stage before running it again")
    est = 0.0 if body.only else KP.estimate(db, ep, stage)
    if not body.override_budget and est > 0 and (ep.cost_usd or 0) + est > ep.budget_usd:
        raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED,
                            f"Estimated ${est:.2f} would pass the episode budget (${ep.budget_usd:.2f}, spent "
                            f"${ep.cost_usd:.2f}). Raise the budget or run anyway.")  # fmt: skip
    G.mark(ep, stage, "running", error=None, estimate_usd=est)
    ep.stage = stage
    db.commit()
    tasks.kids_stage.delay(str(ep.id), stage, body.redo, body.only)
    return {"status": "running", "estimate_usd": est}


class ChooseBody(BaseModel):
    index: int = Field(ge=0, le=9)


@router.post("/episodes/{episode_id}/idea/choose")
def choose_idea(episode_id: uuid.UUID, body: ChooseBody, db: Session = Depends(get_db)):
    ep = _get(db, KidsEpisode, episode_id, "Episode")
    ideas = ((ep.stages or {}).get("idea", {}).get("output") or {}).get("ideas") or []
    if body.index >= len(ideas):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such idea")
    if G.status(ep, "idea") == "approved":
        raise HTTPException(status.HTTP_409_CONFLICT, "Re-open the idea stage to change the idea")
    KP.choose_idea(db, ep, body.index)
    db.commit()
    return _episode_out(ep, db)


def _shorts_out(ep: KidsEpisode) -> dict:
    sh = (ep.stages or {}).get("_shorts") or {}
    items = []
    for it in sh.get("items", []):
        files = it.get("files", {})
        items.append({**{k: v for k, v in it.items() if k != "files"},
                      "files": {lg: KM.url(k) for lg, k in files.items()},
                      "downloads": {lg: KM.url(k, download=f"ep{ep.number}-short{it['n']}-{lg}.mp4")
                                    for lg, k in files.items()}})  # fmt: skip
    return {"status": sh.get("status"), "error": sh.get("error"), "items": items}


@router.get("/episodes/{episode_id}/detail")
def episode_detail(episode_id: uuid.UUID, db: Session = Depends(get_db)):
    """Everything the workspace shows: scenes, lines (voice links), shots (picture/clip links), renders, Shorts."""
    ep = _get(db, KidsEpisode, episode_id, "Episode")
    scenes = db.scalars(
        select(KidsScene).where(KidsScene.episode_id == ep.id).order_by(KidsScene.order)
    ).all()
    lines = db.scalars(select(KidsLine).where(KidsLine.episode_id == ep.id)
                       .order_by(KidsLine.scene_order, KidsLine.order)).all()  # fmt: skip
    shots = db.scalars(select(KidsShot).where(KidsShot.episode_id == ep.id).order_by(KidsShot.order)).all()
    renders = db.scalars(
        select(KidsRender).where(KidsRender.episode_id == ep.id).order_by(KidsRender.language)
    ).all()
    n = ep.number
    return {
        **_episode_out(ep, db),
        "outputs": {s: (ep.stages or {}).get(s, {}).get("output") for s in STAGES},
        "scenes": [{"id": str(s.id), "order": s.order, "act": s.act, "location": s.location,
                    "time_of_day": s.time_of_day, "mood": s.mood, "summary": s.summary, "characters": s.characters}
                   for s in scenes],
        "lines": [{"id": str(ln.id), "order": ln.order, "scene": ln.scene_order,
                   "shot_id": str(ln.shot_id) if ln.shot_id else None, "speaker": ln.speaker,
                   "delivery": ln.delivery, "en": ln.text_en, "hi": ln.text_hi, "needs_sync": ln.needs_sync,
                   "audio": {lg: {"ms": a.get("ms"), "url": KM.url(a.get("key"))} for lg, a in (ln.audio or {}).items()}}
                  for ln in lines],
        "shots": [{"id": str(s.id), "order": s.order, "scene_id": str(s.scene_id), "type": s.shot_type,
                   "camera": s.camera, "characters": s.characters, "picture_prompt": s.meta.get("picture", ""),
                   "motion": s.meta.get("motion", ""), "location": s.meta.get("location", ""),
                   "duration_ms": s.duration_ms, "status": s.status, "error": s.error, "regen_count": s.regen_count,
                   "cost_usd": s.cost_usd, "picture": KM.url(s.media.get("picture")), "clip": KM.url(s.media.get("clip")),
                   "layout": s.meta.get("layout") or "full", "card": s.meta.get("card"),
                   "bad": {"picture_prompt": (s.meta.get("bad") or {}).get("picture", ""),
                           "characters": (s.meta.get("bad") or {}).get("characters", []),
                           "picture": KM.url(s.media.get("picture_b")), "clip": KM.url(s.media.get("clip_b"))}
                   if s.meta.get("layout") == "split" else None}
                  for s in shots],
        "renders": [{"language": r.language, "duration_ms": r.duration_ms, "title": r.title, "titles": r.titles,
                     "description": r.description, "tags": r.tags, "chapters": r.chapters,
                     "made_for_kids": r.made_for_kids, "video": KM.url(r.video_key),
                     "download": KM.url(r.video_key, download=f"episode-{n}-{r.language}.mp4"),
                     "srt": KM.url(r.srt_key, download=f"episode-{n}-{r.language}.srt"),
                     "thumb": KM.url(r.thumb_key), "thumb_download": KM.url(r.thumb_key, download=f"episode-{n}-{r.language}-thumb.png"),
                     "audio": KM.url(r.audio_key, download=f"episode-{n}-hindi-audio.m4a")} for r in renders],
        "shorts": _shorts_out(ep),
        "thumbs": thumbs_out(ep),
    }  # fmt: skip


class LinePatch(BaseModel):
    en: str | None = Field(None, max_length=600)
    hi: str | None = Field(None, max_length=600)
    delivery: str | None = Field(None, max_length=40)


@router.patch("/lines/{line_id}")
def patch_line(line_id: uuid.UUID, body: LinePatch, db: Session = Depends(get_db)):
    """Editing one language flags the other as needing re-sync and drops that language's voice (Voice re-makes it)."""
    ln = _get(db, KidsLine, line_id, "Line")
    ch = body.model_dump(exclude_unset=True)
    if "en" in ch and ch["en"] != ln.text_en:
        ln.text_en, ln.needs_sync = ch["en"], "hi"
        ln.audio = {k: v for k, v in (ln.audio or {}).items() if k != "en"}
    if "hi" in ch and ch["hi"] != ln.text_hi:
        ln.text_hi = ch["hi"]
        ln.needs_sync = None if ln.needs_sync == "hi" else "en"
        ln.audio = {k: v for k, v in (ln.audio or {}).items() if k != "hi"}
    if "delivery" in ch:
        ln.delivery = ch["delivery"]
    db.commit()
    return {"ok": True, "needs_sync": ln.needs_sync}


class ShotPatch(BaseModel):
    type: str | None = Field(None, pattern="^(motion|still_pan|still)$")
    picture_prompt: str | None = Field(None, max_length=3000)
    motion: str | None = Field(None, max_length=2000)
    bad_picture_prompt: str | None = Field(None, max_length=3000)  # the BAD half of a split shot


@router.patch("/shots/{shot_id}")
def patch_shot(shot_id: uuid.UUID, body: ShotPatch, db: Session = Depends(get_db)):
    s = _get(db, KidsShot, shot_id, "Shot")
    ch = body.model_dump(exclude_unset=True)
    if "type" in ch:
        s.shot_type = ch["type"]
        s.media = {**s.media, "seg": None, "seg_en": None, "seg_hi": None}
    if "picture_prompt" in ch:
        s.meta = {**s.meta, "picture": ch["picture_prompt"]}
    if "motion" in ch:
        s.meta = {**s.meta, "motion": ch["motion"]}
    if "bad_picture_prompt" in ch and s.meta.get("layout") == "split":
        s.meta = {**s.meta, "bad": {**(s.meta.get("bad") or {}), "picture": ch["bad_picture_prompt"]}}
    db.commit()
    return {"ok": True}


@router.post("/episodes/{episode_id}/shorts", status_code=status.HTTP_202_ACCEPTED)
def make_shorts(episode_id: uuid.UUID, db: Session = Depends(get_db)):
    from app.kidsniche import tasks

    ep = _get(db, KidsEpisode, episode_id, "Episode")
    if not db.scalar(select(func.count()).select_from(KidsRender).where(KidsRender.episode_id == ep.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Assemble the episode first")
    st = dict(ep.stages or {})
    st["_shorts"] = {**st.get("_shorts", {}), "status": "running", "error": None}
    ep.stages = st
    db.commit()
    tasks.kids_shorts.delay(str(ep.id))
    return {"status": "running"}


@router.post("/episodes/{episode_id}/thumbnails", status_code=status.HTTP_202_ACCEPTED)
def remake_thumbnails(episode_id: uuid.UUID, db: Session = Depends(get_db)):
    """3 new designed thumbnail ideas (about $0.15)."""
    from app.kidsniche import tasks

    ep = _get(db, KidsEpisode, episode_id, "Episode")
    if not db.scalar(select(func.count()).select_from(KidsRender).where(KidsRender.episode_id == ep.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Assemble the episode first")
    out = dict((ep.stages or {}).get("packaging", {}).get("output") or {})
    G.mark(
        ep,
        "packaging",
        G.status(ep, "packaging"),
        output={**out, "thumbs_status": "running", "thumbs_error": None},
    )
    db.commit()
    tasks.kids_thumbs.delay(str(ep.id))
    return {"status": "running"}


@router.post("/episodes/{episode_id}/thumbnails/choose")
def choose_thumbnail(episode_id: uuid.UUID, body: ChooseBody, db: Session = Depends(get_db)):
    ep = _get(db, KidsEpisode, episode_id, "Episode")
    thumbs = ((ep.stages or {}).get("packaging", {}).get("output") or {}).get("thumbs") or []
    if body.index >= len(thumbs):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such thumbnail")
    KP.choose_thumbnail(db, ep, body.index)
    db.commit()
    return {"ok": True}


def thumbs_out(ep: KidsEpisode) -> dict:
    out = (ep.stages or {}).get("packaging", {}).get("output") or {}
    n = ep.number
    return {"status": out.get("thumbs_status"), "error": out.get("thumbs_error"), "chosen": out.get("thumb_chosen"),
            "options": [{"idea": t.get("idea"), "text_en": t.get("text_en"), "text_hi": t.get("text_hi"),
                         "en": KM.url(t.get("en")), "hi": KM.url(t.get("hi")),
                         "en_download": KM.url(t.get("en"), download=f"episode-{n}-thumb{i + 1}-en.png"),
                         "hi_download": KM.url(t.get("hi"), download=f"episode-{n}-thumb{i + 1}-hi.png")}
                        for i, t in enumerate(out.get("thumbs") or [])]}  # fmt: skip
