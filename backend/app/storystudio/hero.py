"""Hero moments: the few strongest beats of a painted episode, animated by an image-to-video model.

The engine's picture is a set of still poses; at the moments that carry the episode (the hook, the humiliation, the
reveal, the bow, the ending) that looks thin. For each chosen moment we take our own rendered frame, have an
image-to-video model (fal.ai: Seedance Lite, or Kling for the single biggest moment) animate it for 5 s in the same
art, and lay the clip over the scene video. The voices and sound are untouched, and moments are picked only inside
narration lines, so nobody's lips ever need to match a voice.

Clips are cached per (line, prompt, model) in `meta.heroes`, so re-rendering costs nothing; the spliced scene videos
are kept apart from the engine's (`meta.hero_scenes`), so a scene re-render drops its stale splice by itself."""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from app.kidsniche import providers as X

log = logging.getLogger(__name__)

CLIP_S = 5
LEAD_MS = 250  # the clip starts a moment after the narration line does
MIN_LINE_MS = CLIP_S * 1000 + LEAD_MS + 300
DEFAULT_COUNT = 6
MODEL = {"big": "action", "normal": "calm"}  # fal: Kling 2.5 Turbo Pro / Seedance Lite (kidsniche.providers)
STYLE = ("Keep this exact 2D hand-painted cartoon style, the same characters, faces, clothes, colours and place. "
         "Subtle, natural acting; mouths stay closed except for a gasp; slow gentle camera. No new people.")  # fmt: skip


def usd(big: bool) -> float:
    return X.video_usd(MODEL["big" if big else "normal"], CLIP_S)


def candidates(scenes: list[dict], lines: dict) -> list[dict]:
    """Narration lines long enough to hold a clip: {id, scene, t (ms in the scene), ms, text, on_screen (who and
    what the picture shows then — the motion prompt may only move these)}."""
    out = []
    for i, sc in enumerate(scenes):
        tl = sc.get("timeline", [])
        cuts = [e["t"] for e in tl if "camera" in e]
        for ev in tl:
            ln = lines.get(ev.get("line", ""))
            if ln is None or ln.speaker != "narrator" or ln.duration_ms < MIN_LINE_MS:
                continue
            a, b = ev["t"], ev["t"] + LEAD_MS + CLIP_S * 1000
            if any(a < c <= b for c in cuts):
                continue  # the engine's camera would move under the clip
            out.append({"id": ln.key, "scene": i, "t": ev["t"], "ms": ln.duration_ms, "text": ln.text,
                        "on_screen": on_screen(sc, ev["t"])})  # fmt: skip
    return out


def on_screen(sc: dict, t: int) -> list[str]:
    """The cast members and props in the scene at time t (roughly: who has entered, which props are shown)."""
    who = [c.get("char") for c in sc.get("cast", []) if (c.get("enter_at") or 0) <= t and c.get("char")]
    things = [p["asset"].replace("_", " ") for p in sc.get("props", [])
              if p.get("asset") and (p.get("from") or 0) <= t < (p.get("until") or 10**9)]  # fmt: skip
    return who + [f"({x})" for x in dict.fromkeys(things)]


def check_plan(d: dict, ids: set[str], n: int) -> list[str]:
    ms = d.get("moments") if isinstance(d, dict) else None
    if not isinstance(ms, list) or not ms:
        return ['return {"moments": [...]}']
    errs = []
    if len(ms) > n:
        errs.append(f"at most {n} moments")
    for k, m in enumerate(ms):
        if not isinstance(m, dict) or m.get("line") not in ids:
            errs.append(f"moments/{k}: line must be one of the candidate ids")
        elif not str(m.get("prompt", "")).strip():
            errs.append(f"moments/{k}: needs a prompt")
    if sum(1 for m in ms if isinstance(m, dict) and m.get("big")) > 1:
        errs.append("only one moment may be big")
    return errs


def splice(video: Path, clips: list[tuple[Path, float]], out: Path, ffmpeg) -> None:
    """Lay each clip (path, start s) over the video for its length, fading out into the engine's picture; the audio is
    copied as it is."""
    args, chain, last = ["-i", str(video)], [], "[0:v]"
    for k, (clip, t0) in enumerate(clips, start=1):
        args += ["-i", str(clip)]
        end = CLIP_S - 0.35
        chain.append(
            f"[{k}:v]scale=1920:1080:flags=lanczos,fps=30,format=yuva420p,trim=duration={CLIP_S},"
            f"setpts=PTS-STARTPTS+{t0:.3f}/TB,fade=t=in:st={t0:.3f}:d=0.12:alpha=1,"
            f"fade=t=out:st={t0 + end:.3f}:d=0.35:alpha=1[c{k}];"
            f"{last}[c{k}]overlay=eof_action=pass:enable='between(t,{t0:.3f},{t0 + CLIP_S:.3f})'[v{k}]"
        )
        last = f"[v{k}]"
    ffmpeg(*args, "-filter_complex", ";".join(chain), "-map", last, "-map", "0:a?", "-c:v", "libx264",
           "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "copy", str(out))  # fmt: skip


def src_of(path, final_key: str | None) -> str | None:
    """A scene render's identity: its key plus the file's write time (a re-render keeps the key)."""
    if not final_key:
        return None
    p = path(final_key)
    return f"{final_key}@{p.stat().st_mtime_ns}" if p.exists() else final_key


def final_for(meta: dict, index: int, final_key: str | None, path) -> str | None:
    """The scene video to assemble: its hero splice when one was made from this very render, else the render."""
    h = (meta.get("hero_scenes") or {}).get(str(index))
    return h["key"] if h and final_key and h.get("src") == src_of(path, final_key) else final_key


def make_clip(frame: bytes, prompt: str, big: bool) -> bytes:
    return X.video_wait(X.video_submit(MODEL["big" if big else "normal"], frame, f"{prompt} {STYLE}", CLIP_S))


def _save(st, **parts) -> None:
    """Write into the story's current meta (other steps, like cost booking, change it meanwhile)."""
    st.meta = {**(st.meta or {}), **parts}


def apply(st, rows: list, lines: dict, *, path, put, key, ffmpeg, frame_at, plan, record) -> None:
    """Plan (once), draw the missing clips within the budget and splice them into their scenes' final renders.
    `plan(cands, n)` returns the moments; `frame_at(video, t_s)` returns a JPEG; `record(cost)` books spend.
    A clip is remade when its scene was rendered again (its picture may have changed)."""
    n = int((st.meta or {}).get("hero_moments", DEFAULT_COUNT))
    if n <= 0:
        return
    scenes = [r.scene_json for r in rows]
    cands = {c["id"]: c for c in candidates(scenes, lines)}
    if not cands:
        return
    heroes = dict((st.meta or {}).get("heroes") or {})
    if not heroes.get("_plan"):
        moments = plan(list(cands.values()), n)
        heroes["_plan"] = [m for m in moments if m["line"] in cands][:n]
        _save(st, heroes=dict(heroes))
    per_scene: dict[int, list[tuple[str, float]]] = {}
    with tempfile.TemporaryDirectory() as td:
        for m in heroes["_plan"]:
            c = cands.get(m["line"])
            if c is None:
                continue
            row = rows[c["scene"]]
            if not row.final_key:
                continue
            big, src = bool(m.get("big")), src_of(path, row.final_key)
            got = heroes.get(m["line"])
            if not (
                got and got.get("prompt") == m["prompt"] and got.get("big") == big and got.get("src") == src
            ):
                cost = usd(big)
                if (st.cost_usd or 0) + cost > st.budget_usd:
                    log.warning("hero moment %s skipped: no budget left", m["line"])
                    continue
                t0 = (c["t"] + LEAD_MS) / 1000
                try:
                    clip = make_clip(frame_at(path(row.final_key), t0), m["prompt"], big)
                except Exception as e:  # noqa: BLE001 — the engine's picture stays
                    log.warning("hero moment %s failed: %s", m["line"], e)
                    continue
                record(cost)
                p = Path(td) / f"{m['line']}.mp4"
                p.write_bytes(clip)
                got = {
                    "prompt": m["prompt"],
                    "big": big,
                    "src": src,
                    "key": put(key(f"hero-{m['line']}.mp4"), p),
                }
                heroes[m["line"]] = got
                _save(st, heroes=dict(heroes))
            per_scene.setdefault(c["scene"], []).append((got["key"], (c["t"] + LEAD_MS) / 1000))
        done = dict((st.meta or {}).get("hero_scenes") or {})
        for i, clips in per_scene.items():
            row = rows[i]
            clips = sorted(clips, key=lambda x: x[1])
            src, have = src_of(path, row.final_key), done.get(str(i)) or {}
            if have.get("src") == src and have.get("clips") == [k for k, _ in clips]:
                continue  # already spliced from this render with these clips
            out = Path(td) / f"scene{i + 1:02d}-hero.mp4"
            splice(path(row.final_key), [(path(k), t) for k, t in clips], out, ffmpeg)
            done[str(i)] = {"src": src, "clips": [k for k, _ in clips],
                            "key": put(key(f"scene{i + 1:02d}", "final-hero.mp4"), out)}  # fmt: skip
        _save(st, heroes=dict(heroes), hero_scenes=done)
