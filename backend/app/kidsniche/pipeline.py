"""Kids Studio episode pipeline: one runner per stage. Runners are idempotent — re-running a stage only makes what is
missing (unless `redo`), so a stage paused for credits resumes from the item where it stopped."""

import base64
import logging
import re
import shutil
import subprocess
import tempfile
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.db import get_sessionmaker
from app.kidsniche import prompts as P
from app.kidsniche import providers as X
from app.kidsniche import stages as G
from app.kidsniche.models import (
    THEMES,
    EpisodeFormat,
    KidsCharacter,
    KidsEpisode,
    KidsLine,
    KidsRender,
    KidsScene,
    KidsSeries,
    KidsShot,
    Role,
)
from app.services.storage import get_storage

log = logging.getLogger(__name__)

W, H, FPS = 3840, 2160, 30
LEAD_MS, GAP_MS, TAIL_MS, EMPTY_MS = 350, 300, 500, 3000
TITLE_S, END_S = 3.0, 3.0
MINUTES = 6  # target episode length
LANGS = ("en", "hi")
PICTURE_WORKERS = 2  # image providers cap request rate (and reserve credit per in-flight request)


# ---------------------------------------------------------------- helpers
def _ffmpeg(*args: str) -> None:
    p = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *args], capture_output=True, check=False)  # noqa: S603, S607
    if p.returncode:
        raise RuntimeError("ffmpeg: " + p.stderr.decode(errors="replace")[-600:])


def _duration(path: Path) -> float:
    cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]
    out = subprocess.check_output(cmd)  # noqa: S603
    return float(out.decode().strip() or 0)


def _key(ep: KidsEpisode, *parts: str) -> str:
    return "/".join(["kidsniche", str(ep.id), *parts])


def _put(key: str, src: Path) -> str:
    get_storage().put_file(key, src)  # moves src
    return key


def _path(key: str) -> Path:
    return get_storage().path(key)


# ---------------------------------------------------------------- episode formats
def is_habits(ep: KidsEpisode) -> bool:
    return (ep.format or EpisodeFormat.story) == EpisodeFormat.habits


def _rules(ep: KidsEpisode) -> str:
    return P.HABITS_RULES if is_habits(ep) else P.SERIES_RULES


def views(s: KidsShot) -> list[tuple[str, str, str, list[str]]]:
    """The pictures a shot needs, as (media suffix, picture text, motion text, characters). A normal shot has one; a
    split shot (Good vs Bad Habit) adds its BAD half as suffix "b"; a title card has none (it is rendered text)."""
    layout = (s.meta or {}).get("layout")
    if layout == "card":
        return []
    out = [
        ("", (s.meta or {}).get("picture", ""), (s.meta or {}).get("motion") or s.action, list(s.characters))
    ]
    if layout == "split":
        b = (s.meta or {}).get("bad") or {}
        out.append(("b", b.get("picture", ""), b.get("motion", ""), list(b.get("characters") or [])))
    return out


def mk(suffix: str, name: str) -> str:
    """Media key of one view: picture / picture_b, clips / clips_b."""
    return f"{name}_{suffix}" if suffix else name


NO_SEGS = {"seg": None, **{f"seg_{lg}": None for lg in ("en", "hi")}}  # cached 4K tracks to rebuild


class Ctx:
    def __init__(self, db: Session, ep: KidsEpisode):
        self.db, self.ep = db, ep
        self.series = db.get(KidsSeries, ep.series_id)
        rows = db.scalars(select(KidsCharacter).where(KidsCharacter.series_id == ep.series_id)).all()
        self.chars = {c.slug: c for c in rows}

    def cast(self) -> list[dict]:
        return [{"slug": c.slug, "name_en": c.name_en, "name_hi": c.name_hi, "role": c.role, "age": c.age,
                 "traits": c.traits, "speech_style": c.speech_style, "look": c.visual_descriptor}
                for c in self.chars.values()]  # fmt: skip

    def speakers(self) -> list[str]:
        return [
            s for s, c in self.chars.items() if all((c.voices or {}).get(lg, {}).get("voice") for lg in LANGS)
        ]

    def slug_of(self, name: str) -> str:
        """Map whatever the writer used (slug, English or Hindi name, role word) to the character slug."""
        n = str(name or "").strip().lower()
        for slug, c in self.chars.items():
            if n in {slug, c.name_en.lower(), (c.name_hi or "").lower(), c.role, c.role.replace("lead_", "")}:
                return slug
        return n

    def cast_slugs(self, names) -> list[str]:
        return [c for c in (self.slug_of(x) for x in names or []) if c in self.chars]

    def mentioned(self, text: str) -> list[str]:
        """Cast members (not the narrator) named in a description."""
        t = text.lower()
        return [
            s
            for s, c in self.chars.items()
            if c.role != Role.narrator and re.search(rf"\b{re.escape(c.name_en.lower())}\b", t)
        ]

    def sheet(self, slug: str) -> Path | None:
        c = self.chars.get(slug)
        k = (c.design or {}).get("sheet") if c else None
        return _path(k) if k and get_storage().exists(k) else None

    def output(self, stage: str) -> dict:
        return dict((self.ep.stages or {}).get(stage, {}).get("output") or {})

    def set_output(self, stage: str, out: dict) -> None:
        G.mark(self.ep, stage, G.status(self.ep, stage), output=out)

    def record(self, stage: str, ptype: str, alias: str, cost: float, **meta) -> None:
        X.record(self.db, self.ep, stage, ptype, alias, cost, **meta)

    def lines(self) -> list[KidsLine]:
        return list(self.db.scalars(select(KidsLine).where(KidsLine.episode_id == self.ep.id)
                                    .order_by(KidsLine.scene_order, KidsLine.order)))  # fmt: skip

    def shots(self) -> list[KidsShot]:
        return list(
            self.db.scalars(
                select(KidsShot).where(KidsShot.episode_id == self.ep.id).order_by(KidsShot.order)
            )
        )

    def scenes(self) -> list[KidsScene]:
        return list(
            self.db.scalars(
                select(KidsScene).where(KidsScene.episode_id == self.ep.id).order_by(KidsScene.order)
            )
        )


# ---------------------------------------------------------------- stage 1: idea
def run_idea(cx: Ctx, redo: bool) -> None:
    fmt = cx.ep.format or EpisodeFormat.story
    prev = cx.db.scalars(select(KidsEpisode).where(KidsEpisode.series_id == cx.ep.series_id,
                                                   KidsEpisode.number < cx.ep.number, KidsEpisode.format == fmt)
                         .order_by(KidsEpisode.number.desc()).limit(15)).all()  # fmt: skip
    history = (
        "\n".join(f"#{e.number} {e.title_en} — {e.objective} ({e.theme})" for e in prev if e.title_en)
        or "(none)"
    )
    template = P.HABITS_IDEA_USER if is_habits(cx.ep) else P.IDEA_USER
    data, cost, alias = X.chat_json(_rules(cx.ep), template.format(
        series=cx.series.name, cast=P.cast_text(cx.cast()), history=history, topic=cx.ep.topic or "(none)",
        themes=", ".join(THEMES)))  # fmt: skip
    cx.record("idea", "llm", alias, cost)
    ideas = data.get("ideas", [])[:5]
    cx.set_output("idea", {"ideas": ideas, "chosen": None})
    # a senior-strategist pass picks the idea to produce (the creator can still click another one before approving)
    listing = "\n".join(f"{i}. {d.get('title_en')} — lesson: {d.get('lesson')} — theme: {d.get('theme')} — "
                        f"setting: {d.get('setting')} — hook: {d.get('hook')} — why: {d.get('why_views')}"
                        for i, d in enumerate(ideas))  # fmt: skip
    pick, c2, a2 = X.chat_json(P.PICK_SYSTEM, P.PICK_USER.format(series=cx.series.name, number=cx.ep.number,
                                                                  history=history, ideas=listing), max_tokens=3000)  # fmt: skip
    cx.record("idea", "llm", a2, c2, what="pick")
    idx = int(pick.get("index", 0)) if str(pick.get("index", 0)).isdigit() else 0
    choose_idea(cx.db, cx.ep, min(max(idx, 0), len(ideas) - 1))
    out = cx.output("idea")
    out["pick"] = {
        "index": out["chosen"],
        "reason": pick.get("reason", ""),
        "improve": pick.get("improve", ""),
        "model": a2,
    }
    cx.set_output("idea", out)


def choose_idea(db: Session, ep: KidsEpisode, index: int) -> None:
    out = dict((ep.stages or {}).get("idea", {}).get("output") or {})
    idea = out["ideas"][index]
    out["chosen"] = index
    ep.title_en, ep.title_hi = idea.get("title_en", "")[:160], idea.get("title_hi", "")[:160]
    ep.objective, ep.theme = (
        idea.get("lesson", ""),
        idea.get("theme") if idea.get("theme") in THEMES else None,
    )
    ep.settings, ep.cast = [idea.get("setting", "")], list(idea.get("cast") or [])
    G.mark(ep, "idea", G.status(ep, "idea"), output=out)


# ---------------------------------------------------------------- stage 2: outline
def _habits_of_idea(cx: Ctx) -> str:
    out = cx.output("idea")
    ideas, chosen = out.get("ideas") or [], out.get("chosen")
    idea = ideas[chosen] if isinstance(chosen, int) and 0 <= chosen < len(ideas) else {}
    hs = [h for h in idea.get("habits") or [] if isinstance(h, dict)]
    return (
        "; ".join(f"{h.get('en', '')} / {h.get('hi', '')}" for h in hs) or cx.ep.topic or "(you choose 5-6)"
    )


def run_outline(cx: Ctx, redo: bool) -> None:
    ep = cx.ep
    note = (cx.output("idea").get("pick") or {}).get("improve") or "(none)"
    if is_habits(ep):
        user = P.HABITS_OUTLINE_USER.format(
            series=cx.series.name, cast=P.cast_text(cx.cast()), title=ep.title_en, lesson=ep.objective,
            setting=", ".join(ep.settings or []), habits=_habits_of_idea(cx), minutes=MINUTES, note=note)  # fmt: skip
    else:
        user = P.OUTLINE_USER.format(
            series=cx.series.name, cast=P.cast_text(cx.cast()), title=ep.title_en, lesson=ep.objective,
            theme=ep.theme, setting=", ".join(ep.settings or []), minutes=MINUTES, scenes="7-9", note=note)  # fmt: skip
    data, cost, alias = X.chat_json(_rules(ep), user)
    cx.record("outline", "llm", alias, cost)
    cx.db.execute(delete(KidsScene).where(KidsScene.episode_id == ep.id))
    looks = {}
    for i, s in enumerate(data.get("scenes", []), 1):
        looks[str(i)] = {"set": s.get("set", ""),
                         "outfits": {cx.slug_of(k): v for k, v in (s.get("outfits") or {}).items()}}  # fmt: skip
        if isinstance(s.get("habit"), dict):  # a Good-vs-Bad round: the habit and who plays which side
            looks[str(i)]["habit"] = {"en": s["habit"].get("en", ""), "hi": s["habit"].get("hi", ""),
                                      "good": cx.slug_of(s.get("good", "")), "bad": cx.slug_of(s.get("bad", ""))}  # fmt: skip
        cx.db.add(KidsScene(episode_id=ep.id, order=i, act=str(s.get("act", ""))[:20],
                            location=str(s.get("location", ""))[:120], time_of_day=str(s.get("time_of_day", "day"))[:20],
                            summary=s.get("summary", ""), mood=str(s.get("mood", ""))[:40],
                            characters=[cx.slug_of(c) for c in s.get("characters") or []]))  # fmt: skip
    cx.set_output("outline", {"key_words": data.get("key_words", []), "looks": looks})


# ---------------------------------------------------------------- stage 3: script (+ safety pass)
def run_script(cx: Ctx, redo: bool) -> None:
    ep = cx.ep
    scenes = cx.scenes()
    outline = "\n".join(f"{s.order}. [{s.act}] {s.location}, {s.time_of_day}: {s.summary}" for s in scenes)
    kw = cx.output("outline").get("key_words", [])
    user = P.SCRIPT_USER.format(
        series=cx.series.name, cast=P.cast_text(cx.cast()), title=ep.title_en, lesson=ep.objective, outline=outline,
        key_words=", ".join(kw), words=MINUTES * 120, minutes=MINUTES, speakers=", ".join(cx.speakers()))  # fmt: skip
    if is_habits(ep):
        user += "\n\n" + P.HABITS_SCRIPT_NOTE
    data, cost, alias = X.chat_json(_rules(ep), user, max_tokens=24000)
    cx.record("script", "llm", alias, cost)
    cx.db.execute(delete(KidsLine).where(KidsLine.episode_id == ep.id))
    ok = set(cx.speakers())
    n = 0
    for sc in data.get("scenes", []):
        for ln in sc.get("lines", []):
            n += 1
            spk = ln.get("speaker") if ln.get("speaker") in ok else "narrator"
            cx.db.add(KidsLine(episode_id=ep.id, scene_order=int(sc.get("scene", 0)), order=n, speaker=spk,
                               text_en=ln.get("en", ""), text_hi=ln.get("hi", ""),
                               delivery=str(ln.get("delivery", ""))[:40], audio={}))  # fmt: skip
    cx.db.flush()
    verdict = _safety(cx)
    if not verdict.get("ok") and verdict.get("flags"):  # one revision round by the writer, then check again
        revise(cx, verdict)
        first = verdict
        verdict = _safety(cx)
        verdict["revised"] = {"flags_before": first.get("flags", [])}
    cx.set_output(
        "script", {"safety": verdict, "words_en": sum(len(ln.text_en.split()) for ln in cx.lines())}
    )


def _numbered(lines: list[KidsLine]) -> str:
    return "\n".join(f"{i}. {ln.speaker}: {ln.text_en} | {ln.text_hi}" for i, ln in enumerate(lines, 1))


def _safety(cx: Ctx) -> dict:
    try:
        verdict, cost, alias = X.chat_json(P.SAFETY_SYSTEM, f"Episode: {cx.ep.title_en}\n{_numbered(cx.lines())}",
                                           alias=X.CHECKER, max_tokens=8000)  # fmt: skip
        cx.record("script", "llm", alias, cost, what="safety")
        return verdict
    except X.ProviderPaused:
        raise
    except Exception as e:  # noqa: BLE001 — the safety pass must not lose the script; flag it instead
        return {
            "ok": False,
            "flags": [{"line": None, "issue": f"safety check failed to run: {e}", "fix": "re-run"}],
        }


def revise(cx: Ctx, verdict: dict) -> int:
    """The writer applies the reviewer's fixes to the flagged lines (voices of changed lines are dropped)."""
    lines = cx.lines()
    flags = "\n".join(
        f"- line {f.get('line')}: {f.get('issue')} → {f.get('fix')}" for f in verdict.get("flags", [])
    )
    fix, cost, alias = X.chat_json(_rules(cx.ep), P.REVISE_USER.format(flags=flags, lines=_numbered(lines)),
                                   max_tokens=8000)  # fmt: skip
    cx.record("script", "llm", alias, cost, what="revise")
    changed = 0
    for f in fix.get("lines", []):
        n = int(f.get("line") or 0) if str(f.get("line") or "").isdigit() else 0
        if 1 <= n <= len(lines):
            ln = lines[n - 1]
            ln.text_en, ln.text_hi = f.get("en") or ln.text_en, f.get("hi") or ln.text_hi
            ln.audio, changed = {}, changed + 1
    cx.db.flush()
    return changed


# ---------------------------------------------------------------- stage 4: shot list
def run_shots(cx: Ctx, redo: bool) -> None:
    ep = cx.ep
    lines = cx.lines()
    scenes = {s.order: s for s in cx.scenes()}
    script = []
    for i, ln in enumerate(lines, 1):
        sc = scenes.get(ln.scene_order)
        script.append(
            f"[scene {ln.scene_order}: {sc.location if sc else ''}] {i}. {ln.speaker} ({ln.delivery}): {ln.text_en}"
        )
    habits = is_habits(ep)
    looks = cx.output("outline").get("looks") or {}
    if habits:
        rounds = "; ".join(f"{n}: {lk['habit'].get('en')} — good {lk['habit'].get('good')} / bad {lk['habit'].get('bad')}"
                           for n, lk in looks.items() if lk.get("habit"))  # fmt: skip
        user = P.HABITS_SHOTS_USER.format(title=ep.title_en, slugs=", ".join(cx.chars), rounds=rounds or "(see script)",
                                          script="\n".join(script), motion_pct=30)  # fmt: skip
    else:
        user = P.SHOTS_USER.format(
            title=ep.title_en, slugs=", ".join(cx.chars), script="\n".join(script), motion_pct=30
        )
    data, cost, alias = X.chat_json(_rules(ep), user, max_tokens=24000)
    cx.record("shots", "llm", alias, cost)
    for ln in lines:
        ln.shot_id = None
    cx.db.execute(delete(KidsShot).where(KidsShot.episode_id == ep.id))
    cx.db.flush()
    assigned: set[int] = set()
    made: list[tuple[KidsShot, list[int]]] = []
    for i, s in enumerate(data.get("shots", []), 1):
        sc = scenes.get(int(s.get("scene") or 0)) or next(iter(scenes.values()))
        nums = [int(n) for n in s.get("lines") or [] if str(n).isdigit() and 1 <= int(n) <= len(lines)
                and int(n) not in assigned]  # fmt: skip
        assigned.update(nums)
        meta, top = {"location": sc.location, "scene_order": sc.order}, s
        layout = s.get("layout") if habits and s.get("layout") in ("split", "card") else None
        habit = (looks.get(str(sc.order)) or {}).get("habit") or {}
        if (
            layout == "split"
        ):  # LEFT = the good side (the shot's own fields), RIGHT = the bad side (meta["bad"])
            top, bad = s.get("good") or {}, s.get("bad") or {}
            meta["bad"] = {"picture": bad.get("picture", ""), "motion": bad.get("motion", ""),
                           "characters": cx.cast_slugs(bad.get("characters")) or [c for c in [habit.get("bad")] if c in cx.chars]}  # fmt: skip
        elif layout == "card":
            card = s.get("card") if isinstance(s.get("card"), dict) else {}
            meta["card"] = {
                "en": card.get("en") or habit.get("en", ""),
                "hi": card.get("hi") or habit.get("hi", ""),
            }
            top = {}
        chars = cx.cast_slugs(top.get("characters"))
        if layout == "split" and not chars:
            chars = [c for c in [habit.get("good")] if c in cx.chars]
        if layout:
            meta["layout"] = layout
        shot = KidsShot(episode_id=ep.id, scene_id=sc.id, order=i,
                        shot_type="motion" if s.get("type") == "motion" and layout != "card" else "still_pan",
                        camera=str(s.get("camera", "medium"))[:16], action=top.get("motion", ""),
                        characters=chars, scene_code={}, media={},
                        meta={**meta, "picture": top.get("picture", ""), "motion": top.get("motion", "")})  # fmt: skip
        cx.db.add(shot)
        made.append((shot, nums))
    cx.db.flush()
    for shot, nums in made:
        for n in nums:
            lines[n - 1].shot_id = shot.id
    last = None  # a line the planner skipped joins the shot of the line before it
    for ln in lines:
        if ln.shot_id is None and last is not None:
            ln.shot_id = last
        last = ln.shot_id or last
    cx.set_output("shots", {"count": len(made), "motion": sum(1 for s, _ in made if s.shot_type == "motion")})


# ---------------------------------------------------------------- stage 5: pictures
HALF_FRAME = ("This picture becomes ONE HALF of a split screen (only its middle half of the width is shown): put the "
              "character and the key prop in the centre third of the width, full body or knees-up. Draw ONE continuous "
              "wide scene: the room carries on naturally to the left and right edges, with no borders, bars, blurred "
              "side panels, frames or picture-in-picture. ONLY this ONE child in the whole picture: no second child, no "
              "sibling sleeping in a bed, no reflection or double of the child, nobody in the background.")  # fmt: skip


def _picture_prompt(
    cx: Ctx, shot: KidsShot, idx: dict, picture: str | None = None, half: bool = False
) -> str:
    """Identity (face, hair, proportions) comes from the sheet; the outfit and set come from the director's scene look."""
    look = (cx.output("outline").get("looks") or {}).get(str(shot.meta.get("scene_order", "")), {})
    outfits = look.get("outfits") or {}
    who = "; ".join(
        f"{cx.chars[s].name_en} = reference {idx[s]} ("
        + (f"{cx.chars[s].visual_descriptor}; " if cx.chars[s].visual_descriptor else "")
        + "keep EXACTLY that face, hair colour and style, skin tone and body proportions)"
        + (f", wearing {outfits[s]}" if outfits.get(s) else ", wearing the outfit from the reference")
        for s in idx
        if s in cx.chars
    )
    loc = (
        f" The room must match reference {idx['_set']} (same furniture and colours); take ONLY the room from it — "
        "anyone shown in it is not in this picture, and beds stay empty unless a character here is in one."
        if "_set" in idx
        else ""
    )
    sets = f" Setting: {look['set']}." if look.get("set") else ""
    picture = shot.meta.get("picture", "") if picture is None else picture
    frame = HALF_FRAME if half else f"16:9 composition with the characters in the middle band. {FILL_FRAME}"
    return (
        f"{cx.series.style_prompt} {shot.camera.capitalize()} shot. {picture}{sets} "
        f"Characters: {who}. Exactly {sum(1 for k in idx if k in cx.chars)} people in the picture — these characters "
        f"only, each appearing once, nobody else, every body normal and intact.{loc} Modest, full-coverage clothing. "
        f"{frame} No text, no letters, no logos."
    )


def _refs_for(
    cx: Ctx, shot: KidsShot, both_kids: bool, chars: list[str] | None = None
) -> tuple[list[Path], dict]:
    look = (cx.output("outline").get("looks") or {}).get(str(shot.meta.get("scene_order", "")), {})
    named = cx.mentioned(
        look.get("set", "")
    )  # the set must not name people; if it does, draw them from their sheets
    chars = shot.characters if chars is None else chars
    slugs = list(dict.fromkeys([*chars, *named]))  # anyone who will be drawn gets their sheet
    kids = [s for s, c in cx.chars.items() if c.role in (Role.lead_sister, Role.lead_brother)]
    if both_kids:
        slugs = list(dict.fromkeys(kids + slugs))
    refs, idx = [], {}
    for s in slugs:
        p = cx.sheet(s)
        if p:
            refs.append(p)
            idx[s] = len(refs)
    loc = ((cx.series.meta or {}).get("locations") or {}).get(shot.meta.get("location", "").lower())
    # a split half shows one child: the location picture (which shows the whole family) made the model copy its people
    if loc and get_storage().exists(loc) and (shot.meta or {}).get("layout") != "split":
        refs.append(_path(loc))
        idx["_set"] = len(refs)
    return refs, idx


REUSE_PICTURES = False  # decision 173: shared pictures read as repeated shots; a new picture is about $0.04


def _plan_reuse(shots: list[KidsShot], todo: list[KidsShot]) -> dict:
    """A calm (still) shot right after a shot of the same scene with the same characters reuses that picture with a
    different camera move — no new picture. At most two shots in a row share one picture."""
    reuse, chain, ids = {}, 0, {s.id for s in todo}
    for prev, s in zip(shots, shots[1:], strict=False):
        if (s.id in ids and s.shot_type == "still_pan" and prev.scene_id == s.scene_id and chain < 1
                and set(prev.characters) == set(s.characters) and s.camera != "close"
                and not (s.meta or {}).get("layout") and not (prev.meta or {}).get("layout")):  # fmt: skip
            reuse[s.id] = prev.id
            chain += 1
        else:
            chain = 0
    return reuse


FILL_FRAME = ("Fill the WHOLE frame edge to edge with the scene: no borders, bars, blank margins or blurred side "
              "panels.")  # fmt: skip


def _side_bars(img: bytes) -> bool:
    """True when the picture's left AND right edges are flat (a smaller picture padded out to the frame)."""
    p = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", "pipe:0", "-vf", "scale=160:90,format=gray",  # noqa: S603, S607
                        "-f", "rawvideo", "-"], input=img, capture_output=True, check=False)  # fmt: skip
    raw = p.stdout
    if p.returncode or len(raw) != 160 * 90:
        return False

    def flat(x0: int) -> bool:
        vals = [raw[y * 160 + x] for y in range(90) for x in range(x0, x0 + 8)]
        m = sum(vals) / len(vals)
        return (sum((v - m) ** 2 for v in vals) / len(vals)) ** 0.5 < 6

    return flat(0) and flat(152)


EMPTY_SET = ("Wide establishing shot of EXACTLY the place in the reference picture: the same layout, furniture, "
             "objects, walls, light and colours, from the same camera position. Completely EMPTY: no people and no "
             "children anywhere; where people stood there is only the floor and what is behind them. Fill the whole "
             "16:9 frame edge to edge. No text, no letters, no logos.")  # fmt: skip


def _empty_set(cx: Ctx, s: KidsShot, pic: Path, work: Path) -> str | None:
    """The location reference is the place without its people: a reference with people in it made the model copy
    their clothes into later shots (decision 181). None when it can't be drawn (the shot's own picture is used)."""
    try:
        img, cost = X.picture(f"{cx.series.style_prompt} {EMPTY_SET}", [pic])
    except X.ProviderPaused:
        raise
    except Exception:  # noqa: BLE001 — the shot's picture still works as a reference
        log.warning("empty set for %s failed", s.meta.get("location"), exc_info=True)
        return None
    cx.record("scenes", "image", X.PICTURE, cost, shot=str(s.id))
    raw, out = work / f"set-{s.id}_raw.jpg", work / f"set-{s.id}.jpg"
    raw.write_bytes(img)
    _ffmpeg("-i", str(raw), "-vf", "crop=iw:min(ih\\,iw*9/16)", "-q:v", "2", str(out))
    return _put(_key(cx.ep, "pic", f"set-{X.new_id()}.jpg"), out)


def run_scenes(cx: Ctx, redo: bool, only: list[str] | None = None) -> None:
    shots = cx.shots()
    fresh = bool(redo or only)  # redo every view of the chosen shots; otherwise only views without a picture
    todo = [s for s in shots if views(s) and (not only or str(s.id) in only)
            and (fresh or any(not s.media.get(mk(sf, "picture")) for sf, *_ in views(s)))]  # fmt: skip
    reuse = {} if only or not REUSE_PICTURES else _plan_reuse(shots, todo)
    todo = [s for s in todo if s.id not in reuse]
    work = Path(tempfile.mkdtemp(dir=_tmp_root()))
    try:
        # first picture of each new location goes alone, so later shots can use it as the location reference
        locs = dict((cx.series.meta or {}).get("locations") or {})
        first, rest, failed = [], [], []
        for s in todo:
            (first if s.meta.get("location", "").lower() not in locs and
             s.meta.get("location", "").lower() not in {f.meta.get("location", "").lower() for f in first} else rest).append(s)  # fmt: skip
        for batch in (first, rest):
            jobs = []
            for s in batch:
                split = (s.meta or {}).get("layout") == "split"
                for sf, pic, _motion, chars in views(s):
                    if not fresh and s.media.get(mk(sf, "picture")):
                        continue
                    # a split half shows one child on purpose; a normal shot draws both leads (the model's best case)
                    both = not split and len([c for c in chars if cx.chars.get(c) and cx.chars[c].role in
                                              (Role.lead_sister, Role.lead_brother)]) == 1  # fmt: skip
                    refs, idx = _refs_for(cx, s, both, chars)
                    jobs.append((s, sf, refs, _picture_prompt(cx, s, idx, pic, half=split)))

            def make(item):
                s, sf, refs, prompt = item
                try:
                    img, cost = X.picture(prompt, refs)
                    if _side_bars(img):  # drawn inside grey/blurred side panels: one more try, told to fill
                        img, more = X.picture(prompt + " " + FILL_FRAME, refs)
                        cost += more
                    return s, sf, img, cost, None
                except X.ProviderPaused:
                    raise
                except Exception as e:  # noqa: BLE001 — one shot failing must not lose the others
                    return s, sf, None, 0.0, e

            with ThreadPoolExecutor(PICTURE_WORKERS) as pool:
                for s, sf, img, cost, err in pool.map(make, jobs):
                    if err is not None:
                        s.status, s.error = "failed", f"picture: {err}"[:500]
                        failed.append(s.order)
                        cx.db.commit()
                        continue
                    raw, out = work / f"{s.id}{sf}_raw.jpg", work / f"{s.id}{sf}.jpg"
                    raw.write_bytes(img)
                    _ffmpeg("-i", str(raw), "-vf", "crop=iw:min(ih\\,iw*9/16)", "-q:v", "2", str(out))
                    key = _put(_key(cx.ep, "pic", f"{s.id}{sf}-{X.new_id()}.jpg"), out)
                    # a new picture makes its old clips stale: motion must animate this one
                    s.media = {**s.media, mk(sf, "picture"): key, mk(sf, "clip"): None, mk(sf, "clips"): [],
                               **NO_SEGS}  # fmt: skip
                    s.status, s.cost_usd = "review", round(s.cost_usd + cost, 4)
                    if fresh and not sf:
                        s.regen_count += 1
                    cx.record("scenes", "image", X.PICTURE, cost, shot=str(s.id))
                    loc = s.meta.get("location", "").lower()
                    if loc and loc not in locs:
                        locs[loc] = _empty_set(cx, s, _path(key), work) or key
                        cx.series.meta = {**(cx.series.meta or {}), "locations": dict(locs)}
                    s.error = None
                    cx.db.commit()
    finally:
        shutil.rmtree(work, ignore_errors=True)
    by_id = {s.id: s for s in shots}
    for sid, src in reuse.items():  # in shot order, so a source made just now is already set
        s, p = by_id[sid], by_id[src]
        if p.media.get("picture"):
            s.media = {**s.media, "picture": p.media["picture"], "clip": None, "seg": None}
            s.meta = {**s.meta, "reused_from": p.order}
            s.status, s.error = "review", None
    cx.db.commit()
    if failed:
        raise RuntimeError(
            f"no picture for shots {failed} (the image model filtered them) — edit their picture "
            "description or Redo them"
        )


# ---------------------------------------------------------------- stage 6: voice
def _tmp_root() -> Path:
    p = get_storage().root / "tmp"
    p.mkdir(parents=True, exist_ok=True)
    return p


def run_voice(cx: Ctx, redo: bool, only: list[str] | None = None) -> None:
    todo = [(ln, lg) for ln in cx.lines() for lg in LANGS
            if (redo or not (ln.audio or {}).get(lg)) and (not only or str(ln.id) in only)]  # fmt: skip
    work = Path(tempfile.mkdtemp(dir=_tmp_root()))

    def make(item):
        ln, lg = item
        vid = ((cx.chars[ln.speaker].voices or {}).get(lg) or {}).get("voice")
        text = getattr(ln, f"text_{lg}")
        audio, cost = X.voice(f"[{ln.delivery}] {text}" if ln.delivery else text, vid)
        return ln, lg, audio, cost

    try:
        with ThreadPoolExecutor(4) as pool:
            for ln, lg, audio, cost in pool.map(make, todo):
                mp3, wav = work / f"{ln.id}_{lg}.mp3", work / f"{ln.id}_{lg}.wav"
                mp3.write_bytes(audio)
                _ffmpeg("-i", str(mp3), "-ar", "48000", "-ac", "1", "-af",
                        "silenceremove=start_periods=1:start_threshold=-50dB,areverse,"
                        "silenceremove=start_periods=1:start_threshold=-50dB,areverse", str(wav))  # fmt: skip
                ms = int(_duration(wav) * 1000)
                key = _put(_key(cx.ep, "voice", f"{ln.id}-{lg}-{X.new_id()}.wav"), wav)
                ln.audio = {**(ln.audio or {}), lg: {"key": key, "ms": ms}}
                ln.needs_sync = None
                cx.record("voice", "tts", X.VOICE, cost, line=str(ln.id), lang=lg)
                cx.db.commit()
    finally:
        shutil.rmtree(work, ignore_errors=True)
    _fit_timings(cx)


def _fit_timings(cx: Ctx) -> None:
    """Each shot lasts as long as its lines in the LONGER language; both languages place lines at the same starts."""
    by_shot: dict[uuid.UUID, list[KidsLine]] = {}
    for ln in cx.lines():
        if ln.shot_id:
            by_shot.setdefault(ln.shot_id, []).append(ln)
    for s in cx.shots():
        t, starts = LEAD_MS, []
        for ln in by_shot.get(s.id, []):
            starts.append([str(ln.id), t])
            t += max((ln.audio or {}).get(lg, {}).get("ms", 0) for lg in LANGS) + GAP_MS
        s.duration_ms = (t - GAP_MS + TAIL_MS) if starts else EMPTY_MS
        s.meta = {**s.meta, "starts": starts}
    cx.db.commit()


# ---------------------------------------------------------------- stage 7: motion
KIND = {"motion": "action", "still_pan": "calm"}  # shot type → video model kind; "still" = picture only


def pieces(duration_ms: int) -> list[int]:
    """Clip lengths (5 or 10 s) covering a shot: long shots get several clips in a row instead of a frozen tail."""
    left, out = duration_ms, []
    while left > 200:
        n = 5 if left <= 5200 else 10
        out.append(n)
        left -= n * 1000
    return out or [5]


def _last_frame(video: Path, out: Path) -> bytes:
    _ffmpeg("-sseof", "-0.08", "-i", str(video), "-frames:v", "1", "-q:v", "2", str(out))
    return out.read_bytes()


def _clips(s: KidsShot, sf: str = "") -> list[str]:
    return list(
        s.media.get(mk(sf, "clips")) or ([s.media[mk(sf, "clip")]] if s.media.get(mk(sf, "clip")) else [])
    )


MOTION_USD = 4.0  # clip spend per episode (decision 171): keeps a whole episode under about $10


def _todo_usd(s: KidsShot, full: bool = False, kind: str | None = None) -> float:
    """What the clips a shot still lacks would cost (with `kind`'s model, default the shot's own)."""
    if s.shot_type not in KIND:
        return 0.0
    kind = kind or KIND[s.shot_type]
    return sum(
        X.video_usd(kind, n)
        for sf, *_ in views(s)
        for n in pieces(s.duration_ms)[0 if full else len(_clips(s, sf)) :]
    )


def motion_cut(
    shots: list[KidsShot], cap: float, full: bool = False
) -> tuple[list[KidsShot], list[KidsShot]]:
    """Fit the clips in `cap` so that as many shots as possible move: first every shot is priced with the cheap calm
    model (action shots first, then calm ones, cheapest first) and those that don't fit become stills; then the action
    shots that fit get the stronger action model, in story order, while the money lasts — the others are made with
    the calm model. Returns (shots to still, action shots to make calm). Made clips cost nothing and always stay."""
    action = [s for s in shots if s.shot_type == "motion"]
    calm = sorted(
        (s for s in shots if s.shot_type == "still_pan"), key=lambda s: (_todo_usd(s, full), s.order)
    )
    left, cut, kept = cap, [], []
    for s in sorted(action, key=lambda s: (_todo_usd(s, full, "calm"), s.order)) + calm:
        c = _todo_usd(s, full, "calm")
        if c <= left + 1e-9:
            left -= c
            kept.append(s)
        else:
            cut.append(s)
    softer = []
    for s in sorted((s for s in kept if s.shot_type == "motion"), key=lambda s: s.order):
        extra = _todo_usd(s, full) - _todo_usd(s, full, "calm")
        if extra <= left + 1e-9:
            left -= extra
        else:
            softer.append(s)
    return cut, softer


def run_motion(cx: Ctx, redo: bool, only: list[str] | None = None) -> None:
    if not only:  # a shot the user asks for by name is always made
        cap = min(MOTION_USD, max(0.0, (cx.ep.budget_usd or 0) - (cx.ep.cost_usd or 0)))
        cut, softer = motion_cut(cx.shots(), cap, full=redo)
        for s in cut:
            s.meta = {**(s.meta or {}), "still_for_budget": True, "was": s.shot_type}
            s.shot_type = "still"  # a slow push-in on its picture (free)
            s.media = {**s.media, **NO_SEGS}
        for s in softer:
            s.shot_type = "still_pan"  # the calm model: half the price of the action model
            s.meta = {**(s.meta or {}), "calm_for_budget": True}
        cx.db.commit()
    plan = []
    for s in cx.shots():
        if s.shot_type not in KIND or (only and str(s.id) not in only):
            continue
        for sf, _pic, motion, _chars in views(s):
            if not s.media.get(mk(sf, "picture")):
                continue
            have = [] if (redo or only) else _clips(s, sf)
            need = pieces(s.duration_ms)
            if len(have) < len(need):
                plan.append((s, sf, motion, have, need))
    work = Path(tempfile.mkdtemp(dir=_tmp_root()))

    def make(item):
        s, sf, motion, have, need = item
        kind = KIND[s.shot_type]
        what = motion or s.action or "The characters talk and react with small natural gestures."
        base = (f"3D animated family film. {what} Keep every character's face, hair and clothes exactly the same. "
                "Smooth natural motion, gentle camera.")  # fmt: skip
        made, cost, prev = [], 0.0, (_path(have[-1]) if have else None)
        try:
            for i in range(len(have), len(need)):
                if prev is None:
                    img, prompt = _path(s.media[mk(sf, "picture")]).read_bytes(), base
                else:
                    img = _last_frame(prev, work / f"{s.id}-{i}-last.jpg")
                    prompt = base + " Continue the same moment smoothly from this frame."
                data = X.video_wait(X.video_submit(kind, img, prompt, need[i]))
                f = work / f"{s.id}{sf}-{i}.mp4"
                f.write_bytes(data)
                made.append((f, need[i]))
                cost += X.video_usd(kind, need[i])
                prev = f
            return s, sf, have, made, kind, cost, None
        except Exception as e:  # noqa: BLE001 — keep what was made; report per shot
            return s, sf, have, made, kind, cost, e

    failed, paused = [], None
    try:
        with ThreadPoolExecutor(6) as pool:
            for s, sf, have, made, kind, cost, err in pool.map(make, plan):
                keys = list(have)
                for f, secs in made:
                    keys.append(_put(_key(cx.ep, "clip", f"{s.id}{sf}-{X.new_id()}.mp4"), f))
                    cx.record("motion", "video", X.VIDEO_MODELS[kind]["label"], X.video_usd(kind, secs),
                              shot=str(s.id), seconds=secs)  # fmt: skip
                s.media = {
                    **s.media,
                    mk(sf, "clips"): keys,
                    mk(sf, "clip"): keys[0] if keys else None,
                    **NO_SEGS,
                }
                s.cost_usd = round(s.cost_usd + cost, 4)
                if (redo or only) and not sf:
                    s.regen_count += 1
                if isinstance(err, X.ProviderPaused):
                    paused = err
                elif err is not None:
                    s.status, s.error = "failed", f"clip: {err}"[:500]
                    failed.append(s.order)
                else:
                    s.error = None
                cx.db.commit()
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if paused:
        raise paused
    if failed:
        raise RuntimeError(f"no clip for shots {failed} — Redo them or make them still")


# ---------------------------------------------------------------- stage 8: music & SFX
def run_audio(cx: Ctx, redo: bool) -> None:
    cx.set_output(
        "audio", {"note": "Music bed and sound effects are not generated yet — voices only for now."}
    )


# ---------------------------------------------------------------- stage 9: assembly (per language)
def card_title(title: str, *series: str) -> str:
    """On-screen title: drop the search tag after "|" and a leading series name ("Pahi & Prish: …")."""
    t = title.split("|")[0].strip()
    for name in series:
        if name and t.lower().startswith(name.lower()):
            t = t[len(name) :].lstrip(" :—-").strip() or t
    return t


def _card(bg: Path, title: str, sub: str, out: Path, seconds: float) -> None:
    from app.services.generation import renderer as R

    b64 = base64.b64encode(bg.read_bytes()).decode()
    size = 132 if len(title) <= 22 else 112 if len(title) <= 34 else 92
    html = f"""<div style="position:absolute;inset:0;background:url(data:image/jpeg;base64,{b64}) center/cover;filter:blur(14px);transform:scale(1.08)"></div>
<div style="position:absolute;inset:0;background:radial-gradient(circle at 50% 45%,rgba(255,248,235,.45),rgba(40,20,40,.45))"></div>
<div style="position:absolute;inset:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:34px;padding:0 120px;text-align:center">
<div id="s" style="font:800 64px/1.2 'Inter Variable','Noto Sans Devanagari',sans-serif;color:#fff8e8;text-shadow:0 5px 0 #4a7fd1,0 10px 24px rgba(0,0,0,.4)">{sub}</div>
<div id="t" style="font:900 {size}px/1.12 'Inter Variable','Noto Sans Devanagari',sans-serif;color:#fff;text-shadow:0 8px 0 #e0567a,0 16px 34px rgba(0,0,0,.4)">{title}</div>
</div>"""
    js = (
        f"const tl=gsap.timeline();tl.from('#t',{{scale:.5,opacity:0,duration:.6,ease:'back.out(1.8)'}})"
        f".from('#s',{{y:40,opacity:0,duration:.45}},.4).to({{}},{{duration:{seconds - 1.0:.2f}}});window.__scene=tl;"
    )
    res = R.render(html=html, css="", js=js, theme_css="", width=1920, height=1080, fps=FPS,
                   duration_ms=int(seconds * 1000), scale=2.0)  # fmt: skip
    shutil.move(str(res.video), out)


ENC = ["-an", "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", "-r", str(FPS)]


def _track(s: KidsShot, sf: str, w: int, h: int, out: Path, work: Path) -> Path:
    """One view's picture track at w×h for exactly the shot's duration: its clips (centre-cropped to the frame), or a
    slow push-in on its picture."""
    d = s.duration_ms / 1000
    clips = _clips(s, sf) if s.shot_type in KIND else []
    if clips:
        clip = _path(clips[0])
        if len(clips) > 1:  # chained clips (each continues from the last frame of the one before) → one take
            lst = work / f"chain-{s.id}{sf}.txt"
            lst.write_text("\n".join(f"file '{_path(k)}'" for k in clips))
            clip = work / f"chain-{s.id}{sf}.mp4"
            _ffmpeg("-f", "concat", "-safe", "0", "-i", str(lst), "-an", "-c:v", "libx264", "-crf", "16",
                    "-pix_fmt", "yuv420p", str(clip))  # fmt: skip
        pad = max(0.0, d - _duration(clip))
        _ffmpeg("-i", str(clip), "-vf",
                f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},unsharp=5:5:0.5,"
                f"fps={FPS},tpad=stop_mode=clone:stop_duration={pad:.3f}", "-t", f"{d:.3f}", *ENC, str(out))  # fmt: skip
    else:  # still: slow push-in on the picture (free); a reused picture pulls back instead, so it reads as a new shot
        frames = max(1, round(d * FPS))
        zoom = "max(1.08-0.0005*on,1.0)" if s.meta.get("reused_from") else "min(zoom+0.0005,1.08)"
        _ffmpeg("-loop", "1", "-i", str(_path(s.media[mk(sf, "picture")])), "-vf",
                f"scale={int(w * 1.1)}:{int(h * 1.1)}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={int(w * 1.1)}:{int(h * 1.1)},zoompan=z='{zoom}':d={frames}"
                f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={w}x{h}:fps={FPS},unsharp=5:5:0.4",
                "-frames:v", str(frames), *ENC, str(out))  # fmt: skip
    return out


def _segment(s: KidsShot, work: Path) -> Path:
    """The shot's 4K picture track for exactly its duration (cached in storage)."""
    if s.media.get("seg") and get_storage().exists(s.media["seg"]):
        return _path(s.media["seg"])
    return _track(s, "", W, H, work / f"seg-{s.id}.mp4", work)


LABEL_H = 200  # height of the GOOD / BAD bar strip on a 4K split screen
CHECK = ('<svg width="58" height="58" viewBox="0 0 24 24"><circle cx="12" cy="12" r="11" fill="#fff"/>'
         '<path d="M6.5 12.5l3.6 3.6 7.4-8" fill="none" stroke="#1f9a3a" stroke-width="3.2" stroke-linecap="round" '
         'stroke-linejoin="round"/></svg>')  # fmt: skip
CROSS = ('<svg width="58" height="58" viewBox="0 0 24 24"><circle cx="12" cy="12" r="11" fill="#fff"/>'
         '<path d="M7.8 7.8l8.4 8.4M16.2 7.8l-8.4 8.4" stroke="#d22d2d" stroke-width="3.2" stroke-linecap="round"/>'
         "</svg>")  # fmt: skip


def _label_strip(lg: str, out: Path) -> Path:
    """The green GOOD HABIT / red BAD HABIT bars across the top of a split screen, in the video's language."""
    from app.services.generation import renderer as R

    if out.exists():
        return out
    good, bad = P.HABIT_LABELS[lg]
    big = 'width="112" height="112"'
    bar = ("flex:1;display:flex;align-items:center;justify-content:center;gap:34px;font:900 112px/1 'Inter Variable',"
           "'Noto Sans Devanagari',sans-serif;color:#fff;letter-spacing:.02em;text-shadow:0 6px 0 rgba(0,0,0,.22)")  # fmt: skip
    html = f"""<div style="position:absolute;inset:0;display:flex;background:#fff">
<div style="{bar};background:linear-gradient(#4cc75a,#23a03a)">{CHECK.replace('width="58" height="58"', big)}<span>{good}</span></div>
<div style="width:12px;background:#fff"></div>
<div style="{bar};background:linear-gradient(#f45b5b,#cf2b2b)">{CROSS.replace('width="58" height="58"', big)}<span>{bad}</span></div></div>"""
    # full size at scale 1: the still renderer does not upscale, so a half-size render covered only half the width
    png = R.render_still(html=html, css="", js="window.__scene=gsap.timeline().to({},{duration:.1});", theme_css="",
                         width=W, height=LABEL_H, scale=1.0)  # fmt: skip
    shutil.move(str(png), out)
    return out


def _segment_lang(s: KidsShot, lg: str, work: Path, bg: Path | None) -> Path:
    """Habits layouts, made per language: a split screen (GOOD left, BAD right, labelled bars on top, white divider)
    or a round title card (the habit's name over a soft blurred picture)."""
    out = work / f"seg-{s.id}-{lg}.mp4"
    if (s.meta or {}).get("layout") == "card":
        card = (s.meta or {}).get("card") or {}
        if bg is None:
            raise RuntimeError(f"title card {s.order} has no picture to sit on")
        _card(bg, card.get(lg) or card.get("en") or "", P.HABIT_CARD_SUB[lg], out, s.duration_ms / 1000)
        return out
    half = W // 2
    left = _track(s, "", half, H, work / f"L-{s.id}.mp4", work) if not (work / f"L-{s.id}.mp4").exists() \
        else work / f"L-{s.id}.mp4"  # fmt: skip
    right = _track(s, "b", half, H, work / f"R-{s.id}.mp4", work) if not (work / f"R-{s.id}.mp4").exists() \
        else work / f"R-{s.id}.mp4"  # fmt: skip
    strip = _label_strip(lg, work / f"labels-{lg}.png")
    fc = (f"[0:v][1:v]hstack=inputs=2[v0];[v0]drawbox=x={half - 6}:y=0:w=12:h={H}:color=white:t=fill[v1];"
          f"[2:v]scale={W}:{LABEL_H},format=rgba[lb];[v1][lb]overlay=0:0:shortest=0[v]")  # fmt: skip
    _ffmpeg("-i", str(left), "-i", str(right), "-loop", "1", "-i", str(strip), "-filter_complex", fc,
            "-map", "[v]", "-t", f"{s.duration_ms / 1000:.3f}", *ENC, str(out))  # fmt: skip
    return out


def _srt(entries: list[tuple[float, float, str]]) -> str:
    def ts(t: float) -> str:
        ms = int(round(t * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"

    return "\n".join(f"{i}\n{ts(a)} --> {ts(b)}\n{t}\n" for i, (a, b, t) in enumerate(entries, 1))


def run_assembly(cx: Ctx, redo: bool) -> None:
    ep, shots, lines = cx.ep, cx.shots(), {str(ln.id): ln for ln in cx.lines()}
    missing = [s.order for s in shots if any(not s.media.get(mk(sf, "picture")) or
                                             (s.shot_type in KIND and not _clips(s, sf)) for sf, *_ in views(s))]  # fmt: skip
    if missing:
        raise RuntimeError(f"shots without a picture/clip: {missing[:10]}")
    pictured = [s for s in shots if s.media.get("picture")]
    if not pictured:
        raise RuntimeError("no shot has a picture")
    work = Path(tempfile.mkdtemp(dir=_tmp_root()))
    try:
        segs: dict[str, list[Path]] = {lg: [] for lg in LANGS}
        for i, s in enumerate(shots):
            if (s.meta or {}).get("layout") in ("split", "card"):  # their words are in the video's language
                # a title card sits on the next shot's picture (the round it opens), else the one before
                near = next(
                    (x for x in [*shots[i + 1 :], *reversed(shots[:i])] if x.media.get("picture")), None
                )
                bg = _path(near.media["picture"]) if near else None
                for lg in LANGS:
                    k = f"seg_{lg}"
                    if not (s.media.get(k) and get_storage().exists(s.media[k])):
                        seg = _segment_lang(s, lg, work, bg)
                        s.media = {**s.media, k: _put(_key(ep, "seg", f"{s.id}-{lg}-{X.new_id()}.mp4"), seg)}
                        cx.db.commit()
                    segs[lg].append(_path(s.media[k]))
                continue
            seg = _segment(s, work)
            if not s.media.get("seg"):
                s.media = {**s.media, "seg": _put(_key(ep, "seg", f"{s.id}-{X.new_id()}.mp4"), seg)}
                cx.db.commit()
            for lg in LANGS:
                segs[lg].append(_path(s.media["seg"]))
        cover = _path(pictured[0].media["picture"])
        series_hi = cx.series.meta.get("name_hi", "") if cx.series.meta else ""
        _card(cover, cx.series.name, series_hi or "", work / "end.mp4", END_S)
        cx.db.execute(delete(KidsRender).where(KidsRender.episode_id == ep.id))
        chapters, t = [], TITLE_S
        scene_of = {s.id: s.scene_id for s in shots}
        seen = set()
        for s in shots:
            if scene_of[s.id] not in seen:
                seen.add(scene_of[s.id])
                chapters.append({"t": round(t, 1), "scene_id": str(scene_of[s.id])})
            t += s.duration_ms / 1000
        for lg in LANGS:
            title = ep.title_en if lg == "en" else (ep.title_hi or ep.title_en)
            _card(cover, card_title(title, cx.series.name, series_hi), cx.series.name if lg == "en" else (series_hi or cx.series.name), work / f"title-{lg}.mp4",
                  TITLE_S)  # fmt: skip
            (work / f"list-{lg}.txt").write_text("\n".join(f"file '{p}'" for p in
                                                           [work / f"title-{lg}.mp4", *segs[lg], work / "end.mp4"]))  # fmt: skip
            pic = work / f"picture-{lg}.mp4"
            _ffmpeg("-f", "concat", "-safe", "0", "-i", str(work / f"list-{lg}.txt"), "-c", "copy", str(pic))
            total = _duration(pic)
            ins, flt, subs, t0 = [], [], [], TITLE_S
            for s in shots:
                for lid, start_ms in s.meta.get("starts", []):
                    ln = lines.get(lid)
                    a = (ln.audio or {}).get(lg) if ln else None
                    if not a:
                        continue
                    at = t0 + start_ms / 1000
                    ins += ["-i", str(_path(a["key"]))]
                    ms = int(at * 1000)
                    flt.append(f"[{len(flt) + 1}:a]adelay={ms}|{ms}[a{len(flt)}]")
                    subs.append((at, at + a["ms"] / 1000, getattr(ln, f"text_{lg}")))
                t0 += s.duration_ms / 1000
            mix = (";".join(flt) + ";" + "".join(f"[a{i}]" for i in range(len(flt))) +
                   f"amix=inputs={len(flt)}:normalize=0,apad,atrim=0:{total:.3f},loudnorm=I=-14:TP=-1.5:LRA=11[aout]")  # fmt: skip
            script = work / f"mix-{lg}.txt"
            script.write_text(mix)
            out = work / f"episode-{lg}.mp4"
            _ffmpeg("-i", str(pic), *ins, "-filter_complex_script", str(script), "-map", "0:v", "-map", "[aout]",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-movflags", "+faststart", str(out))  # fmt: skip
            srt = work / f"episode-{lg}.srt"
            srt.write_text(_srt(subs), "utf-8")
            audio_key = None
            if lg == "hi":  # standalone Hindi track for YouTube multi-language audio
                m4a = work / "hindi-audio.m4a"
                _ffmpeg("-i", str(out), "-vn", "-c:a", "copy", str(m4a))
                audio_key = _put(_key(ep, "render", f"hi-audio-{X.new_id()}.m4a"), m4a)
            cx.db.add(KidsRender(episode_id=ep.id, language=lg, duration_ms=int(total * 1000),
                                 video_key=_put(_key(ep, "render", f"episode-{lg}-{X.new_id()}.mp4"), out),
                                 srt_key=_put(_key(ep, "render", f"episode-{lg}-{X.new_id()}.srt"), srt),
                                 audio_key=audio_key, titles=[], tags=[], chapters=chapters, status="done"))  # fmt: skip
            cx.db.commit()
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------- stage 10: packaging
def _thumb(bg: Path, text: str, out: Path) -> None:
    from app.services.generation import renderer as R

    b64 = base64.b64encode(bg.read_bytes()).decode()
    html = f"""<div style="position:absolute;inset:0;background:url(data:image/jpeg;base64,{b64}) center/cover"></div>
<div style="position:absolute;left:0;right:0;top:0;height:300px;background:linear-gradient(rgba(30,10,40,.6),transparent)"></div>
<div style="position:absolute;left:50px;right:50px;top:30px;text-align:center;font:900 108px/1.05 'Inter Variable','Noto Sans Devanagari',sans-serif;color:#fff;-webkit-text-stroke:3px #3b1f4a;text-shadow:0 8px 0 #f2a03d,0 14px 30px rgba(0,0,0,.45)">{text}</div>"""
    png = R.render_still(html=html, css="", js="window.__scene=gsap.timeline().to({},{duration:.1});", theme_css="",
                         width=1280, height=720, scale=1.0)  # fmt: skip
    shutil.move(str(png), out)


def _two_lines(text: str) -> tuple[str, str]:
    """Split a short title into two banner lines (at a comma, else near the middle word)."""
    t = " ".join(text.split())
    if "," in t:
        a, b = t.split(",", 1)
        return a.strip() + ",", b.strip()
    words = t.split()
    if len(words) < 2:
        return "", t
    cut = max(1, min(len(words) - 1, round(len(words) / 2)))
    return " ".join(words[:cut]), " ".join(words[cut:])


def _thumb_words(art: Path, text: str, side: str, accent: str, out: Path) -> None:
    """Kids-channel title banner at the top: a white pill and a yellow pill with heavy navy words, a red swoosh under
    the second line and yellow burst marks (rendered, so Hindi is spelled correctly)."""
    from app.services.generation import renderer as R

    b64 = base64.b64encode(art.read_bytes()).decode()
    l1, l2 = _two_lines(text)
    longest = max(len(l1), len(l2))
    size = 74 if longest <= 12 else 64 if longest <= 16 else 54
    font = "'Inter Variable','Noto Sans Devanagari',sans-serif"
    pill = (f"display:inline-block;padding:4px 30px 10px;border-radius:999px;font:900 {size}px/1.05 {font};"
            "color:#16245c;letter-spacing:-.01em;box-shadow:0 8px 18px rgba(0,0,0,.28)")  # fmt: skip
    burst = ('<svg width="70" height="70" viewBox="0 0 90 90" style="position:absolute;top:0;{side}:-84px">'
             '<g stroke="#ffd43b" stroke-width="9" stroke-linecap="round" transform="{flip}">'
             '<line x1="20" y1="70" x2="6" y2="40"/><line x1="40" y1="62" x2="44" y2="22"/>'
             '<line x1="60" y1="70" x2="82" y2="46"/></g></svg>')  # fmt: skip
    line1 = f'<div style="{pill};background:#fff;transform:rotate(-2deg)">{l1}</div>' if l1 else ""
    img = f"url(data:image/jpeg;base64,{b64})"
    # the picture slides down so the banner sits above the faces; a blurred copy fills the strip it leaves at the top
    html = f"""<div style="position:absolute;inset:-40px;background:{img} center top/cover;filter:blur(18px) brightness(.8)"></div>
<div style="position:absolute;left:0;right:0;top:96px;height:720px;background:{img} center top/cover;
  -webkit-mask-image:linear-gradient(transparent,#000 70px);mask-image:linear-gradient(transparent,#000 70px)"></div>
<div style="position:absolute;left:0;right:0;top:0;height:260px;background:linear-gradient(rgba(10,10,40,.35),transparent)"></div>
<div style="position:absolute;left:0;right:0;top:14px;display:flex;justify-content:center">
<div style="position:relative;display:flex;flex-direction:column;align-items:center;gap:4px;text-align:center">
{line1}
<div style="position:relative;{pill};background:#ffd43b;transform:rotate(-2deg)">{l2}
<svg viewBox="0 0 300 30" preserveAspectRatio="none" style="position:absolute;left:18%;width:64%;bottom:3px;height:18px">
<path d="M5 22 Q150 4 295 18" fill="none" stroke="#e8262b" stroke-width="9" stroke-linecap="round"/></svg></div>
{burst.format(side="left", flip="")}
{burst.format(side="right", flip="translate(90,0) scale(-1,1)")}
</div></div>"""
    png = R.render_still(html=html, css="", js="window.__scene=gsap.timeline().to({},{duration:.1});", theme_css="",
                         width=1280, height=720, scale=1.0)  # fmt: skip
    shutil.move(str(png), out)


def make_thumbnails(cx: Ctx) -> list[dict]:
    """3 designed thumbnail options: Opus picks the moments and words, the image model draws the art from the
    character sheets (big faces, strong expressions, space for words), the words are rendered per language."""
    ep = cx.ep
    moments = "\n".join(f"- {s.meta.get('picture', '')[:200]}" for s in cx.shots()[::3])
    cast = ", ".join(f"{s}: {c.name_en}" for s, c in cx.chars.items() if c.role != Role.narrator)
    data, cost, alias = X.chat_json(P.SERIES_RULES, P.THUMB_USER.format(title=ep.title_en, lesson=ep.objective,
                                                                        cast=cast, moments=moments), max_tokens=4000)  # fmt: skip
    cx.record("packaging", "llm", alias, cost, what="thumbnail ideas")
    work = Path(tempfile.mkdtemp(dir=_tmp_root()))
    options = []
    try:
        for n, o in enumerate(data.get("options", [])[:3], 1):
            slugs = [c for c in (cx.slug_of(x) for x in o.get("characters") or []) if c in cx.chars] or \
                [s for s, c in cx.chars.items() if c.role in (Role.lead_sister, Role.lead_brother)]  # fmt: skip
            refs = [p for p in (cx.sheet(s) for s in slugs) if p]
            who = "; ".join(f"{cx.chars[s].name_en} = reference {i} ({cx.chars[s].visual_descriptor or 'as in the sheet'})"
                            for i, s in enumerate(slugs, 1) if cx.sheet(s))  # fmt: skip
            side = "right" if o.get("side") == "right" else "left"
            prompt = (
                f"YouTube thumbnail art for a 3D animated kids' family film, 16:9. {o.get('composition', '')} "
                f"Expressions: {o.get('expressions', '')}. Characters: {who}; keep EXACTLY their faces, hair, "
                "proportions AND outfits from their own reference (never swap clothes between characters). "
                "Layout: the characters are BIG, centred in the LOWER 62% of the frame, faces clearly visible; the "
                "TOP 35% is simple background (window, wall, lamp) with no faces or important objects — a title "
                "banner goes there later. Make it magical and cosy: warm fairy lights, a glowing lantern or lamp, "
                "soft bokeh, vivid saturated colours, glossy 3D animated look, strong rim light, crisp faces. Every "
                "body normal and intact. No text, no letters, no logos."
            )
            try:
                img, c = X.picture(prompt, refs)
            except X.ProviderPaused:
                raise
            except Exception as e:  # noqa: BLE001 — one idea failing still leaves the others
                log.warning("thumbnail %d failed: %s", n, e)
                continue
            cx.record("packaging", "image", X.PICTURE, c, what="thumbnail art")
            raw, art = work / f"t{n}-raw.jpg", work / f"t{n}.jpg"
            raw.write_bytes(img)
            _ffmpeg("-i", str(raw), "-vf", "crop=iw:min(ih\\,iw*9/16),scale=1280:720", "-q:v", "2", str(art))
            item = {
                "idea": o.get("idea", ""),
                "text_en": o.get("text_en", ""),
                "text_hi": o.get("text_hi", ""),
            }
            for lg in LANGS:
                png = work / f"t{n}-{lg}.png"
                _thumb_words(art, item[f"text_{lg}"] or ep.title_en, side, o.get("accent", ""), png)
                item[lg] = _put(_key(ep, "thumb", f"thumb{n}-{lg}-{X.new_id()}.png"), png)
            item["art"] = _put(_key(ep, "thumb", f"thumb{n}-art-{X.new_id()}.jpg"), art)
            options.append(item)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return options


def _habit_thumb(good: Path, bad: Path, lg: str, out: Path) -> None:
    """Two tilted cards — green GOOD HABITS ✓ with the good half, red BAD HABITS ✗ with the bad half — and a VS badge,
    on a sunny background (rendered, so Hindi is spelled correctly)."""
    from app.services.generation import renderer as R

    g64, b64 = (base64.b64encode(p.read_bytes()).decode() for p in (good, bad))
    gt, bt = P.HABITS_THUMB[lg]
    font = "'Inter Variable','Noto Sans Devanagari',sans-serif"

    def card(img: str, title: str, color: str, dark: str, icon: str, tilt: float, side: str) -> str:
        return f"""<div style="position:absolute;top:58px;{side}:40px;width:576px;height:626px;transform:rotate({tilt}deg);
background:#fff;border-radius:34px;box-shadow:0 18px 40px rgba(0,0,0,.35);overflow:hidden;border:10px solid {color}">
<div style="height:118px;display:flex;align-items:center;justify-content:center;gap:16px;background:linear-gradient({color},{dark});
font:900 62px/1 {font};color:#fff;text-shadow:0 4px 0 rgba(0,0,0,.25)">{icon}<span>{title}</span></div>
<div style="position:absolute;top:118px;left:0;right:0;bottom:0;background:url(data:image/jpeg;base64,{img}) center/200% auto"></div></div>"""

    html = f"""<div style="position:absolute;inset:0;background:radial-gradient(circle at 50% 40%,#fff6b8,#ffd23f 45%,#ff9f1c)"></div>
{card(g64, gt, "#2fb344", "#1d8a30", CHECK, -3, "left")}
{card(b64, bt, "#e8383d", "#b8232a", CROSS, 3, "right")}
<div style="position:absolute;left:50%;top:50%;width:150px;height:150px;margin:-75px 0 0 -75px;border-radius:50%;
background:#ffd43b;border:9px solid #fff;box-shadow:0 10px 26px rgba(0,0,0,.35);display:flex;align-items:center;
justify-content:center;font:900 64px/1 {font};color:#16245c">VS</div>"""
    png = R.render_still(html=html, css="", js="window.__scene=gsap.timeline().to({},{duration:.1});", theme_css="",
                         width=1280, height=720, scale=1.0)  # fmt: skip
    shutil.move(str(png), out)


def make_habit_thumbnails(cx: Ctx) -> list[dict]:
    """Good-vs-Bad episodes: up to 3 two-card thumbnails from the first split shot of different rounds (no new art)."""
    ep, options, seen = cx.ep, [], set()
    rounds = [s for s in cx.shots() if (s.meta or {}).get("layout") == "split" and s.media.get("picture")
              and s.media.get("picture_b")]  # fmt: skip
    picks = []
    for s in rounds:
        if s.scene_id not in seen:
            seen.add(s.scene_id)
            picks.append(s)
    looks = cx.output("outline").get("looks") or {}
    for n, s in enumerate(picks[:3], 1):
        habit = (looks.get(str(s.meta.get("scene_order", ""))) or {}).get("habit") or {}
        item = {"idea": f"Good vs bad: {habit.get('en') or 'habit ' + str(n)}",
                "text_en": " / ".join(P.HABITS_THUMB["en"]), "text_hi": " / ".join(P.HABITS_THUMB["hi"])}  # fmt: skip
        for lg in LANGS:
            with tempfile.TemporaryDirectory(dir=_tmp_root()) as wd:
                png = Path(wd) / f"t{n}-{lg}.png"
                _habit_thumb(_path(s.media["picture"]), _path(s.media["picture_b"]), lg, png)
                item[lg] = _put(_key(ep, "thumb", f"thumb{n}-{lg}-{X.new_id()}.png"), png)
        item["art"] = s.media["picture"]
        options.append(item)
    return options


def choose_thumbnail(db: Session, ep: KidsEpisode, index: int) -> None:
    out = dict((ep.stages or {}).get("packaging", {}).get("output") or {})
    opt = out["thumbs"][index]
    for r in db.scalars(select(KidsRender).where(KidsRender.episode_id == ep.id)):
        if opt.get(r.language):
            r.thumb_key = opt[r.language]
    out["thumb_chosen"] = index
    G.mark(ep, "packaging", G.status(ep, "packaging"), output=out)


def run_packaging(cx: Ctx, redo: bool) -> None:
    ep, shots = cx.ep, cx.shots()
    renders = {r.language: r for r in cx.db.scalars(select(KidsRender).where(KidsRender.episode_id == ep.id))}
    scenes = {s.id: s for s in cx.scenes()}
    chap = renders["en"].chapters if "en" in renders else []
    chapters = "; ".join(f"{c['t']}s {scenes[uuid.UUID(c['scene_id'])].summary[:60]}" for c in chap
                         if uuid.UUID(c["scene_id"]) in scenes)  # fmt: skip
    data, cost, alias = X.chat_json(P.SERIES_RULES, P.PACKAGING_USER.format(
        title=ep.title_en, lesson=ep.objective, chapters=chapters,
        summary=" ".join(s.summary for s in scenes.values())[:3000]))  # fmt: skip
    cx.record("packaging", "llm", alias, cost)
    pictured = [s for s in shots if s.media.get("picture")]
    pick = next((s for s in pictured if len(s.characters) >= 2 and s.camera in ("medium", "close")
                 and not (s.meta or {}).get("layout")), pictured[0])  # fmt: skip
    work = Path(tempfile.mkdtemp(dir=_tmp_root()))
    try:
        for lg, r in renders.items():
            d = data.get(lg) or {}
            r.titles = list(d.get("titles") or [])[:3]
            r.title = (r.titles or [ep.title_en])[0][:160]
            r.description, r.tags, r.made_for_kids = (
                d.get("description", ""),
                list(d.get("tags") or [])[:20],
                True,
            )
            png = work / f"thumb-{lg}.png"  # simple fallback; replaced by the designed thumbnail below
            _thumb(_path(pick.media["picture"]), d.get("thumbnail_text") or r.title, png)
            r.thumb_key = _put(_key(ep, "render", f"thumb-{lg}-{X.new_id()}.png"), png)
        cx.db.commit()
    finally:
        shutil.rmtree(work, ignore_errors=True)
    thumbs = make_habit_thumbnails(cx) if is_habits(ep) else make_thumbnails(cx)
    if thumbs:
        cx.set_output("packaging", {**cx.output("packaging"), "thumbs": thumbs})
        choose_thumbnail(cx.db, ep, 0)
        cx.db.commit()


# ---------------------------------------------------------------- shorts / reels (after assembly, ~free)
SW, SH = 1080, 1920


def _band(text: str, out: Path) -> None:
    from app.services.generation import renderer as R

    html = f"""<div style="position:absolute;inset:0;background:linear-gradient(180deg,#3b1d55,#6a2c6e);display:flex;
align-items:center;justify-content:center;padding:0 60px;text-align:center;font:900 76px/1.12 'Inter Variable',
'Noto Sans Devanagari',sans-serif;color:#fff;text-shadow:0 6px 0 #e0567a,0 10px 26px rgba(0,0,0,.4)">{text}</div>"""
    png = R.render_still(html=html, css="", js="window.__scene=gsap.timeline().to({},{duration:.1});",
                         theme_css="", width=SW, height=420)  # fmt: skip
    shutil.move(str(png), out)


def make_shorts(episode_id: str) -> None:
    with get_sessionmaker()() as db:
        ep = db.get(KidsEpisode, uuid.UUID(episode_id))
        cx = Ctx(db, ep)
        try:
            shots = cx.shots()
            lines = {str(ln.id): ln for ln in cx.lines()}
            starts, t = [], TITLE_S
            for s in shots:
                starts.append(t)
                t += s.duration_ms / 1000
            timeline = "\n".join(
                f"shot {i} ({starts[i - 1]:.1f}-{starts[i - 1] + s.duration_ms / 1000:.1f}s): " +
                " / ".join(f"{lines[lid].speaker}: {lines[lid].text_en}" for lid, _ in s.meta.get("starts", []) if lid in lines)
                for i, s in enumerate(shots, 1))  # fmt: skip
            data, cost, alias = X.chat_json(P.SERIES_RULES, P.SHORTS_USER.format(
                title=ep.title_en, lesson=ep.objective, timeline=timeline))  # fmt: skip
            X.record(db, ep, "shorts", "llm", alias, cost)
            renders = {
                r.language: r for r in db.scalars(select(KidsRender).where(KidsRender.episode_id == ep.id))
            }
            made = []
            work = Path(tempfile.mkdtemp(dir=_tmp_root()))
            try:
                for n, sh in enumerate(data.get("shorts", [])[:4], 1):
                    a = max(1, min(int(sh["from_shot"]), len(shots)))
                    b = max(a, min(int(sh["to_shot"]), len(shots)))
                    t0, t1 = starts[a - 1], starts[b - 1] + shots[b - 1].duration_ms / 1000
                    item = {"n": n, "title_en": sh.get("title_en", ""), "title_hi": sh.get("title_hi", ""),
                            "start": round(t0, 2), "end": round(t1, 2), "files": {}}  # fmt: skip
                    for lg, r in renders.items():
                        band = work / f"band-{n}-{lg}.png"
                        _band(sh.get(f"hook_{lg}") or sh.get(f"title_{lg}") or ep.title_en, band)
                        out = work / f"short-{n}-{lg}.mp4"
                        fc = (
                            f"[0:v]split[a][b];[a]scale={SW}:{SH}:force_original_aspect_ratio=increase,crop={SW}:{SH},"
                            f"gblur=sigma=40,eq=brightness=-0.08[bg];[b]scale={SW}:-2:flags=lanczos[fg];"
                            f"[bg][fg]overlay=0:(H-h)/2+80[v1];[v1][1:v]overlay=0:150,fps=30,format=yuv420p[v]"
                        )
                        _ffmpeg("-ss", f"{t0:.3f}", "-to", f"{t1:.3f}", "-i", str(_path(r.video_key)), "-i", str(band),
                                "-filter_complex", fc, "-map", "[v]", "-map", "0:a", "-c:v", "libx264", "-preset",
                                "medium", "-crf", "19", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
                                str(out))  # fmt: skip
                        item["files"][lg] = _put(_key(ep, "shorts", f"short-{n}-{lg}-{X.new_id()}.mp4"), out)
                    made.append(item)
            finally:
                shutil.rmtree(work, ignore_errors=True)
            st = dict(ep.stages or {})
            st["_shorts"] = {"status": "done", "items": made}
            ep.stages = st
            db.commit()
        except Exception as e:  # noqa: BLE001
            log.exception("kids shorts failed")
            db.rollback()
            ep = db.get(KidsEpisode, uuid.UUID(episode_id))
            st = dict(ep.stages or {})
            st["_shorts"] = {
                **st.get("_shorts", {}),
                "status": "failed",
                "error": f"{type(e).__name__}: {e}"[:1000],
            }
            ep.stages = st
            db.commit()


# ---------------------------------------------------------------- dispatcher
RUNNERS = {"idea": run_idea, "outline": run_outline, "script": run_script, "shots": run_shots, "scenes": run_scenes,
           "voice": run_voice, "motion": run_motion, "audio": run_audio, "assembly": run_assembly,
           "packaging": run_packaging}  # fmt: skip
ITEM_STAGES = {"scenes", "voice", "motion"}


def run_stage(episode_id: str, stage: str, redo: bool = False, only: list[str] | None = None) -> None:
    with get_sessionmaker()() as db:
        ep = db.get(KidsEpisode, uuid.UUID(episode_id))
        if ep is None:
            return
        try:
            cx = Ctx(db, ep)
            runner = RUNNERS[stage]
            if stage in ITEM_STAGES:
                runner(cx, redo, only)
            else:
                runner(cx, redo)
            G.mark(ep, stage, "review", error=None)
            ep.paused = None
            db.commit()
        except X.ProviderPaused as e:
            db.rollback()
            ep = db.get(KidsEpisode, uuid.UUID(episode_id))
            G.mark(ep, stage, "paused", error=str(e)[:1000])
            ep.paused = (
                f"{stage}: {str(e)[:300]} — add credit, then press Run again (it resumes where it stopped)."
            )
            db.commit()
        except Exception as e:  # noqa: BLE001
            log.exception("kids stage %s failed", stage)
            db.rollback()
            ep = db.get(KidsEpisode, uuid.UUID(episode_id))
            G.mark(ep, stage, "failed", error=f"{type(e).__name__}: {e}"[:2000])
            db.commit()


def estimate(db: Session, ep: KidsEpisode, stage: str) -> float:
    """Rough cost of running a stage now (only what is missing)."""
    shots = db.scalars(select(KidsShot).where(KidsShot.episode_id == ep.id)).all()
    if stage == "scenes":
        return round(sum(1 for s in shots for sf, *_ in views(s) if not s.media.get(mk(sf, "picture")))
                     * X.PICTURE_USD, 2)  # fmt: skip
    if stage == "motion":
        return round(min(sum(_todo_usd(s) for s in shots), MOTION_USD), 2)
    if stage == "voice":
        return 0.0  # ElevenLabs plan credits
    return {"idea": 0.15, "outline": 0.2, "script": 0.6, "shots": 0.6, "packaging": 0.2}.get(stage, 0.0)


def remake_thumbnails(episode_id: str) -> None:
    """New thumbnail ideas for a packaged episode (keeps titles and descriptions)."""
    with get_sessionmaker()() as db:
        ep = db.get(KidsEpisode, uuid.UUID(episode_id))
        cx = Ctx(db, ep)
        out = cx.output("packaging")
        try:
            thumbs = make_habit_thumbnails(cx) if is_habits(ep) else make_thumbnails(cx)
            cx.set_output(
                "packaging", {**out, "thumbs": thumbs or out.get("thumbs", []), "thumbs_status": "done"}
            )
            if thumbs:
                choose_thumbnail(db, ep, 0)
            db.commit()
        except Exception as e:  # noqa: BLE001
            log.exception("kids thumbnails failed")
            db.rollback()
            ep = db.get(KidsEpisode, uuid.UUID(episode_id))
            G.mark(ep, "packaging", G.status(ep, "packaging"),
                   output={**out, "thumbs_status": "failed", "thumbs_error": f"{type(e).__name__}: {e}"[:500]})  # fmt: skip
            db.commit()
