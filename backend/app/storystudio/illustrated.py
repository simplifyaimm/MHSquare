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
import subprocess
import tempfile
from pathlib import Path

from PIL import Image
from sqlalchemy import select

from app.kidsniche import providers as X
from app.storystudio import backdrops
from app.storystudio import prompts as PR
from app.storystudio import sprites as SP

log = logging.getLogger(__name__)

W, H, FPS = 1920, 1080, 30
MAX_HEROES_PER_SCENE = 2
MAX_HEROES = 6  # per episode
CAMERAS = ("wide", "medium", "close")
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


def check_shots(d: dict, ids: list[str], slugs: set[str], ms: dict[str, int]) -> list[str]:
    shots = d.get("shots") if isinstance(d, dict) else None
    if not isinstance(shots, list) or not shots:
        return ['return {"shots": [...]}']
    errs, order = [], []
    for k, s in enumerate(shots):
        if not isinstance(s, dict) or not isinstance(s.get("lines"), list) or not s["lines"]:
            errs.append(f"shots/{k}: needs lines")
            continue
        order += s["lines"]
        bad = [c for c in s.get("characters") or [] if c not in slugs]
        if bad:
            errs.append(
                f"shots/{k}: unknown characters {bad} — use slugs from the list (others are background people)"
            )
        if not str(s.get("picture", "")).strip():
            errs.append(f"shots/{k}: needs a picture")
        if s.get("camera") not in CAMERAS:
            errs.append(f"shots/{k}: camera must be wide, medium or close")
        if len(s["lines"]) > 1 and sum(ms.get(i, 0) for i in s["lines"]) > 12000:
            errs.append(f"shots/{k}: too long (over 12 s) — split it")
    if order != ids:
        errs.append("every line must be in exactly one shot, in the given order: " + ", ".join(ids))
    if sum(1 for s in shots if isinstance(s, dict) and s.get("hero")) > MAX_HEROES_PER_SCENE:
        errs.append(f"at most {MAX_HEROES_PER_SCENE} hero shots")
    return errs


def timing(shots: list[dict], starts: dict[str, int], total_ms: int) -> list[tuple[int, int]]:
    """Each shot's (start, end) in the scene: from its first line's start (the first shot from 0) to the next shot."""
    a = [0 if k == 0 else starts[s["lines"][0]] for k, s in enumerate(shots)]
    return [(a[k], a[k + 1] if k + 1 < len(a) else total_ms) for k in range(len(a))]


def with_looks(slugs: list[str], chars) -> list[str]:
    """The scene's characters plus the other looks of the same people (vikram ↔ vikram_ceo): the storyboard draws
    the look the story says, whichever slug speaks."""
    base = {s.split("_")[0] for s in slugs}
    return list(dict.fromkeys(slugs + [c for c in chars if c.split("_")[0] in base]))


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
    shot: dict, names: dict[str, str], looks: dict[str, str], place: str, has_set: bool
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
            f"modestly, bodies normal. {NO_TEXT}")  # fmt: skip


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *args], check=True)  # noqa: S603, S607


def _dur(p: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],  # noqa: S603, S607
                         capture_output=True, text=True, check=True).stdout  # fmt: skip
    return float(out.strip())


def still_track(pic: Path, ms: int, k: int, out: Path, past: bool = False) -> None:
    """A slow camera move on the picture: push in, pull back or pan, by turns."""
    frames = max(1, round(ms / 1000 * FPS))
    move = k % 3
    z = ("min(1.0+0.0006*on,1.12)", "max(1.12-0.0006*on,1.0)", "1.08")[move]
    x = "iw/2-(iw/zoom/2)" if move < 2 else f"(iw-iw/zoom)*on/{frames}"
    _ffmpeg("-loop", "1", "-i", str(pic), "-vf",
            f"scale={int(W * 1.15)}:{int(H * 1.15)},zoompan=z='{z}':d={frames}:x='{x}':y='ih/2-(ih/zoom/2)'"
            f":s={W}x{H}:fps={FPS}" + (f",{TINT}" if past else ""), "-frames:v", str(frames), *ENC, str(out))  # fmt: skip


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
    from app.storystudio import pipeline as P
    from app.storystudio.models import StoryScene

    rows = db.scalars(select(StoryScene).where(StoryScene.story_id == st.id).order_by(StoryScene.index)).all()
    lines = {ln.key: ln for ls in P._lines_by_scene(db, st).values() for ln in ls}
    chars = {c.slug: c for c in P.cast_of(db, st.channel)}
    locs = {loc.slug: loc for loc in P.locations_of(db, st.channel)}
    cache = dict((st.meta or {}).get("illustrated") or {})
    heroes_left = MAX_HEROES - sum(1 for sc in cache.values() for s in sc.get("shots", []) if s.get("hero"))
    out_keys = []
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        for row in rows:
            sc, i = row.scene_json, row.index
            sid = str(i)
            evs = [e for e in sc["timeline"] if e.get("line") in lines]
            ids = [e["line"] for e in evs]
            starts = {e["line"]: e["t"] for e in evs}
            ms = {k: lines[k].duration_ms for k in ids}
            loc = locs.get((sc.get("location") or {}).get("asset", ""))
            place = backdrops.describe(loc) if loc else str((sc.get("location") or {}).get("asset", ""))
            in_scene = list(dict.fromkeys([c["char"] for c in sc.get("cast", [])] +
                                          [lines[k].speaker for k in ids if lines[k].speaker in chars]))  # fmt: skip
            in_scene = with_looks(in_scene, chars)
            entry = dict(cache.get(sid) or {})
            if entry.get("ids") != ids:
                cast_txt = "\n".join(
                    f"- {s}: {chars[s].name} — {SP.appearance(chars[s])}" for s in in_scene if s in chars
                )
                text = "\n".join(
                    f"{k} [{lines[k].speaker}, {ms[k] / 1000:.1f}s] {lines[k].text}" for k in ids
                )
                d = P._llm(db, st, "illustrate",
                           PR.illustrated_shots(st.title, place, cast_txt, text, min(MAX_HEROES_PER_SCENE, heroes_left)),
                           max_tokens=6000, temperature=0.5,
                           validate=lambda d, ids=ids, ms=ms, sl=set(in_scene): check_shots(d, ids, sl, ms))  # fmt: skip
                shots = d["shots"]
                for s in shots:
                    if s.get("hero") and heroes_left <= 0:
                        s["hero"] = False
                    heroes_left -= 1 if s.get("hero") else 0
                entry = {"ids": ids, "shots": shots}
                cache[sid] = entry
                _save(st, illustrated=dict(cache))
                db.commit()
            shots = entry["shots"]
            span = timing(shots, starts, sc["duration_ms"])
            light = backdrops.lighting((st.screenplay["scenes"][i] or {}).get("time", "noon"))
            set_key = backdrops.key_of(loc, light) if loc else None
            tracks = []
            for k, (s, (a, b)) in enumerate(zip(shots, span, strict=True)):
                if not s.get("key"):
                    if (st.cost_usd or 0) + X.PICTURE_USD > st.budget_usd:
                        raise P.Paused(
                            f"the story budget (${st.budget_usd:.2f}) is used up — raise it to continue"
                        )
                    if s.get(
                        "today"
                    ):  # the narrator's present-day aside: modern strangers, not the story's set
                        s["characters"] = []
                    refs = [P._path(SP.art_of(chars[c])["sprites"]["stand"]["raw"]) for c in s["characters"]
                            if c in chars and SP.art_of(chars[c]).get("sprites", {}).get("stand")]  # fmt: skip
                    own_set = set_key and not s.get("today")
                    if own_set:
                        refs.append(P._path(set_key))
                    names = {c: chars[c].name for c in s["characters"] if c in chars}
                    looks = {c: SP.appearance(chars[c]) for c in names}
                    s["characters"] = [c for c in s["characters"] if c in names]
                    prompt = picture_prompt(s, names, looks, place, bool(own_set))
                    img, cost = X.picture(prompt, refs)
                    P._record(st, "illustrate", cost or X.PICTURE_USD)
                    if boxed(img):  # drawn as a framed picture on a blank page: one more try, told to fill
                        img, cost = X.picture(prompt + FILL, refs)
                        P._record(st, "illustrate", cost or X.PICTURE_USD)
                    f = work / f"s{i}-{k}.jpg"
                    f.write_bytes(to_frame(img))
                    s["key"] = P._put(
                        P._key(st, f"scene{i + 1:02d}", "shots", f"{k:02d}-{X.new_id()}.jpg"), f
                    )
                    _save(st, illustrated=dict(cache))
                    db.commit()
                if s.get("hero") and not s.get("clip"):
                    secs = 5 if b - a <= 5200 else 10
                    cost = X.video_usd("calm", secs)
                    if (st.cost_usd or 0) + cost <= st.budget_usd:
                        try:
                            data = X.video_wait(X.video_submit("calm", P._path(s["key"]).read_bytes(),
                                                               f"{s.get('motion') or 'Subtle natural movement.'} Keep "
                                                               "this exact 2D painted cartoon style, faces and place. "
                                                               "Slow gentle camera. No new people.", secs))  # fmt: skip
                            f = work / f"s{i}-{k}.mp4"
                            f.write_bytes(data)
                            P._record(st, "illustrate", cost)
                            s["clip"] = P._put(
                                P._key(st, f"scene{i + 1:02d}", "shots", f"{k:02d}-{X.new_id()}.mp4"), f
                            )
                            _save(st, illustrated=dict(cache))
                            db.commit()
                        except Exception as e:  # noqa: BLE001 — the picture with a camera move stays
                            log.warning("hero clip scene %s shot %s failed: %s", i, k, e)
                t = work / f"t{i}-{k}.mp4"
                if s.get("clip"):
                    clip_track(P._path(s["clip"]), b - a, t, bool(s.get("flashback")))
                else:
                    still_track(P._path(s["key"]), b - a, k, t, bool(s.get("flashback")))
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


def _save(st, **parts) -> None:
    st.meta = {**(st.meta or {}), **parts}
