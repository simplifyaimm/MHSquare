"""Kids Studio API (/api/kids/...): series bible, characters, episodes, stage gates, cost."""

import re
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.deps import get_current_user
from app.kidsniche import stages as G
from app.kidsniche.models import (
    STAGES,
    THEMES,
    EpisodeFormat,
    KidsCharacter,
    KidsEpisode,
    KidsLine,
    KidsSeries,
    KidsShot,
    KidsUsageEvent,
    Role,
)
from app.services.storage import get_storage

router = APIRouter(prefix="/kids", tags=["kids"], dependencies=[Depends(get_current_user)])

LEAD_SEED = [
    {"slug": "sister", "name_en": "Sister", "role": Role.lead_sister, "age": 7},
    {"slug": "brother", "name_en": "Brother", "role": Role.lead_brother, "age": 4},
    {"slug": "narrator", "name_en": "Narrator", "role": Role.narrator, "recurring": True},
]
BIBLE_FIELDS = ("name", "age_band", "art_style", "style_prompt", "negative_prompt", "music_mood", "languages")
LOCKED_FIELDS = {"visual_descriptor", "outfits", "svg_rig"}  # can't change while the character is locked


# ---------------------------------------------------------------- helpers
def _get(db: Session, model, oid: uuid.UUID, what: str):
    row = db.get(model, oid)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{what} not found")
    return row


def _series_out(s: KidsSeries) -> dict:
    return {
        "id": str(s.id), "name": s.name, "age_band": s.age_band, "art_style": s.art_style,
        "style_prompt": s.style_prompt, "negative_prompt": s.negative_prompt, "music_mood": s.music_mood,
        "languages": s.languages, "version": s.version, "budget_usd": s.budget_usd,
        "updated_at": s.updated_at.isoformat() if s.updated_at else None,
    }  # fmt: skip


def _char_out(c: KidsCharacter) -> dict:
    return {
        "id": str(c.id), "slug": c.slug, "name_en": c.name_en, "name_hi": c.name_hi, "role": c.role, "age": c.age,
        "traits": c.traits, "speech_style": c.speech_style, "catchphrases": c.catchphrases,
        "visual_descriptor": c.visual_descriptor, "outfits": c.outfits, "has_rig": bool(c.svg_rig),
        "voices": c.voices, "recurring": c.recurring, "locked": c.locked,
        "design": {k: v for k, v in (c.design or {}).items() if k != "options"},
    }  # fmt: skip


def _episode_out(ep: KidsEpisode, db: Session | None = None) -> dict:
    out = {
        "id": str(ep.id), "series_id": str(ep.series_id), "number": ep.number, "title_en": ep.title_en,
        "title_hi": ep.title_hi, "topic": ep.topic, "format": ep.format or EpisodeFormat.story, "objective": ep.objective, "theme": ep.theme,
        "settings": ep.settings, "cast": ep.cast, "stage": ep.stage,
        "stages": {s: (ep.stages or {}).get(s, {"status": "locked"}) for s in STAGES},
        "budget_usd": ep.budget_usd, "cost_usd": round(ep.cost_usd or 0.0, 4), "paused": ep.paused,
        "updated_at": ep.updated_at.isoformat() if ep.updated_at else None,
    }  # fmt: skip
    if db is not None:
        out["counts"] = {
            "shots": db.scalar(
                select(func.count()).select_from(KidsShot).where(KidsShot.episode_id == ep.id)
            ),
            "lines": db.scalar(
                select(func.count()).select_from(KidsLine).where(KidsLine.episode_id == ep.id)
            ),
        }
    return out


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:40]
    return s or f"c_{uuid.uuid4().hex[:6]}"


# ---------------------------------------------------------------- series bible
class SeriesIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    age_band: str = Field("3-7", max_length=20)
    art_style: str = Field("", max_length=4000)
    style_prompt: str = Field("", max_length=4000)
    negative_prompt: str = Field("", max_length=4000)
    music_mood: str = Field("gentle, playful", max_length=80)
    languages: list[str] = Field(default_factory=lambda: ["en", "hi"])
    budget_usd: float = Field(5.0, ge=0, le=500)


class SeriesPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    age_band: str | None = Field(None, max_length=20)
    art_style: str | None = Field(None, max_length=4000)
    style_prompt: str | None = Field(None, max_length=4000)
    negative_prompt: str | None = Field(None, max_length=4000)
    music_mood: str | None = Field(None, max_length=80)
    languages: list[str] | None = None
    budget_usd: float | None = Field(None, ge=0, le=500)


@router.get("/series")
def list_series(db: Session = Depends(get_db)):
    return [_series_out(s) for s in db.scalars(select(KidsSeries).order_by(KidsSeries.created_at))]


@router.post("/series", status_code=status.HTTP_201_CREATED)
def create_series(body: SeriesIn, db: Session = Depends(get_db)):
    s = KidsSeries(**body.model_dump(), history=[], meta={})
    db.add(s)
    db.flush()
    for seed in LEAD_SEED:
        db.add(KidsCharacter(series_id=s.id, traits=[], catchphrases=[], outfits=[], design={}, voices={},
                             **{"recurring": True, **seed}))  # fmt: skip
    db.commit()
    return _series_out(s)


@router.get("/series/{series_id}")
def get_series(series_id: uuid.UUID, db: Session = Depends(get_db)):
    s = _get(db, KidsSeries, series_id, "Series")
    chars = db.scalars(
        select(KidsCharacter).where(KidsCharacter.series_id == s.id).order_by(KidsCharacter.created_at)
    )
    return {**_series_out(s), "characters": [_char_out(c) for c in chars], "themes": THEMES}


@router.patch("/series/{series_id}")
def patch_series(series_id: uuid.UUID, body: SeriesPatch, db: Session = Depends(get_db)):
    """Bible changes are versioned: the previous values are kept in `history`."""
    s = _get(db, KidsSeries, series_id, "Series")
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        return _series_out(s)
    bible_change = any(k in BIBLE_FIELDS and getattr(s, k) != v for k, v in changes.items())
    if bible_change:
        snap = {k: getattr(s, k) for k in BIBLE_FIELDS}
        s.history = [*(s.history or []), {"version": s.version, "at": datetime.now(UTC).isoformat(), **snap}][
            -50:
        ]
        s.version += 1
    for k, v in changes.items():
        setattr(s, k, v)
    db.commit()
    return _series_out(s)


# ---------------------------------------------------------------- characters
class CharacterIn(BaseModel):
    name_en: str = Field(min_length=1, max_length=80)
    name_hi: str = Field("", max_length=80)
    role: Role = Role.supporting
    age: int | None = Field(None, ge=0, le=120)
    traits: list[str] = Field(default_factory=list, max_length=12)
    speech_style: str = Field("", max_length=1000)
    catchphrases: list[str] = Field(default_factory=list, max_length=6)
    visual_descriptor: str = Field("", max_length=3000)
    outfits: list[str] = Field(default_factory=list, max_length=8)
    recurring: bool = True


class CharacterPatch(BaseModel):
    name_en: str | None = Field(None, min_length=1, max_length=80)
    name_hi: str | None = Field(None, max_length=80)
    age: int | None = Field(None, ge=0, le=120)
    traits: list[str] | None = Field(None, max_length=12)
    speech_style: str | None = Field(None, max_length=1000)
    catchphrases: list[str] | None = Field(None, max_length=6)
    visual_descriptor: str | None = Field(None, max_length=3000)
    outfits: list[str] | None = Field(None, max_length=8)
    recurring: bool | None = None
    locked: bool | None = None


@router.post("/series/{series_id}/characters", status_code=status.HTTP_201_CREATED)
def add_character(series_id: uuid.UUID, body: CharacterIn, db: Session = Depends(get_db)):
    s = _get(db, KidsSeries, series_id, "Series")
    taken = set(db.scalars(select(KidsCharacter.slug).where(KidsCharacter.series_id == s.id)))
    slug, n = _slug(body.name_en), 2
    base = slug
    while slug in taken:
        slug, n = f"{base}_{n}", n + 1
    c = KidsCharacter(series_id=s.id, slug=slug, design={}, voices={}, **body.model_dump())
    db.add(c)
    db.commit()
    return _char_out(c)


@router.patch("/characters/{char_id}")
def patch_character(char_id: uuid.UUID, body: CharacterPatch, db: Session = Depends(get_db)):
    c = _get(db, KidsCharacter, char_id, "Character")
    changes = body.model_dump(exclude_unset=True)
    if c.locked and changes.get("locked") is not False and LOCKED_FIELDS & changes.keys():
        raise HTTPException(status.HTTP_409_CONFLICT, "Unlock the character before changing how it looks")
    if changes.get("locked") and not (c.svg_rig or (c.design or {}).get("sheet")):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Design and pick the character's look before locking it"
        )
    for k, v in changes.items():
        setattr(c, k, v)
    db.commit()
    return _char_out(c)


@router.delete("/characters/{char_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_character(char_id: uuid.UUID, db: Session = Depends(get_db)):
    c = _get(db, KidsCharacter, char_id, "Character")
    if c.role in (Role.lead_sister, Role.lead_brother, Role.narrator):
        raise HTTPException(status.HTTP_409_CONFLICT, "The leads and the narrator can't be deleted")
    db.delete(c)
    db.commit()


# ---------------------------------------------------------------- episodes
class EpisodeIn(BaseModel):
    topic: str = Field("", max_length=2000)  # empty → the model suggests ideas
    format: EpisodeFormat = EpisodeFormat.story
    budget_usd: float | None = Field(None, ge=0, le=500)


class EpisodePatch(BaseModel):
    title_en: str | None = Field(None, max_length=160)
    title_hi: str | None = Field(None, max_length=160)
    topic: str | None = Field(None, max_length=2000)
    objective: str | None = Field(None, max_length=1000)
    budget_usd: float | None = Field(None, ge=0, le=500)


@router.get("/series/{series_id}/episodes")
def list_episodes(series_id: uuid.UUID, db: Session = Depends(get_db)):
    _get(db, KidsSeries, series_id, "Series")
    rows = db.scalars(
        select(KidsEpisode).where(KidsEpisode.series_id == series_id).order_by(KidsEpisode.number)
    )
    return [_episode_out(e) for e in rows]


@router.post("/series/{series_id}/episodes", status_code=status.HTTP_201_CREATED)
def create_episode(series_id: uuid.UUID, body: EpisodeIn, db: Session = Depends(get_db)):
    s = _get(db, KidsSeries, series_id, "Series")
    last = db.scalar(select(func.max(KidsEpisode.number)).where(KidsEpisode.series_id == s.id)) or 0
    ep = KidsEpisode(series_id=s.id, number=last + 1, topic=body.topic, format=body.format, settings=[], cast=[],
                     stages=G.initial_stages(), budget_usd=body.budget_usd if body.budget_usd is not None
                     else s.budget_usd)  # fmt: skip
    db.add(ep)
    db.commit()
    return _episode_out(ep, db)


@router.get("/episodes/{episode_id}")
def get_episode(episode_id: uuid.UUID, db: Session = Depends(get_db)):
    return _episode_out(_get(db, KidsEpisode, episode_id, "Episode"), db)


@router.patch("/episodes/{episode_id}")
def patch_episode(episode_id: uuid.UUID, body: EpisodePatch, db: Session = Depends(get_db)):
    ep = _get(db, KidsEpisode, episode_id, "Episode")
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(ep, k, v)
    db.commit()
    return _episode_out(ep, db)


@router.delete("/episodes/{episode_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_episode(episode_id: uuid.UUID, db: Session = Depends(get_db)):
    ep = _get(db, KidsEpisode, episode_id, "Episode")
    if any(v.get("status") == "running" for v in (ep.stages or {}).values()):
        raise HTTPException(status.HTTP_409_CONFLICT, "A stage is running; wait for it to finish")
    db.delete(ep)
    db.commit()
    get_storage().delete_prefix(f"kidsniche/{episode_id}")  # pictures, voices, clips, renders, thumbnails


@router.post("/episodes/{episode_id}/stages/{stage}/approve")
def approve_stage(episode_id: uuid.UUID, stage: str, db: Session = Depends(get_db)):
    ep = _get(db, KidsEpisode, episode_id, "Episode")
    if stage == "idea" and ((ep.stages or {}).get("idea", {}).get("output") or {}).get("chosen") is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Pick one of the ideas first")
    try:
        G.approve(ep, stage)
    except G.GateError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
    db.commit()
    return _episode_out(ep, db)


@router.post("/episodes/{episode_id}/stages/{stage}/reopen")
def reopen_stage(episode_id: uuid.UUID, stage: str, db: Session = Depends(get_db)):
    ep = _get(db, KidsEpisode, episode_id, "Episode")
    try:
        G.reopen(ep, stage)
    except G.GateError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from e
    db.commit()
    return _episode_out(ep, db)


@router.get("/episodes/{episode_id}/cost")
def episode_cost(episode_id: uuid.UUID, db: Session = Depends(get_db)):
    ep = _get(db, KidsEpisode, episode_id, "Episode")
    rows = db.execute(
        select(KidsUsageEvent.stage, KidsUsageEvent.provider_type, func.sum(KidsUsageEvent.cost_usd))
        .where(KidsUsageEvent.episode_id == ep.id)
        .group_by(KidsUsageEvent.stage, KidsUsageEvent.provider_type)
    ).all()
    spent = round(sum(r[2] or 0.0 for r in rows), 4)
    return {
        "spent_usd": spent,
        "budget_usd": ep.budget_usd,
        "remaining_usd": round(ep.budget_usd - spent, 4),
        "by": [{"stage": r[0], "provider_type": r[1], "cost_usd": round(r[2] or 0.0, 4)} for r in rows],
    }
