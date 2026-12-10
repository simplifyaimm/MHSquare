"""Low-res proxy preview: every shot's best take on the narration timeline.

Layout follows the Style Profile (v2.1):
  long-form  1280×720; face-cam composited as a circle in the bottom-right safe area
             (layout.facecam_circle == composite); watermark top-right on shots without the footer.
  shorts     540×960 (proxy of 1080×1920); the animation canvas (3:4 or 9:16) is centred on the brand
             background; face (a_roll) segments fill the frame.
The full-quality single render + FCPXML/SRT exports are phase 7. Frame counts come from absolute
timeline positions so shot boundaries never drift against the audio.
"""

import json
import logging
import os
import re
import subprocess
import tempfile
import uuid
import zlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from sqlalchemy import select

from app.core.db import get_sessionmaker
from app.models import AssetKind, Project, Shot
from app.services import style
from app.services.generation import _best_take, _ffmpeg
from app.services.ingest import media
from app.services.ingest.pipeline import latest_asset, replace_derived
from app.services.storage import get_storage

log = logging.getLogger(__name__)
FONT = Path("/usr/share/fonts/brand/Poppins-SemiBold.ttf")
FOOTER_GENERATORS = {"html_motion", "html_animation", "template", "image", "video"}
CPUS = os.cpu_count() or 2
# concurrent shot encodes and x264 threads each. Proxy clips are small (720p); a final 1080p/4K encode needs far
# more memory per job (4 parallel 4K "slow" encodes exhausted the 8 GB Docker VM and hung Docker).
JOBS = {"proxy": (max(1, min(4, CPUS // 2)), 2), "final": (2, max(2, CPUS // 2))}
PROXY_VERSION = "p2"  # bump when the proxy encode settings change: old cached clips are then rebuilt


def _escape_drawtext(s: str) -> str:
    return s.replace("\\", "\\\\").replace(":", "\\:").replace("'", "’").replace("%", "\\%")


QUALITY = {
    # key: (meta key, asset kind, crf, preset, audio bitrate)
    "proxy": ("preview", "preview", "24", "veryfast", "160k"),
    # motion graphics at crf 18: "veryfast" measured 24 fps on 4K vs 11 fps for "slow", PSNR 54.7 vs 57.5 dB
    # (both far above the ~45 dB visibility threshold) and a smaller file; YouTube re-encodes the upload anyway
    "final": ("final", "final_render", "18", "veryfast", "320k"),
}


def _watermark(profile, cv: style.Canvas, W: int) -> str:  # noqa: N803
    """drawtext filter for the top-right watermark (shots without the brand footer), or ''."""
    text = style.watermark_text(profile)
    if not text or not FONT.exists():
        return ""
    unit = W / (540 if cv.is_short else 1280)
    size = round((18 if cv.is_short else 20) * unit)
    return (f"drawtext=fontfile={FONT}:text='{_escape_drawtext(text)}':fontsize={size}:fontcolor=white@0.72:"
            f"x=w-tw-{round(28 * unit)}:y={round(24 * unit)}:shadowcolor=black@0.5:shadowx=1:shadowy=1")  # fmt: skip


def _size(p: Project, cv: style.Canvas, quality: str) -> tuple[int, int]:
    if quality == "proxy":
        return (540, 960) if cv.is_short else (1280, 720)
    if cv.is_short:
        return cv.export_w, cv.export_h
    return (3840, 2160) if p.resolution == "3840x2160" else (1920, 1080)


def _bg(profile) -> str:
    return ((profile.animation_style or {}).get("background") or {}).get("to", "#060b14").lstrip("#")


def _proxy_cache(project_id: uuid.UUID) -> Path:
    d = get_storage().root / "cache" / "proxy" / str(project_id)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _take_segment(src: Path | None, out: Path, W: int, H: int, bg: str, fps: int, n: int, quality: str,  # noqa: N803
                  wm: str = "", face: "FaceLayer | None" = None, start: float = 0.0) -> None:  # fmt: skip
    """One shot, fitted to the frame and held to exactly n frames (no take → brand background), with the
    watermark (and, in the final render, the face-cam circle from `start` s) burned in here so the whole video
    never needs a second full encode. The proxy downscales with the fast bilinear filter: shot renders are 4K,
    and the default scaler was most of the preview time."""
    _, _, crf, preset, _ = QUALITY[quality]
    threads = JOBS[quality][1]
    flags = ":flags=fast_bilinear" if quality == "proxy" else ""
    part = out.with_name(f"{out.stem}.{uuid.uuid4().hex[:8]}.part")  # unique: warm-up and a build may race
    if src is None:
        inp, vf = ["-f", "lavfi", "-i", f"color=c=0x{bg}:s={W}x{H}:r={fps}:d={n / fps:.3f}"], "null"
    else:
        inp = ["-i", str(src)]
        vf = (f"scale={W}:{H}:force_original_aspect_ratio=decrease{flags},pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:"
              f"color=0x{bg},fps={fps},tpad=stop_mode=clone:stop_duration={n / fps:.3f}")  # fmt: skip
    if wm:
        vf += "," + wm
    if face is not None:
        video = [*inp, *face.inputs(start), "-filter_complex", f"[0:v]{vf}[base];{face.graph('base', 1, start)}",
                 "-map", "[vout]"]  # fmt: skip
    else:
        video = [*inp, "-vf", vf]
    _ffmpeg(*video, "-frames:v", str(n), "-an", "-c:v", "libx264", "-preset", preset, "-crf", crf,
            "-pix_fmt", "yuv420p", "-r", str(fps), "-threads", str(threads), "-f", "mp4", str(part))  # fmt: skip
    part.replace(out)  # atomic: a half-written clip is never picked up from the cache


def _proxy_path(p: Project, shot: Shot, take, W: int, H: int, bg: str, wm: str = "") -> tuple[Path, int]:  # noqa: N803
    """Cached proxy clip of a take: keyed by the take and everything that changes its pixels."""
    a, b = round(shot.start_ms * p.fps / 1000), round(shot.end_ms * p.fps / 1000)
    tag = f"_wm{zlib.crc32(wm.encode()):08x}" if wm else ""
    return _proxy_cache(p.id) / f"{PROXY_VERSION}_{take.id}_{W}x{H}_{p.fps}_{b - a}_{bg}{tag}.mp4", b - a


def _encoded_audio(project_id: uuid.UUID, audio, abr: str) -> Path:
    """The final narration as AAC, cached per audio asset and bitrate (an 18-minute WAV took ~50 s per build)."""
    d = get_storage().root / "cache" / "audio" / str(project_id)
    d.mkdir(parents=True, exist_ok=True)
    out = d / f"{audio.id}_{abr}.m4a"
    if not out.exists():
        for old in d.glob(f"*_{abr}.m4a"):  # a new narration replaces the old one
            old.unlink(missing_ok=True)
        part = d / f"{audio.id}_{abr}.{uuid.uuid4().hex[:8]}.part"
        _ffmpeg("-i", str(get_storage().path(audio.storage_key)), "-vn", "-c:a", "aac", "-b:a", abr, "-f", "mp4",
                str(part))  # fmt: skip
        part.replace(out)
    return out


def warm_proxy(take_id: str) -> bool:
    """After a take renders: prepare its preview clip now, so building the preview mostly just joins clips."""
    from app.models import Take

    storage = get_storage()
    with get_sessionmaker()() as db:
        take = db.get(Take, uuid.UUID(take_id))
        if (
            take is None
            or take.status != "done"
            or not take.storage_key
            or not storage.exists(take.storage_key)
        ):
            return False
        shot = db.get(Shot, take.shot_id)
        p = db.get(Project, shot.project_id)
        best = _best_take(db, shot)
        if best is None or best.id != take.id:
            return False
        profile = style.active(db)
        cv = style.canvas(profile, p)
        W, H = _size(p, cv, "proxy")  # noqa: N806
        bg = _bg(profile)
        wm = "" if cv.footer and take.generator in FOOTER_GENERATORS else _watermark(profile, cv, W)
        out, n = _proxy_path(p, shot, take, W, H, bg, wm)
        if n <= 0 or out.exists():
            return False
        _take_segment(storage.path(take.storage_key), out, W, H, bg, p.fps, n, "proxy", wm)
        return True


def build_preview(project_id: str, quality: str = "proxy") -> None:
    meta_key, kind, crf, preset, abr = QUALITY[quality]
    pid = uuid.UUID(project_id)
    with get_sessionmaker()() as db:
        p = db.get(Project, pid)
        if p is None:
            return
        try:
            profile = style.active(db)
            cv = style.canvas(profile, p)
            W, H = _size(p, cv, quality)  # noqa: N806
            bg = _bg(profile)
            shots = list(db.scalars(select(Shot).where(Shot.project_id == pid).order_by(Shot.index)))
            audio = latest_asset(db, pid, AssetKind.audio_final)
            if not shots or audio is None:
                raise RuntimeError("needs a shot list and the final narration")
            storage = get_storage()
            fps = p.fps
            root = storage.root / "tmp"
            root.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=root) as wd:
                work = Path(wd)
                listing, missing, jobs, used = [], 0, [], set()
                watermark = _watermark(profile, cv, W)
                # final: the circle goes into each shot clip (no second full-length 4K encode)
                face = face_layer(p, profile, cv, work, W, H) if quality == "final" else None
                for s in shots:
                    a, b = round(s.start_ms * fps / 1000), round(s.end_ms * fps / 1000)
                    n = b - a
                    if n <= 0:
                        continue
                    take = _best_take(db, s)
                    if take and take.storage_key and storage.exists(take.storage_key):
                        src = storage.path(take.storage_key)
                        wm = "" if cv.footer and take.generator in FOOTER_GENERATORS else watermark
                        if quality == "proxy":  # reuse the clip from the last build or from warm_proxy
                            seg, _ = _proxy_path(p, s, take, W, H, bg, wm)
                            used.add(seg.name)
                        else:
                            seg = work / f"s{s.index:04d}.mp4"
                    else:
                        missing += 1
                        src, wm, seg = None, watermark, work / f"s{s.index:04d}.mp4"
                    if not seg.exists():
                        jobs.append(
                            partial(_take_segment, src, seg, W, H, bg, fps, n, quality, wm, face, a / fps)
                        )
                    listing.append(f"file '{seg}'")
                # shots are independent: encode them in parallel (bounded by memory for the final render)
                with ThreadPoolExecutor(max_workers=JOBS[quality][0]) as pool:
                    list(pool.map(lambda job: job(), jobs))
                (work / "list.txt").write_text("\n".join(listing))
                video = work / "video.mp4"
                _ffmpeg("-f", "concat", "-safe", "0", "-i", str(work / "list.txt"), "-c", "copy", str(video))
                if quality != "final":
                    video = _facecam(p, profile, cv, video, work, W, H, crf, preset)
                out = work / f"{kind}.mp4"
                aac = _encoded_audio(p.id, audio, abr)  # the narration rarely changes: encode it once
                _ffmpeg("-i", str(video), "-i", str(aac), "-map", "0:v", "-map", "1:a", "-c", "copy",
                        "-shortest", "-movflags", "+faststart", str(out))  # fmt: skip
                cuts = keep_ranges((p.plan_meta or {}).get("post_cuts"), media.media_meta(out)["duration_ms"])
                if cuts:  # mistakes removed by hand after the edit: every rebuild removes them again
                    cut = work / f"{kind}-cut.mp4"
                    remove_ranges(out, cuts, cut, crf, preset, abr)
                    out = cut
                info = media.media_meta(out) | {"missing_shots": missing, "shots": len(shots),
                                                "layout": "shorts" if cv.is_short else "long_form"}  # fmt: skip
                replace_derived(db, p, kind, out, "mp4", "video/mp4", info)
            if quality == "proxy":  # drop cached clips of takes/timings this build no longer uses
                for f in _proxy_cache(pid).glob("*.mp4"):
                    if f.name not in used:
                        f.unlink(missing_ok=True)
            result = {"status": "done", "missing_shots": missing}
        except Exception as e:  # noqa: BLE001
            log.exception("preview failed")
            db.rollback()
            p = db.get(Project, pid)
            result = {"status": "failed", "error": f"{type(e).__name__}: {e}"[:2000]}
        # re-read plan_meta: a build runs for minutes, and a snapshot from its start would overwrite what changed
        # meanwhile (a preview that finished during a final render went back to "running" forever)
        db.refresh(p, with_for_update=True)
        p.plan_meta = {**(p.plan_meta or {}), meta_key: result}
        db.commit()


def keep_ranges(post_cuts, total_ms: int) -> list[tuple[int, int]]:
    """`plan_meta.post_cuts` ([[start_ms, end_ms], ...] on the built video's timeline: a fluffed line the creator
    asked to drop) → the stretches to keep, in ms; [] when nothing is cut."""
    cuts = sorted(
        (max(0, int(a)), min(total_ms, int(b)))
        for a, b in (post_cuts or [])
        if int(b) > int(a) and int(a) < total_ms
    )
    if not cuts:
        return []
    keep, t = [], 0
    for a, b in cuts:
        if a > t:
            keep.append((t, a))
        t = max(t, b)
    if t < total_ms:
        keep.append((t, total_ms))
    return keep


def remove_ranges(src: Path, keep: list[tuple[int, int]], out: Path, crf: str, preset: str, abr: str) -> None:
    """Join the kept stretches of `src` (video and audio), with a 15 ms audio fade at each join so it never clicks."""
    parts, labels = [], ""
    for k, (a, b) in enumerate(keep):
        s, e, d = a / 1000, b / 1000, (b - a) / 1000
        parts.append(f"[0:v]trim={s:.3f}:{e:.3f},setpts=PTS-STARTPTS[v{k}];[0:a]atrim={s:.3f}:{e:.3f},"
                     f"asetpts=PTS-STARTPTS,afade=t=in:d=0.015,afade=t=out:st={max(0.0, d - 0.015):.3f}:d=0.015[a{k}]")  # fmt: skip
        labels += f"[v{k}][a{k}]"
    fc = ";".join(parts) + f";{labels}concat=n={len(keep)}:v=1:a=1[v][a]"
    _ffmpeg("-i", str(src), "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", preset,
            "-crf", crf, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", abr, "-movflags", "+faststart", str(out))  # fmt: skip


def recover_interrupted() -> int:
    """Worker boot: a preview/final build still 'running' died with its worker. Mark it failed so the page stops
    spinning and offers to build again (a redelivered build task that does run overwrites this)."""
    n = 0
    with get_sessionmaker()() as db:
        for p in db.scalars(select(Project)):
            meta = dict(p.plan_meta or {})
            for key in ("preview", "final"):
                if (meta.get(key) or {}).get("status") == "running":
                    meta[key] = {
                        "status": "failed",
                        "error": "Interrupted (worker or Docker restarted). Build again.",
                    }
                    n += 1
            if meta != (p.plan_meta or {}):
                p.plan_meta = meta
        db.commit()
    return n


# The circle shows the webcam frame's full height (the creator's normal framing; a tighter head-and-shoulders crop
# looked too zoomed in), with a light grade so a bright room doesn't glow on a dark video: a little less exposure,
# a little more contrast, and a soft vignette that lets the edge fall off into the background.
def face_crop(w: int, h: int) -> str:
    """Centred crop of the recording to the w:h box, keeping the full height for a square (the normal framing)."""
    return f"crop='min(iw,ih*{w}/{h})':'min(ih,iw*{h}/{w})'"


FACE_GRADE = "eq=brightness=-0.04:contrast=1.08:saturation=1.08:gamma=0.95,vignette=angle=PI/4.5"
# a background-removed face-cam already sits on a dark backdrop: only a touch of contrast and a gentle vignette
KEYED_GRADE = "eq=contrast=1.05:saturation=1.06,vignette=angle=PI/5"


@dataclass
class FaceLayer:
    """The long-form face-cam circle, ready to lay over any stretch of the video: the circle's picture (d × d,
    keyed / graded once and cached), the round mask, the rim and shadow, where they go, and when the camera is off."""

    clip: Path
    mask: Path
    ring: Path
    ring_xy: tuple[int, int]
    cam_xy: tuple[int, int]
    off: list[tuple[float, float]]

    def inputs(self, start: float = 0.0) -> list[str]:
        """ffmpeg inputs: the circle clip from `start` s (the stretch's place in the video), then mask and ring
        (stills, looped: a single frame would only be applied to frame 1)."""
        ss = ["-ss", f"{start:.3f}"] if start > 0 else []
        return [
            *ss,
            "-i",
            str(self.clip),
            "-loop",
            "1",
            "-i",
            str(self.mask),
            "-loop",
            "1",
            "-i",
            str(self.ring),
        ]

    def graph(self, base: str, first: int, start: float = 0.0, out: str = "vout") -> str:
        """Filters laying the circle over [base]; `first` is the index of the clip among the inputs."""
        on = visible_when(self.off, start)  # no circle while the camera is off
        (rx, ry), (x, y) = self.ring_xy, self.cam_xy
        return (f"[{first}:v][{first + 1}:v]alphamerge[cam];[{base}][{first + 2}:v]overlay={rx}:{ry}:shortest=1{on}"
                f"[vring];[vring][cam]overlay={x}:{y}:eof_action=pass{on}[{out}]")  # fmt: skip


FACE_CLIP_VERSION = "c1"  # bump when the circle's picture changes in a way the chain text doesn't show


def face_picture(p, profile, cam, w: int, h: int, work: Path, grade: str = FACE_GRADE) -> Path:
    """The face-cam as a w × h clip, as long as the recording: cropped, and graded, or (background removed) keyed
    onto the themed backdrop. Made once per recording, size and look and cached — keying runs per frame, and doing
    it inside a full-resolution pass made a 4K final render crawl. Used for the long-form circle and the Shorts box.
    """
    storage = get_storage()
    keyed = background_removed(cam)
    inputs = ["-i", str(storage.path(cam.storage_key))]
    if keyed:  # background removed: the creator on a backdrop in the video's own colours, not a room
        backdrop = _backdrop(profile, p, w, h, work / f"backdrop_{w}x{h}.png")
        inputs += ["-loop", "1", "-i", str(backdrop)]
        chain = (f"[0:v]{face_crop(w, h)}[raw];{key_chain(keyed, 'raw', 'cut')};[cut]scale={w}:{h}:flags=lanczos[k];"
                 f"[1:v][k]overlay=0:0:shortest=1,{KEYED_GRADE},fps={p.fps},format=yuv420p[c]")  # fmt: skip
        look = chain + backdrop.read_bytes().hex()
    else:
        tail = f",{grade}" if grade else ""
        chain = f"[0:v]{face_crop(w, h)},scale={w}:{h}:flags=lanczos{tail},fps={p.fps},format=yuv420p[c]"
        look = chain
    cache = storage.root / "cache" / "facecam" / str(p.id)
    cache.mkdir(parents=True, exist_ok=True)
    clip = cache / f"{FACE_CLIP_VERSION}_{cam.id}_{w}x{h}_{zlib.crc32(look.encode()):08x}.mp4"
    if not clip.exists():
        for old in cache.glob(
            f"*_{w}x{h}_*.mp4"
        ):  # an older look or recording at this size is no longer used
            old.unlink(missing_ok=True)
        part = clip.with_suffix(f".{uuid.uuid4().hex[:8]}.part")
        # near-lossless: it is encoded once more into the video
        _ffmpeg(*inputs, "-filter_complex", chain, "-map", "[c]", "-an", "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "12", "-pix_fmt", "yuv420p", "-f", "mp4", str(part))  # fmt: skip
        part.replace(clip)
    return clip


def face_layer(p, profile, cv: style.Canvas, work: Path, W: int, H: int) -> FaceLayer | None:  # noqa: N803
    """Prepare the face-cam circle for this output size, or None (no face-cam, or the layout leaves space only).

    The circle's picture is made once per recording, size and look, and cached: keying a background-removed
    recording runs per frame, and doing it inside the full-resolution pass made a 4K final render crawl."""
    storage = get_storage()
    if cv.facecam_circle != "composite":
        return None
    with get_sessionmaker()() as db:
        cam = latest_asset(db, p.id, AssetKind.facecam_final)
    if cam is None or not storage.exists(cam.storage_key):
        return None
    cx, cy, d = facecam_geometry(cv, W, H)
    # a quiet frame: a thin light rim and a soft dark shadow (an accent-coloured glow pulled the eye away from
    # the content)
    ring_w = max(2, round(d * 0.012))
    glow = max(4, round(d * 0.06))
    size = d + 2 * (ring_w + 3 * glow)
    c, r_in, r_out = size / 2, d / 2 - 1, d / 2 + ring_w
    # the circle mask and the ring never change: draw each ONCE as an image (a per-pixel geq on every frame of a
    # 15-minute video was most of the preview time)
    mask, ring = work / "mask.png", work / "ring.png"
    _ffmpeg("-f", "lavfi", "-i", f"color=c=black:s={d}x{d}", "-vf",
            f"format=gray,geq=lum='if(lte(hypot(X-{d / 2},Y-{d / 2}),{d / 2 - 1}),255,0)'",
            "-frames:v", "1", str(mask))  # fmt: skip
    # rim (white, 40 %) + gaussian-ish dark shadow outside it, transparent inside
    rr = f"hypot(X-{c},Y-{c})"
    rim = f"lte({rr},{r_out})"
    _ffmpeg("-f", "lavfi", "-i", f"color=c=black:s={size}x{size}", "-vf",
            f"format=rgba,geq=r='if({rim},255,0)':g='if({rim},255,0)':b='if({rim},255,0)':"
            f"a='if(lt({rr},{r_in}),0,if({rim},100,150*exp(-pow({rr}-{r_out},2)/{2 * glow * glow})))'",
            "-frames:v", "1", str(ring))  # fmt: skip

    clip = face_picture(p, profile, cam, d, d, work)
    return FaceLayer(clip, mask, ring, (int(cx - size / 2), int(cy - size / 2)), (int(cx - d / 2), int(cy - d / 2)),
                     camera_off(cam))  # fmt: skip


def _facecam(p, profile, cv: style.Canvas, video: Path, work: Path, W: int, H: int,  # noqa: N803
             crf: str = "24", preset: str = "veryfast") -> Path:  # fmt: skip
    """Preview: the face-cam circle in one pass over the joined proxy video (its shot clips are cached without
    it). The final render lays the circle into each shot clip instead, so it never re-encodes the whole video."""
    layer = face_layer(p, profile, cv, work, W, H)
    if layer is None:
        return video
    out = work / "video_overlay.mp4"
    _ffmpeg("-i", str(video), *layer.inputs(), "-filter_complex", layer.graph("0:v", 1), "-map", "[vout]", "-an",
            "-c:v", "libx264", "-preset", preset, "-crf", crf, "-pix_fmt", "yuv420p", str(out))  # fmt: skip
    return out


BLACK_RE = re.compile(r"black_start:([\d.]+) black_end:([\d.]+)")


def camera_off(cam) -> list[tuple[float, float]]:
    """Stretches (s) where the face-cam picture is black (camera off, e.g. during a screen demo), detected once
    per recording and cached. The face overlay is hidden there instead of showing an empty black disc."""
    storage = get_storage()
    cache = storage.root / "cache" / "camera_off" / f"{cam.id}.json"
    if cache.exists():
        return [tuple(r) for r in json.loads(cache.read_text())]
    res = subprocess.run(["ffmpeg", "-nostdin", "-i", str(storage.path(cam.storage_key)), "-an", "-vf",
                          "blackdetect=d=0.5:pix_th=0.08", "-f", "null", "-"],
                         capture_output=True, text=True, check=False)  # fmt: skip
    ranges = [(float(a), float(b)) for a, b in BLACK_RE.findall(res.stderr)]
    if res.returncode == 0:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(ranges))
    return ranges


def _edge_colours(path: Path, t: float) -> list[tuple[int, int, int]] | None:
    """Average colour of small patches at the frame's top corners and side middles, plus the centre (last)."""
    spots = ["16:16:8:8", "16:16:iw-24:8", "16:16:8:ih/2", "16:16:iw-24:ih/2", "iw/4:ih/4:iw*3/8:ih*3/8"]
    out = []
    for spot in spots:
        res = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{t:.2f}", "-i", str(path), "-frames:v",
                              "1", "-vf", f"crop={spot},scale=1:1:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24",
                              "-"], capture_output=True, check=False)  # fmt: skip
        if res.returncode or len(res.stdout) < 3:
            return None
        out.append(tuple(res.stdout[:3]))
    return out


def _keyed_colour(rgb: tuple[int, int, int]) -> str:
    r, g, b = rgb
    if max(r, g, b) <= 10:
        return "black"
    if g >= 100 and g > 1.4 * max(r, b):
        return "green"
    return ""


def background_removed(cam) -> dict:
    """{"kind": "black"|"green", "rgb": [...]} when the face-cam was exported with its background removed (the
    frame's edges are one flat key colour in most sampled frames while the centre is not), else {}. Detected once
    per recording and cached."""
    storage = get_storage()
    cache = storage.root / "cache" / "keyed" / f"{cam.id}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    path = storage.path(cam.storage_key)
    dur = float(media.media_meta(path).get("duration_ms", 0)) / 1000
    votes: list[tuple[str, tuple[int, int, int]]] = []
    for k in range(6):
        cols = _edge_colours(path, dur * (k + 0.5) / 6) if dur else None
        if not cols:
            continue
        kinds = {_keyed_colour(c) for c in cols[:4]}
        centre_flat = _keyed_colour(cols[4]) != ""
        votes.append((kinds.pop() if len(kinds) == 1 and not centre_flat else "", cols[0]))
    hits = [v for v in votes if v[0]]
    found: dict = {}
    if votes and len(hits) >= max(2, round(len(votes) * 0.6)) and len({k for k, _ in hits}) == 1:
        found = {"kind": hits[0][0], "rgb": [round(sum(c[i] for _, c in hits) / len(hits)) for i in range(3)]}
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(found))
    return found


def _hex(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _backdrop(profile, project, w: int, h: int, out: Path) -> Path:
    """The studio backdrop for a background-removed face-cam: the video's own dark background, a little lighter and
    tinted with the accent behind the head, falling off to the theme's darkest colour at the edge."""
    bg = (profile.animation_style or {}).get("background") or {}
    lo, hi, acc = (
        _hex(bg.get("to", "#060b14")),
        _hex(bg.get("from", "#0a1626")),
        _hex(style.accent(profile, project)),
    )
    mid = [min(255, round(hi[i] * 1.5 + acc[i] * 0.16)) for i in range(3)]
    t = f"min(1,hypot(X-{w / 2},Y-{h * 0.4})/{min(w, h) * 0.62})"
    ch = [f"{mid[i]}+({lo[i]}-{mid[i]})*{t}" for i in range(3)]
    _ffmpeg("-f", "lavfi", "-i", f"color=c=black:s={w}x{h}", "-vf",
            f"format=rgb24,geq=r='{ch[0]}':g='{ch[1]}':b='{ch[2]}'", "-frames:v", "1", str(out))  # fmt: skip
    return out


def key_chain(keyed: dict, src: str, out: str) -> str:
    """ffmpeg filters from [src] to [out] (rgba) with the removed background transparent.

    Green: a chroma key with despill. Black: dark hair and a black headset are nearly black too (a colour key ate
    them), but the removal tool writes the background as exact 0 while hair is mostly 1–35. So the matte is
    "brighter than 1", opened (drops compression specks beside the hair), closed (fills the speckle holes inside
    it) and softened.
    """
    r, g, b = keyed["rgb"]
    if keyed["kind"] == "green":
        return f"[{src}]format=rgba,chromakey=0x{r:02x}{g:02x}{b:02x}:0.13:0.06,despill=type=green[{out}]"
    clean = ",".join(["erosion"] * 2 + ["dilation"] * 14 + ["erosion"] * 12)
    # split's outputs share one pixel format: fix it to colour first, or the gray matte turns the picture gray
    return (f"[{src}]format=rgb24,split[{out}c][{out}m];"
            f"[{out}m]format=gray,lut=c0='if(gt(val,1),255,0)',{clean},gblur=sigma=1.2[{out}a];"
            f"[{out}c][{out}a]alphamerge,format=rgba[{out}]")  # fmt: skip


def visible_when(ranges: list[tuple[float, float]], shift: float = 0.0) -> str:
    """An ffmpeg `enable` expression: on except in these camera-off ranges (shifted into the output's clock)."""
    if not ranges:
        return ""
    off = "+".join(f"between(t,{a - shift:.3f},{b - shift:.3f})" for a, b in ranges)
    return f":enable='not({off})'"


def facecam_geometry(cv: style.Canvas, W: int, H: int) -> tuple[float, float, int]:  # noqa: N803
    """Centre (x, y) and diameter of the face-cam circle in output pixels."""
    if not cv.is_short:  # long-form: 25 % of the frame height, tucked into the bottom-right corner
        d = int(H * 0.25) // 2 * 2
        m = round(H * 0.022)
        return W - m - d / 2, H - m - d / 2, d
    if cv.safe_zones:  # shorts with a full 9:16 canvas: centred in the keep-clear zone
        z = cv.safe_zones[0]
        sx = W / cv.export_w
        d = int(min(z["w"], z["h"]) * sx * 0.9) // 2 * 2  # a margin from the frame edge
        return (z["x"] + z["w"] / 2) * sx, (z["y"] + cv.offset_y + z["h"] * 0.46) * sx, d
    # shorts with a 3:4 canvas: in the bottom band under the animation, right-aligned
    sx = W / cv.export_w
    band = cv.offset_y * sx
    d = int(band * 0.86) // 2 * 2
    return W - d / 2 - 36 * sx, H - band / 2, d
