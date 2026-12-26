"""Illustrated stories: one painted picture per beat, each showing exactly what its lines say.

The puppet engine can only move fixed character drawings over a set, so lines like "he told the whole queue" or "a
voice answered from inside" could never be shown. Here a storyboard step (one LLM call per scene) breaks each scene's
voice lines into shots and describes the moment each one shows; the picture is painted by the image model from the
characters' own painted art and the painted set (as references, so faces, clothes and the look stay the same); a few
hero shots are animated by a video model and the rest get a slow camera move. The scenes keep their voice tracks and
line timings, so a story's script and voices are reused as they are.

Pictures and clips are cached per scene in `meta.illustrated`; a re-run draws only what is missing."""

from __future__ import annotations

import io
import json
import logging
import re
import subprocess
import tempfile
from pathlib import Path

from PIL import Image
from sqlalchemy import select

from app.kidsniche import providers as X
from app.llm.errors import LLMError
from app.storystudio import backdrops
from app.storystudio import prompts as PR
from app.storystudio import providers as SPV
from app.storystudio import sprites as SP

log = logging.getLogger(__name__)

W, H, FPS = 1920, 1080, 30
MAX_HEROES_PER_SCENE = 2
MAX_HEROES = 6  # per episode
EARLY_HEROES = 2  # at most this many before the climax: the payoff gets the rest (decision #184)
CAMERAS = ("wide", "medium", "close")
# picture pace (decision #184): "fast" everywhere by default; a story with meta.pacing="varied" holds pictures longer
# in its middle (the narration carries it) and in the closing minute (moral/epilogue), and keeps the hook (first 2 min)
# and the climax (from ~72% to the last minute) fast
PACES = {"fast": {"lines": "1-3", "max_s": 10, "limit_ms": 12000},
         "slow": {"lines": "1-4", "max_s": 15, "limit_ms": 17000}}  # fmt: skip
HOOK_MS, CLIMAX_FROM, OUTRO_MS = 120_000, 0.72, 60_000


def pace_of(start_ms: int, total_ms: int, pacing: str | None) -> str:
    """The picture pace of a scene starting at `start_ms` in a story `total_ms` long."""
    if pacing != "varied" or total_ms <= 0:
        return "fast"
    if start_ms >= total_ms - OUTRO_MS:
        return "slow"
    return "fast" if start_ms < HOOK_MS or start_ms >= CLIMAX_FROM * total_ms else "slow"


def hero_room(start_ms: int, total_ms: int, left: int, early_used: int) -> int:
    """Animated hero moments a scene may still use: scenes before the climax share only EARLY_HEROES."""
    if total_ms > 0 and start_ms < CLIMAX_FROM * total_ms:
        return max(0, min(left, EARLY_HEROES - early_used))
    return max(0, left)


STYLE = ("A frame of a 2D animated Hindi drama, in EXACTLY the art style of the reference pictures: hand-drawn "
         "digital illustration, soft dark outlines, cel shading with soft shadows, warm natural colours, a painted "
         "background. Cinematic 16:9 composition, the people full-bodied and natural in proportion to the room.")  # fmt: skip
NO_TEXT = ("No text, letters, numbers, labels, logos or captions anywhere in the picture: shop, bank and building "
           "signboards are blank coloured boards.")  # fmt: skip
PAST = ("This is a FLASHBACK to years earlier: draw the named people as they looked then, as the description says "
        "(younger: slimmer, smoother face, simpler clothes), still recognisably the same person as the reference.")  # fmt: skip
TODAY = ("This shot is PRESENT-DAY modern India, not the story's era: a modern home and modern things, ordinary "
         "unnamed people of today.")  # fmt: skip
TINT = (
    "colorbalance=rs=0.10:gs=0.03:bs=-0.10,eq=saturation=0.7,vignette=PI/4"  # flashbacks look like memories
)
ENC = ("-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", "-r", str(FPS))


def check_shots(
    d: dict, ids: list[str], slugs: set[str], ms: dict[str, int], pace: str = "fast", new: int | None = None
) -> list[str]:
    shots = d.get("shots") if isinstance(d, dict) else None
    if not isinstance(shots, list) or not shots:
        return ['return {"shots": [...]}']
    errs, order = [], []
    for k, s in enumerate(shots):
        if not isinstance(s, dict) or not isinstance(s.get("lines"), list) or not s["lines"]:
            errs.append(f"shots/{k}: needs lines")
            continue
        order += s["lines"]
        if new is not None and s.get("same_as") is not None:
            a = s["same_as"]
            if not isinstance(a, int) or not 0 <= a < k or shots[a].get("same_as") is not None:
                errs.append(f"shots/{k}: same_as must be the number of an earlier NEW picture")
            elif a == k - 1 or shots[k - 1].get("same_as") == a:
                errs.append(f"shots/{k}: the same picture twice in a row — join the two shots")
            continue
        bad = [c for c in s.get("characters") or [] if c not in slugs]
        if bad:
            errs.append(
                f"shots/{k}: unknown characters {bad} — use slugs from the list (others are background people)"
            )
        if not str(s.get("picture", "")).strip():
            errs.append(f"shots/{k}: needs a picture")
        if s.get("camera") not in CAMERAS:
            errs.append(f"shots/{k}: camera must be wide, medium or close")
        limit = PACES[pace]["limit_ms"]
        if len(s["lines"]) > 1 and sum(ms.get(i, 0) for i in s["lines"]) > limit:
            errs.append(f"shots/{k}: too long (over {limit // 1000} s) — split it")
    fresh = sum(1 for s in shots if isinstance(s, dict) and s.get("same_as") is None)
    if new is not None and fresh > new + 1:
        errs.append(f"{fresh} new pictures: at most {new}; cut back to earlier ones with same_as")
    if order != ids:
        errs.append("every line must be in exactly one shot, in the given order: " + ", ".join(ids))
    if sum(1 for s in shots if isinstance(s, dict) and s.get("hero")) > MAX_HEROES_PER_SCENE:
        errs.append(f"at most {MAX_HEROES_PER_SCENE} hero shots")
    return errs


def split_long(d: dict, ms: dict[str, int], pace: str = "fast") -> None:
    """Split a new picture's shot that runs past the pace limit at line boundaries, instead of failing the scene.

    The extra parts are new pictures of the same moment from a different distance; later same_as numbers follow.
    """
    shots = d.get("shots") if isinstance(d, dict) else None
    if not isinstance(shots, list):
        return
    limit, out, where = PACES[pace]["limit_ms"], [], {}
    for k, s in enumerate(shots):
        where[k] = len(out)
        lines = s.get("lines") if isinstance(s, dict) else None
        if not isinstance(lines, list) or len(lines) < 2 or s.get("same_as") is not None or \
                sum(ms.get(i, 0) for i in lines) <= limit:  # fmt: skip
            out.append(s)
            continue
        parts, cur, t = [], [], 0
        for i in lines:
            if cur and t + ms.get(i, 0) > limit:
                parts.append(cur)
                cur, t = [], 0
            cur.append(i)
            t += ms.get(i, 0)
        parts.append(cur)
        for n, p in enumerate(parts):
            c = {**s, "lines": p}
            if n:
                c["hero"] = False
                c["camera"] = "close" if s.get("camera") != "close" else "medium"
            out.append(c)
    for s in out:
        if isinstance(s, dict) and isinstance(s.get("same_as"), int) and s["same_as"] in where:
            s["same_as"] = where[s["same_as"]]
    d["shots"] = out


def timing(shots: list[dict], starts: dict[str, int], total_ms: int) -> list[tuple[int, int]]:
    """Each shot's (start, end) in the scene: from its first line's start (the first shot from 0) to the next shot."""
    a = [0 if k == 0 else starts[s["lines"][0]] for k, s in enumerate(shots)]
    return [(a[k], a[k + 1] if k + 1 < len(a) else total_ms) for k in range(len(a))]


def new_pictures(total_ms: int, every_s: float) -> int:
    """How many paintings a talking scene may have (its other shots cut back to them)."""
    return max(2, round(total_ms / 1000 / every_s))


def fit_new(shots: list[dict], cap: int) -> int:
    """Hold a scene to its number of new pictures in code when the storyboard paints too many (#193): keep the first
    shot, the animated ones, each shot that brings someone new on screen, then shots spread evenly; every other shot
    cuts back to the earlier new picture with the most of its people (never the same picture twice in a row).
    Returns how many shots were turned into cut-backs."""
    fresh = [k for k, s in enumerate(shots) if s.get("same_as") is None]
    if len(fresh) <= cap + 1:
        return 0
    keep, seen = {fresh[0]}, set(shots[fresh[0]].get("characters") or [])
    keep |= {k for k in fresh if shots[k].get("hero")}
    for k in fresh:
        cs = set(shots[k].get("characters") or [])
        if len(keep) < cap and cs - seen:
            keep.add(k)
        seen |= cs
    rest = [k for k in fresh if k not in keep]
    need = cap - len(keep)
    if need > 0 and rest:
        step = len(rest) / need
        keep |= {rest[min(len(rest) - 1, int((j + 0.5) * step))] for j in range(need)}
    changed = 0
    for k, s in enumerate(shots):
        if k in keep:
            continue
        a = s.get("same_as")
        if a is not None and a in keep and a != k - 1 and shots[k - 1].get("same_as") != a:
            continue  # the storyboard's own cut-back is fine
        cands = [a for a in sorted(keep) if a < k and a != k - 1 and shots[k - 1].get("same_as") != a]
        if not cands:
            if s.get("picture"):
                keep.add(k)
                s["same_as"] = None
            continue
        mine = set(s.get("characters") or [])
        s["same_as"] = max(cands, key=lambda a: (len(mine & set(shots[a].get("characters") or [])), a))
        s["hero"] = False
        changed += 1
    return changed


def cut_back(shots: list[dict]) -> None:
    """A shot that reuses an earlier picture takes over what it shows (never its animated clip)."""
    for s in shots:
        if s.get("same_as") is not None:
            src = shots[s["same_as"]]
            s.update({k: src.get(k) for k in ("characters", "camera", "picture", "flashback", "today")})
            s["hero"] = False


def with_looks(slugs: list[str], chars) -> list[str]:
    """The scene's characters plus the other looks of the same people (vikram ↔ vikram_ceo): the storyboard draws
    the look the story says, whichever slug speaks."""
    base = {s.split("_")[0] for s in slugs}
    return list(dict.fromkeys(slugs + [c for c in chars if c.split("_")[0] in base]))


def outfit_of(slug: str, scene: int, outfits: list[dict]) -> dict | None:
    """The special clothes (wedding, uniform, ...) this person wears in this scene, or None for their usual look."""
    return next((o for o in outfits if o["char"] == slug.split("_")[0] and scene in o["scenes"]), None)


def look_in(char, slug: str, scene: int, outfits: list[dict]) -> str:
    """The character in words, with the usual clothes replaced by the scene's outfit when there is one."""
    base, o = SP.appearance(char), outfit_of(slug, scene, outfits)
    if not o:
        return base
    worn = f"wearing {o['look']}"
    new, n = re.subn(r"wearing .*?(?=\. Personality|$)", lambda _: worn, base, count=1, flags=re.S)
    return new if n else f"{base}; in this scene {worn}, not the usual clothes"


def one_look(slugs: list[str], scene: int, outfits: list[dict]) -> list[str]:
    """In an outfit scene a person has ONE look: drop their other slugs (vikram_ceo's suit at his own wedding)."""
    out, seen = [], set()
    for s in slugs:
        if outfit_of(s, scene, outfits):
            s = s.split("_")[0]
            if s in seen:
                continue
            seen.add(s)
        out.append(s)
    return out


def check_outfits(d: dict, chars: set[str], n: int) -> list[str]:
    rows = d.get("outfits") if isinstance(d, dict) else None
    if not isinstance(rows, list):
        return ['return {"outfits": [...]} (an empty list when everyone keeps their usual clothes)']
    errs, seen = [], set()
    for k, o in enumerate(rows):
        if not isinstance(o, dict) or o.get("char") not in chars or not str(o.get("look", "")).strip():
            errs.append(f"outfits/{k}: needs a char from the list and a look")
            continue
        sc = o.get("scenes")
        if not isinstance(sc, list) or not sc or any(not isinstance(x, int) or not 0 <= x < n for x in sc):
            errs.append(f"outfits/{k}: scenes must be scene numbers 0-{n - 1}")
            continue
        for x in sc:
            if (o["char"], x) in seen:
                errs.append(f"outfits/{k}: {o['char']} already has an outfit in scene {x}")
            seen.add((o["char"], x))
    return errs


def _outfit_id(char: str, look: str, art_key: str) -> str:
    import hashlib

    return hashlib.sha256(f"{char}|{' '.join(look.lower().split())}|{art_key}".encode()).hexdigest()[:24]


def _outfit_library(channel: str) -> dict:
    from app.storystudio import pipeline as P

    key = f"storystudio/{channel}/outfit_library.json"
    st = P.get_storage()
    return json.loads(st.open(key).read()) if st.exists(key) else {}


def _save_outfit_library(channel: str, lib: dict) -> None:
    import io

    from app.storystudio import pipeline as P

    P.get_storage().put_stream(
        f"storystudio/{channel}/outfit_library.json", io.BytesIO(json.dumps(lib).encode())
    )


# ------------------------------------------------------------------ acts, clips, wording (#191)

TURN_AT = 0.55  # where a mystery turns (its lint puts the turn at 45-65%)


def act_groups(at: list[int], total: int) -> list[list[int]]:
    """The scenes in 3-4 acts by running time (hook and setup, rising, turn, climax and ending): one storyboard call
    each instead of one per scene."""
    n = len(at)
    k = 4 if n >= 8 else 3 if n >= 3 else 1
    groups: list[list[int]] = [[] for _ in range(k)]
    for i, t in enumerate(at):
        groups[min(k - 1, int(k * t / total) if total else 0)].append(i)
    return [g for g in groups if g]


def clip_plan(at: list[int], total: int, n: int) -> dict[int, int]:
    """How many animated clips each scene may have: the hook, the turn and the climax first (#191)."""
    if n <= 0 or not at:
        return {}
    if n == 1:
        marks = [0.85]
    elif n == 2:
        marks = [0.0, 0.85]
    elif n == 3:
        marks = [0.0, TURN_AT, 0.85]
    else:
        marks = [0.0, TURN_AT] + [0.75 + 0.2 * j / (n - 3) for j in range(n - 2)]
    out: dict[int, int] = {}
    for m in marks:
        i = max(j for j, t in enumerate(at) if t <= m * total) if total else 0
        out[i] = out.get(i, 0) + 1
    return out


SAFE_WORDS = [  # wording the picture filter tends to refuse → wording it paints (checked before any picture is paid for)
    (r"\bas (?:s?he|they) (?:was|were) then\b", "in those younger years"),
    (r"\b(?:dead body|corpse)\b", "a still figure under a white sheet"),
    (r"\bblood(?:y|stained)?\b", "a dark red mark"),
    (r"\bwound(?:ed|s)?\b", "bandaged"),
    (r"\bslap(?:s|ped|ping)?\b", "raises a hand in anger at"),
    (r"\b(?:shirtless|bare-chested|naked)\b", "in a plain cotton vest"),
    (r"\bbath(?:e|es|ing)?\b", "washing up"),
    (r"\bdrunk(?:en)?\b", "worn-out"),
    (r"\b(?:cigarette|beedi|smoking)\b", "a cup of tea"),
    (r"\bkiss(?:es|ed|ing)?\b", "embrace"),
    (r"\bsuicid(?:e|al)\b", "deep sorrow"),
    (r"\b(?:ghost(?:ly)?|spirit|demon|possessed)\b", "a pale shadow"),
]


def clips_wanted(st, cfg: dict) -> int:
    """The episode's own number of animated clips, else the channel's default (3)."""
    n = (st.meta or {}).get("clips_per_episode")
    return int(n) if isinstance(n, int) and 0 <= n <= 6 else int(cfg["story.clips_per_episode"])


SUBTLE_S = 5  # a small-movement clip is always the short, cheap kind (#193)


def subtle_wanted(st, cfg: dict) -> int:
    """The episode's own number of small-movement clips, else the channel's default (4)."""
    n = (st.meta or {}).get("subtle_clips")
    return int(n) if isinstance(n, int) and 0 <= n <= 10 else int(cfg["story.subtle_clips"])


def pick_subtle(cache: dict, n: int, at: list[int], total: int) -> None:
    """Mark n shots for a small-movement clip (#193), spread evenly through the middle of the story, away from the
    scenes that already have a big animated moment. In each chosen scene the pick is a new picture (not a repeat or a
    flashback), lamp- or fire-lit first, then wide or medium framing, then the one covering the most lines. Shots that
    already have their clip keep it."""
    for sc in cache.values():
        for sh in sc.get("shots", []):
            if sh.get("subtle") and not sh.get("clip"):
                sh["subtle"] = False
    have = sum(1 for sc in cache.values() for sh in sc.get("shots", []) if sh.get("subtle"))
    n -= have
    if n <= 0 or not at or not total:
        return
    heroes = {int(i) for i, sc in cache.items() if any(sh.get("hero") for sh in sc.get("shots", []))}

    def ok(sh: dict) -> bool:
        return (not sh.get("hero") and not sh.get("subtle") and sh.get("same_as") is None
                and not sh.get("flashback") and not sh.get("today") and sh.get("picture"))  # fmt: skip

    def best(i: int) -> tuple[int, int] | None:
        shots = (cache.get(str(i)) or {}).get("shots", [])
        c = [(j, sh) for j, sh in enumerate(shots) if ok(sh)]
        if not c:
            return None
        j, _ = max(
            c,
            key=lambda x: (lit(x[1]), x[1].get("camera") in ("wide", "medium"), len(x[1].get("lines") or [])),
        )
        return i, j

    used: set[int] = set()
    for m in range(n):
        mark = 0.12 + 0.68 * (m + 0.5) / n
        order = sorted(range(len(at)), key=lambda i: abs(at[i] / total - mark))
        for i in order:
            if i in heroes or i in used:
                continue
            pick = best(i)
            if pick:
                cache[str(pick[0])]["shots"][pick[1]]["subtle"] = True
                used.add(i)
                break


def unpainted_new(cache: dict) -> int:
    """New pictures still to paint. A shot that reuses an earlier picture (same_as) costs nothing, so it doesn't
    count: counting it kept every clip from being made on मंदिर का दीया (75 of 160 shots reuse a picture)."""
    return sum(
        1
        for sc in cache.values()
        for x in sc.get("shots", [])
        if not x.get("key") and x.get("same_as") is None
    )


def fill_heroes(cache: dict, clips: dict[int, int]) -> int:
    """Each scene that is owed an animated clip (hook, turn, climax) gets one even when the storyboard marked none
    (#193): the new picture there that is lamp- or fire-lit first, then wide or medium, then the longest."""
    added = 0
    for i, want in clips.items():
        shots = (cache.get(str(i)) or {}).get("shots", [])
        have = sum(1 for sh in shots if sh.get("hero"))
        c = [sh for sh in shots if not sh.get("hero") and not sh.get("subtle") and sh.get("same_as") is None
             and not sh.get("flashback") and sh.get("picture")]  # fmt: skip
        c.sort(
            key=lambda sh: (lit(sh), sh.get("camera") in ("wide", "medium"), len(sh.get("lines") or [])),
            reverse=True,
        )
        for sh in c[: max(0, want - have)]:
            sh["hero"] = True
            added += 1
    return added


def subtle_prompt(shot: dict) -> str:
    hint = "The lamp flame flickers softly and its light breathes on the walls. " if lit(shot) else ""
    return (f"Very subtle, slow natural movement only. {hint}People stay in place: a slow blink, a breath, hair or cloth "
            "stirring a little. Camera locked, no zoom. Keep this exact 2D painted cartoon style, faces and place. "
            "No new people, no new objects.")  # fmt: skip


def limit_clips(cache: dict, n: int, at: list[int], total: int) -> None:
    """Keep at most n hero shots (fewer asked for after planning): the climax first, then the hook, then the turn."""
    heroes = [
        (int(k), j) for k, sc in cache.items() for j, sh in enumerate(sc.get("shots", [])) if sh.get("hero")
    ]
    if len(heroes) <= n:
        return

    def rank(h):
        t = at[h[0]] / total if total and h[0] < len(at) else 0
        return 0 if t >= 0.72 else 1 if t < 0.15 else 2

    for i, j in sorted(heroes, key=rank)[n:]:
        cache[str(i)]["shots"][j]["hero"] = False


def safe_wording(prompt: str) -> tuple[str, list[str]]:
    """The prompt with likely-refused wording rewritten, and what changed."""
    import re

    changes = []
    for pat, new in SAFE_WORDS:
        found = re.findall(pat, prompt, flags=re.I)
        if found:
            changes += [f"{w} → {new}" for w in dict.fromkeys(found)]
            prompt = re.sub(pat, new, prompt, flags=re.I)
    return prompt, changes


def paint_outfits(db, st, chars) -> list[dict]:
    """Paint the missing outfit references (the character's own art, in the new clothes); returns the outfits."""
    from app.storystudio import pipeline as P

    outfits = [dict(o) for o in (st.meta or {}).get("outfits") or []]
    library = _outfit_library(st.channel)
    for o in outfits:
        if o.get("key"):
            continue
        c = chars[o["char"]]
        lib_key = _outfit_id(o["char"], o["look"], SP.art_of(c)["sprites"]["stand"]["raw"])
        if library.get(lib_key) and P.get_storage().exists(library[lib_key]):
            o["key"] = library[lib_key]  # the same person in the same clothes in an earlier episode (#191)
            _save(st, outfits=[dict(x) for x in outfits])
            continue
        if (st.cost_usd or 0) + X.PICTURE_USD > P.spend_limit(st):
            raise P.Paused(f"the story budget (${st.budget_usd:.2f}) is used up — raise it to continue")
        img, cost = SPV.call_picture(
            P.story_route(st, "thumbnails"),
            f"{STYLE} Character reference: ONE person, full body, standing, facing the viewer, on a plain flat light "
            f"grey background. The same person as the reference picture — keep exactly that face, hair, skin, age and "
            f"build — but now wearing {o['look']}. Nothing else in the picture. {NO_TEXT}",
            [P._path(SP.art_of(c)["sprites"]["stand"]["raw"])],
        )
        P._record(st, "art", cost or X.PICTURE_USD)
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "o.png"
            f.write_bytes(img)
            o["key"] = P._put(P._key(st, "outfits", f"{o['char']}-{X.new_id()}.png"), f)
        library[lib_key] = o["key"]
        _save_outfit_library(st.channel, library)
        _save(st, outfits=[dict(x) for x in outfits])
        db.commit()
    return outfits


def plan_outfits(db, st, chars, scenes: list[dict]) -> list[dict]:
    """Once per story, before any picture: who wears special clothes in which scenes (a bride, a groom, a uniform).
    Without it every shot copies the everyday clothes of the cast art (decision #184)."""
    from app.storystudio import pipeline as P

    meta = st.meta or {}
    if "outfits" not in meta and not meta.get("illustrated"):
        base = {c for c in chars if "_" not in c and SP.art_of(chars[c]).get("sprites", {}).get("stand")}
        used = {ln["speaker"].split("_")[0] for sc in scenes for ln in sc["lines"]}
        used |= {c.split("_")[0] for sc in scenes for c in sc["cast"]}
        who = sorted(base & used)
        cast = "\n".join(f"- {c}: {SP.appearance(chars[c])}" for c in who)
        text = "\n".join(
            f"Scene {i}: " + " ".join(f"[{ln['speaker']}] {ln['text']}" for ln in sc["lines"])
            for i, sc in enumerate(scenes)
        )
        d = P._llm(db, st, "scene_plan", PR.story_outfits(st.title, cast, text), max_tokens=4000, temperature=0.3,
                   validate=lambda d: check_outfits(d, set(who), len(scenes)))  # fmt: skip
        objects = [{"name": str(o.get("name", ""))[:60], "look": str(o.get("look", ""))[:300]}
                   for o in (d.get("objects") or []) if isinstance(o, dict) and o.get("name") and o.get("look")][:6]  # fmt: skip
        _save(
            st,
            outfits=[{"char": o["char"], "scenes": o["scenes"], "look": o["look"]} for o in d["outfits"]],
            objects=objects,
        )
        db.commit()
    return paint_outfits(db, st, chars)


def shot_people(s: dict, scene: int, chars, outfits: list[dict]) -> tuple[list[Path], dict, dict]:
    """Reference pictures, names and looks of a shot's characters, in the order of s["characters"]. A flashback keeps
    the usual art: its own words say what they wore then."""
    from app.storystudio import pipeline as P

    worn = [] if s.get("flashback") else outfits
    s["characters"] = [c for c in one_look(s["characters"], scene, worn) if c in chars]
    refs = []
    for c in s["characters"]:
        o = outfit_of(c, scene, worn)
        stand = SP.art_of(chars[c]).get("sprites", {}).get("stand")
        if o and o.get("key"):
            refs.append(P._path(o["key"]))
        elif stand:
            refs.append(P._path(stand["raw"]))
    return (refs, {c: chars[c].name for c in s["characters"]},
            {c: look_in(chars[c], c, scene, worn) for c in s["characters"]})  # fmt: skip


GENTLE = " A calm, warm, family-friendly everyday scene; everyone fully dressed, safe and comfortable."


def _filtered(e: Exception) -> bool:
    return isinstance(e, LLMError) and "filtered" in str(e)


FILL = " Fill the WHOLE frame edge to edge with the scene: no border, frame, mat or blank margin around it."


def boxed(img: bytes) -> bool:
    """True when the picture sits inside a flat border (top AND bottom, or left AND right edges are one flat colour)."""
    im = Image.open(io.BytesIO(img)).convert("L").resize((160, 90))
    px = im.load()

    def flat(cells: list[int]) -> bool:
        m = sum(cells) / len(cells)
        return (sum((v - m) ** 2 for v in cells) / len(cells)) ** 0.5 < 6

    def rows(ys: range) -> list[int]:
        return [px[x, y] for x in range(160) for y in ys]

    def cols(xs: range) -> list[int]:
        return [px[x, y] for x in xs for y in range(90)]

    return (flat(rows(range(3))) and flat(rows(range(87, 90)))) or (
        flat(cols(range(3))) and flat(cols(range(157, 160)))
    )


def to_frame(img: bytes) -> bytes:
    """Centre-crop to 16:9 and scale to the video size."""
    im = Image.open(io.BytesIO(img)).convert("RGB")
    w, h = im.size
    if w / h > W / H:
        nw = int(h * W / H)
        im = im.crop(((w - nw) // 2, 0, (w - nw) // 2 + nw, h))
    else:
        nh = int(w * H / W)
        im = im.crop((0, (h - nh) // 2, w, (h - nh) // 2 + nh))
    buf = io.BytesIO()
    im.resize((W, H), Image.LANCZOS).save(buf, "JPEG", quality=93)
    return buf.getvalue()


def picture_prompt(
    shot: dict, names: dict[str, str], looks: dict[str, str], place: str, has_set: bool, guard: str = ""
) -> str:
    past = bool(shot.get("flashback"))
    keep = "keep that face, hair and skin; age and clothes as described" if past else (
        "keep exactly that face, hair, skin, build and clothes")  # fmt: skip
    who = "; ".join(
        f"{names[c]} = reference {k + 1} ({keep}"
        + (f": {looks[c]}" if looks.get(c) and not past else "")
        + ")"
        for k, c in enumerate(shot["characters"])
    )
    n = len(shot["characters"])
    setref = (
        f" The place is the last reference picture ({place}): keep its look and colours." if has_set else ""
    )
    people = (f" The named people: {who}. Each appears once." if n else " No named character in this picture.")  # fmt: skip
    era = PAST + " " if past else (TODAY + " " if shot.get("today") else "")
    return (f"{STYLE} {shot['camera'].capitalize()} shot. {era}{shot['picture']}{people}"
            f"{setref} Only the reference "
            f"pictures' people are named characters; anyone else is an unnamed background person. Everyone dressed "
            f"modestly, bodies normal. {NO_TEXT}" + (f" {guard}" if guard else ""))  # fmt: skip


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *args], check=True)  # noqa: S603, S607


def _dur(p: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],  # noqa: S603, S607
                         capture_output=True, text=True, check=True).stdout  # fmt: skip
    return float(out.strip())


LIGHT_WORDS = ("lamp", "diya", "diyas", "lantern", "candle", "fire", "flame", "bonfire", "hearth", "chulha", "torch",
               "दीया", "दीये", "लालटेन", "आग", "लौ", "अलाव")  # fmt: skip


def move_for(shot: dict | None, k: int, secs: float) -> tuple[str, str, str]:
    """The camera move for a still (zoom, x, y expressions for zoompan), free and eased (#192): close shots push in or
    ease back on the face, wide shots pan across the place, medium shots push in while drifting to one side. The move
    grows with the shot's length so short shots stay calm and long holds keep moving."""
    cam = (shot or {}).get("camera", "")
    e = f"(1-cos(PI*on/{max(1, round(secs * FPS))}))/2"  # ease in and out over the shot
    amp = min(0.12, max(0.04, 0.03 + 0.012 * secs))
    mid_x, mid_y = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    if cam == "wide":
        frac = min(1.0, max(0.35, 0.25 + 0.07 * secs))
        lo, hi = (0.5 - frac / 2, 0.5 + frac / 2) if k % 2 == 0 else (0.5 + frac / 2, 0.5 - frac / 2)
        return "1.10", f"(iw-iw/zoom)*({lo:.3f}+({hi - lo:.3f})*{e})", mid_y
    if cam == "close":
        z = f"1+{amp:.3f}*{e}" if k % 2 == 0 else f"1+{amp:.3f}*(1-{e})"
        return z, mid_x, "(ih-ih/zoom)*0.42"  # a touch above centre: faces sit high in the frame
    side = 0.35 if k % 2 == 0 else 0.65
    return f"1+{amp:.3f}*{e}", f"(iw-iw/zoom)*(0.5+({side - 0.5:.2f})*{e})", mid_y


def lit(shot: dict | None) -> bool:
    text = str((shot or {}).get("picture", "")).lower()
    return any(w in text for w in LIGHT_WORDS)


def still_track(pic: Path, ms: int, k: int, out: Path, past: bool = False, shot: dict | None = None) -> None:
    """A slow, eased camera move on the picture, chosen by the shot's framing (move_for). The picture is scaled up 2x
    first so slow moves glide instead of stepping a pixel at a time; lamp- or fire-lit shots get a soft flicker."""
    frames = max(1, round(ms / 1000 * FPS))
    z, x, y = move_for(shot, k, ms / 1000)
    flicker = ",eq=brightness='0.016*sin(2*PI*t*1.1)+0.009*sin(2*PI*t*3.3)':eval=frame" if lit(shot) else ""
    _ffmpeg("-loop", "1", "-i", str(pic), "-vf",
            f"scale={W * 2}:{H * 2}:flags=lanczos,zoompan=z='{z}':d={frames}:x='{x}':y='{y}'"
            f":s={W}x{H}:fps={FPS}{flicker}" + (f",{TINT}" if past else ""), "-frames:v", str(frames), *ENC, str(out))  # fmt: skip


def merge_holds(segs: list[dict]) -> list[dict]:
    """Back-to-back stills of the same picture become one longer move, so a held picture doesn't jump back to its
    first frame at every new line."""
    out: list[dict] = []
    for g in segs:
        p = out[-1] if out else None
        if p and not p["clip"] and not g["clip"] and p["pic"] == g["pic"] and p["past"] == g["past"]:
            p["ms"] += g["ms"]
            continue
        out.append(dict(g))
    return out


def clip_track(clip: Path, ms: int, out: Path, past: bool = False) -> None:
    """The hero clip for the shot's length: if the shot is longer, its last frame holds with a slow push in."""
    d = ms / 1000
    pad = max(0.0, d - _dur(clip))
    _ffmpeg("-i", str(clip), "-vf", f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,crop={W}:{H},"
            f"fps={FPS},tpad=stop_mode=clone:stop_duration={pad:.3f}" + (f",{TINT}" if past else ""),
            "-t", f"{d:.3f}", *ENC, str(out))  # fmt: skip


def render(db, st) -> str:
    """Storyboard, paint and animate every scene, then join them with the existing dissolves; returns the video key.
    Spends only within the story's budget; stops (keeping what's made) when it runs out."""
    from app.storystudio import lint, plot, strategy
    from app.storystudio import pipeline as P
    from app.storystudio.models import StoryScene

    rows = db.scalars(select(StoryScene).where(StoryScene.story_id == st.id).order_by(StoryScene.index)).all()
    lines = {ln.key: ln for ls in P._lines_by_scene(db, st).values() for ln in ls}
    chars = {c.slug: c for c in P.cast_of(db, st.channel)}
    locs = {loc.slug: loc for loc in P.locations_of(db, st.channel)}
    cache = dict((st.meta or {}).get("illustrated") or {})
    out_keys = []
    at = P.scene_starts(st, [r.scene_json for r in rows]) if rows else []
    total = (at[-1] + rows[-1].scene_json["duration_ms"]) if rows else 0
    pacing = (st.meta or {}).get("pacing")
    reuse = None  # talk-driven stories cut back to earlier paintings instead of painting every shot
    fmt, cfg = P.fmt_of(st), lint.settings(st.channel)
    if fmt in plot.FORMATS:  # a longer episode spaces its new pictures out, to stay in the budget (#189)
        reuse = cfg["story.new_picture_every_s"] * max(
            1.0, total / 1000 / cfg["story.picture_pace_reference_s"]
        )
    outfits = plan_outfits(db, st, chars, [
        {"cast": [c["char"] for c in r.scene_json.get("cast", [])],
         "lines": [{"speaker": lines[e["line"]].speaker, "text": lines[e["line"]].text}
                   for e in r.scene_json["timeline"] if e.get("line") in lines]} for r in rows])  # fmt: skip
    clips = clip_plan(at, total, clips_wanted(st, cfg))
    objects = "\n".join(f"- {o['name']}: {o['look']}" for o in (st.meta or {}).get("objects") or [])

    def info(row) -> dict:
        """What a scene's storyboard needs: its lines, place, cast and limits."""
        sc, i = row.scene_json, row.index
        evs = [e for e in sc["timeline"] if e.get("line") in lines]
        ids = [e["line"] for e in evs]
        ms = {k: lines[k].duration_ms for k in ids}
        loc = locs.get((sc.get("location") or {}).get("asset", ""))
        place = backdrops.describe(loc) if loc else str((sc.get("location") or {}).get("asset", ""))
        in_scene = list(dict.fromkeys([c["char"] for c in sc.get("cast", [])] +
                                      [lines[k].speaker for k in ids if lines[k].speaker in chars]))  # fmt: skip
        in_scene = one_look(with_looks(in_scene, chars), i, outfits)
        worn = "".join(f"Outfit in this scene: {c} wears {outfit_of(c, i, outfits)['look']}\n"
                       for c in in_scene if outfit_of(c, i, outfits))  # fmt: skip
        return {"index": i, "ids": ids, "ms": ms, "starts": {e["line"]: e["t"] for e in evs}, "loc": loc,
                "place": place, "slugs": [c for c in in_scene if c in chars], "outfits": worn,
                "pace": PACES[pace_of(at[i] if i < len(at) else 0, total, pacing)],
                "pace_name": pace_of(at[i] if i < len(at) else 0, total, pacing), "clips": clips.get(i, 0),
                "new": new_pictures(sc["duration_ms"], reuse) if reuse else None,
                "lines": "\n".join(f"{k} [{lines[k].speaker}, {ms[k] / 1000:.1f}s] {lines[k].text}" for k in ids)}  # fmt: skip

    infos = {row.index: info(row) for row in rows}
    everyone = sorted({c for x in infos.values() for c in x["slugs"]})
    prefix = PR.scene_plan_prefix(st.title, "\n".join(f"- {c}: {chars[c].name} — {SP.appearance(chars[c])}"
                                                       for c in everyone), objects)  # fmt: skip

    def check_act(d, todo):
        rows_ = {x.get("scene"): x for x in (d.get("scenes") or []) if isinstance(x, dict)}
        errs = []
        for i in todo:
            x, sc = infos[i], rows_.get(i)
            if not sc:
                errs.append(f"scene {i}: missing — give its shots")
                continue
            split_long(sc, x["ms"], x["pace_name"])
            if (
                x["new"] is not None
                and isinstance(sc.get("shots"), list)
                and all(isinstance(h, dict) for h in sc["shots"])
            ):
                n = fit_new(
                    sc["shots"], x["new"]
                )  # too many new pictures: cut back in code, not another call (#193)
                if n:
                    log.info("story %s scene %s: %d shots cut back to earlier pictures", st.id, i, n)
            errs += [f"scene {i}: {e}" for e in check_shots(sc, x["ids"], set(x["slugs"]), x["ms"], x["pace_name"],
                                                            x["new"]) + strategy.picture_errors(fmt, sc.get("shots") or [], cfg)]  # fmt: skip
        return errs

    for group in act_groups(at, total):  # plan what isn't planned yet, one act per call
        todo = [i for i in group if (cache.get(str(i)) or {}).get("ids") != infos[i]["ids"]]
        if not todo:
            continue
        d = P._llm(db, st, "scene_plan", PR.act_shots([infos[i] for i in todo]), max_tokens=16000,
                   temperature=0.5, prefix=prefix, validate=lambda d, t=todo: check_act(d, t))  # fmt: skip
        got = {x["scene"]: x["shots"] for x in d["scenes"] if isinstance(x, dict) and x.get("scene") in todo}
        for i in todo:
            shots = got[i]
            if reuse:
                cut_back(shots)
            room = infos[i]["clips"]
            for sh in shots:
                sh["hero"] = bool(sh.get("hero")) and room > 0 and sh.get("same_as") is None
                room -= 1 if sh["hero"] else 0
            cache[str(i)] = {"ids": infos[i]["ids"], "shots": shots}
        _save(st, illustrated=dict(cache))
        db.commit()

    def board(row):
        """The scene's (planned) storyboard and what its pictures need."""
        x, i = infos[row.index], row.index
        light = backdrops.lighting((st.screenplay["scenes"][i] or {}).get("time", "noon"))
        set_key = backdrops.key_of(x["loc"], light) if x["loc"] else None
        return row.scene_json, i, x["starts"], x["place"], cache[str(i)]["shots"], set_key

    painted_any = any(sh.get("key") for sc in cache.values() for sh in sc.get("shots", []))
    if not painted_any:
        fill_heroes(cache, clip_plan(at, total, clips_wanted(st, cfg)))
    limit_clips(cache, clips_wanted(st, cfg), at, total)
    pick_subtle(cache, subtle_wanted(st, cfg), at, total)
    if (
        not (st.meta or {}).get("shotlist_approved") and not painted_any
    ):  # you approve the shot list first (#191)
        _save(st, illustrated=dict(cache), shotlist_pending=True)
        db.commit()
        return None
    _save(st, shotlist_pending=False)
    limit_clips(cache, clips_wanted(st, cfg), at, total)
    max_paints = 1 + int(cfg["story.max_repaints"])

    def request(s: dict, i: int, place: str, set_key) -> tuple[list[Path], str, bool]:
        """A shot's reference pictures and prompt."""
        if s.get("today"):  # the narrator's present-day aside: modern strangers, not the story's set
            s["characters"] = []
        refs, names, looks = shot_people(s, i, chars, outfits)
        own_set = bool(set_key and not s.get("today"))
        if own_set:
            refs.append(P._path(set_key))
        prompt, changes = safe_wording(
            picture_prompt(s, names, looks, place, own_set, strategy.picture_guard(fmt))
        )
        if changes:
            s["safe_changes"] = changes
        return refs, prompt, own_set

    pic = P.story_route(st, "pictures")
    batch_mode = cfg["story.images.keyframe_mode"] == "batch"
    if batch_mode and P.batch_on(
        st, "pictures", pic
    ):  # every new picture in one half-price batch, then the rest
        todo = {}
        for row in rows:
            sc, i, starts, place, shots, set_key = board(row)
            for k, s in enumerate(shots):
                if not s.get("key") and s.get("same_as") is None and s.get("paints", 0) < max_paints:
                    refs, prompt, _ = request(s, i, place, set_key)
                    todo[f"{i}:{k}"] = (prompt, refs)
                    s["paints"] = s.get("paints", 0) + 1
        room = int(
            (P.spend_limit(st) - (st.cost_usd or 0)) // max(SPV.picture_usd(pic["model"], batch=True), 0.001)
        )
        todo = dict(list(todo.items())[: max(0, room)])
        if todo:
            try:
                job = SPV.submit_picture_batch(pic, todo, f"story-{st.id}-pictures")
            except LLMError as e:  # the account can't batch (no billing, quota): paint them now instead
                log.warning("story %s: picture batch refused (%s); painting now", st.id, str(e)[:200])
                SPV.mark_down("gemini")
                job = None
            if job:
                _save(st, illustrated=dict(cache))
                db.commit()
                raise SPV.Batched({**job, "route": "pictures"})
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        for row in rows:
            sc, i, starts, place, shots, set_key = board(row)
            span = timing(shots, starts, sc["duration_ms"])
            tracks, segs = [], []
            for k, (s, (a, b)) in enumerate(zip(shots, span, strict=True)):
                if not s.get("key") and s.get("same_as") is not None:
                    s["key"] = shots[s["same_as"]]["key"]
                    _save(st, illustrated=dict(cache))
                if (
                    not s.get("key") and s.get("paints", 0) >= max_paints
                ):  # the repaint cap (#191): keep going
                    prev = next((x["key"] for x in reversed(shots[:k]) if x.get("key")), None) or next(
                        (x["key"] for sc_ in cache.values() for x in sc_.get("shots", []) if x.get("key")),
                        None,
                    )
                    if prev:
                        log.warning(
                            "story %s scene %s shot %s: repaint cap reached, holding a picture", st.id, i, k
                        )
                        s["key"], s["reused"] = prev, True
                if not s.get("key"):
                    if (st.cost_usd or 0) + X.PICTURE_USD > P.spend_limit(st):
                        raise P.Paused(
                            f"the story budget (${st.budget_usd:.2f}) is used up — raise it to continue"
                        )
                    refs, prompt, own_set = request(s, i, place, set_key)
                    names = {c: chars[c].name for c in s["characters"]}
                    looks = {
                        c: look_in(chars[c], c, i, [] if s.get("flashback") else outfits)
                        for c in s["characters"]
                    }
                    img = None
                    s["paints"] = s.get("paints", 0) + 1
                    try:
                        img, cost = SPV.call_picture(pic, prompt, refs)
                    except LLMError as e:
                        # the image filter sometimes refuses a harmless picture (seen on "draw her as she was
                        # then" flashbacks): one gentler try without the flashback rule, then the shot before
                        if not _filtered(e):
                            raise
                        log.warning(
                            "story %s scene %s shot %s: picture refused, retrying gently", st.id, i, k
                        )
                        try:
                            if s["paints"] >= max_paints:
                                raise
                            s["paints"] += 1
                            img, cost = SPV.call_picture(
                                pic,
                                safe_wording(picture_prompt({**s, "flashback": False}, names, looks, place,
                                                            bool(own_set), strategy.picture_guard(fmt)))[0] + GENTLE,
                                refs,
                            )  # fmt: skip
                        except LLMError as e2:
                            if not _filtered(e2):
                                raise
                            prev = next((x["key"] for x in reversed(shots[:k]) if x.get("key")), None)
                            if prev is None:
                                raise
                            log.warning(
                                "story %s scene %s shot %s: refused twice, holding the shot before",
                                st.id,
                                i,
                                k,
                            )
                            s["key"], s["reused"] = prev, True
                    if img is not None:
                        P._record(st, "pictures", cost or X.PICTURE_USD)
                        if (
                            boxed(img) and s["paints"] < max_paints
                        ):  # a framed picture on a blank page: told to fill
                            s["paints"] += 1
                            img, cost = SPV.call_picture(pic, prompt + FILL, refs)
                            P._record(st, "pictures", cost or X.PICTURE_USD)
                        f = work / f"s{i}-{k}.jpg"
                        f.write_bytes(to_frame(img))
                        s["key"] = P._put(
                            P._key(st, f"scene{i + 1:02d}", "shots", f"{k:02d}-{X.new_id()}.jpg"), f
                        )
                    _save(st, illustrated=dict(cache))
                    db.commit()
                if (s.get("hero") or s.get("subtle")) and not s.get("clip") and s.get("key"):
                    secs = SUBTLE_S if not s.get("hero") or b - a <= 5200 else 10
                    cost = X.video_usd("calm", secs)
                    unpainted = unpainted_new(cache)
                    if (st.cost_usd or 0) + cost + unpainted * X.PICTURE_USD <= P.spend_limit(
                        st
                    ):  # pictures first
                        try:
                            ask = subtle_prompt(s) if not s.get("hero") else (
                                f"{s.get('motion') or 'Subtle natural movement.'} Keep this exact 2D painted cartoon "
                                "style, faces and place. Slow gentle camera. No new people.")  # fmt: skip
                            data = X.video_wait(
                                X.video_submit("calm", P._path(s["key"]).read_bytes(), ask, secs)
                            )
                            f = work / f"s{i}-{k}.mp4"
                            f.write_bytes(data)
                            P._record(st, "clips", cost)
                            s["clip"] = P._put(
                                P._key(st, f"scene{i + 1:02d}", "shots", f"{k:02d}-{X.new_id()}.mp4"), f
                            )
                            _save(st, illustrated=dict(cache))
                            db.commit()
                        except Exception as e:  # noqa: BLE001 — the picture with a camera move stays
                            log.warning("hero clip scene %s shot %s failed: %s", i, k, e)
                segs.append({"clip": s.get("clip"), "pic": s["key"], "ms": b - a, "k": k, "shot": s,
                             "past": bool(s.get("flashback"))})  # fmt: skip
            for n, g in enumerate(merge_holds(segs)):
                t = work / f"t{i}-{n}.mp4"
                if g["clip"]:
                    clip_track(P._path(g["clip"]), g["ms"], t, g["past"])
                else:
                    still_track(P._path(g["pic"]), g["ms"], g["k"], t, g["past"], g["shot"])
                tracks.append(t)
            lst = work / f"scene{i}.txt"
            lst.write_text("".join(f"file '{t}'\n" for t in tracks), "utf-8")
            video, out = work / f"scene{i}-v.mp4", work / f"scene{i}.mp4"
            _ffmpeg("-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(video))
            _ffmpeg("-i", str(video), "-i", str(P._path(row.audio_key)), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest", str(out))  # fmt: skip
            out_keys.append(P._put(P._key(st, f"scene{i + 1:02d}", "illustrated.mp4"), out))
        joins = P.scene_joins(st, [r.scene_json for r in rows])
        paths = [P._path(k) for k in out_keys]
        final = work / "episode.mp4"
        P.dissolve_join(paths, [P._duration_ms(p) for p in paths], joins, final)
        key = P._put(P._key(st, "final-illustrated.mp4"), final)
    _save(st, illustrated=dict(cache), illustrated_key=key)
    db.commit()
    log.info("illustrated %s: %s", st.id, json.dumps({k: len(v.get("shots", [])) for k, v in cache.items()}))
    return key


def ab_requests(db, st, n: int) -> list[dict]:
    """n planned new-picture shots spread over the episode, each as the exact request the painter would get (refs as
    file paths): for the picture A/B (#191)."""
    from app.storystudio import pipeline as P
    from app.storystudio import strategy
    from app.storystudio.models import StoryScene

    cache = (st.meta or {}).get("illustrated") or {}
    rows = {r.index: r for r in db.scalars(select(StoryScene).where(StoryScene.story_id == st.id))}
    chars = {c.slug: c for c in P.cast_of(db, st.channel)}
    locs = {loc.slug: loc for loc in P.locations_of(db, st.channel)}
    outfits = (st.meta or {}).get("outfits") or []
    fmt = P.fmt_of(st)
    cands = [(int(i), k, s) for i, sc in sorted(cache.items(), key=lambda x: int(x[0]))
             for k, s in enumerate(sc.get("shots", [])) if s.get("same_as") is None and int(i) in rows]  # fmt: skip
    if not cands:
        return []
    picks = [cands[round(j * (len(cands) - 1) / max(1, n - 1))] for j in range(min(n, len(cands)))]
    out, seen = [], set()
    for i, k, s in picks:
        if (i, k) in seen:
            continue
        seen.add((i, k))
        s = dict(s)
        sc = rows[i].scene_json
        loc = locs.get((sc.get("location") or {}).get("asset", ""))
        place = backdrops.describe(loc) if loc else str((sc.get("location") or {}).get("asset", ""))
        set_key = backdrops.key_of(loc, backdrops.lighting((st.screenplay["scenes"][i] or {}).get("time", "noon"))) \
            if loc else None  # fmt: skip
        if s.get("today"):
            s["characters"] = []
        refs, names, looks = shot_people(s, i, chars, outfits)
        own = bool(set_key and not s.get("today"))
        if own:
            refs.append(P._path(set_key))
        prompt = safe_wording(picture_prompt(s, names, looks, place, own, strategy.picture_guard(fmt)))[0]
        out.append(
            {
                "ref": f"{i}:{k}",
                "picture": s.get("picture", ""),
                "prompt": prompt,
                "refs": [str(p) for p in refs],
            }
        )
    return out


def _save(st, **parts) -> None:
    import copy

    from sqlalchemy.orm.attributes import flag_modified

    st.meta = copy.deepcopy({**(st.meta or {}), **parts})  # a fresh copy: nested changes are always written
    flag_modified(st, "meta")


def take_pictures(st, results: dict) -> None:
    """Pictures back from a batch, into their shots ("scene:shot" keys). A missing, refused or framed picture is
    left empty: the stage paints it right away (with its usual gentler and fill-the-frame retries)."""
    from app.storystudio import pipeline as P

    cache = {k: dict(v) for k, v in ((st.meta or {}).get("illustrated") or {}).items()}
    with tempfile.TemporaryDirectory() as td:
        for key, res in results.items():
            if "ok" not in res or ":" not in key:
                continue
            P._record(st, "pictures", res["cost"])
            i, k = (int(x) for x in key.split(":"))
            shots = [dict(s) for s in (cache.get(str(i)) or {}).get("shots") or []]
            if k >= len(shots) or shots[k].get("key") or boxed(res["ok"]):
                continue
            f = Path(td) / f"s{i}-{k}.jpg"
            f.write_bytes(to_frame(res["ok"]))
            shots[k]["key"] = P._put(P._key(st, f"scene{i + 1:02d}", "shots", f"{k:02d}-{X.new_id()}.jpg"), f)
            cache[str(i)] = {**cache[str(i)], "shots": shots}
    _save(st, illustrated=cache)
    errs = [r["error"] for r in results.values() if "error" in r]
    if errs:
        log.warning(
            "story %s: %d picture(s) not in the batch (%s); painting them now",
            st.id,
            len(errs),
            errs[0][:200],
        )
