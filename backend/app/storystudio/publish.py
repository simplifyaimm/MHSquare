"""Publish pack (the stage after Final): titles scored for click-through, a description with chapters, tags,
3 designed thumbnails and 3 Shorts cut from the episode.

- One planner call reads the whole timeline and plans everything (prompts.publish).
- Thumbnail art: the Kids image model redraws the episode's own characters (frames of the final video as references)
  as a cinematic poster; if it can't, the frame itself is used. The words are rendered in HTML (torn red banner,
  highlighted word, yellow sub-hook box), so Hindi is always spelled right.
- Shorts: 9:16, the episode clip with a hook headline on top and big burned-in Hindi captions (libass)."""

from __future__ import annotations

import html
import logging
import random
import shutil
import tempfile
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.storystudio import audio
from app.storystudio import prompts as PR
from app.storystudio.models import Story, StoryLine, StoryScene

log = logging.getLogger(__name__)

PARTS = ("text", "thumbs", "shorts")  # run "publish" with only=[...] to redo one part
THUMB_W, THUMB_H = 1280, 720
SW, SH = 1080, 1920
SHORT_MIN_S, SHORT_MAX_S = 20, 59
IMAGE_USD = 0.04  # approx. per thumbnail art (estimate only; the real cost is recorded)
STILL_JS = "window.__scene=gsap.timeline().to({},{duration:.1});"
FONT = "'Noto Sans Devanagari','Inter Variable',sans-serif"


# ------------------------------------------------------------------ timeline


def timeline(db: Session, st: Story) -> tuple[list[dict], list[dict]]:
    """Every spoken line with its time in the final video, and every scene's start — the same clock as the SRT."""
    rows = db.scalars(select(StoryScene).where(StoryScene.story_id == st.id).order_by(StoryScene.index)).all()
    lines = {ln.key: ln for ln in db.scalars(select(StoryLine).where(StoryLine.story_id == st.id))}
    sp = (st.screenplay or {}).get("scenes", [])
    from app.storystudio.pipeline import scene_starts

    out, scenes = [], []
    for r, offset in zip(
        rows, scene_starts(st, [r.scene_json or {"duration_ms": 0} for r in rows]), strict=True
    ):
        scenes.append({"index": r.index, "t": offset / 1000,
                       "location": sp[r.index].get("location", "") if r.index < len(sp) else ""})  # fmt: skip
        for ev in (r.scene_json or {}).get("timeline", []):
            ln = lines.get(ev.get("line", ""))
            if ln:
                a = (offset + ev["t"]) / 1000
                out.append({"i": len(out), "t": round(a, 2), "end": round(a + ln.duration_ms / 1000, 2),
                            "speaker": ln.speaker, "text": ln.text, "scene": r.index})  # fmt: skip
    return out, scenes


def _mmss(s: float) -> str:
    s = int(s)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


# ------------------------------------------------------------------ plan


def validate_plan(data: dict, tl: list[dict]) -> list[str]:
    n, errs = len(tl), []
    if len(data.get("titles") or []) < 3:
        errs.append("give 3 titles")
    if not (data.get("description") or "").strip():
        errs.append("description is empty")
    for c in data.get("chapters") or []:
        if not isinstance(c.get("line"), int) or not 0 <= c["line"] < n:
            errs.append(f"chapter line {c.get('line')} is not a line index (0–{n - 1})")
    if len(data.get("thumbs") or []) < 3:
        errs.append("give 3 thumbs")
    for k, t in enumerate(data.get("thumbs") or []):
        if not isinstance(t.get("moment_line"), int) or not 0 <= t["moment_line"] < n:
            errs.append(f"thumbs[{k}].moment_line is not a line index")
        if not (t.get("headline") or "").strip():
            errs.append(f"thumbs[{k}].headline is empty")
    for k, s in enumerate(data.get("shorts") or []):
        a, b = s.get("from_line"), s.get("to_line")
        if not (isinstance(a, int) and isinstance(b, int) and 0 <= a <= b < n):
            errs.append(f"shorts[{k}]: from_line/to_line must be line indexes, from ≤ to")
            continue
        d = tl[b]["end"] - tl[a]["t"]
        if not SHORT_MIN_S <= d <= SHORT_MAX_S + 1:
            errs.append(
                f"shorts[{k}] runs {d:.0f} s (lines {a}–{b}); it must be {SHORT_MIN_S}–{SHORT_MAX_S} s"
            )
    return errs


def chapters_text(chapters: list[dict], tl: list[dict]) -> str:
    """YouTube chapters: the first at 0:00, ascending, each at least 10 s long."""
    out, last = [], -10.0
    for c in sorted(chapters, key=lambda c: c["line"]):
        t = 0.0 if not out else tl[c["line"]]["t"]
        if t - last < 10:
            continue
        out.append(f"{_mmss(t)} {c['title']}")
        last = t
    return "\n".join(out)


def full_description(pub: dict) -> str:
    parts = [pub.get("description", "").strip()]
    if pub.get("source"):  # the devotional katha's source (decision #189)
        parts.append(pub["source"])
    if pub.get("chapters_text"):
        parts.append("⏱️ Chapters\n" + pub["chapters_text"])
    if pub.get("hashtags"):
        parts.append(" ".join(pub["hashtags"]))
    return "\n\n".join(p for p in parts if p)


# ------------------------------------------------------------------ thumbnails


def _frame(video: Path, t: float, out: Path) -> Path:
    audio._ffmpeg("-ss", f"{max(0.0, t):.2f}", "-i", str(video), "-frames:v", "1", "-q:v", "2", str(out))
    return out


def _character_time(tl: list[dict], slug: str, screenplay: dict) -> float | None:
    """Mid-point of the longest line where the picture is on this character (they speak, or the narration's focus)."""
    sp = screenplay.get("scenes", [])
    best = None
    for ln in tl:
        on = ln["speaker"] == slug
        if not on and ln["speaker"] == PR.NARRATOR:
            # narration lines carry their focus in the screenplay; match by text within the scene
            for sl in sp[ln["scene"]].get("lines", []) if ln["scene"] < len(sp) else []:
                if sl.get("text") == ln["text"] and sl.get("focus") == slug:
                    on = True
                    break
        if on and (best is None or ln["end"] - ln["t"] > best["end"] - best["t"]):
            best = ln
    return None if best is None else (best["t"] + best["end"]) / 2


ART_LAYOUT = {
    "evidence": "COMPOSITION (overrides the rest): ONE big face on the {face} side with the object held up beside it; the "
                "{words} 45% of the frame is plain dark background, because words go there. ",
    "before_after": "COMPOSITION (overrides the rest): a SPLIT picture of the SAME person: the left half humiliated and "
                    "alone in cold light, the right half standing tall and respected in warm light. ",
    "fear_object": "COMPOSITION (overrides the rest): ONE child's frightened face, big and lit, on the {face} side, "
                   "eyes wide, looking at the story's central object, which is large and clearly drawn beside the face "
                   "in lamplight; the {words} 45% of the frame is plain dark background, because words go there. ",
}  # fmt: skip


def art_prompt(t: dict, who: str, guard: str = "") -> str:
    words = "right" if t.get("sub_side") == "right" else "left"
    layout = ART_LAYOUT.get(t.get("layout", ""), "").format(
        words=words, face="left" if words == "right" else "right"
    )
    return (
        layout
        + (
            "YouTube thumbnail ART for a Hindi drama channel, 16:9, high click-through. Redraw these cartoon "
            "characters as a polished cinematic illustration (premium animated-film poster look, semi-realistic, rich "
            f"detail), keeping each one's identity from the references: {who}. Picture: {t.get('art', '')}. "
            "Composition: max two characters, BIG, faces large, sharp and lit, with strong readable emotions; they fill "
            "the lower 70% of the frame; the top 28% is simpler, darker background (a title banner goes there). "
            "Every character's FACE is fully visible, front or three-quarter view, lit and detailed — never a "
            "silhouette, never a dark or shadowed featureless figure, never seen from behind. "
            "Lighting: warm golden glow, bokeh lights, strong rim light separating the characters from the background, "
            "high contrast, saturated colours. Indian setting. Every body normal and intact: each person has exactly two arms and two hands. "
            "Each character keeps EXACTLY their reference look: clean-shaven stays clean-shaven (never add a beard), "
            "a moustache stays a moustache only, glasses stay, same outfit type and colours, same age. "
            "No physical aggression: nobody pushes, hits, grabs or lunges at anyone, especially not the elderly — "
            "insults show through faces and pointing only. "
            "No text, no letters, no logos, no watermark."
        )
        + (f" {guard}" if guard else "")
    )


def _jagged(rng: random.Random, n: int = 26, depth: float = 2.2) -> str:
    """A torn-paper clip-path polygon (percent points along the top and bottom edges)."""
    top = [f"{i * 100 / n:.1f}% {rng.uniform(0, depth * 2):.1f}%" for i in range(n + 1)]
    bot = [f"{100 - i * 100 / n:.1f}% {100 - rng.uniform(0, depth * 2):.1f}%" for i in range(n + 1)]
    return "polygon(" + ",".join(top + bot) + ")"


HEAD_SHIFT = (
    120  # px the art slides down, so the title banner never covers a forehead (the gap is under the banner)
)


SPLIT = ('<div style="position:absolute;top:0;bottom:0;left:50%;width:10px;margin-left:-5px;background:#ffd400;'
         'transform:skewX(-4deg);box-shadow:0 0 24px rgba(0,0,0,.7)"></div>')  # fmt: skip


def evidence_html(art_b64: str, headline: str, highlight: str, sub: str, side: str) -> str:
    """One face and the proof on one side; the words stacked big on the dark other side, no banner."""
    hl, words = (highlight or "").split(), headline.split()
    longest = max((len(w) for w in words), default=1)
    size = min(
        170, int(1000 / max(5, longest)), int((550 if sub.strip() else 660) / 1.2 / max(2, len(words)))
    )
    rows = "".join(
        f'<div style="color:{"#ffd400" if w in hl else "#fff"}">{html.escape(w)}</div>' for w in words
    )
    box = f'<div class="sub">{html.escape(sub.strip())}</div>' if sub.strip() else ""
    s, end = ("right", "end") if side == "right" else ("left", "start")
    return f"""<style>
.bg{{position:absolute;inset:0;background:url(data:image/jpeg;base64,{art_b64}) center/cover;
  filter:contrast(1.08) saturate(1.15)}}
.dark{{position:absolute;inset:0;background:linear-gradient(to {s},transparent 45%,rgba(8,6,14,.88) 68%)}}
.words{{position:absolute;{s}:44px;top:0;bottom:0;width:560px;display:flex;flex-direction:column;justify-content:center;
  text-align:{s};font:900 {size}px/1.2 {FONT};text-shadow:0 6px 0 rgba(0,0,0,.6),0 0 26px rgba(0,0,0,.6)}}
.sub{{align-self:flex-{end};margin-top:22px;padding:6px 26px 12px;background:#ffd400;color:#111;font-size:58px;
  text-shadow:none;white-space:nowrap}}
</style><div class="bg"></div><div class="dark"></div><div class="words">{rows}{box}</div>"""


def thumb_html(art_b64: str, headline: str, highlight: str, sub: str, sub_side: str, seed: int = 1,
               layout: str = "") -> str:  # fmt: skip
    if layout in ("evidence", "fear_object"):  # a face on one side, the words on the other
        return evidence_html(art_b64, headline, highlight, sub, sub_side)
    rng = random.Random(seed)  # noqa: S311 — torn-paper edges, not security
    words = html.escape(headline.strip())
    hl = html.escape((highlight or "").strip())
    if hl and hl in words:
        words = words.replace(hl, f'<span class="hl">{hl}<svg viewBox="0 0 300 30" preserveAspectRatio="none">'
                                  '<path d="M4 20 Q150 2 296 16" /></svg></span>', 1)  # fmt: skip
    n = len(headline)
    size = 118 if n <= 11 else 104 if n <= 15 else 90 if n <= 20 else 76
    side = "right" if sub_side == "right" else "left"
    return f"""<style>
.bg,.back{{position:absolute;inset:0;background:url(data:image/jpeg;base64,{art_b64}) center/cover;
  filter:contrast(1.08) saturate(1.18)}}
.bg{{top:{HEAD_SHIFT}px;bottom:-{HEAD_SHIFT}px;-webkit-mask-image:linear-gradient(transparent,#000 40px)}}
.back{{filter:blur(24px) brightness(.6);transform:scale(1.1)}}
.vig{{position:absolute;inset:0;background:radial-gradient(ellipse at 50% 60%,transparent 55%,rgba(0,0,0,.55));}}
.top{{position:absolute;left:0;right:0;top:0;height:230px;background:linear-gradient(rgba(0,0,0,.45),transparent)}}
.banner{{position:absolute;left:26px;right:26px;top:16px;padding:18px 30px 26px;transform:rotate(-1deg);
  background:linear-gradient(180deg,#b3121e,#7a0a14);clip-path:{_jagged(rng)};
  box-shadow:0 10px 0 rgba(0,0,0,.35);display:flex;justify-content:center}}
.banner-under{{position:absolute;left:20px;right:20px;top:24px;height:{size + 58}px;transform:rotate(-1deg);
  background:#f4efe6;clip-path:{_jagged(rng, 30, 3)}}}
.words{{font:900 {size}px/1.12 {FONT};color:#fff;text-align:center;letter-spacing:-.01em;
  text-shadow:0 5px 0 rgba(0,0,0,.45),0 0 22px rgba(0,0,0,.35);white-space:nowrap}}
.hl{{position:relative;color:#ffd400}}
.hl svg{{position:absolute;left:4%;width:92%;bottom:-6px;height:22px;overflow:visible}}
.hl path{{fill:none;stroke:#ffd400;stroke-width:10;stroke-linecap:round}}
.sub{{position:absolute;bottom:44px;{side}:40px;padding:10px 34px 18px;transform:rotate(-3deg);
  background:#ffd400;clip-path:{_jagged(rng, 14, 3.5)};font:900 68px/1.1 {FONT};color:#111;white-space:nowrap}}
.sub svg{{position:absolute;left:12%;width:76%;bottom:6px;height:16px}}
.sub path{{fill:none;stroke:#e3101e;stroke-width:9;stroke-linecap:round}}
.burst{{position:absolute;bottom:150px;{side}:{40 + 20}px;width:84px;height:84px;transform:scaleX({1 if side == "left" else -1})}}
.burst line{{stroke:#ffd400;stroke-width:9;stroke-linecap:round}}
</style>
<div class="back"></div><div class="bg"></div>{SPLIT if layout == "before_after" else ""}<div class="vig"></div><div class="top"></div>
<div class="banner-under"></div>
<div class="banner"><div class="words">{words}</div></div>
<div class="sub">{html.escape(sub.strip())}<svg viewBox="0 0 300 20" preserveAspectRatio="none"><path d="M5 14 Q150 2 295 12"/></svg></div>
<svg class="burst" viewBox="0 0 90 90"><line x1="70" y1="78" x2="88" y2="50"/><line x1="48" y1="70" x2="52" y2="28"/><line x1="26" y1="76" x2="8" y2="48"/></svg>"""


def _still(page: str, w: int, h: int, out: Path) -> Path:
    from app.services.generation import renderer as R

    png = R.render_still(html=page, css="", js=STILL_JS, theme_css="", width=w, height=h, scale=1.0)
    shutil.move(str(png), out)
    return out


# ------------------------------------------------------------------ Shorts


def _ass_time(s: float) -> str:
    s = max(0.0, s)
    return f"{int(s // 3600)}:{int(s // 60 % 60):02d}:{s % 60:05.2f}"


def captions_ass(lines: list[dict], start: float, end: float) -> str:
    """Big Hindi captions for a 1080×1920 Short: narration white, dialogue yellow, thick black outline."""
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {SW}
PlayResY: {SH}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: N,Noto Sans Devanagari,66,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,6,2,8,70,70,1330,1
Style: D,Noto Sans Devanagari,70,&H0000D4FF,&H0000D4FF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,6,2,8,70,70,1330,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    for ln in lines:
        a, b = max(ln["t"], start) - start, min(ln["end"], end) - start
        if b <= a:
            continue
        style = "N" if ln["speaker"] == PR.NARRATOR else "D"
        text = ln["text"].replace("\n", " ").replace("{", "(").replace("}", ")")
        ev.append(f"Dialogue: 0,{_ass_time(a)},{_ass_time(b)},{style},,0,0,0,,{text}")
    return head + "\n".join(ev) + "\n"


def short_frame_html(hook: str) -> str:
    """The 9:16 frame the clip sits in: hook on top, CTA at the bottom (the clip goes at y 600–1300)."""
    n = len(hook)
    size = 112 if n <= 14 else 96 if n <= 20 else 80
    return f"""<div style="position:absolute;inset:0;background:radial-gradient(ellipse at 50% 45%,#4a0f16,#14060a 70%)"></div>
<div style="position:absolute;left:50px;right:50px;top:200px;height:330px;display:flex;align-items:center;
justify-content:center;text-align:center;font:900 {size}px/1.18 {FONT};color:#fff;
text-shadow:0 6px 0 #b3121e,0 10px 30px rgba(0,0,0,.6)">{html.escape(hook)}</div>
<div style="position:absolute;left:0;right:0;top:590px;height:4px;background:#ffd400"></div>
<div style="position:absolute;left:0;right:0;top:1306px;height:4px;background:#ffd400"></div>
<div style="position:absolute;left:0;right:0;top:1580px;display:flex;justify-content:center">
<div style="padding:12px 36px 18px;border-radius:999px;background:#ffd400;font:900 50px/1.1 {FONT};color:#111">
पूरी कहानी चैनल पर ▶</div></div>"""


def cut_short(video: Path, frame_png: Path, ass: Path, start: float, end: float, out: Path) -> None:
    fc = (f"[0:v]scale=-2:700:flags=lanczos,crop={SW}:700[clip];[1:v]scale={SW}:{SH}[bg];"
          f"[bg][clip]overlay=0:600:shortest=1,ass={ass}:fontsdir=/usr/share/fonts,fps=30,format=yuv420p[v]")  # fmt: skip
    audio._ffmpeg("-ss", f"{start:.2f}", "-to", f"{end:.2f}", "-i", str(video), "-loop", "1", "-i", str(frame_png),
                  "-filter_complex", fc, "-map", "[v]", "-map", "0:a", "-c:v", "libx264", "-preset", "medium",
                  "-crf", "20", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart",
                  str(out))  # fmt: skip


def short_window(tl: list[dict], a: int, b: int) -> tuple[float, float]:
    start = max(0.0, tl[a]["t"] - 0.3)
    while b > a and tl[b]["end"] + 0.6 - start > SHORT_MAX_S:
        b -= 1
    return start, min(tl[b]["end"] + 0.6, start + SHORT_MAX_S)


def make_tmp() -> Path:
    return Path(tempfile.mkdtemp(prefix="story-publish-"))
