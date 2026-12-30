"""Active Style Profile access, versioning, canvas geometry and prompt/CSS rendering from the profile."""

from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, object_session

from app.models import Asset, AssetKind, Project
from app.models.style import CoveredTopic, StyleProfile
from app.services.style import defaults as D

FIELDS = ["language", "brand", "voice_rules", "judge_rubric", "audience_default", "presets", "animation_style",
          "layout", "caption_formula", "reply_framework"]  # fmt: skip
THEMES_DIR = Path(__file__).resolve().parent.parent / "generation" / "themes"
EXPLAIN_MODES = ["tech", "flow", "lecture", "sketch", "scenario", "story"]


def as_dict(p: StyleProfile) -> dict:
    return {"id": str(p.id), "version": p.version, "is_active": p.is_active, "note": p.note,
            "created_at": p.created_at.isoformat() if p.created_at else None, **{f: getattr(p, f) for f in FIELDS}}  # fmt: skip


def ensure_seeded(db: Session) -> None:
    if db.scalar(select(func.count()).select_from(StyleProfile)) == 0:
        db.add(
            StyleProfile(
                version=1, is_active=True, note="Seeded Simplify AI defaults (v2.1)", **D.default_profile()
            )
        )
    if db.scalar(select(func.count()).select_from(CoveredTopic)) == 0:
        for title, pillar, ctype, status in D.SEED_TOPICS:
            db.add(CoveredTopic(title=title, pillar=pillar, content_type=ctype, status=status))
    db.commit()
    _upgrade_explain_modes(db)
    _upgrade_consistency(db)


def _upgrade_consistency(db: Session) -> None:
    """v3 defaults: scenario mode, cartoon story off, mode cap, vision QA, face cam always on (new version)."""
    cur = db.scalar(select(StyleProfile).where(StyleProfile.is_active.is_(True)))
    if cur is None or "enabled_modes" in (cur.animation_style or {}):
        return
    a = dict(cur.animation_style or {})
    a["explain_modes"] = {
        **D.EXPLAIN_MODES,
        **{k: v for k, v in a.get("explain_modes", {}).items() if k != "story"},
    }
    a["explain_modes"]["story"] = D.EXPLAIN_MODES["story"]
    a.update(enabled_modes=D.ENABLED_MODES, max_modes_per_video=3, qa_review=True)
    lay = {
        **(cur.layout or {}),
        "facecam_circle_shorts": "composite",
        "facecam_ring": {"glow": True, "width_px": 4},
    }
    save_version(
        db,
        {"animation_style": a, "layout": lay},
        "Consistency: scenario mode, cartoon off, max 3 modes, vision QA, face cam always on",
    )


def _upgrade_explain_modes(db: Session) -> None:
    """Existing installs: add the explanation modes (from the new reference samples) as a NEW profile version,
    keeping every user edit."""
    cur = db.scalar(select(StyleProfile).where(StyleProfile.is_active.is_(True)))
    if cur is None or "explain_modes" in (cur.animation_style or {}):
        return
    a = dict(cur.animation_style or {})
    a["explain_modes"] = D.EXPLAIN_MODES
    a["allowed_fonts"] = sorted(set(a.get("allowed_fonts", [])) | {"Caveat"})
    a["fonts"] = {**a.get("fonts", {}), "handwriting": "Caveat"}
    save_version(
        db, {"animation_style": a}, "Added explanation modes: tech · flow · lecture · sketch · story"
    )


def active(db: Session) -> StyleProfile:
    p = db.scalar(select(StyleProfile).where(StyleProfile.is_active.is_(True)))
    if p is None:
        ensure_seeded(db)
        p = db.scalar(select(StyleProfile).where(StyleProfile.is_active.is_(True)))
    return p


def save_version(db: Session, data: dict, note: str = "") -> StyleProfile:
    """Every save creates a new version and activates it (old versions stay for history/rollback)."""
    if data.get("language", "en") != "en":
        raise ValueError("language is locked to 'en'")
    cur = active(db)
    merged = {f: data.get(f, getattr(cur, f)) for f in FIELDS}
    nxt = (db.scalar(select(func.max(StyleProfile.version))) or 0) + 1
    db.execute(update(StyleProfile).values(is_active=False))
    p = StyleProfile(version=nxt, is_active=True, note=note[:300], **merged)
    db.add(p)
    db.commit()
    return p


def activate(db: Session, version: int) -> StyleProfile:
    p = db.scalar(select(StyleProfile).where(StyleProfile.version == version))
    if p is None:
        raise ValueError("unknown version")
    db.execute(update(StyleProfile).values(is_active=False))
    p.is_active = True
    db.commit()
    return p


# ---------------------------------------------------------------- canvas / layout per content type


@dataclass
class Canvas:
    stage_w: int  # the animation stage (what scenes are authored on)
    stage_h: int
    export_w: int  # the final frame
    export_h: int
    offset_y: int  # where the stage sits inside the export frame (shorts 3:4)
    is_short: bool
    safe_zones: list[dict]  # areas to keep free of important content (stage coordinates)
    footer: bool
    facecam_circle: str | None  # composite | leave_space | None

    @property
    def label(self) -> str:
        return f"{self.stage_w}×{self.stage_h}"


def is_short(content_type: str | None) -> bool:
    return (content_type or "long_form") != "long_form"


def has_facecam(project: Project) -> bool:
    """Whether the creator recorded a talking-head video for this project. Without one the video is faceless: no
    circle is composited and no corner is kept clear for it. A project not bound to a session counts as having one
    (the layout that keeps the corner clear is the safe default)."""
    db = object_session(project)
    if db is None or project.id is None:
        return True
    return db.scalar(select(func.count()).select_from(Asset).where(
        Asset.project_id == project.id, Asset.kind.in_([AssetKind.facecam, AssetKind.facecam_final]))) > 0  # fmt: skip


def canvas(profile: StyleProfile, project: Project) -> Canvas:
    lay = profile.layout or {}
    face = has_facecam(project)
    footer = bool(lay.get("footer_on_animations", True)) and bool(
        (profile.animation_style or {}).get("footer", {}).get("enabled", True)
    )
    if is_short(project.content_type):
        ew, eh = lay.get("shorts_export", [1080, 1920])
        cam = lay.get("facecam_circle_shorts", "composite")
        cam = None if cam == "off" or not face else cam
        if lay.get("shorts_canvas_aspect", "3:4") == "9:16":
            # full-frame canvas: the face-cam circle sits over the animation → keep its corner clear
            zones = ([{"name": "face-cam circle (bottom-right)", "x": ew - 330, "y": eh - 420, "w": 330, "h": 420}]
                     if cam else [])  # fmt: skip
            return Canvas(ew, eh, ew, eh, 0, True, zones, footer, cam)
        sh = round(ew * 4 / 3)
        # 3:4 canvas: the circle lives in the bottom band below the canvas → no zone inside the animation
        return Canvas(ew, sh, ew, eh, (eh - sh) // 2, True, [], footer, cam)
    w, h = (1920, 1080)
    sa = lay.get("facecam_safe_area", {"w_pct": 22, "h_pct": 22})
    zw, zh = round(w * sa["w_pct"] / 100), round(h * sa["h_pct"] / 100)
    if not face:  # faceless: the visuals use the whole frame
        return Canvas(w, h, w, h, 0, False, [], footer, None)
    zones = [{"name": "face-cam circle (bottom-right)", "x": w - zw, "y": h - zh, "w": zw, "h": zh}]
    return Canvas(w, h, w, h, 0, False, zones, footer, lay.get("facecam_circle", "composite"))


def look(project: Project | None) -> str:
    """The video's look from its creative direction: "brand" (dark navy) or "notebook" (light paper). Without a
    chosen look every video is "brand"; a Short's look is chosen per script by its direction (decision #198)."""
    if project is not None and (fixed := D.series_of(getattr(project, "name", None)).get("look")):
        return fixed  # a series keeps its look (decision #201)
    v = ((project.direction if project is not None else None) or {}).get("look")
    if v in D.LOOKS:
        return v
    return "brand"


def look_style(
    profile: StyleProfile, project: Project | None, theme: str = "tech"
) -> tuple[dict, dict, bool]:
    """(palette, fonts, is_notebook) for the shot: the notebook remaps the pillar colours to inks that read on
    paper. The legacy cartoon "story" theme keeps its own look."""
    a = profile.animation_style or {}
    if theme != "story" and look(project) == "notebook":
        return D.NOTEBOOK["palette"], D.NOTEBOOK["fonts"], True
    return a.get("palette", {}), a.get("fonts", {}), False


def accent(profile: StyleProfile, project: Project, theme: str | None = None) -> str:
    """The pillar colour. With a theme: the colour scenes use in the video's look (covers and captions keep the
    brand colour, so they pass no theme)."""
    pal = (
        look_style(profile, project, theme)[0]
        if theme
        else (profile.animation_style or {}).get("palette", {})
    )
    return pal.get(project.pillar or "series", pal.get("series", "#48cae4"))


# ---------------------------------------------------------------- CSS + footer rendered from the profile


def theme_css(
    profile: StyleProfile, project: Project, theme: str, cv: Canvas, *, brand_only: bool = False
) -> str:
    """brand_only: the dark brand kit whatever the video's look (cover thumbnails keep their tested design)."""
    a = profile.animation_style or {}
    bg = a.get("background", {})
    pal, fonts, notebook = look_style(profile, None if brand_only else project, theme)
    head_fallback = "'Noto Serif',serif" if notebook else "sans-serif"
    head = (
        f":root{{--accent:{pal.get(project.pillar or 'series', pal.get('series', '#48cae4'))};"
        f"--warn:{pal.get('warning', '#f4a261')};"
        f"--good:{pal.get('success', '#2dd4a7')};--growth:{pal.get('growth', '#e63946')};"
        f"--series:{pal.get('series', '#48cae4')};--tools:{pal.get('tools', '#9d4edd')};"
        f"--advice:{pal.get('advice', '#3a86ff')};--bg-from:{bg.get('from', '#0a1626')};--bg-to:{bg.get('to', '#060b14')};"
        f"--grid:{bg.get('grid_px', 54)}px;--grid-color:{bg.get('grid_color', 'rgba(72,202,228,.07)')};"
        f"--f-head:'{fonts.get('headline', 'Oswald')}',{head_fallback};--f-body:'{fonts.get('body', 'Poppins')}',sans-serif;"
        f"--f-mono:'{fonts.get('mono', 'JetBrains Mono')}',monospace;"
        f"--f-code:'{fonts.get('code', 'Consolas')}','JetBrains Mono',monospace;"
        f"--stage-w:{cv.stage_w}px;--stage-h:{cv.stage_h}px;--safe-x:{72 if cv.is_short else 120}px;"
        f"--safe-top:{80 if cv.is_short else 90}px}}\n"
    )
    name = "story" if theme == "story" else "brand"
    css = (THEMES_DIR / f"{name}.css").read_text("utf-8")
    mode = THEMES_DIR / "modes" / f"{theme}.css"  # flow / lecture / sketch build on the brand kit
    if theme in EXPLAIN_MODES and mode.exists():
        css += "\n" + mode.read_text("utf-8")
    css += "\n" + (THEMES_DIR / "footer.css").read_text("utf-8")
    if notebook:  # last, so it re-skins the kit, the mode and the template stylesheet
        css += "\n" + (THEMES_DIR / "looks" / "notebook.css").read_text("utf-8")
    if not brand_only and theme != "story":  # the series' subject kit (direction.kit)
        from app.services.generation import kits

        css += "\n" + kits.css(project)
    return head + css


def footer_html(profile: StyleProfile, cv: Canvas) -> str:
    if not cv.footer:
        return ""
    f = (profile.animation_style or {}).get("footer", {})
    import html as h

    # long-form: the right-hand handle ends before the face-cam circle zone so they never collide
    right_pad = (cv.safe_zones[0]["w"] + 24) if cv.safe_zones else (40 if cv.is_short else 60)
    return (f'<div class="mh-footer" style="right:{right_pad}px"><span class="l">{h.escape(f.get("left", ""))}</span>'
            f'<span class="r">{h.escape(f.get("right", ""))}</span></div>')  # fmt: skip


# ---------------------------------------------------------------- prompt text from the profile


def preset(profile: StyleProfile, content_type: str | None) -> dict:
    return (profile.presets or {}).get(content_type or "long_form", {})


def planner_brief(profile: StyleProfile, project: Project, has_facecam: bool) -> str:
    b, ps = profile.brand or {}, preset(profile, project.content_type)
    cv = canvas(profile, project)
    pillar = (b.get("pillars", {}).get(project.pillar or "", {}) or {}).get("label", project.pillar or "—")
    lines = [
        f"Brand: {b.get('name')} — “{b.get('tagline')}” ({b.get('handle')}). Language: English only.",
        f"Content type: {ps.get('label', project.content_type)} · pillar: {pillar} · audience: {project.audience_level}"
        f" · topic kind: {project.topic_kind or '—'}",
        f"Preset rules: {ps.get('rules', '')}",
        "Visual rules: " + " ".join((profile.animation_style or {}).get("rules", [])),
        _modes_brief(profile),
    ]
    if cv.is_short and has_facecam:
        lines.append(f"SHORTS layout: animation canvas {cv.label} fills the frame. The creator's face cam is a small"
                     " circle that stays on screen the whole time (composited separately) — never plan a_roll for"
                     " animation segments; a_roll only for genuine talking-to-camera moments.")  # fmt: skip
    elif cv.is_short:
        lines.append(f"SHORTS layout: animation canvas {cv.label} fills the frame.")
    elif has_facecam:
        lines.append("LONG-FORM layout: the full frame always shows visuals. NEVER plan a_roll shots — the face cam is a"
                     " persistent small circle bottom-right, not a shot. Keep the bottom-right 22%×22% free of"
                     " important content in every visual.")  # fmt: skip
    else:
        lines.append("LONG-FORM layout: the full frame always shows visuals.")
    if not has_facecam:
        lines.append("FACELESS video: there is no face cam and no talking head anywhere. Never plan a_roll shots. The"
                     " visuals use the WHOLE frame (no corner to keep clear) and carry the video on their own, so keep"
                     " every moment visually rich and changing with the narration.")  # fmt: skip
    return "\n".join(lines)


def animation_rules(profile: StyleProfile, project: Project, theme: str, cv: Canvas) -> str:
    a = profile.animation_style or {}
    pal, fonts, notebook = look_style(profile, project, theme)
    zones = (
        "; ".join(f"{z['name']}: x≥{z['x']}, y≥{z['y']} ({z['w']}×{z['h']})" for z in cv.safe_zones) or "none"
    )
    entry = a.get("entry", {}).get("stagger_total_s", [4, 6])
    return "\n".join([
        f"## Brand style (Style Profile v{profile.version}) — follow exactly",
        f"- Stage: {cv.stage_w}×{cv.stage_h} px, fixed, absolute positioning. "
        + ("Vertical SHORTS canvas: stack content vertically, big type, full-canvas animation, no face." if cv.is_short
           else "Landscape long-form."),  # fmt: skip
        f"- Accent colour for this video (pillar): {accent(profile, project, theme)} (CSS var --accent). Warnings "
        f"{pal.get('warning')} (--warn), success {pal.get('success')} (--good). Other pillar colours: "
        f"series {pal.get('series')}, growth {pal.get('growth')}, tools {pal.get('tools')}, advice {pal.get('advice')}."
        + (" Plus the notebook colours below." if notebook else " Neutrals: white/greys/navy only.")
        + " NO other colours.",
        f"- Fonts: headlines {fonts.get('headline')} (var(--f-head)), body {fonts.get('body')}"
        f" (var(--f-body)), meta labels {fonts.get('mono')} (var(--f-mono)), code "
        f"{fonts.get('code')} (var(--f-code))"
        + (f", handwritten notes {fonts.get('handwriting')} (.nb-hand)" if notebook else "") + ". No other fonts.",
        f"- Entry: staggered over the first {entry[0]}–{entry[1]} s, each element landing on its spoken word, then HOLD"
        " the final frame.",
        *[f"- {r}" for r in a.get("rules", [])],
        f"- Keep these zones completely EMPTY (checked automatically): {zones}.",
        ("- A brand footer is added automatically along the bottom edge: keep the bottom 80 px free and never draw"
         " your own footer, handle or watermark." if cv.footer else "- No footer on this shot."),  # fmt: skip
        f"- Explanation mode: {theme}" + (" (flat cartoon kit)." if theme == "story" else " (built on the brand kit)."),
        *([NOTEBOOK_RULES] if notebook else []),
    ])  # fmt: skip


NOTEBOOK_RULES = """
## LOOK: NOTEBOOK — light lecture-notes paper. This OVERRIDES the dark/navy/glow/Oswald-capitals wording anywhere above
(including the mode notes): the classes are the same, the stylesheet re-skins them.
- The page: the mode's background div (.mh-bg / .fl-bg / .lx-bg / .sk-bg) draws cream graph paper with a red margin
  line — keep it first and never restyle it. No dark panels or full-screen fills, no glows, neon, blur-in or pulses.
- Ink: headlines navy ink in var(--f-head) (Roboto Slab, bold, Sentence case — never all caps), e.g. "Written for
  people." with ONE key word in red pen (<span class="hl">). Kicker above it: .mh-eyebrow (small red mono caps).
  Body var(--ink-2), muted var(--ink-3). Red pen var(--pen) only for the one thing to notice.
- Paper components (loaded): .mh-card / .mh-node / .mh-item = white paper cards with a soft shadow ·
  <div class="nb-file t-orange"><b>CLAUDE.md</b><i></i><i></i><i></i></div> file card with a coloured top tab
  (.t-grey .t-orange .t-blue .t-green; replace the <i> lines with <div class="t">…</div> to show content) ·
  <div class="nb-sticky"><span class="nb-tape"></span>Rules</div> sticky note (Caveat) · .nb-tape (masking tape) ·
  <div class="nb-folder">.skills/</div> · <div class="nb-count"><small>It remembers</small><b>2</b></div> counter card
  (.alert = red; roll it with mhCount) · <div class="nb-type"># My notes\\n- one</div> typed note (TextPlugin, mono) ·
  <div class="nb-hand">"What is this project?"</div> red handwritten aside (.sm .lg .ink) · <span class="nb-mark">word</span>
  yellow highlighter behind words.
- Doodles: one full-stage <svg class="nb"></svg>; simple line art in navy ink, 4 px round strokes, flat pale fills
  (.fill-white .fill-sticky .fill-sun) — a person, a laptop, a thought bubble, a sun, a desk, arrows, circles,
  underlines. Draw them on with DrawSVG (tl.from(el,{drawSVG:0})) and use mhSketchPath / mhArrowHead for hand-drawn
  arrows (class "pen" = red). Friendly and clean, never childish; the icon library still works (ink colour).
- Motion: calm and tactile, synced to the words — cards drop in with a slight rotation (±2°) and settle, text types
  itself, red-pen notes write in letter by letter (SplitText chars, stagger .03), strokes draw on, an underline or
  circle is drawn around the key word, a note gets wiped off. Entrances fade + y 20–30 px (no blur).
- Code: keep the VS Code .vsc window (a dark window on the paper is fine).
Notebook colours (with the pillar vars above): ink #1c2541 #3a4560 #7a8299 · paper #f7f5ee #ffffff · margin #d9534f ·
red pen #c0392b · tabs #8a93a6 #d9822b #2f5bd3 #2e9d57 · sticky #fbe9a0 · highlighter #ffe58a · pale #e3e1d8 #dbe8ff."""


def watermark_text(profile: StyleProfile) -> str:
    return (profile.brand or {}).get("watermark") or (profile.brand or {}).get("handle", "")


def enabled_modes(profile: StyleProfile) -> list[str]:
    a = profile.animation_style or {}
    return list(a.get("enabled_modes") or a.get("explain_modes", {}).keys() or EXPLAIN_MODES)


def _modes_brief(profile: StyleProfile) -> str:
    a = profile.animation_style or {}
    desc = a.get("explain_modes") or {}
    n = int(a.get("max_modes_per_video", 3))
    rows = "\n".join(f"  - {m}: {desc.get(m, '')}" for m in enabled_modes(profile))
    return (f"EXPLANATION MODES (shot `theme`). ONE video = ONE visual language: pick a primary_mode and use at most {n}"
            " modes in total, each only where it clearly explains better; keep one mode through a depends_on_previous"
            f" chain. Enabled modes:\n{rows}")  # fmt: skip
