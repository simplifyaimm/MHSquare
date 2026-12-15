"""Shot generation: one Take per attempt, routed by visual type (spec §5.4).

Generators
  html_motion  code_animation: LLM writes an HTML/GSAP scene → sandboxed Chromium renders MP4
  template     text_card: local template, no AI cost
  passthrough  a_roll: the cut face-cam segment
  image        still_image: AI illustration + animated push-in/callouts
  video        ai_clip: keyframe + video model (falls back to the image path until a video model is configured)
"""

import base64
import hashlib
import html as htmllib
import json
import logging
import re
import shutil
import subprocess
import tempfile
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_sessionmaker
from app.llm import client as llm
from app.llm.errors import ErrorKind, LLMError
from app.models import Asset, AssetKind, Project, Shot, ShotState, Take, Transcript
from app.models.style import StyleProfile
from app.services import routing, screens, style
from app.services.generation import kits, renderer
from app.services.generation import prompts as GP
from app.services.generation import scene as S
from app.services.generation import templates as T
from app.services.generation.icons import runtime_js as icon_runtime
from app.services.generation.lint import lint as lint_scene
from app.services.ingest.pipeline import latest_asset
from app.services.storage import get_storage

log = logging.getLogger(__name__)
GENERATOR_VERSION = "3"  # bump when prompts/themes change so the cache does not reuse old looks


class GenerationError(RuntimeError):
    def __init__(self, message: str, logs: list[str] | None = None):
        super().__init__(message)
        self.logs = logs or []


# ---------------------------------------------------------------- helpers


def cache_key(*, visual_type: str, model: str | None, prompt: str, style_version: int, refs_hash: str,
              seed: int, duration_ms: int, resolution: str, extra: str = "") -> str:  # fmt: skip
    payload = json.dumps([visual_type, model, prompt, style_version, refs_hash, seed, duration_ms, resolution,
                          extra, GENERATOR_VERSION])  # fmt: skip
    return hashlib.sha256(payload.encode()).hexdigest()


def shot_words(db: Session, shot: Shot) -> list[dict]:
    t = db.scalar(
        select(Transcript).where(Transcript.project_id == shot.project_id, Transcript.is_final.is_(True))
        .order_by(Transcript.version.desc())
    )  # fmt: skip
    if t is None:
        return []
    return [
        {"w": w["w"], "t": round((w["start_ms"] - shot.start_ms) / 1000, 2)}
        for w in t.words
        if shot.start_ms <= w["start_ms"] < shot.end_ms
    ]


def _store(db: Session, p: Project, take: Take, video: Path, thumb: Path | None) -> None:
    storage = get_storage()
    key = storage.new_key(p.id, "mp4")
    size, digest = storage.put_file(key, video)
    a = Asset(project_id=p.id, kind="take_video", storage_key=key, sha256=digest, size=size, mime="video/mp4",
              meta={"take_id": str(take.id)})  # fmt: skip
    db.add(a)
    take.storage_key = key
    ta = None
    if thumb:
        tkey = storage.new_key(p.id, "jpg")
        tsize, tdigest = storage.put_file(tkey, thumb)
        ta = Asset(project_id=p.id, kind="take_thumb", storage_key=tkey, sha256=tdigest, size=tsize,
                   mime="image/jpeg", meta={"take_id": str(take.id)})  # fmt: skip
        db.add(ta)
        take.thumb_key = tkey
    db.flush()
    take.meta = {**(take.meta or {}), "asset_id": str(a.id), "thumb_asset_id": str(ta.id) if ta else None}


def _ffmpeg(*args: str) -> None:
    proc = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-y", *args], capture_output=True, check=False
    )  # noqa: S603, S607
    if proc.returncode:
        raise GenerationError("ffmpeg: " + proc.stderr.decode(errors="replace")[-800:])


def _thumb_from(video: Path, out: Path, at_s: float) -> Path:
    _ffmpeg("-ss", f"{at_s:.2f}", "-i", str(video), "-frames:v", "1", "-q:v", "3", str(out))
    return out


# ---------------------------------------------------------------- characters


def ensure_characters(db: Session, p: Project, ids: list[str]) -> tuple[dict[str, str], list[dict], float]:
    """Draw each needed character once per project (SVG rig) and keep it in the style guide."""
    sg = dict(p.style_guide or {})
    chars = {c["id"]: c for c in sg.get("characters", [])}
    svgs = dict(sg.get("character_svgs", {}))
    cost = 0.0
    route = routing.resolve("code_animation")
    for cid in ids:
        if cid in svgs or cid not in chars:
            continue
        c = chars[cid]
        text, res = llm.chat(route.model, [{"role": "user", "content": f"Character: {c['name']} — {c['description']}"}],
                             system=GP.CHARACTER_SYSTEM, fallbacks=route.fallbacks, max_tokens=12000,
                             temperature=0.4)  # fmt: skip
        cost += res.cost_usd
        svgs[cid] = S.parse_svg(text)
    if svgs != sg.get("character_svgs"):
        sg["character_svgs"] = svgs
        p.style_guide = sg
        db.commit()
    return {k: svgs[k] for k in ids if k in svgs}, [chars[k] for k in ids if k in chars], cost


def _shot_character_ids(p: Project, shot: Shot) -> list[str]:
    sg = p.style_guide or {}
    ids = (sg.get("shot_characters") or {}).get(str(shot.index), [])
    if not ids and shot.uses_character:
        ids = [c["id"] for c in sg.get("characters", [])]
    return ids


# ---------------------------------------------------------------- html_motion


def _render_scene(p: Project, sc: S.Scene, theme: str, svgs: dict[str, str], duration_ms: int,
                  extra_html: str = "", extra_css: str = "", probe: str | None = "fail",
                  profile: StyleProfile | None = None, qa_frames: list[float] | None = None,
                  time_scale: float = 1.0, shot_prompt: str = "") -> renderer.RenderResult:  # fmt: skip
    """Render on the content type's canvas with the brand theme + injected footer (Style Profile). The real screens
    the shot names (SCREEN[slug] in its prompt) are embedded for the mhScreen helpers."""
    profile = profile or _profile_for(p)
    cv = style.canvas(profile, p)
    scale = 2.0 if (not cv.is_short and p.resolution == "3840x2160") else 1.0
    screen_html = screens.embed_for(p, shot_prompt)[0]
    return renderer.render(
        html=S.character_templates(svgs) + screen_html + extra_html + sc.html + style.footer_html(profile, cv),
        css=extra_css + sc.css,
        js=GP.RUNTIME_JS + "\n" + icon_runtime() + "\n" + sc.js,
        theme_css=style.theme_css(profile, p, theme, cv),
        width=cv.stage_w, height=cv.stage_h, fps=p.fps, duration_ms=duration_ms, scale=scale,
        probe={"safe_zones": cv.safe_zones, "mode": probe} if probe else None, qa_frames=qa_frames, time_scale=time_scale,
    )  # fmt: skip


def _profile_for(p: Project) -> StyleProfile:
    with get_sessionmaker()() as db:
        prof = style.active(db)
        db.expunge(prof)
        return prof


def _screens_doc(p: Project, prompt: str) -> str:
    """Scene-writer instructions for the real screens this shot names (empty when it names none)."""
    used = screens.embed_for(p, prompt)[1]
    if not used:
        return ""
    rows = "; ".join(
        f"'{u['slug']}' = {u['title'].split(' - ')[0]} ({u['url']}), texts: "
        + (", ".join(f'"{t}"' for t in u["found"]) or "none (just show and scroll the page)")
        for u in used
    )
    return "\n\n" + GP.SCREENS_DOC.format(screens=rows)


def _lint(sc: S.Scene, profile: StyleProfile, theme: str, p: Project | None = None) -> list[str]:
    a = profile.animation_style or {}
    b = profile.brand or {}
    from app.services.generation.icons import icons
    from app.services.generation.lint import lint_icons

    pal, fonts, notebook = style.look_style(profile, p, theme)
    extra_colors = style.D.NOTEBOOK["colors"] + list(pal.values()) if notebook else []
    extra_fonts = list(fonts.values()) if notebook else []
    return lint_icons(sc, set(icons())) + lint_scene(
        sc,
        palette=list((a.get("palette") or {}).values()) + list(a.get("neutrals") or []) + extra_colors,
        allowed_fonts=(a.get("allowed_fonts") or ["Oswald", "Poppins", "JetBrains Mono", "Consolas"])
        + extra_fonts,
        theme=theme,
        story_palette=a.get("story_palette") or [],
        handle=(a.get("footer") or {}).get("right") or b.get("handle", ""),
        tagline=(a.get("footer") or {}).get("left", ""),
    )


def write_and_render(db: Session, p: Project, shot: Shot, take: Take, model: str, fallbacks: list[str], *,
                     brief: str, extra_html: str = "", extra_css: str = "") -> tuple[Path, Path | None]:  # fmt: skip
    """LLM writes the scene → static checks → render. One repair round for check OR render errors."""
    char_ids = _shot_character_ids(p, shot) if shot.theme == "story" else []
    svgs, chars, cost = ensure_characters(db, p, char_ids)
    previous = None
    if shot.depends_on_previous and shot.index > 0:
        prev = db.scalar(select(Shot).where(Shot.project_id == p.id, Shot.index == shot.index - 1))
        ptake = (
            _best_take(db, prev) if prev and prev.theme == shot.theme else None
        )  # only continue within a mode
        previous = ptake.code if ptake else None
    user = GP.scene_user(
        prompt=brief, duration_ms=shot.duration_ms, words=shot_words(db, shot), style_guide=p.style_guide or {},
        theme=shot.theme, characters=chars, previous=previous, feedback=take.feedback_note,
        transcript=shot.transcript_text,
    )  # fmt: skip
    profile = style.active(db)
    cv = style.canvas(profile, p)
    sg = p.style_guide or {}
    vocab_ids = (sg.get("shot_entities") or {}).get(str(shot.index), [])
    ents = [e for e in sg.get("entities", []) if not vocab_ids or e["id"] in vocab_ids] or sg.get(
        "entities", []
    )
    user += "\n\n" + GP.vocabulary_block(ents, sg.get("primary_mode")) if ents else ""
    messages = [{"role": "user", "content": user}]
    system = (
        GP.scene_system(shot.theme, cv.stage_w, cv.stage_h)
        + "\n\n"
        + style.animation_rules(profile, p, shot.theme, cv)
        + _screens_doc(p, shot.prompt)
        + (kits.scene_doc(p) if shot.theme != "story" else "")
    )
    take.prompt_used = user
    take.meta = {
        **(take.meta or {}),
        "style_profile_version": profile.version,
        "canvas": cv.label,
        "theme": shot.theme,
    }
    qa_on = bool((profile.animation_style or {}).get("qa_review", True))
    dur_s = shot.duration_ms / 1000
    qa_times = [round(dur_s * 0.35, 3), round(dur_s * 0.7, 3), round(max(0.0, dur_s - 1 / p.fps), 3)]
    logs: list[str] = []
    tech_fix_used = qa_fix_used = False
    fallback: renderer.RenderResult | None = None
    lint_issues: list[str] = []
    for _ in range(3):  # first draft · ≤1 technical fix · ≤1 vision-QA polish
        text, res = llm.chat(
            model, messages, system=system, fallbacks=fallbacks, max_tokens=SCENE_MAX_TOKENS, temperature=0.5
        )
        cost += res.cost_usd
        take.model = res.alias
        take.cost_usd = round(cost, 5)
        try:
            sc = S.parse(text)
            S.check(sc)  # security: always enforced
            lint_issues = _lint(sc, profile, shot.theme, p)
            if lint_issues and not tech_fix_used:
                raise S.SceneError("style lint: " + " | ".join(lint_issues))
            # before the technical fix is used, layout problems abort cheaply (no frames rendered)
            result = _render_scene(p, sc, shot.theme, svgs, shot.duration_ms, extra_html, extra_css,
                                   probe="warn" if tech_fix_used else "fail", profile=profile,
                                   qa_frames=qa_times if qa_on and not qa_fix_used else None,
                                   shot_prompt=shot.prompt)  # fmt: skip
        except (S.SceneError, renderer.RenderError) as e:
            elogs = getattr(e, "logs", [])
            logs += [f"{e}", *elogs]
            take.logs = logs[-60:]
            if fallback is not None:  # the QA polish broke the scene → keep the earlier good render
                logs.append("QA polish failed; kept the previous render")
                result = fallback
                break
            if tech_fix_used:
                raise GenerationError(f"scene failed after a fix attempt: {e}", logs) from e
            tech_fix_used = True
            messages += [
                {"role": "assistant", "content": text},
                {"role": "user", "content": GP.fix_user(str(e), elogs)},
            ]
            continue
        take.code = json.dumps(sc.as_dict())
        logs += result.info.get("logs", [])
        measured = list(result.info.get("layout_warnings") or [])
        reviewable = qa_on and bool(result.qa_frames)
        if not qa_fix_used and (reviewable or measured):
            verdict: dict = {"ok": True, "issues": [], "skipped": "frame review off"}
            if reviewable:
                verdict, qcost = vision_qa(
                    model, fallbacks, shot, ents, profile, result.qa_frames, style.look(p)
                )
                cost += qcost
                take.cost_usd = round(cost, 5)
            if measured:  # facts measured on the final frame outrank any model's opinion (or its absence)
                verdict = {**verdict, "ok": False, "measured": measured,
                           "issues": (measured + list(verdict.get("issues", [])))[:6]}  # fmt: skip
            take.meta = {**take.meta, "qa": verdict}
            if not verdict.get("ok", True) and verdict.get("issues"):
                qa_fix_used = True
                fallback = result
                messages += [{"role": "assistant", "content": text},
                             {"role": "user", "content": GP.qa_fix_user(verdict["issues"])}]  # fmt: skip
                continue
        break
    take.meta = {**(take.meta or {}), "render_s": result.info.get("render_s"), "timeline_s": result.info.get("timeline_s"),
                 "fix_rounds": int(tech_fix_used) + int(qa_fix_used), "lint": "pass" if not lint_issues else "warnings",
                 "lint_warnings": lint_issues, "layout_warnings": result.info.get("layout_warnings", [])}  # fmt: skip
    take.logs = logs[-60:]
    return result.video, result.thumb


# ---------------------------------------------------------------- text card (template, free)


# a quoted value: the closing quote is not followed by a letter, so apostrophes (isn't, Robin's) stay inside
_Q = (r"(?:(?<![A-Za-z])['‘]((?:[^'‘’\n]|['’](?=[A-Za-z]))+?)['’](?![A-Za-z])"  # 'Java isn't baggage.'
      r"|\"([^\"\n]+?)\"|“([^”\n]+?)”)")  # fmt: skip
_LABELLED = re.compile(r"([A-Za-z][A-Za-z -]{0,40}?)(?:\s+in\s+[^:'\"]{1,30})?:\s*" + _Q)
_QUOTED = re.compile(_Q)


def _val(groups: tuple) -> str:
    return next((g for g in groups if g), "")


_CARD_LINE = re.compile(r"^\s*(eyebrow|headline|sub|highlight)\s*:\s*(.+?)\s*$", re.I | re.M)


def card_fields(prompt: str) -> dict:
    """Text-card fields. Canonical form (written by the planner): `eyebrow:/headline:/sub:/highlight:` lines.
    Older free-text prompts: labelled quotes (Tag: '…', Headline: '…', Sub-line in Poppins: '…'), then the first
    two quoted strings. Never prose — instructions must not reach the screen."""
    f = {"eyebrow": "", "headline": "", "sub": "", "highlight": []}
    lines = {k.lower(): v for k, v in _CARD_LINE.findall(prompt)}
    if lines.get("headline"):
        f.update({k: lines.get(k, "") for k in ("eyebrow", "headline", "sub")})
        f["highlight"] = [w.strip() for w in lines.get("highlight", "").split(",") if w.strip()]
        return f
    for label, *vals in _LABELLED.findall(prompt):
        lab, val = label.lower(), _val(vals)
        key = ("sub" if any(k in lab for k in ("sub", "second", "meta line", "subtitle")) else
               "eyebrow" if any(k in lab for k in ("tag", "eyebrow", "kicker", "label")) else "headline")  # fmt: skip
        if not f[key]:
            f[key] = val.strip()
    if not f["headline"]:
        quoted = [_val(q).strip() for q in _QUOTED.findall(prompt)]
        f["headline"] = quoted[0] if quoted else ""
        f["sub"] = f["sub"] or (quoted[1] if len(quoted) > 1 else "")
    return f


def _highlighted(text: str, words: list[str]) -> str:
    out = htmllib.escape(text)
    for w in sorted(words, key=len, reverse=True):
        if w:
            out = re.sub(
                rf"(?i)\b({re.escape(htmllib.escape(w))})\b", r'<span class="hl">\1</span>', out, count=1
            )
    return out


def text_card_scene(shot: Shot) -> S.Scene:
    f = card_fields(shot.prompt)
    title = f["headline"] or " ".join(shot.transcript_text.split()[:7]).rstrip(",.;:") or "…"
    sub, eyebrow = f["sub"], f["eyebrow"]
    size = "xl" if len(title) <= 26 else "lg" if len(title) <= 44 else ""
    e = htmllib.escape
    html = f"""<div class="mh-bg"></div><div class="mh-glow" style="left:510px;top:90px"></div>
<div class="center tc col gap-24" id="card" style="width:calc(var(--stage-w) - 2*var(--safe-x) - 160px);align-items:center">
  {f'<div class="mh-eyebrow" id="eb" style="font-size:26px">{e(eyebrow)}</div>' if eyebrow else ""}
  <div class="mh-title {size}" id="tt" style="text-wrap:balance">{_highlighted(title, f["highlight"])}</div>
  {f'<div class="mh-sub" id="sb" style="font-size:36px;text-wrap:balance">{_highlighted(sub, f["highlight"])}</div>' if sub else ""}
</div>"""
    beats = ["tl.fromTo('#card', {scale:1}, {scale:1.035, duration:D, ease:'none'}, 0);"]
    if eyebrow:
        beats.append(
            "tl.from('#eb', {opacity:0, y:16, filter:'blur(6px)', duration:.6, ease:'power3.out'}, .1);"
        )
    beats.append(
        "tl.from('#tt', {opacity:0, y:34, filter:'blur(10px)', duration:.9, ease:'power3.out'}, .2);"
    )
    if sub:
        beats.append(
            "tl.from('#sb', {opacity:0, y:20, filter:'blur(6px)', duration:.7, ease:'power3.out'}, .7);"
        )
    js = (f"const tl = gsap.timeline(); window.__scene = tl;\nconst D = {shot.duration_ms / 1000:.3f};\n"
          + "\n".join(beats) + "\ntl.set({}, {}, D);")  # fmt: skip
    return S.Scene(html=html, css="", js=js)


def template_ctx(db: Session, p: Project, shot: Shot) -> T.Ctx:
    from app.services.generation.icons import icons

    cv = style.canvas(style.active(db), p)
    ents = {e["id"]: e for e in (p.style_guide or {}).get("entities", [])}
    return T.Ctx(w=cv.stage_w, h=cv.stage_h, short=cv.is_short, zones=cv.safe_zones,
                 duration=shot.duration_ms / 1000, words=shot_words(db, shot), entities=ents,
                 icons=frozenset(icons()))  # fmt: skip


def _template_theme(shot: Shot) -> str:
    """Templates and text cards take the shot's explainer mode (flow → the blueprint look); story projects keep the
    brand kit for them."""
    return "tech" if shot.theme == "story" else shot.theme


def template_scene(db: Session, p: Project, shot: Shot) -> S.Scene:
    parsed = T.parse(shot.prompt)
    if parsed is None:
        raise GenerationError("not a template shot")
    try:
        return T.build(parsed[0], parsed[1], template_ctx(db, p, shot))
    except T.TemplateError as ex:
        raise GenerationError(f"{ex} — fix the shot's JSON and generate again") from ex


# ---------------------------------------------------------------- a_roll (passthrough)


def a_roll_clip(db: Session, p: Project, shot: Shot, work: Path) -> Path:
    cam = latest_asset(db, p.id, AssetKind.facecam_final)
    if cam is None:
        raise GenerationError("a_roll needs a face-cam video")
    cv = style.canvas(style.active(db), p)
    if cv.is_short:  # shorts: face segments fill the vertical frame
        w, h = cv.export_w, cv.export_h
    else:
        w, h = (3840, 2160) if p.resolution == "3840x2160" else (1920, 1080)
    out = work / "aroll.mp4"
    dur = shot.duration_ms / 1000
    _ffmpeg("-ss", f"{shot.start_ms / 1000:.3f}", "-i", str(get_storage().path(cam.storage_key)), "-t", f"{dur:.3f}",
            "-vf", f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={p.fps},"
                   f"tpad=stop_mode=clone:stop_duration={dur:.3f},format=yuv420p",
            "-frames:v", str(round(dur * p.fps)), "-an", "-c:v", "libx264", "-crf", "16", "-preset", "medium", str(out))  # fmt: skip
    return out


# ---------------------------------------------------------------- image (+ animated push-in / callouts)


def image_scene(
    db: Session, p: Project, shot: Shot, take: Take, route: routing.Resolved, work: Path
) -> tuple[Path, Path | None]:
    sg = p.style_guide or {}
    chars = {c["id"]: c for c in sg.get("characters", [])}
    who = "; ".join(
        f"{chars[c]['name']}: {chars[c]['description']}" for c in _shot_character_ids(p, shot) if c in chars
    )
    art = ("Flat 2D vector cartoon illustration, clean dark outlines, soft shading, warm friendly mood, soft teal "
           "palette" if shot.theme == "story" else
           "Polished cinematic digital illustration, deep navy and electric blue palette, soft glow")  # fmt: skip
    prompt = (
        f"{art}. {shot.prompt}. {('Characters: ' + who) if who else ''} Widescreen 16:9. No text, no letters."
    )
    if take.feedback_note:
        prompt += f" Revision feedback: {take.feedback_note}"
    img, res = llm.generate_image(
        route.model or "image-gen", prompt, size="1536x1024", fallbacks=route.fallbacks
    )
    take.cost_usd = round(take.cost_usd + res.cost_usd, 5)
    take.model = res.alias
    src = work / "img.bin"
    src.write_bytes(img)
    jpg = work / "img.jpg"
    _ffmpeg(
        "-i",
        str(src),
        "-vf",
        "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080",
        "-q:v",
        "3",
        str(jpg),
    )
    data = base64.b64encode(jpg.read_bytes()).decode()
    extra_css = (
        f"#mh-image{{position:absolute;inset:0;background:url(data:image/jpeg;base64,{data}) center/cover}}"
    )
    brief = (f"{shot.prompt}\n\nAn AI illustration already fills the stage as the element #mh-image (do not recreate "
             "it, do not add a background). Animate a slow camera push-in on #mh-image (scale 1 → 1.12, toward the "
             "subject) and add 1–3 tasteful animated callouts (labels, bubbles, badges, sparkles) synced to the words.")  # fmt: skip
    return write_and_render(db, p, shot, take, route.route.llm_model or "code-llm", [], brief=brief,
                            extra_html='<div id="mh-image"></div>', extra_css=extra_css)  # fmt: skip


# ---------------------------------------------------------------- orchestration


def _best_take(db: Session, shot: Shot) -> Take | None:
    if shot.accepted_take_id:
        t = db.get(Take, shot.accepted_take_id)
        if t and t.status == "done":
            return t
    done = [t for t in shot.takes if t.status == "done" and t.kind == "final"]
    return done[-1] if done else None


TIME_SCALE = (
    0.5,
    2.0,
)  # a re-timed scene plays at most twice as fast / half as fast; past that it holds or cuts


def source_scene(db: Session, p: Project, shot: Shot, take: Take) -> tuple[S.Scene, str, float, Take] | None:
    """A language version (Hinglish) re-uses the English shot's finished scene: same code, played faster or slower
    so it fits this shot's narration — no AI call. Only while the shot is unchanged (same prompt and type) and the
    take has no feedback note; an edited shot is generated normally."""
    if not p.source_project_id or take.feedback_note:
        return None
    sid = ((p.plan_meta or {}).get("source_shots") or {}).get(str(shot.id))
    src = db.get(Shot, uuid.UUID(sid)) if sid else None
    if (
        src is None
        or src.prompt != shot.prompt
        or src.visual_type != shot.visual_type
        or src.theme != shot.theme
    ):
        return None
    t = _best_take(db, src)
    if t is None or not t.code:
        return None
    templated = (T.parse(src.prompt) is not None
                 or routing.resolve(src.visual_type, src.override_model).generator == "template")  # fmt: skip
    k = min(max(src.duration_ms / max(shot.duration_ms, 1), TIME_SCALE[0]), TIME_SCALE[1])
    return S.Scene(**json.loads(t.code)), _template_theme(src) if templated else src.theme, round(k, 4), t


def queue_shot(db: Session, shot: Shot, note: str | None = None, keep_seed: bool = False) -> Take:
    """Create the next Take (pending) and mark the shot queued. The worker fills it in."""
    attempt = max((t.attempt for t in shot.takes), default=0) + 1
    last = shot.takes[-1] if shot.takes else None
    seed = last.seed if (keep_seed and last) else uuid.uuid4().int % 2_000_000_000
    route = routing.resolve(shot.visual_type, shot.override_model)
    take = Take(shot_id=shot.id, attempt=attempt, generator=route.generator, seed=seed,
                feedback_note=(note or "").strip() or None, status="pending")  # fmt: skip
    db.add(take)
    shot.state, shot.error = ShotState.queued, None
    db.flush()
    return take


PAUSED = "Paused"


def pause_project(db: Session, project_id) -> int:
    """Stop a project's queued shots from starting: their pending takes are closed (the worker skips a take that is
    no longer pending) and the shots go back to planned, so Generate resumes them. Shots already rendering finish."""
    n = 0
    for s in db.scalars(select(Shot).where(Shot.project_id == project_id, Shot.state == ShotState.queued)):
        for t in s.takes:
            if t.status == "pending":
                t.status, t.error = "failed", PAUSED
        s.state, s.error = ShotState.planned, None
        n += 1
    db.flush()
    return n


# reasoning models (DeepSeek V4, o-series) spend hidden tokens; 16k cut complex scenes off
SCENE_MAX_TOKENS = 32000
INTERRUPTED = "Interrupted (worker or Docker restarted). Generate again."


def recover_interrupted() -> int:
    """Worker boot: a take still 'running' belongs to a worker that died (single generation worker), so it can
    never finish. Fail it so the shot doesn't show 'generating' forever. 'pending' takes stay: their task is
    still in the durable queue and will run."""
    with get_sessionmaker()() as db:
        stuck = db.scalars(select(Take).where(Take.status == "running")).all()
        for t in stuck:
            t.status, t.error = "failed", INTERRUPTED
            shot = db.get(Shot, t.shot_id)
            if shot.state in (ShotState.generating, ShotState.queued):
                shot.state, shot.error = ShotState.failed, INTERRUPTED
        db.commit()
        return len(stuck)


def run_take(take_id: str) -> None:
    """Worker entry point. All state transitions are persisted (crash-safe)."""
    tid = uuid.UUID(take_id)
    with get_sessionmaker()() as db:
        take = db.get(Take, tid)
        if take is None or take.status in ("done", "failed"):  # done, or cancelled / interrupted
            return
        shot = db.get(Shot, take.shot_id)
        p = db.get(Project, shot.project_id)
        route = routing.resolve(shot.visual_type, shot.override_model)
        take.status, shot.state = "running", ShotState.generating
        db.commit()

        feedback = take.feedback_note or ""
        reuse = source_scene(db, p, shot, take) if route.generator in ("html_animation", "template") else None
        if reuse:
            feedback += f"|reuse:{reuse[3].id}:{reuse[2]}"  # its own cache entry: same code, different timing
        look = style.look(p)  # a notebook take is its own cache entry (brand keys stay as they were)
        key = cache_key(visual_type=shot.visual_type, model=route.model,
                        prompt=shot.prompt + "|" + shot.theme + ("" if look == "brand" else "|" + look),
                        style_version=int((p.style_guide or {}).get("version", 0)), refs_hash="",
                        seed=take.seed, duration_ms=shot.duration_ms, resolution=p.resolution,
                        extra=f"{route.generator}|{feedback}|{shot.start_ms}|{p.content_type}|sp{p.style_profile_version}"
                                f"|{style.active(db).version}")  # fmt: skip
        take.cache_key = key
        hit = db.scalar(select(Take).where(Take.cache_key == key, Take.status == "done", Take.id != take.id))
        if hit and hit.storage_key and get_storage().exists(hit.storage_key):
            take.storage_key, take.thumb_key, take.code = hit.storage_key, hit.thumb_key, hit.code
            take.meta = {**hit.meta, "cache_hit_of": str(hit.id)}
            take.model, take.cost_usd, take.status = hit.model, 0.0, "done"
            shot.state = ShotState.review
            db.commit()
            return

        try:
            with tempfile.TemporaryDirectory(dir=_work_root()) as wd:
                work = Path(wd)
                if reuse:  # language version: the English scene, re-timed (no AI call)
                    sc, theme, k, src_take = reuse
                    take.model = "reuse:" + (src_take.model or "")
                    take.code = json.dumps(sc.as_dict())
                    svgs = (p.style_guide or {}).get("character_svgs") or {}
                    r = _render_scene(
                        p,
                        sc,
                        theme,
                        svgs,
                        shot.duration_ms,
                        probe="warn",
                        time_scale=k,
                        shot_prompt=shot.prompt,
                    )
                    take.meta = {**(take.meta or {}), "reused_take": str(src_take.id), "time_scale": k,
                                 "render_s": r.info.get("render_s")}  # fmt: skip
                    video, thumb = r.video, r.thumb
                elif route.generator == "html_animation" and T.parse(shot.prompt):
                    take.model = "template:" + T.parse(shot.prompt)[0]  # deterministic, no AI call
                    sc = template_scene(db, p, shot)
                    take.code = json.dumps(sc.as_dict())
                    r = _render_scene(p, sc, _template_theme(shot), {}, shot.duration_ms, probe="warn")
                    take.meta = {**(take.meta or {}), "template": take.model[9:], "render_s": r.info.get("render_s"),
                                 "layout_warnings": r.info.get("layout_warnings", [])}  # fmt: skip
                    video, thumb = r.video, r.thumb
                elif route.generator == "html_animation":
                    video, thumb = write_and_render(
                        db, p, shot, take, route.model, route.fallbacks, brief=shot.prompt
                    )
                elif route.generator == "template":
                    take.model = "template"
                    sc = text_card_scene(shot)
                    take.code = json.dumps(sc.as_dict())
                    r = _render_scene(p, sc, _template_theme(shot), {}, shot.duration_ms, probe="warn")
                    video, thumb = r.video, r.thumb
                elif route.generator == "passthrough":
                    take.model = "facecam"
                    video = a_roll_clip(db, p, shot, work)
                    thumb = _thumb_from(video, work / "t.jpg", shot.duration_ms / 2000)
                elif route.generator in ("image", "video"):
                    if route.generator == "video":
                        img_route = routing.resolve("still_image")
                        take.meta = {
                            **(take.meta or {}),
                            "video_fallback": "keyframe image + motion (no video model yet)",
                        }
                        video, thumb = image_scene(db, p, shot, take, img_route, work)
                    else:
                        video, thumb = image_scene(db, p, shot, take, route, work)
                else:
                    raise GenerationError(f"generator {route.generator} not available")
                local_v = work / "out.mp4"
                shutil.move(str(video), local_v)
                local_t = None
                if thumb:
                    local_t = work / "out.jpg"
                    shutil.move(str(thumb), local_t)
                _store(db, p, take, local_v, local_t)
            take.status, take.error = "done", None
            shot.state, shot.error = ShotState.review, None
            db.commit()
        except LLMError as e:
            db.rollback()
            _fail(tid, e, {ErrorKind.budget: ShotState.paused_budget,
                           ErrorKind.content_policy: ShotState.needs_edit}.get(e.kind, ShotState.failed))  # fmt: skip
        except Exception as e:  # noqa: BLE001
            log.exception("take %s failed", take_id)
            db.rollback()
            _fail(tid, e, ShotState.failed, getattr(e, "logs", None))


def _fail(take_id: uuid.UUID, err: Exception, state: str, logs: list[str] | None = None) -> None:
    with get_sessionmaker()() as db:
        take = db.get(Take, take_id)
        shot = db.get(Shot, take.shot_id)
        msg = f"{type(err).__name__}: {err}"[:4000]
        take.status, take.error = "failed", msg
        if logs:
            take.logs = (take.logs or []) + logs[-40:]
        shot.state, shot.error = state, msg
        db.commit()


def _work_root() -> Path:
    d = get_storage().root / "tmp"
    d.mkdir(parents=True, exist_ok=True)
    return d


def standalone_html(db: Session, take: Take) -> str:
    """The take's scene as a self-contained auto-playing HTML file (same brand theme, footer, characters)."""
    shot = db.get(Shot, take.shot_id)
    p = db.get(Project, shot.project_id)
    if not take.code:
        raise GenerationError("this take has no scene source")
    sc = S.Scene(**json.loads(take.code))
    profile = style.active(db)
    cv = style.canvas(profile, p)
    svgs = (p.style_guide or {}).get("character_svgs", {}) if shot.theme == "story" else {}
    return renderer.standalone(
        html=S.character_templates(svgs) + screens.embed_for(p, shot.prompt)[0] + sc.html
        + style.footer_html(profile, cv), css=sc.css,
        js=GP.RUNTIME_JS + "\n" + icon_runtime() + "\n" + sc.js, theme_css=style.theme_css(profile, p, shot.theme, cv),
        width=cv.stage_w, height=cv.stage_h, title=f"{p.name} — shot {shot.index + 1}",
    )  # fmt: skip


_BLIND = re.compile(  # explicit "I can't see it" phrasings only — never a genuine layout issue
    r"\b(cannot|can't|can not|unable to|don't|do not|am not able to) (see|view|access) (the |any |your )?"
    r"(attached )?(image|frame|picture|screenshot)s?"
    r"|\b(image|frame|picture|screenshot)s? (was|were|is|are)(n't| not) (attached|provided|visible|included|shared)"
    r"|\bno (frame |video )?(image|frame|picture|screenshot)s? (is |are |was |were )?"
    r"(attached|provided|visible|included|shared)",
    re.I,
)


def vision_qa(model: str, fallbacks: list[str], shot: Shot, entities: list[dict], profile: StyleProfile,
              frames: list[Path], look: str = "brand") -> tuple[dict, float]:  # fmt: skip
    """The code LLM looks at frames of its own render and judges them against a checklist."""
    look_note = ("Look: NOTEBOOK — light cream graph paper with a red margin line, navy ink, slab-serif headlines, "
                 "red-pen notes is CORRECT for this video (not the navy brand background).\n"
                 if look == "notebook" else "")  # fmt: skip
    parts: list[dict] = [{"type": "text", "text": (
        f"Narration: “{shot.transcript_text}”\nBrief: {shot.prompt[:3000]}\nMode: {shot.theme}\n{look_note}"
        + (GP.vocabulary_block(entities, None) if entities else ""))}]  # fmt: skip
    for f in frames:
        b64 = base64.b64encode(f.read_bytes()).decode()
        parts.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
    try:
        text, res = llm.chat(model, [{"role": "user", "content": parts}], system=GP.QA_SYSTEM, fallbacks=fallbacks,
                             max_tokens=1500, temperature=0.1)  # fmt: skip
        from app.services.planner import extract_json

        if _BLIND.search(text):  # a text-only model "reviewing" frames it never saw: its verdict is invented
            log.warning("vision QA skipped: %s can't see images", res.alias)
            return {"ok": True, "skipped": f"{res.alias} cannot see images"}, res.cost_usd
        v = extract_json(text)
        verdict = {
            "ok": bool(v.get("ok", True)),
            "score": v.get("score"),
            "issues": [str(i) for i in v.get("issues", [])][:5],
        }
        return verdict, res.cost_usd
    except LLMError as e:
        # e.g. a text-only fallback model can't take images: skip QA, keep the render
        if e.kind == ErrorKind.invalid:
            log.warning("vision QA skipped (model can't review images?): %s", e)
            return {"ok": True, "skipped": str(e)[:200]}, 0.0
        raise
    except Exception as e:  # noqa: BLE001 — QA must never block a usable render
        log.warning("vision QA skipped: %s", e)
        return {"ok": True, "skipped": str(e)[:200]}, 0.0
    finally:
        for f in frames:
            f.unlink(missing_ok=True)
