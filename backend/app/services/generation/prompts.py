"""Prompts for the scene writer (code-llm) and the character designer."""

RUNTIME_JS = r"""
// ---- mhsquare scene helpers (available to every scene) ----
window.mhCharacter = function (id, o) {
  o = Object.assign({ x: 960, y: 900, scale: 1, flip: false, parent: '#stage' }, o || {});
  const tpl = document.getElementById('mh-char-' + id);
  if (!tpl) throw new Error('unknown character ' + id);
  const wrap = document.createElement('div');
  wrap.className = 'mh-character'; wrap.dataset.char = id;
  wrap.style.cssText = 'position:absolute;width:400px;height:800px;transform-origin:50% 100%;left:' + (o.x - 200) +
    'px;top:' + (o.y - 800) + 'px;transform:scale(' + (o.flip ? -o.scale : o.scale) + ',' + o.scale + ')';
  wrap.innerHTML = tpl.innerHTML;
  document.querySelector(o.parent).appendChild(wrap);
  return wrap;
};
window.mhSparkle = function (x, y, size, color) {
  const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  s.setAttribute('viewBox', '-10 -10 20 20'); s.setAttribute('class', 'mh-sparkle');
  size = size || 40;
  s.style.cssText = 'position:absolute;overflow:visible;left:' + (x - size / 2) + 'px;top:' + (y - size / 2) + 'px;width:' + size + 'px;height:' + size + 'px';
  s.innerHTML = '<path d="M0,-10 L2,-2 L10,0 L2,2 L0,10 L-2,2 L-10,0 L-2,-2Z" fill="' + (color || '#fff7c2') + '"/>';
  document.getElementById('stage').appendChild(s);
  return s;
};
window.mhWire = function (svg, x1, y1, x2, y2, bend, cls) {
  const p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  const mx = (x1 + x2) / 2;
  p.setAttribute('d', bend === 'straight' ? `M${x1},${y1} L${x2},${y2}` : `M${x1},${y1} C${mx},${y1} ${mx},${y2} ${x2},${y2}`);
  if (cls) p.setAttribute('class', cls);
  (typeof svg === 'string' ? document.querySelector(svg) : svg).appendChild(p);
  return p;
};
// hand-drawn path through points (seeded wobble → deterministic); animate with tl.from(p,{drawSVG:0})
window.mhSketchPath = function (svg, pts, o) {
  o = Object.assign({ wobble: 3, cls: "" }, o || {});
  let d = `M${pts[0][0]},${pts[0][1]}`;
  for (let i = 1; i < pts.length; i++) {
    const [x0, y0] = pts[i - 1], [x1, y1] = pts[i];
    const mx = (x0 + x1) / 2 + (Math.random() - .5) * o.wobble * 4, my = (y0 + y1) / 2 + (Math.random() - .5) * o.wobble * 4;
    d += ` Q${mx},${my} ${x1},${y1}`;
  }
  const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
  p.setAttribute("d", d); if (o.cls) p.setAttribute("class", o.cls);
  (typeof svg === "string" ? document.querySelector(svg) : svg).appendChild(p);
  return p;
};
// arrow head at (x,y) pointing along angle (degrees); returns the polyline
window.mhArrowHead = function (svg, x, y, angle, cls, size) {
  size = size || 16; const a = angle * Math.PI / 180, s = 0.5;
  const p = document.createElementNS("http://www.w3.org/2000/svg", "polyline");
  const l = [x - size * Math.cos(a - s), y - size * Math.sin(a - s)], r = [x - size * Math.cos(a + s), y - size * Math.sin(a + s)];
  p.setAttribute("points", `${l[0]},${l[1]} ${x},${y} ${r[0]},${r[1]}`); if (cls) p.setAttribute("class", cls);
  (typeof svg === "string" ? document.querySelector(svg) : svg).appendChild(p);
  return p;
};
window.mhCount = function (tl, el, from, to, at, dur, fmt) {
  el = typeof el === 'string' ? document.querySelector(el) : el;
  const o = { v: from }; el.textContent = fmt ? fmt(from) : Math.round(from);
  tl.to(o, { v: to, duration: dur, ease: 'power2.inOut', onUpdate: () => { el.textContent = fmt ? fmt(o.v) : Math.round(o.v); } }, at);
};
// ---- payloads and packets (subject kits) ----
// a JSON / code payload revealed line by line with syntax colours; returns the line elements (to highlight later)
window.mhJson = function (el, text, tl, at, perLine) {
  el = typeof el === 'string' ? document.querySelector(el) : el;
  const esc = s => s.replace(/&/g, '&amp;').replace(/</g, '&lt;');
  const lines = String(text).replace(/^\n+|\s+$/g, '').split('\n').map(raw => {
    const span = document.createElement('span'); span.className = 'ln';
    span.innerHTML = esc(raw).replace(/("[^"]*")(\s*:)/g, '<span class="k">$1</span>$2')
      .replace(/:\s*("[^"]*")/g, (m, s) => m.replace(s, '<span class="s">' + s + '</span>'))
      .replace(/([:\[,]\s*)(-?\d[\d.]*)/g, '$1<span class="n">$2</span>') || ' ';
    el.appendChild(span); return span;
  });
  if (tl) tl.from(lines, { opacity: 0, x: -8, duration: 0.25, stagger: perLine == null ? 0.09 : perLine }, at || 0);
  return lines;
};
// a labelled packet travelling along a path (mhWire result); cls 'res' for a response
window.mhPacket = function (tl, path, label, at, dur, cls, parent) {
  const d = document.createElement('div'); d.className = 'bk-packet' + (cls ? ' ' + cls : ''); d.textContent = label;
  document.querySelector(parent || '#stage').appendChild(d);
  gsap.set(d, { opacity: 0, xPercent: -50, yPercent: -50 });
  tl.set(d, { opacity: 1 }, at);
  tl.to(d, { motionPath: { path: path, align: path, alignOrigin: [0.5, 0.5] }, duration: dur || 1.2, ease: 'power1.inOut' }, at);
  tl.to(d, { opacity: 0, duration: 0.25 }, at + (dur || 1.2));
  return d;
};
// ---- real documentation screens (services/screens.py): a page printout you can scroll, zoom and mark ----
window.mhScreen = function (id, o) {
  o = Object.assign({ x: 160, y: 200, w: 980, h: 640, parent: '#stage' }, o || {});
  const tpl = document.getElementById('mh-screen-' + id);
  if (!tpl) throw new Error('unknown screen ' + id + ' (only the screens listed in the brief are available)');
  const m = JSON.parse(tpl.dataset.meta);
  const el = document.createElement('div');
  el.className = 'mh-print';
  el.style.cssText = 'left:' + o.x + 'px;top:' + o.y + 'px;width:' + o.w + 'px;height:' + o.h + 'px';
  const bar = document.createElement('div'); bar.className = 'mh-print-bar';
  const t = document.createElement('b'); t.textContent = (m.title || '').split(' - ')[0];
  const u = document.createElement('span'); u.textContent = m.url.replace(/^https:\/\//, '');
  bar.appendChild(t); bar.appendChild(u);
  const vp = document.createElement('div'); vp.className = 'mh-print-vp';
  const cam = document.createElement('div'); cam.className = 'mh-print-cam';
  const page = document.createElement('div'); page.className = 'mh-print-page';
  const k = o.w / m.w;
  page.style.cssText = 'width:' + m.w + 'px;height:' + m.h + 'px;transform:scale(' + k + ')';
  page.innerHTML = tpl.innerHTML;
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 ' + m.w + ' ' + m.h); svg.setAttribute('class', 'mh-print-ink');
  page.appendChild(svg); cam.appendChild(page); vp.appendChild(cam); el.appendChild(bar); el.appendChild(vp);
  document.querySelector(o.parent).appendChild(el);
  el._m = m; el._k = k; el._svg = svg; el._cam = cam; el._s = { x: 0, y: 0, z: 1 };
  el._vp = { w: o.w, h: o.h - bar.offsetHeight };
  gsap.set(cam, { x: 0, y: 0, scale: 1, transformOrigin: '0 0' });
  return el;
};
window.mhScreenFind = function (el, text) {
  const t = String(text).toLowerCase();
  let best = null;
  for (const b of el._m.blocks) if (b.t.toLowerCase().includes(t) && (!best || b.w * b.h < best.w * best.h)) best = b;
  if (!best) console.warn('screen text not found: ' + text);
  return best;
};
window.__mhScreenTo = function (tl, el, s, at, dur) {
  const z = s.z, span = el._k * z, vp = el._vp;
  s.x = Math.min(0, Math.max(vp.w - el._m.w * span, s.x)); s.y = Math.min(0, Math.max(vp.h - el._m.h * span, s.y));
  el._s = s;
  tl.to(el._cam, { x: s.x, y: s.y, scale: z, duration: dur, ease: 'power2.inOut' }, at);
};
// scroll the page (zoom back to 1) so the text sits ~30% from the top of the window
window.mhScreenScroll = function (tl, el, text, at, dur) {
  const b = mhScreenFind(el, text); if (!b) return;
  __mhScreenTo(tl, el, { x: 0, y: el._vp.h * 0.3 - b.y * el._k, z: 1 }, at, dur == null ? 1.2 : dur);
};
// zoom in so the text is centred and large
window.mhScreenZoom = function (tl, el, text, zoom, at, dur) {
  const b = mhScreenFind(el, text); if (!b) return;
  const z = zoom || 1.8, span = el._k * z;
  __mhScreenTo(tl, el, { x: el._vp.w / 2 - (b.x + b.w / 2) * span, y: el._vp.h / 2 - (b.y + b.h / 2) * span, z: z },
    at, dur == null ? 1 : dur);
};
// red-pen mark drawn ON the page (it scrolls and zooms with it): 'circle' | 'underline' | 'box' | 'highlight'
window.mhScreenMark = function (tl, el, text, kind, at, dur) {
  const b = mhScreenFind(el, text); if (!b) return null;
  kind = kind || 'circle'; const pad = 8, sw = 4 / el._k;
  let p;
  if (kind === 'highlight') {
    p = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
    p.setAttribute('x', b.x - 4); p.setAttribute('y', b.y - 2); p.setAttribute('width', b.w + 8);
    p.setAttribute('height', b.h + 4); p.setAttribute('class', 'hl');
    el._svg.insertBefore(p, el._svg.firstChild);
    tl.from(p, { scaleX: 0, transformOrigin: '0 50%', duration: dur || 0.5, ease: 'power2.out' }, at);
    return p;
  }
  p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  const x1 = b.x - pad, y1 = b.y - pad, x2 = b.x + b.w + pad, y2 = b.y + b.h + pad;
  if (kind === 'underline') p.setAttribute('d', `M${x1},${y2} C${(x1 + x2) / 2},${y2 + 6} ${(x1 + x2) / 2},${y2 - 2} ${x2},${y2 + 3}`);
  else if (kind === 'box') p.setAttribute('d', `M${x1},${y1} L${x2},${y1} L${x2},${y2} L${x1},${y2} Z`);
  else {
    const cx = (x1 + x2) / 2, cy = (y1 + y2) / 2, rx = (x2 - x1) / 2 + 10, ry = (y2 - y1) / 2 + 8;
    p.setAttribute('d', `M${cx - rx * 0.2},${cy - ry} C${cx + rx * 1.05},${cy - ry * 1.08} ${cx + rx * 1.1},${cy + ry * 1.05} ${cx},${cy + ry}` +
      ` C${cx - rx * 1.1},${cy + ry * 0.98} ${cx - rx * 1.05},${cy - ry * 1.02} ${cx + rx * 0.12},${cy - ry * 1.1}`);
  }
  p.setAttribute('class', 'pen'); p.style.strokeWidth = sw;
  el._svg.appendChild(p);
  tl.from(p, { drawSVG: 0, duration: dur || 0.7, ease: 'power1.inOut' }, at);
  return p;
};
"""

SCREENS_DOC = """## REAL SCREENS in this shot — the official page, captured; show it, don't redraw it
Available (only these): {screens}
- mhScreen(slug, {{x, y, w, h}}) → a page printout: header strip with the page title + URL, then the page inside a
  window w×h (px on the stage). Make it big: w 900–1250, h 560–760 on 1920×1080. It is a normal element: animate
  its entrance (y + opacity, or a slight rotation settling to 0).
- mhScreenScroll(tl, el, "text", at, dur) scrolls so that text is near the top of the window (a real browser scroll).
- mhScreenZoom(tl, el, "text", 1.6–2.2, at, dur) zooms in on the text; mhScreenScroll zooms back out.
- mhScreenMark(tl, el, "text", 'circle'|'underline'|'box'|'highlight', at) draws a red-pen mark on the page itself.
- Pass the EXACT texts listed (they are found in the page's text). Time each scroll/zoom/mark on its spoken word.
- Pair the page with ONE short label or handwritten note beside it that says what to notice — never re-type the page.
- The page stays readable: one screen per shot is best, two only side by side for a comparison."""

COMMON_RULES = """You write ONE animated scene for a YouTube explainer, as HTML + CSS + JavaScript (GSAP 3).
A headless browser renders it frame by frame into video, in sync with the narrator's voice.

## Output format — exactly three fenced blocks, nothing else
```html
<!-- markup placed inside #stage (STAGE_W×STAGE_H, position:relative, overflow:hidden) -->
```
```css
/* optional extra CSS for this scene */
```
```js
const tl = gsap.timeline(); window.__scene = tl;
// … build the whole animation on tl with ABSOLUTE positions (third argument, seconds) …
tl.set({}, {}, DURATION);   // the timeline must end exactly at the shot duration
```

## Hard technical rules (violations are rejected)
- Use absolute px positioning on the STAGE_W×STAGE_H stage. Inline SVG is allowed and encouraged.
- No <script>, <img>, <link>, <iframe>, <video>, external URLs, @import, web fonts, emoji images.
  Fonts: only the brand fonts via var(--f-head) / var(--f-body) / var(--f-mono) / var(--f-code) — all installed.
- No setTimeout, setInterval, requestAnimationFrame, fetch, Date, CSS animations or transitions.
  ALL motion is GSAP tweens on `tl` (GSAP 3 with DrawSVGPlugin, MotionPathPlugin, TextPlugin, SplitText).
- The renderer seeks the timeline forward frame by frame: t=0 must already look correct
  (use tl.from / gsap.set for initial states). tl.call / onUpdate callbacks are fine.
- Helpers already defined: mhCharacter(id,{x,y,scale,flip}) → element, mhSparkle(x,y,size,color) → element,
  mhWire(svgOrSelector,x1,y1,x2,y2,'curve'|'straight',cls) → path, mhCount(tl,el,from,to,at,dur,fmt).

## Direction (this is what makes it feel natural)
- Sync to the voice: you get each spoken word's time. Start each beat ~0.15 s BEFORE its trigger word.
- One idea per beat. At most 3–4 focal elements on screen; remove or dim what is no longer discussed.
- Entrances: 0.5–0.9 s, ease "power3.out", from opacity 0 + y 24–40 px + filter "blur(8px)".
  Exits: 0.35–0.5 s fade/blur. Emphasis: brief scale 1.04, highlight bar, glow, colour change.
- Move the eye with the narration: whatever is being said should be what's moving or highlighted.
- Give the frame life: a slow camera drift (scale a wrapper 1.0 → 1.03 over the shot) is good.
- Safe area: keep text ≥ 120 px from left/right edges and ≥ 90 px from top/bottom. Minimum font 20 px.
- Keep on-screen text short (labels ≤ 6 words). Never paste the narration as paragraphs.
- Fill the frame: the main composition sits centred in the safe area and spans ~60–85% of the width and
  ≥ 40% of the height. Prefer few LARGE elements over many small ones: ≤ 6 groups in the final frame, nothing
  stacked on top of other text. Sizes (1080p stage): labels ≥ 24 px, body ≥ 28 px, NOTHING below 20 px (eyebrows,
  captions and indices included). Cards in diagrams at least 280×110 px. These are MEASURED on the final frame:
  text under 20 px or text overlapping text fails the render; an unbalanced layout is sent back for a polish.
- End on a calm, composed frame held for ≥ 0.8 s. Do NOT fade everything out at the end."""

TECH_DOC = """## Brand kit (theme "tech") — use these classes (already loaded); colours/fonts come from the Style Profile
Background: `<div class="mh-bg"></div>` first (navy gradient + blueprint grid). Optional `<div class="mh-glow" style="left:..;top:..">`.
Scene heading (never a lone tiny label in a corner): <div class="mh-header"><div class="mh-eyebrow">BEFORE</div>
  <div class="mh-title">Direct calls</div></div> — pre-positioned in the safe area; keep the diagram below it.
Layout helpers: .abs .center .row .col .gap-8/16/24/32/48/64 .tc .nowrap
Type: .mh-title (Oswald, uppercase; .xl .lg .sm) · .mh-eyebrow / .mh-meta (JetBrains Mono labels) · .mh-sub · .mh-body
      (Poppins) · .mh-num · colour helpers .mh-accent .mh-good .mh-bad .mh-warn
Pills + LEDs (signature components): <span class="mh-pill"><i class="mh-led"></i>Retriever</span>
      pill variants .warn .good .bad .series .growth .tools .advice · LED states .off .warn .good .bad
Panels: .mh-card (.tight .focus .danger .warn .success) · node: <div class="mh-node"><small>SERVICE</small><b>Checkout</b></div>
Chips: .mh-chip (mono label) · List: <div class="mh-list"><div class="mh-item on"><i class="mh-led"></i>OpenAI<small>hosted API</small></div></div>
Code demo — VS Code on Windows (controls on the RIGHT, never macOS dots):
  <div class="vsc"><div class="vsc-title"><span class="name">app.py — Visual Studio Code</span>
  <span class="ctl">—</span><span class="ctl">☐</span><span class="ctl">✕</span></div>
  <div class="vsc-tabs"><span class="vsc-tab">app.py</span></div>
  <div class="vsc-body"><span class="ln"><span class="kw">from</span> litellm <span class="kw">import</span> completion</span>
  <span class="ln hl">model=<span class="str">"gpt-4o"</span></span></div>
  <div class="vsc-status">Python 3.12 · UTF-8</div></div>
  Dark+ tokens: .kw .ctrl .str .fn .num .cm .ty .var .pun · line states .hl .bad .good .dim
Connectors: <svg class="mh-wires"></svg> (full stage) then mhWire(svg, x1,y1,x2,y2) → tl.from(path,{drawSVG:0,duration:.6});
  classes "hot" (glowing active), "bad", "good"; circle.dot = travelling packet (motionPath:{path, align:path, alignOrigin:[.5,.5]}).
Dividers .mh-divider-v / .mh-divider-h · Progress <div class="mh-bar"><i style="width:40%"></i></div>
Prefer diagrams that show the mechanism moving: data flowing along wires, LEDs switching on, pills lighting up in
sequence, a counter rolling (mhCount), before/after split with a divider, a code line highlighting as it runs."""


STORY_DOC = """## House theme "story" — warm flat 2D cartoon illustration; match this exact look
Background: `<div class="st-bg"></div><div class="st-floor"></div><div class="st-light"></div>` (soft teal room).
Draw props as inline SVG in a flat style with dark outlines: use classes on shapes — .ink (2b2f36 outline 4px),
.skin .hair .paper .wood .wood-dark, or explicit fills from the palette (teal #7fc6ba, red #e0473c,
yellow #f6d04d, orange #f39a5b, green #8ccf7e, blue #6aa6e8, paper #fffdf6). Rounded, friendly shapes.
Typical props: desk, laptop with code lines, coffee mug, plant, shelf with folders, whiteboard, wall sign.
UI: .st-bubble (speech bubble, set style="--tail-x:30%"; .small) · .st-note (sticky note) · .st-sign (wall sign)
    .st-badge (.red .green .orange .yellow .blue; round icon badge with an inline <svg> icon + 1–2 word label)
    .st-caption (bottom caption pill) · .st-check (green ✓ circle) · mhSparkle(x,y) for twinkles.
Characters: if CHARACTERS are listed below, ALWAYS draw them with mhCharacter('<id>', {x, y, scale, flip})
  (x,y = feet position; the figure is 400×800 at scale 1). Animate parts inside the returned element:
  .head (nod/tilt), .arm-l / .arm-r (wave, point, type: rotate with transformOrigin "50% 8%"), .eyes (blink: scaleY .1),
  .mouth (talk: scaleY), the whole figure (walk in with x, small bounce). Never redraw a character by hand.
Signature moves from the reference: name intro bubble "Meet Robin!" with a wave; the camera pushes in
(scale a wrapper 1 → 1.15 toward the action); topic badges pop in one by one with a slight overshoot
(ease "back.out(1.7)") and sparkles; a green check + thumbs-up for success; gentle idle motion (blink, breathe)."""

CHARACTER_SYSTEM = """You are a character designer for a flat 2D cartoon explainer (warm, friendly, clean dark outlines
#2b2f36 4px, flat fills, soft cel shading, slightly big head ~1/4 body height, expressive eyes, glasses if described).
Draw ONE full-body standing character as SVG markup for a 400×800 box: <svg viewBox="0 0 400 800" width="400" height="800">.
Feet stand on y≈790, body centred on x=200, facing the viewer slightly 3/4.
Required groups (exact class names, each a <g>), drawn back-to-front:
  .legs · .body (torso, clothes, tie…) · .arm-l and .arm-r (each a whole arm incl. hand; the shoulder joint at the
  TOP of the group so rotating with transform-origin "50% 8%" swings it naturally) · .head (contains .hair, .face,
  .eyes, .mouth groups; neck at the bottom of the head group).
Use transform-box:fill-box friendly geometry (no transforms on the groups themselves).
Output ONLY the <svg>…</svg> markup in a ```svg fenced block. No scripts, no external refs, no text."""


def scene_system(theme: str, stage_w: int = 1920, stage_h: int = 1080) -> str:
    from app.services.generation.icons import names

    rules = COMMON_RULES.replace("STAGE_W", str(stage_w)).replace("STAGE_H", str(stage_h))
    icon_rules = ICON_RULES.format(names=", ".join(names())) if theme != "story" else ""
    return f"{rules}\n\n{icon_rules}\n\n{mode_doc(theme)}"


def scene_user(*, prompt: str, duration_ms: int, words: list[dict], style_guide: dict, theme: str,
               characters: list[dict], previous: str | None, feedback: str | None, transcript: str,
               vocabulary: str = "", neighbours: str = "") -> str:  # fmt: skip
    timing = "\n".join(f"{w['t']:.2f}s  {w['w']}" for w in words) or "(no speech)"
    chars = "\n".join(f"- id '{c['id']}': {c['name']} — {c['description']}" for c in characters) or "(none)"
    parts = [
        f"DURATION = {duration_ms / 1000:.3f} seconds (timeline must end exactly here).",
        f"Theme: {theme}",
        f"Narration in this shot: “{transcript}”",
        f"Spoken word timings (seconds from shot start):\n{timing}",
        f"Shot brief from the director:\n{prompt}",
        "Colour words in the brief (teal, red, blue…) mean ROLES, not hex values: the highlighted thing uses "
        "var(--accent); problems var(--warn); success var(--good); everything else neutral. Brand palette wins.",
        f"Global style guide: {style_guide.get('summary', '')} | mood: {style_guide.get('mood', '')} | "
        f"camera: {style_guide.get('camera_language', '')}",
        f"CHARACTERS (use mhCharacter):\n{chars}" if theme == "story" else "",
        vocabulary,
        neighbours,
    ]
    parts = [x for x in parts if x]
    if previous:
        parts.append(
            "This shot CONTINUES the previous one. Start from its final frame (same positions/elements) and "
            f"evolve it. Previous scene source:\n{previous[:12000]}"
        )
    if feedback:
        parts.append(f"Revision feedback from the creator (must address): {feedback}")
    return "\n\n".join(parts)


def fix_user(error: str, logs: list[str]) -> str:
    return (
        "The scene failed to render. Fix it and return all three blocks again.\n"
        f"Error: {error}\nBrowser logs:\n" + "\n".join(logs[-15:])
    )


FLOW_DOC = """## Mode "flow" — protocol / request-flow / sequence diagrams (brand palette)
Background: `<div class="fl-bg"></div>` — PURE BLACK, the blueprint look. This overrides the navy rule: never restyle
fl-bg, no grid, no navy or blue gradients, no glow blobs. Panels / boxes are near-black (#0b0f16) with thin #2a3140
borders; colour comes only from the accent on icons, arrows, step numbers and highlights. Wires: `<svg class="mh-wires"></svg>` + mhWire(svg,x1,y1,x2,y2,'straight','dash')
and mhArrowHead(svg,x2,y2,angleDeg,'arrow-head') — dashed arrows that DRAW in (tl.from(path,{drawSVG:0})).
Actors / systems: <div class="fl-actor" style="left:300px;top:160px"><div class="ic"><svg viewBox="0 0 48 48">…line icon…</svg></div>
  <b>Client (Browser)</b><small>holds the token</small></div>  (left = centre x)
Lifelines (sequence diagrams): <div class="fl-lifeline" style="left:299px;top:280px;height:620px"></div>
Numbered steps: <div class="fl-step" style="left:..;top:..">1</div> (.good .bad) placed ON the arrow start.
Arrow labels: <div class="fl-label" style="left:centreX;top:..">GET /dashboard<small>with session cookie</small></div>
Tokens/payload chips: <div class="fl-token">Authorization: Bearer &lt;token&gt;</div>
Guiding question: <div class="fl-question" style="left:960px;top:..">how does it know it's you?</div>
Concept cards row: <div class="fl-cards" style="left:960px;top:..">
  <div class="fl-card"><svg viewBox="0 0 48 48">…</svg>Cookies</div>…</div>
Signature moves: steps appear one by one IN ORDER on their spoken words (1 → 2 → 3…), each arrow drawing from sender
to receiver with its label; replies drawn right-to-left; the active step glows, earlier ones stay visible; a red
"expires" chip for failure paths; sequence diagrams grow downward."""

LECTURE_DOC = """## Mode "lecture" — calm chalk-talk for concepts, encodings, maths, tables (brand palette)
Background: `<div class="lx-bg"></div>` (dark slate). Chapter tag (top-left): <div class="lx-chapter"><b>01</b> One-hot encoding</div>
Section title: <div class="lx-title" style="top:150px">Three problems</div>
Tables/matrices: <table class="lx-table" style="left:..;top:.."><tr><th></th><th>you</th>…</tr>
  <tr><th class="row">amazing</th><td>0</td><td class="on hl">1</td>…</tr></table> — reveal row by row / cell by cell
  (stagger 0.05–0.12 s), then highlight the key cell (.hl) on its word.
Numbered points with evidence: <ul class="lx-list" style="left:..;top:.."><li><i>1.</i> Too big</li>…</ul> and on the right
  <div class="lx-evidence" style="left:..;top:.."><div class="lx-vec">[0 0 0 … <span class="on">1</span> … 0]</div>one 1 and 9,999 zeros</div>
  Each point + its evidence appears on its word; previous points stay; the current one is bright, others .lx-dim.
Vectors / maths: .lx-vec (mono), .lx-math (expressions, e.g. "amazing · excellent = 0"), .lx-strip (row of tiny cells, .on).
Signature moves: slow, deliberate reveals; one highlighted thing at a time; numbers typed in; a cell outline that
travels; chapter number changes between sections (01 → 02) as a mini title card."""

SKETCH_DOC = """## Mode "sketch" — whiteboard intuition, problem framing, "imagine…" (brand palette, hand-drawn)
Background: `<div class="sk-bg"></div>` (dark board). Draw EVERYTHING as strokes in one <svg class="sk"></svg>:
  mhSketchPath(svg, [[x,y],[x,y],…], {cls:'accent'|'', wobble:2–4}) → hand-drawn curve; animate tl.from(p,{drawSVG:0,duration:.6–1.2,ease:'power1.inOut'})
  so lines visibly DRAW THEMSELVES; mhArrowHead(svg,x,y,angle) at the end of arrows.
  Doodle icons as simple stroked shapes in that svg: database (stacked ellipses), file stack (rects with lines),
  chat window, magnifier, brain/neural net (circles + lines), stick figure (circle head + line body) with a "?" or "ho…".
Handwritten notes: <div class="sk-note" style="left:..;top:..">500 GB of files</div> (.sm .lg .accent; rotate a few degrees
  along a curve for "only a few files"). Braces: a "}" drawn with mhSketchPath next to a group. Simple UI: .sk-window with
  <b>ChatBot</b> and .sk-bubble bars. File lists: <div class="sk-files">kode_kloud.pdf\nservice_agreement.pdf\n…</div>.
Signature moves: mostly white strokes with ONE accent colour for the key idea; things are drawn in the order they're
spoken; arrows sweep between ideas; a confused stick figure for the problem; a crossed-out wrong path, then the right one."""


def mode_doc(theme: str) -> str:
    docs = {"story": STORY_DOC, "flow": FLOW_DOC, "lecture": LECTURE_DOC, "sketch": SKETCH_DOC,
            "scenario": SCENARIO_DOC}  # fmt: skip
    return docs.get(theme, TECH_DOC)


SCENARIO_DOC = """## Mode "scenario" — the real-world example in action, ON BRAND (no cartoons)
Background: `<div class="mh-bg"></div>`. People are personas, never drawn bodies:
  <div class="sc-persona" style="left:480px;top:300px"><div class="ring"><i data-icon="user-round"></i></div>
  <b>NAME</b><small>ROLE</small></div>  — the glowing ring matches the creator's face-cam circle. NAME and ROLE
  come from the visual vocabulary (label + note) and are IDENTICAL in every shot; never invent a different role.
Speech: <div class="sc-say" style="left:..;top:..">Why did my order fail?</div> (one short line) · thought: .sc-think
Places / things from the icon library: <div class="sc-place" style="left:..;top:.."><i data-icon="store"></i><b>Bookstore</b></div>
Status badges: <span class="sc-badge"><i data-icon="circle-check"></i>Order placed</span>
Connect things with mhWire / pills / LEDs from the brand kit. Motion: personas fade+scale in, callouts pop on their
words, a gentle camera push (wrapper scale 1 → 1.04). Never animate facial features; no limbs, no mouths.
CONTINUITY: the main persona has ONE anchor in every scenario shot of the video — ring centred at x≈20% of the stage
width, y≈45% of the height (left:STAGE_W*0.2-ring/2), always the same size. The situation builds to its right
across the middle band. One idea per shot: at most 3 cards/places around the persona; never pile up duplicates
(show "everyone says X" as ONE card with a ×3 badge or a count, not three overlapping cards)."""

ICON_RULES = """## Icons — ONLY from the fixed icon library (consistency across the whole video)
Use <i data-icon="NAME"></i> (size with font-size, colour = currentColor / var(--accent)) or mhIcon('NAME') in JS.
Never draw your own icons or emoji. Available names: {names}"""


def vocabulary_block(entities: list[dict], primary_mode: str | None) -> str:
    if not entities:
        return ""
    rows = "\n".join(
        f"- {e['label']} (id {e['id']}): icon '{e['icon']}', colour role {e.get('color', 'accent')} "
        f"(class ent-{e.get('color', 'accent')})" + (f" — {e['note']}" if e.get("note") else "")
        for e in entities
    )
    return ("VISUAL VOCABULARY for this video — draw every entity EXACTLY like this in every shot (same icon, same "
            f"colour role, same label text):\n{rows}\nPrimary explanation mode of the video: {primary_mode or 'tech'}.")  # fmt: skip


QA_SYSTEM = """You are the senior motion designer reviewing ONE rendered shot of a brand explainer video before the
creator sees it. You get 3 frames (≈35%, ≈70% and the final frame), the narration, the brief and the visual vocabulary.
Check, strictly:
1. Readability: text large enough, nothing clipped, cut off, overlapping or running off-frame.
2. Composition: balanced, uses the frame (not tiny in a corner, not crammed), clear focal point, safe margins;
   the bottom-right corner is kept clear for the face-cam circle on long-form videos that have one.
3. On brand & consistent: the mode's background (navy grid; pure black with no grid in flow mode), brand fonts and palette, entities drawn with their vocabulary icon/colour/label.
4. Explains the narration: the frames clearly show what is being said (not decorative filler, not off-topic).
5. Mature, professional look: no childish or broken drawings, no stray artefacts, no empty frames late in the shot.
Reply with ONLY JSON: {"ok": true|false, "score": 1-10, "issues": ["specific, actionable fixes (max 5)"]}.
ok=false only for problems a viewer would notice; score ≥ 7 with minor nits is ok=true."""


def qa_fix_user(issues: list[str]) -> str:
    return ("A design review of the rendered frames found these problems. Fix ALL of them and return all three "
            "blocks again (keep what works):\n- " + "\n- ".join(issues))  # fmt: skip
