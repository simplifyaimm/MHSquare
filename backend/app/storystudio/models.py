"""Story Studio data model (tables prefixed `story_`): a reusable cast and locations, stories that move through
review-gated stages, their dialogue lines (one cached TTS take each) and scenes (Scene JSON → engine2d)."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow


class Stage(enum.StrEnum):
    premise = "premise"  # 10 premise ideas, originality-filtered; I pick one (or type my own)
    outline = "outline"  # beats with timings
    screenplay = "screenplay"  # scenes + lines (Hindi first), judged
    voice = "voice"  # one Sarvam take per line (cached)
    scenes = "scenes"  # Scene JSON per scene (validated) + animatic
    final = "final"  # 1080p render, mix, assembly
    publish = "publish"  # titles, description, chapters, tags, thumbnails, Shorts


STAGES: list[str] = [s.value for s in Stage]


def _ts() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=utcnow)


class StoryCharacter(Base):
    """A locked, reusable character: engine2d traits + a voice per language + the series bible."""

    __tablename__ = "story_characters"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    channel: Mapped[str] = mapped_column(String(40), default="story", index=True)
    slug: Mapped[str] = mapped_column(String(40), unique=True)  # the id used in Scene JSON
    name: Mapped[str] = mapped_column(String(80))
    traits: Mapped[dict] = mapped_column(JSON, default=dict)  # engine2d CharacterTraits
    voice: Mapped[dict] = mapped_column(JSON, default=dict)  # {provider, model, speaker, settings}
    bible: Mapped[dict] = mapped_column(JSON, default=dict)  # personality, relationships, history, arcs
    locked: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class StoryLocation(Base):
    __tablename__ = "story_locations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    channel: Mapped[str] = mapped_column(String(40), default="story", index=True)
    slug: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    template: Mapped[str] = mapped_column(String(40))  # an engine2d location template
    params: Mapped[dict] = mapped_column(JSON, default=dict)  # palette overrides, variant
    created_at: Mapped[datetime] = _ts()


class StoryProp(Base):
    """A painted prop: an object or a non-speaking figure the narration names (a car, a tea stall with its seller,
    a glass of water), drawn once per channel and reused by name in every episode."""

    __tablename__ = "story_props"
    __table_args__ = (UniqueConstraint("channel", "slug", name="uq_story_props_channel_slug"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    channel: Mapped[str] = mapped_column(String(40), default="story", index=True)
    slug: Mapped[str] = mapped_column(String(40))  # the asset name in Scene JSON
    desc: Mapped[str] = mapped_column(Text)  # what to draw, in English
    size: Mapped[float] = mapped_column(Float, default=0.5)  # height relative to a standing adult
    shape: Mapped[str] = mapped_column(
        String(10), default="square"
    )  # wide | tall | square (the drawing's frame)
    art: Mapped[dict] = mapped_column(JSON, default=dict)  # {key, raw, w, h, ax} once drawn
    created_at: Mapped[datetime] = _ts()


class Story(Base):
    __tablename__ = "stories"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    channel: Mapped[str] = mapped_column(String(40), default="story", index=True)
    title: Mapped[str] = mapped_column(String(160), default="")
    language: Mapped[str] = mapped_column(String(8), default="hi-IN")
    target_s: Mapped[int] = mapped_column(Integer, default=720)  # target length in seconds
    brief: Mapped[str] = mapped_column(Text, default="")  # optional: my own premise or direction
    premises: Mapped[list] = mapped_column(JSON, default=list)  # the proposed options
    premise: Mapped[dict] = mapped_column(JSON, default=dict)  # the chosen one
    outline: Mapped[dict] = mapped_column(JSON, default=dict)
    screenplay: Mapped[dict] = mapped_column(JSON, default=dict)  # {scenes: [{location, time, cast, lines}]}
    judge: Mapped[dict] = mapped_column(JSON, default=dict)
    fingerprint: Mapped[dict] = mapped_column(JSON, default=dict)
    stages: Mapped[dict] = mapped_column(JSON, default=dict)
    stage: Mapped[str] = mapped_column(String(16), default="premise")
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    budget_usd: Mapped[float] = mapped_column(Float, default=4.0)
    animatic_key: Mapped[str | None] = mapped_column(String(300), nullable=True)
    final_key: Mapped[str | None] = mapped_column(String(300), nullable=True)
    srt_key: Mapped[str | None] = mapped_column(String(300), nullable=True)
    finished: Mapped[bool] = mapped_column(Boolean, default=False)  # counts for the originality registry
    meta: Mapped[dict] = mapped_column(JSON, default=dict)  # costs per stage, notes
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class StoryLine(Base):
    __tablename__ = "story_lines"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    story_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stories.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(40))  # line id in Scene JSON, e.g. s02_l05
    scene_index: Mapped[int] = mapped_column(Integer)
    index: Mapped[int] = mapped_column(Integer)  # order within the scene
    speaker: Mapped[str] = mapped_column(String(40))  # character slug (or "narrator")
    text: Mapped[str] = mapped_column(Text)
    emotion: Mapped[str] = mapped_column(String(20), default="neutral")
    action: Mapped[str] = mapped_column(String(30), default="")
    status: Mapped[str] = mapped_column(String(16), default="pending")  # pending|done|needs_edit|needs_voice
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    cache_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    audio_key: Mapped[str | None] = mapped_column(String(300), nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    env: Mapped[list] = mapped_column(JSON, default=list)  # loudness per 40 ms (lip-sync)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)


class StoryScene(Base):
    __tablename__ = "story_scenes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    story_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("stories.id", ondelete="CASCADE"), index=True)
    index: Mapped[int] = mapped_column(Integer)
    scene_json: Mapped[dict] = mapped_column(JSON, default=dict)
    errors: Mapped[list] = mapped_column(JSON, default=list)
    source: Mapped[str] = mapped_column(String(16), default="")  # llm | auto (the deterministic director)
    note: Mapped[str] = mapped_column(Text, default="")  # my direction for a regenerate
    audio_key: Mapped[str | None] = mapped_column(String(300), nullable=True)  # the scene's dialogue track
    animatic_key: Mapped[str | None] = mapped_column(String(300), nullable=True)
    final_key: Mapped[str | None] = mapped_column(String(300), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="pending")


class TtsCache(Base):
    """One synthesized line, keyed by hash(provider, model, speaker, settings, language, text)."""

    __tablename__ = "story_tts_cache"

    cache_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    audio_key: Mapped[str] = mapped_column(String(300))
    duration_ms: Mapped[int] = mapped_column(Integer)
    chars: Mapped[int] = mapped_column(Integer)
    cost_usd: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = _ts()
