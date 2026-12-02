"""Kids Studio data model (tables prefixed `kids_`). Separate from the Tech flow's tables."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow


class Stage(enum.StrEnum):
    idea = "idea"
    outline = "outline"
    script = "script"
    shots = "shots"
    scenes = "scenes"  # drawn HTML scenes (the spec's "keyframes")
    voice = "voice"
    motion = "motion"
    audio = "audio"  # music + SFX
    assembly = "assembly"
    packaging = "packaging"


STAGES: list[str] = [s.value for s in Stage]


class Role(enum.StrEnum):
    lead_sister = "lead_sister"
    lead_brother = "lead_brother"
    supporting = "supporting"
    narrator = "narrator"


class EpisodeFormat(enum.StrEnum):
    story = "story"  # one story with a lesson (hook → clash → mistake → idea → recap)
    habits = "habits"  # Good Habit vs Bad Habit: rounds of split-screen comparisons, roles swap each round


class ShotType(enum.StrEnum):
    motion = "motion"  # animated HTML scene
    still_pan = "still_pan"  # scene background + slow pan (template, no LLM cost)
    reuse = "reuse"  # cached establishing shot of a library location


THEMES = [
    "manners_feelings",
    "safety",
    "health_habits",
    "nature_science",
    "festivals_culture",
    "everyday_adventures",
    "early_learning",
]


def _ts() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=utcnow)


class KidsSeries(Base):
    __tablename__ = "kids_series"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120))
    age_band: Mapped[str] = mapped_column(String(20), default="3-7")
    art_style: Mapped[str] = mapped_column(Text, default="")  # human description
    style_prompt: Mapped[str] = mapped_column(Text, default="")  # locked block, reused verbatim
    negative_prompt: Mapped[str] = mapped_column(Text, default="")
    music_mood: Mapped[str] = mapped_column(String(80), default="gentle, playful")
    languages: Mapped[list] = mapped_column(JSON, default=lambda: ["en", "hi"])
    version: Mapped[int] = mapped_column(Integer, default=1)  # bumped on every bible change
    history: Mapped[list] = mapped_column(JSON, default=list)  # previous versions (snapshots)
    budget_usd: Mapped[float] = mapped_column(Float, default=5.0)  # default per-episode budget
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class KidsCharacter(Base):
    __tablename__ = "kids_characters"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    series_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("kids_series.id", ondelete="CASCADE"), index=True)
    slug: Mapped[str] = mapped_column(String(40))  # stable id used in scenes: mhKid('<slug>')
    name_en: Mapped[str] = mapped_column(String(80))
    name_hi: Mapped[str] = mapped_column(String(80), default="")
    role: Mapped[str] = mapped_column(String(20), default=Role.supporting)
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    traits: Mapped[list] = mapped_column(JSON, default=list)
    speech_style: Mapped[str] = mapped_column(Text, default="")
    catchphrases: Mapped[list] = mapped_column(JSON, default=list)
    visual_descriptor: Mapped[str] = mapped_column(Text, default="")  # locked paragraph
    outfits: Mapped[list] = mapped_column(JSON, default=list)
    svg_rig: Mapped[str] = mapped_column(Text, default="")  # locked SVG rig (the "reference sheet")
    design: Mapped[dict] = mapped_column(JSON, default=dict)  # options, chosen, originality check
    voices: Mapped[dict] = mapped_column(JSON, default=dict)  # {"en": {"voice", "settings"}, "hi": {...}}
    recurring: Mapped[bool] = mapped_column(Boolean, default=True)
    locked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class KidsEpisode(Base):
    __tablename__ = "kids_episodes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    series_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("kids_series.id", ondelete="CASCADE"), index=True)
    number: Mapped[int] = mapped_column(Integer)
    title_en: Mapped[str] = mapped_column(String(160), default="")
    title_hi: Mapped[str] = mapped_column(String(160), default="")
    topic: Mapped[str] = mapped_column(Text, default="")  # my optional starting idea
    format: Mapped[str] = mapped_column(String(16), default="story")  # story | habits (EpisodeFormat)
    objective: Mapped[str] = mapped_column(Text, default="")
    theme: Mapped[str | None] = mapped_column(String(40), nullable=True)
    settings: Mapped[list] = mapped_column(JSON, default=list)
    cast: Mapped[list] = mapped_column(JSON, default=list)  # character slugs
    stage: Mapped[str] = mapped_column(String(20), default=Stage.idea)  # current (first unapproved) stage
    stages: Mapped[dict] = mapped_column(JSON, default=dict)  # {stage: {status, approved_at, output, error}}
    budget_usd: Mapped[float] = mapped_column(Float, default=5.0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    paused: Mapped[str | None] = mapped_column(Text, nullable=True)  # why a job paused (credits), resumable
    created_at: Mapped[datetime] = _ts()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class KidsScene(Base):
    __tablename__ = "kids_scenes"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    episode_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("kids_episodes.id", ondelete="CASCADE"), index=True
    )
    order: Mapped[int] = mapped_column(Integer)
    act: Mapped[str] = mapped_column(String(20), default="")
    location: Mapped[str] = mapped_column(String(120), default="")
    time_of_day: Mapped[str] = mapped_column(String(20), default="day")
    summary: Mapped[str] = mapped_column(Text, default="")
    mood: Mapped[str] = mapped_column(String(40), default="")
    characters: Mapped[list] = mapped_column(JSON, default=list)


class KidsShot(Base):
    __tablename__ = "kids_shots"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    episode_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("kids_episodes.id", ondelete="CASCADE"), index=True
    )
    scene_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("kids_scenes.id", ondelete="CASCADE"), index=True)
    order: Mapped[int] = mapped_column(Integer)
    duration_ms: Mapped[int] = mapped_column(Integer, default=6000)  # target, then fitted to the voice
    shot_type: Mapped[str] = mapped_column(String(16), default=ShotType.motion)
    camera: Mapped[str] = mapped_column(String(16), default="medium")  # wide | medium | close
    action: Mapped[str] = mapped_column(Text, default="")
    sfx: Mapped[str] = mapped_column(String(160), default="")
    characters: Mapped[list] = mapped_column(JSON, default=list)
    scene_code: Mapped[dict] = mapped_column(JSON, default=dict)  # {html, css, js} drawn by the model
    media: Mapped[dict] = mapped_column(JSON, default=dict)  # {"en": storage key, "hi": ..., "thumb": ...}
    status: Mapped[str] = mapped_column(
        String(16), default="pending"
    )  # pending|drawing|review|approved|failed
    regen_count: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)  # prompt, model, timestamps (shown on hover)


class KidsLine(Base):
    __tablename__ = "kids_lines"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    episode_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("kids_episodes.id", ondelete="CASCADE"), index=True
    )
    shot_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("kids_shots.id", ondelete="SET NULL"), nullable=True, index=True
    )
    scene_order: Mapped[int] = mapped_column(Integer, default=0)
    order: Mapped[int] = mapped_column(Integer)
    speaker: Mapped[str] = mapped_column(String(40))  # character slug or "narrator"
    text_en: Mapped[str] = mapped_column(Text, default="")
    text_hi: Mapped[str] = mapped_column(Text, default="")
    delivery: Mapped[str] = mapped_column(String(40), default="")  # excited, whispering, giggles…
    needs_sync: Mapped[str | None] = mapped_column(
        String(4), nullable=True
    )  # "en"/"hi": the other was edited
    audio: Mapped[dict] = mapped_column(JSON, default=dict)  # {"en": {key, ms, voice, cost}, "hi": {...}}
    status: Mapped[str] = mapped_column(String(16), default="draft")


class KidsRender(Base):
    __tablename__ = "kids_renders"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    episode_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("kids_episodes.id", ondelete="CASCADE"), index=True
    )
    language: Mapped[str] = mapped_column(String(4))
    video_key: Mapped[str | None] = mapped_column(String(300), nullable=True)
    srt_key: Mapped[str | None] = mapped_column(String(300), nullable=True)
    thumb_key: Mapped[str | None] = mapped_column(String(300), nullable=True)
    audio_key: Mapped[str | None] = mapped_column(String(300), nullable=True)  # audio-only track (HI)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    titles: Mapped[list] = mapped_column(JSON, default=list)
    title: Mapped[str] = mapped_column(String(160), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list] = mapped_column(JSON, default=list)
    chapters: Mapped[list] = mapped_column(JSON, default=list)
    made_for_kids: Mapped[bool] = mapped_column(Boolean, default=True)
    published: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(16), default="pending")
    created_at: Mapped[datetime] = _ts()


class KidsUsageEvent(Base):
    __tablename__ = "kids_usage_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    episode_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("kids_episodes.id", ondelete="CASCADE"), nullable=True, index=True
    )
    series_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    stage: Mapped[str] = mapped_column(String(20))  # a Stage, or "bible"
    provider_type: Mapped[str] = mapped_column(String(12))  # llm | image | video | tts | music | sfx
    alias: Mapped[str] = mapped_column(String(60), default="")
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = _ts()
