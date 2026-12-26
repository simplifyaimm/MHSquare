"""Language versions: a Hinglish (Hindi + English mixed) video made from a finished English project.

The creator uploads the Hinglish narration (required) and, optionally, the Hinglish script. The version project goes
through the normal ingest (cleanup, transcription, cut review). Then, instead of planning new shots, `match` lines
the English shot list up with the Hinglish narration: one text call tells, for every English shot, at which phrase
of the Hinglish narration the same idea starts. Most shots keep their visuals (same prompts, English on screen) and
are re-rendered from the English scene code, sped up or slowed down to the new timing — no AI cost per shot
(generation.source_scene). Then `localise` reviews the shot list once: where the screen should follow the Hinglish
narration (a line shown as spoken, a question or punchline, an example the Hinglish told differently) it rewrites
only that shot's on-screen text in Roman Hinglish; a rewritten shot is generated normally (decision #197).
"""

import logging
import uuid

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.llm import client as llm
from app.models import AssetKind, Project, ProjectStatus, Shot, ShotState, Transcript
from app.models.project import DEFAULT_INGEST_SETTINGS
from app.services import routing
from app.services.ingest.pipeline import latest_asset
from app.services.storage import get_storage

log = logging.getLogger(__name__)

LANGUAGES = {"hinglish": {"label": "Hinglish", "asr": "hi"}}
HINDI_FILLERS = ["उम", "अ", "आ", "हम्म", "अम्म"]
MIN_SHOT_MS = 700


class VersionError(Exception):
    pass


def create(db: Session, src: Project, language: str) -> Project:
    """The version project (or the existing one): same settings, direction and style guide as the English one."""
    if language not in LANGUAGES:
        raise VersionError(f"Unknown language {language}")
    if src.source_project_id:
        raise VersionError("This is already a language version")
    if src.status != ProjectStatus.planned:
        raise VersionError("Plan the English shot list first: the version re-uses its shots")
    existing = db.scalar(
        select(Project).where(Project.source_project_id == src.id, Project.language == language)
    )
    if existing is not None:
        return existing
    settings = {**DEFAULT_INGEST_SETTINGS, **(src.ingest_settings or {})}
    settings["language"] = LANGUAGES[language][
        "asr"
    ]  # Hinglish is transcribed as Hindi (English words come through)
    settings["fillers"] = list(dict.fromkeys([*settings.get("fillers", []), *HINDI_FILLERS]))
    settings["engine"] = (
        "scribe"  # ElevenLabs Scribe: local Whisper skips stretches of Hinglish and is very slow
    )
    p = Project(
        name=f"{src.name} · {LANGUAGES[language]['label']}"[:200], resolution=src.resolution, fps=src.fps,
        content_type=src.content_type, pillar=src.pillar, topic_kind=src.topic_kind,
        audience_level=src.audience_level, topic=src.topic, style_notes=src.style_notes, direction=src.direction,
        style_profile_version=src.style_profile_version, style_guide=dict(src.style_guide or {}),
        ingest_settings=settings, language=language, source_project_id=src.id,
    )  # fmt: skip
    db.add(p)
    db.commit()
    db.refresh(p)
    return p


def script_text(db: Session, p: Project) -> str:
    """The project's script; a language version without its own falls back to the English one's."""
    for pid in (p.id, p.source_project_id):
        a = latest_asset(db, pid, AssetKind.script) if pid else None
        if a is not None:
            return get_storage().path(a.storage_key).read_text("utf-8-sig")
    return ""


def versions_of(db: Session, p: Project) -> dict[str, uuid.UUID]:
    return {v.language: v.id for v in db.scalars(select(Project).where(Project.source_project_id == p.id))}


SYSTEM = """You line up two narrations of the same video. The English one is split into numbered SHOTS (one visual
each). The other is a Hinglish narration (Hindi and English mixed; the Hindi may be written in Devanagari and English
tech words may appear in Devanagari too) split into numbered PHRASES with their times. It says the same things in
about the same order, but it may say a point in more or fewer words, merge or split sentences, or add a short aside.

For EVERY shot, give the number of the Hinglish phrase where that shot's idea STARTS being said. Rules:
- one entry per shot, in shot order; the numbers never go down (equal is allowed when two short shots fall in one
  phrase);
- shot 1 starts at phrase 1;
- match by meaning, not by spelling.
Reply with ONLY JSON: {"starts": [1, 3, 4, ...]}"""


def _user(shots: list[Shot], segs: list[dict], script: str) -> str:
    en = "\n".join(f"{s.index + 1}. {s.transcript_text.strip()}" for s in shots)
    hi = "\n".join(f"{g['n']}. [{g['start_ms'] / 1000:.1f}s] {g['text']}" for g in segs)
    extra = (
        f"\n\nTHE HINGLISH SCRIPT (as written, for reference):\n{script.strip()[:20000]}"
        if script.strip()
        else ""
    )
    return (f"ENGLISH SHOTS ({len(shots)}):\n{en}\n\nHINGLISH PHRASES ({len(segs)}):\n{hi}{extra}\n\n"
            f"Give {len(shots)} starts.")  # fmt: skip


def clean_starts(raw: list, n_shots: int, n_segs: int) -> list[int]:
    """Exactly one start per shot, within 1..n_segs, never going down; shot 1 starts at phrase 1."""
    out: list[int] = []
    for i in range(n_shots):
        try:
            v = int(raw[i])
        except (IndexError, TypeError, ValueError):
            v = out[-1] if out else 1
        v = min(max(v, 1), n_segs)
        out.append(max(v, out[-1]) if out else 1)
    return out


def shot_times(
    starts: list[int], segs: list[dict], words: list[dict], duration: int
) -> list[tuple[int, int]]:
    """Start/end per shot. Shots sharing a phrase split the time until the next shot's phrase, at word starts."""
    n = len(starts)
    begin = [0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and starts[j + 1] == starts[i]:
            j += 1
        a = 0 if i == 0 else segs[starts[i] - 1]["start_ms"]
        b = segs[starts[j + 1] - 1]["start_ms"] if j + 1 < n else duration
        group = j - i + 1
        inside = [w["start_ms"] for w in words if a <= w["start_ms"] < b]
        for k in range(group):
            t = a + (b - a) * k // group
            if k and inside:  # snap the split to the nearest word start
                t = min(inside, key=lambda s, t=t: abs(s - t))
            begin[i + k] = t
        i = j + 1
    for k in range(1, n):  # never shorter than MIN_SHOT_MS, never past the end
        begin[k] = min(max(begin[k], begin[k - 1] + MIN_SHOT_MS), duration - (n - k) * MIN_SHOT_MS)
    return [(begin[k], begin[k + 1] if k + 1 < n else duration) for k in range(n)]


def match(db: Session, p: Project) -> None:
    """Re-time the English shot list to this version's narration (replaces this version's shots)."""
    from app.services.planner import PlanError, extract_json, segment_words

    src = db.get(Project, p.source_project_id) if p.source_project_id else None
    if src is None:
        raise PlanError("the English project this version was made from is gone")
    src_shots = list(db.scalars(select(Shot).where(Shot.project_id == src.id).order_by(Shot.index)))
    if not src_shots:
        raise PlanError("the English project has no shots")
    transcript = db.scalar(
        select(Transcript).where(Transcript.project_id == p.id, Transcript.is_final.is_(True))
        .order_by(Transcript.version.desc())
    )  # fmt: skip
    audio = latest_asset(db, p.id, AssetKind.audio_final)
    if transcript is None or audio is None or not transcript.words:
        raise PlanError("final transcript missing")
    words = transcript.words
    duration = int(audio.meta.get("duration_ms") or words[-1]["end_ms"])
    if duration < len(src_shots) * MIN_SHOT_MS:
        raise PlanError("the narration is too short for the English shot list")
    segs = segment_words(words, max_words=8)  # short phrases: a shot boundary can only fall on a phrase start
    script_asset = latest_asset(db, p.id, AssetKind.script)
    script = get_storage().path(script_asset.storage_key).read_text("utf-8-sig") if script_asset else ""
    cfg = routing.load()
    text, res = llm.chat(cfg.planner.model, [{"role": "user", "content": _user(src_shots, segs, script)}],
                         system=SYSTEM, fallbacks=cfg.planner.fallbacks, max_tokens=8000, temperature=0.1,
                         timeout=600)  # fmt: skip
    try:
        raw = extract_json(text).get("starts") or []
    except ValueError as e:
        raise PlanError(f"the matcher's reply was not JSON: {e}") from e
    if len(raw) < len(src_shots) * 0.8:
        raise PlanError(f"the matcher gave {len(raw)} starts for {len(src_shots)} shots")
    starts = clean_starts(raw, len(src_shots), len(segs))
    times = shot_times(starts, segs, words, duration)

    db.execute(delete(Shot).where(Shot.project_id == p.id))
    mapping: dict[str, str] = {}
    for s, (a, b) in zip(src_shots, times, strict=True):
        said = " ".join(w["w"] for w in words if a <= w["start_ms"] < b).strip()
        new = Shot(project_id=p.id, index=s.index, start_ms=a, end_ms=b, transcript_text=said or s.transcript_text,
                   visual_type=s.visual_type, theme=s.theme, prompt=s.prompt, notes=s.notes,
                   depends_on_previous=s.depends_on_previous, uses_character=s.uses_character,
                   state=ShotState.planned)  # fmt: skip
        db.add(new)
        db.flush()
        mapping[str(new.id)] = str(s.id)
    p.style_guide = dict(src.style_guide or {})
    p.direction = src.direction
    p.plan_meta = {"model": res.alias, "cost_usd": round(res.cost_usd, 4), "segments": len(segs),
                   "matched_from": str(src.id), "source_shots": mapping}  # fmt: skip
    db.flush()
    try:  # never fails the version: without it every shot simply keeps its English screen
        changed, cost = localise(db, p, src_shots)
        p.plan_meta = {**p.plan_meta, "localised": changed, "cost_usd": round(res.cost_usd + cost, 4)}
    except Exception as e:  # noqa: BLE001
        log.warning("version %s: on-screen text not localised: %s", p.id, e)
    p.status, p.error = ProjectStatus.planned, None
    db.commit()
    log.info("version %s: %d shots re-timed to %d ms", p.id, len(times), duration)


# ---------------------------------------------------------------- Hinglish on screen where it matters

MAX_LOCALISED = (
    0.3  # at most this share of shots is rewritten: the version stays the English video, re-voiced
)

LOCALISE_SYSTEM = """You adapt the ON-SCREEN TEXT of a tech explainer's shots for its Hinglish version (Hindi +
English mixed). The animations stay the same; most shots keep their English text, which is fine: Indian viewers read
tech English every day. Change a shot only where the screen should follow what the Hinglish narration says:
- a line the narrator says that is also written on screen (a question, a punchline, a quote, a takeaway, a hook);
- an example, analogy or name that the Hinglish narration tells differently (an Indian example instead of the
  English one, a different number or scenario);
- a heading that would read oddly against the Hinglish voice-over.
Never change a shot just to translate it. Never translate technical terms, API names, code, numbers, product names,
UI labels or anything copied from a real page.

How to rewrite a chosen shot:
- write the new text in ROMAN Hinglish (Latin letters, e.g. "Kya hota hai agar server down ho jaye?"), never
  Devanagari, keeping tech words in English; about the same length as before so the layout still fits;
- change ONLY the visible text (headings, labels, captions, card text, quoted lines). Keep everything else
  character for character: the layout, icons, colours, animation description, SCREEN[...] references and their
  quoted page text, and the JSON structure of an @template prompt (same keys, valid JSON);
- an "on" cue (the narration word that triggers a beat) must be a word that appears in the HINGLISH narration of
  that shot written in Latin letters exactly as transcribed; if there is none, remove that "on" entry.
Rewrite at most {cap} shots; fewer is better. Reply with ONLY JSON:
{{"shots": [{{"n": 3, "why": "one short reason", "prompt": "the complete new prompt"}}]}}  ({{"shots": []}} if none)"""


def _localise_user(shots: list[Shot], src_by_index: dict[int, Shot]) -> str:
    rows = []
    for s in shots:
        en = src_by_index.get(s.index)
        rows.append(f"### SHOT {s.index + 1} ({s.visual_type})\nENGLISH NARRATION: {(en.transcript_text if en else '').strip()}"
                    f"\nHINGLISH NARRATION: {s.transcript_text.strip()}\nPROMPT:\n{s.prompt.strip()}")  # fmt: skip
    return "\n\n".join(rows)


def _keeps_shape(old: str, new: str) -> bool:
    """A rewrite may change visible text only: a template stays a valid template, real-page references stay."""
    from app.services.generation import templates as T
    from app.services.screens import REF

    if not new.strip() or REF.findall(old) != REF.findall(new):
        return False
    try:
        a, b = T.parse(old), T.parse(new)
    except T.TemplateError:
        return False
    if (a is None) != (b is None):
        return False
    if a is not None:
        if a[0] != b[0]:
            return False
        try:
            T.validate(b[0], b[1])
        except T.TemplateError:
            return False
    return True


def localise(db: Session, p: Project, src_shots: list[Shot]) -> tuple[list[dict], float]:
    """Rewrite the on-screen text of the few shots that should follow the Hinglish narration. Returns
    ([{index, why}], cost). A rewrite that breaks the shot's structure is dropped (the shot keeps English)."""
    from app.services.planner import extract_json

    shots = list(db.scalars(select(Shot).where(Shot.project_id == p.id).order_by(Shot.index)))
    if not shots:
        return [], 0.0
    cap = max(1, int(len(shots) * MAX_LOCALISED))
    cfg = routing.load()
    text, res = llm.chat(cfg.planner.model,
                         [{"role": "user", "content": _localise_user(shots, {s.index: s for s in src_shots})}],
                         system=LOCALISE_SYSTEM.format(cap=cap), fallbacks=cfg.planner.fallbacks, max_tokens=16000,
                         temperature=0.3, timeout=900)  # fmt: skip
    try:
        picks = extract_json(text).get("shots") or []
    except ValueError:
        return [], res.cost_usd
    by_n = {s.index + 1: s for s in shots}
    changed: list[dict] = []
    for x in picks:
        if len(changed) >= cap or not isinstance(x, dict):
            continue
        s, new = by_n.get(x.get("n")), str(x.get("prompt") or "")
        if s is None or new.strip() == s.prompt.strip() or not _keeps_shape(s.prompt, new):
            continue
        s.prompt = new.strip()
        s.notes = ((s.notes or "") + f"\n[Hinglish on screen: {str(x.get('why') or '')[:160]}]").strip()
        changed.append({"index": s.index, "why": str(x.get("why") or "")[:160]})
    return changed, res.cost_usd
