"""AI-designed covers: the planner model plans the content, an image model (via the `image-gen` LiteLLM alias,
e.g. OpenAI gpt-image) draws the designed thumbnail, and the creator's REAL cut-out photo is composited on top.

Why this split:
  - The model plans WHAT is on the cover (headline, highlight, subline, pills, a diagram with real tool names,
    a feature strip) as validated JSON — short, accurate, no hype.
  - The image prompt is built HERE from one fixed brand template (pillar colour, dark grid, neon glow, layout and
    a reserved empty zone), so every cover looks like the same channel.
  - The face is never generated: the creator's cut-out headshot is placed into the reserved zone with a rim
    light in the pillar colour, so it is always exactly them.
"""

import io
import json
import logging
import re
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError, field_validator

from app.llm import client as llm
from app.llm.errors import LLMError
from app.models import Project
from app.services import routing, style
from app.services.planner import extract_json

log = logging.getLogger(__name__)

# final sizes, the image-model canvas for each, and where the photo goes
OUT = {"youtube": (1920, 1080), "short": (1080, 1920)}
# exact 16:9 / 9:16 (sizes must be multiples of 16): nothing the model draws is cropped away
CANVAS = {"youtube": "1920x1088", "short": "1088x1920"}
IMAGE_ALIAS = "image-gen"  # LiteLLM alias; its model is chosen in Settings → AI providers
# when the image-gen provider can't serve (no credit, key, account): Gemini via OpenRouter (the Kids image alias).
# Gemini ignores `size`, so the aspect ratio is sent its own way.
FALLBACK_ALIAS = "kids-image"
ASPECT = {"youtube": "16:9", "short": "9:16"}


def _image(prompt: str, fmt: str, state: dict) -> tuple[bytes, "llm.CallResult"]:
    """Draw with image-gen; if its provider is unavailable, with the fallback (and stay on it for `state`'s call)."""
    if not state.get("fallback"):
        try:
            return llm.generate_image(IMAGE_ALIAS, prompt, size=CANVAS[fmt], timeout=300)
        except LLMError as e:
            if not ("all models unavailable" in str(e) or llm.provider_down(e)):
                raise  # mhsquare's own daily budget, a bad prompt…: not a reason to switch models
            log.warning(
                "cover: %s unavailable (%s); drawing with %s", IMAGE_ALIAS, str(e)[:160], FALLBACK_ALIAS
            )
            state["fallback"] = True
    return llm.generate_image(FALLBACK_ALIAS, prompt, size=CANVAS[fmt], timeout=300,
                              extra={"image_config": {"aspect_ratio": ASPECT[fmt]}})  # fmt: skip


PHOTO_ZONE = 0.42  # youtube: the right share of the width kept empty for the creator's photo


def _clip(v: object, n: int) -> str:
    """Shorten at a word boundary: a cover must never show half a word ("mode" for "model")."""
    s = " ".join(str(v or "").split())
    if len(s) <= n:
        return s
    cut = s[: n + 1].rsplit(" ", 1)[0]
    return (cut if len(cut) >= n // 2 else s[:n]).rstrip(" ,;:-+&")


HEADLINE_CHARS = 24  # the one line of text on a cover


class Visual(BaseModel):
    kind: str = "hub"  # hub | versus | steps | stack
    center: str = ""
    items: list[str] = Field(default_factory=list)

    @field_validator("kind", mode="before")
    @classmethod
    def _k(cls, v: object) -> str:
        return v if v in ("hub", "versus", "steps", "stack") else "hub"

    @field_validator("center", mode="before")
    @classmethod
    def _c(cls, v: object) -> str:
        return _clip(v, 20)

    @field_validator("items", mode="before")
    @classmethod
    def _i(cls, v: object) -> list[str]:
        return [_clip(x, 22) for x in (v or []) if str(x or "").strip()][:6]


class Concept(BaseModel):
    eyebrow: str = ""
    headline: list[str] = Field(min_length=1)  # 1–2 lines
    highlight: str = ""  # the line (or word) drawn in the pillar colour
    subline: str = ""
    pills: list[str] = Field(default_factory=list)
    visual: Visual = Field(default_factory=Visual)
    strip: list[str] = Field(default_factory=list)

    @field_validator("eyebrow", mode="before")
    @classmethod
    def _e(cls, v: object) -> str:
        return _clip(v, 28).upper()

    @field_validator("headline", mode="before")
    @classmethod
    def _h(cls, v: object) -> list[str]:
        # ONE line: the cover carries a single line of text, the diagram and the photo (more text read as clutter)
        lines = [v] if isinstance(v, str) else list(v or [])
        line = _clip(
            " ".join(str(x or "").strip() for x in lines if str(x or "").strip()), HEADLINE_CHARS
        ).upper()
        if not line:
            raise ValueError("empty headline")
        return [line]

    @field_validator("highlight", mode="before")
    @classmethod
    def _hl(cls, v: object) -> str:
        return _clip(v, 18).upper()

    @field_validator("subline", mode="before")
    @classmethod
    def _s(cls, v: object) -> str:
        return _clip(v, 48)

    @field_validator("pills", mode="before")
    @classmethod
    def _p(cls, v: object) -> list[str]:
        return [_clip(x, 30).upper() for x in (v or []) if str(x or "").strip()][:2]

    @field_validator("strip", mode="before")
    @classmethod
    def _st(cls, v: object) -> list[str]:
        return [_clip(x, 16) for x in (v or []) if str(x or "").strip()][:4]

    @property
    def headline_text(self) -> str:
        return " ".join(self.headline)


PLAN_SYSTEM = """You plan YouTube cover content for the channel "{brand}" — “{tagline}”. The cover must make the
video's value obvious in one second at small size, and be accurate: no hype, no clickbait, no invented numbers.

The cover has ONE line of text, a diagram and the presenter's photo — nothing else (more text is clutter at
thumbnail size). Return {n} genuinely different concepts (different diagram and wording). Each concept:
- headline: ONE line, ≤ 4 words, ≤ 22 characters — the video's subject in the words of its title or the core
  context (e.g. "MCP EXPLAINED", "DECISION MODELS", "JAVA IS ENOUGH")
- highlight: the one word of the headline drawn in the accent colour (usually the key term)
- visual: the diagram that shows the idea:
    {{"kind": "hub", "center": "MCP", "items": ["Slack", "GitHub", "Postgres", "Notion"]}}  (3–6 items) or
    {{"kind": "versus", "items": ["Python first", "Spring AI"]}}  (2 items: the wrong path, the right path) or
    {{"kind": "steps", "items": ["Chunk", "Embed", "Store", "Retrieve"]}}  (3–4 items) or
    {{"kind": "stack", "items": ["Agent", "Tools", "Model"]}}  (3–4 layers, top first)
  Item and center labels ≤ 16 characters each (1–2 words). Use REAL product / technology names from the script
  where they fit (their logos will be drawn).

Reply with ONLY JSON: {{"concepts": [{{"headline": "...", "highlight": "...",
"visual": {{"kind": "hub", "center": "...", "items": ["..."]}}}}]}}"""


def plan(
    project: Project, profile, script: str, n: int, note: str = "", title: str = ""
) -> tuple[list[Concept], float]:
    b = profile.brand or {}
    system = PLAN_SYSTEM.format(brand=b.get("name", ""), tagline=b.get("tagline", ""), n=n)
    user = (f"Topic: {project.topic or project.name}\nFormat: {project.content_type} · audience: {project.audience_level}\n"
            + (f"Video title: {title}\n" if title else "") + (f"Creator's note: {note}\n" if note else "")
            + f"\n## Script\n{script[:12000]}")  # fmt: skip
    cfg = routing.load()
    cost, last = 0.0, ""
    messages = [{"role": "user", "content": user}]
    for _ in range(2):
        text, res = llm.chat(cfg.planner.model, messages, system=system, fallbacks=cfg.planner.fallbacks,
                             max_tokens=4000, temperature=0.8)  # fmt: skip
        cost += res.cost_usd
        try:
            out = []
            for c in extract_json(text).get("concepts", [])[:n]:
                try:
                    out.append(Concept.model_validate(c))
                except ValidationError as ex:
                    last = str(ex)[:200]
            if out:
                return out, cost
            last = last or "no concepts"
        except (ValueError, KeyError, json.JSONDecodeError) as ex:
            last = str(ex)[:200]
        messages += [
            {"role": "assistant", "content": text},
            {"role": "user", "content": f"Invalid: {last}. JSON only."},
        ]
    raise ValueError(f"cover concepts invalid: {last}")


def _visual_prompt(v: Visual, accent: str) -> str:
    if v.kind == "versus" and len(v.items) >= 2:
        return (
            f'a clear comparison: a dim, desaturated card "{v.items[0]}" with a small red ✗ versus a bright '
            f'glowing {accent} card "{v.items[1]}" with a green ✓, joined by a bold "VS"'
        )
    if v.kind == "steps" and len(v.items) >= 2:
        steps = ", ".join(f'"{x}"' for x in v.items)
        return f"a left-to-right chain of numbered glowing step cards ({steps}) linked by neon arrows"
    if v.kind == "stack" and len(v.items) >= 2:
        layers = ", ".join(f'"{x}"' for x in v.items)
        return f"an isometric stack of glowing layers labelled top to bottom: {layers}"
    nodes = ", ".join(f'"{x}"' for x in v.items) or '"Tools"'
    center = v.center or (v.items[0] if v.items else "AI")
    return (
        f'a glowing circular hub labelled "{center}" connected by thin dashed neon lines to small dark rounded '
        f"cards with these labels: {nodes}. A card that names a real product or company shows that product's "
        "real logo; a card that names a concept shows a simple matching line icon (never a company logo)"
    )


def image_prompt(c: Concept, fmt: str, accent: str, person: bool) -> str:
    """The brand template for the image model: content from the concept, style and layout fixed here."""
    line = c.headline_text
    hot = c.highlight if c.highlight and c.highlight in line.split() else ""
    headline = (f'ONE line of text only — a huge heavy condensed headline on a single line: "{line}" in white'
                + (f', the word "{hot}" in bold {accent} with a soft glow' if hot else ""))  # fmt: skip
    style_txt = (f"Style: dark navy-black background (#060b14) with a faint grid and subtle circuit lines, cinematic "
                 f"depth, crisp neon glow in {accent} with small white and teal accents. Premium, modern, high "
                 "contrast, readable at small size. Heavy condensed sans-serif headline. Spell every text EXACTLY as "
                 "given. The headline and the diagram's short labels are the ONLY text: no subline, no badges, no "
                 "pills, no captions, no logo text, no watermark, no fake UI text.")  # fmt: skip
    visual = _visual_prompt(c.visual, accent)
    if not person:  # a faceless video gets a faceless cover: the diagram carries it, nobody is drawn
        style_txt += (" FACELESS: no people anywhere — no face, head, hands, silhouette, avatar or character; the "
                      "headline and the diagram fill the frame.")  # fmt: skip
    if fmt == "youtube":
        pct = round(PHOTO_ZONE * 100)
        reserve = (f"RIGHT {pct}% OF THE WIDTH: keep it completely EMPTY — only dark background with a soft rim glow "
                   f"in {accent} and faint circuit lines. No person, no face, no text, no cards, no lines and no "
                   "graphics there (a photo of the presenter is placed there later).") if person else ""  # fmt: skip
        zone = f"the left {100 - pct}% of the width" if person else "the full width"
        return (f"Design a premium 16:9 YouTube thumbnail for a tech-education channel. All text and graphics stay "
                f"inside {zone}, with a comfortable margin from every edge.\n\n{style_txt}\n\n"
                f"TOP OF THE LEFT PART: {headline}.\n\nBELOW IT, LARGE (the main visual, still outside the empty right "
                f"zone): {visual}.\n\n{reserve}")  # fmt: skip
    reserve = ("BOTTOM 42% OF THE HEIGHT: keep it EMPTY — only dark background with a soft rim glow in "
               f"{accent}. No person, no text, no graphics there (a photo of the presenter is placed there later)."
               if person else "")  # fmt: skip
    return (f"Design a premium 9:16 vertical cover (YouTube Shorts / Reels) for a tech-education channel, with a "
            f"comfortable margin from every edge.\n\n{style_txt}\n\nTOP: {headline}.\n\nBELOW IT: {visual}.\n\n"
            f"{reserve}")  # fmt: skip


def _fit(img, w: int, h: int):
    """Scale to cover (w, h) and centre-crop."""
    from PIL import Image

    s = max(w / img.width, h / img.height)
    img = img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)
    x, y = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((x, y, x + w, y + h))


def composite(design: bytes, fmt: str, person_png: Path | None, accent: str) -> bytes:
    """Final cover JPEG: the AI design at the output size + the real cut-out photo with a rim light."""
    from PIL import Image, ImageFilter

    W, H = OUT[fmt]  # noqa: N806
    canvas = _fit(Image.open(io.BytesIO(design)).convert("RGB"), W, H).convert("RGBA")
    if person_png is not None:
        person = strip_frame_ring(Image.open(person_png).convert("RGBA"))
        ph = round(H * (0.94 if fmt == "youtube" else 0.46))
        person = person.resize((round(person.width * ph / person.height), ph), Image.LANCZOS)
        if fmt == "youtube":
            # the photo starts at the reserved zone and may run off the right edge (never over the design)
            x = round(W * (1 - PHOTO_ZONE)) + 8
            person = person.crop((0, 0, min(person.width, W - x), person.height))
        else:
            x = (W - person.width) // 2
        y = H - person.height
        rgb = tuple(int(accent.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
        glow = Image.new("RGBA", person.size, (*rgb, 0))
        a = person.getchannel("A").filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(22))
        glow.putalpha(a.point(lambda v: int(v * 0.85)))
        canvas.alpha_composite(glow, (x, y))
        canvas.alpha_composite(person, (x, y))
    buf = io.BytesIO()
    canvas.convert("RGB").save(buf, "JPEG", quality=90, optimize=True)  # YouTube: < 2 MB
    if buf.tell() > 1_900_000:
        buf = io.BytesIO()
        canvas.convert("RGB").save(buf, "JPEG", quality=82, optimize=True)
    return buf.getvalue()


ZONE_BUSY_MAX = (
    0.002  # strong-edge share allowed in the photo zone; measured: clean 0.0000–0.0004, cards crossing 0.0062
)
RETRY_NOTE = ("\n\nIMPORTANT: the previous attempt put cards or text into the right zone, where they would be "
              "hidden behind the presenter's photo. Keep the right zone EMPTY; make the diagram smaller and move it "
              "left if needed.")  # fmt: skip


def zone_busy(design: bytes, fmt: str) -> float:
    """How much drawn detail (strong edges: text, cards, logos) the model put where the photo will go."""
    from PIL import Image, ImageFilter

    W, H = OUT[fmt]  # noqa: N806
    img = _fit(Image.open(io.BytesIO(design)).convert("L"), W, H)
    box = (round(W * (1 - PHOTO_ZONE)), 0, W, H) if fmt == "youtube" else (0, round(H * 0.58), W, H)
    edges = img.crop(box).resize((320, 360)).filter(ImageFilter.FIND_EDGES)
    hist = edges.histogram()
    return sum(hist[90:]) / max(1, sum(hist))


def draw(
    c: Concept, fmt: str, project: Project, profile, person_png: Path | None
) -> tuple[bytes, float, str]:
    """Draw a cover; if graphics landed in the photo zone, redraw once and keep the cleaner design."""
    accent = style.accent(profile, project)
    prompt = image_prompt(c, fmt, accent, person_png is not None)
    best, cost, alias, state = None, 0.0, IMAGE_ALIAS, {}
    for attempt in range(2 if person_png is not None else 1):
        img, res = _image(prompt + (RETRY_NOTE if attempt else ""), fmt, state)
        cost, alias = cost + res.cost_usd, res.alias
        busy = zone_busy(img, fmt) if person_png is not None else 0.0
        log.info("cover %s attempt %d: photo-zone busy %.4f", fmt, attempt + 1, busy)
        if best is None or busy < best[1]:
            best = (img, busy)
        if busy <= ZONE_BUSY_MAX:
            break
    return composite(best[0], fmt, person_png, accent), cost, alias


# ---------------------------------------------------------------- Shorts / Reels covers (the creator's reference)
# 9:16: a text column on the left (pill, 2–3 line headline with the key phrase on a red block, a subline, 3–4 feature
# cards), the creator's photo LARGE on the right, a topic pipeline strip at the bottom, then handle + tagline.

SHORT_PHOTO_BOX = (0.52, 0.15, 1.00, 1.00)  # x0, y0, x1, y1 (fractions): kept empty for the creator's photo
SHORT_LINE_CHARS = 34  # the one line of text on a Short's cover


def cover_line(title: str, hook: str = "") -> str:
    """The cover's one line: the Short's own title up to its ":" / "|" (its subject, e.g. "LLM Ticket
    Classification"), else its hook."""
    main = re.split(r"\s*[:|]\s*", title or "")[0].strip()
    return _clip(main or hook, SHORT_LINE_CHARS)


def short_cover_prompt(line: str, highlight: str, visual: str, accent: str, faceless: bool = False) -> str:
    """One line of text, a diagram and (composited later) the creator's photo — nothing else: more text read as
    clutter at the size a Short's cover is seen. `faceless`: no photo; the diagram fills the width, nobody drawn."""
    hot = highlight if highlight and highlight.lower() in line.lower().split() else ""
    x0, y0, x1, y1 = (round(v * 100) for v in SHORT_PHOTO_BOX)
    if faceless:
        return (
            "Design a premium vertical 9:16 cover (YouTube Shorts / Instagram Reels) for a developer-education "
            f"channel. Dark near-black background with subtle {accent}-tinted light and depth, crisp neon accents, "
            "premium and modern, very high contrast, readable as a small thumbnail.\n\n"
            f'TOP (the top 13% of the height, full width): ONE line of text only — a huge heavy condensed headline: "{line}"'
            " in white"
            + (f', the word "{hot}" in bold {accent}' if hot else "")
            + ". If it is too long for one line, use two lines; never shorten or change the words.\n\n"
            "BELOW, centred and using most of the width down to near the bottom: ONE large clear diagram of this "
            f"idea: {visual or line}. A vertical flow of 3–5 big glowing icon tiles joined by {accent} arrows (or a "
            "small hub / comparison if that shows the idea better). Each tile has a 1–2 word label (a concrete noun "
            "such as Data, Model, API, Tickets — never a phrase from this description); the key tile is highlighted "
            f"in {accent}.\n\n"
            "The headline and the diagram's short labels are the ONLY text: no subline, no badges, no pills, no cards "
            "with sentences, no handle, no footer, no tagline, no watermark. Spell every text EXACTLY as given.\n\n"
            "FACELESS: no people anywhere — no face, head, hands, silhouette, avatar or character."
        )
    return (
        "Design a premium vertical 9:16 cover (YouTube Shorts / Instagram Reels) for a developer-education channel. "
        f"Dark near-black background with subtle {accent}-tinted light and depth, crisp neon accents, premium and "
        "modern, very high contrast, readable as a small thumbnail.\n\n"
        f'TOP (the top 13% of the height, full width): ONE line of text only — a huge heavy condensed headline: "{line}"'
        f" in white"
        + (f', the word "{hot}" in bold {accent}' if hot else "")
        + ". If it is too long for one line, "
        "use two lines; never shorten or change the words.\n\n"
        f"LEFT COLUMN (the left 48% of the width, below the headline down to near the bottom): ONE large clear "
        f"diagram of this idea: {visual or line}. A vertical flow of 3–5 glowing icon tiles joined by {accent} "
        "arrows (or a small hub / comparison if that shows the idea better). Each tile has a 1–2 word label (a "
        "concrete noun such as Data, Model, API, Tickets — never a phrase from this description); the key tile is "
        f"highlighted in {accent}.\n\n"
        "The headline and the diagram's short labels are the ONLY text: no subline, no badges, no pills, no cards "
        "with sentences, no handle, no footer, no tagline, no watermark. Spell every text EXACTLY as given.\n\n"
        f"RIGHT SIDE, from {x0}% to {x1}% of the width and {y0}% to {y1}% of the height: keep it EMPTY — only the dark "
        f"background with a soft {accent} glow. No person, no text, no diagram there (the presenter's photo is placed "
        "there later)."
    )


def _busy_box(design: bytes, size: tuple[int, int], box: tuple[float, float, float, float]) -> float:
    from PIL import Image, ImageFilter

    W, H = size  # noqa: N806
    img = _fit(Image.open(io.BytesIO(design)).convert("L"), W, H)
    crop = img.crop((round(W * box[0]), round(H * box[1]), round(W * box[2]), round(H * box[3])))
    hist = crop.resize((320, 360)).filter(ImageFilter.FIND_EDGES).histogram()
    return sum(hist[90:]) / max(1, sum(hist))


def strip_frame_ring(person):
    """Remove a glowing frame ring the source photo had (a blue arc with a white core along the cut-out's edge):
    clearly blue pixels anywhere, and near-white ones only in a thin band along the edge. Skin and a grey T-shirt are
    never strongly blue, so the person is untouched."""
    from PIL import Image, ImageChops, ImageFilter

    r, g, b, a = person.split()
    # blue glow and the navy photo background inside the ring (skin is red-dominant, a grey T-shirt is neutral)
    blue = ImageChops.multiply(ImageChops.subtract(b, r).point(lambda v: 255 if v > 25 else 0),
                               b.point(lambda v: 255 if v > 50 else 0))  # fmt: skip
    # the ring's bright white core, only in a thin band along the cut-out edge
    edge_band = ImageChops.subtract(a, a.filter(ImageFilter.MinFilter(11))).point(
        lambda v: 255 if v > 0 else 0
    )
    bright = ImageChops.multiply(ImageChops.multiply(r.point(lambda v: 255 if v > 228 else 0),
                                                     g.point(lambda v: 255 if v > 228 else 0)),
                                 b.point(lambda v: 255 if v > 228 else 0))  # fmt: skip
    kill = ImageChops.lighter(blue, ImageChops.multiply(bright, edge_band)).filter(ImageFilter.MaxFilter(3))
    a = ImageChops.subtract(a, kill)
    # a soft fade over the bottom quarter: the person blends into the design (and any ring trace disappears)
    w, h = person.size
    fade = Image.linear_gradient("L").rotate(180).resize((w, h))  # 255 at the top → 0 at the bottom
    fade = fade.point(lambda v: 255 if v > 64 else int(v * 255 / 64))
    person.putalpha(ImageChops.multiply(a, fade))
    return person


def compose_short_cover(design: bytes, person_png: Path | None, accent: str, framing: str = "mid") -> bytes:
    """The AI design at 1080×1920 + the creator's real photo, large on the right, standing behind the bottom strip."""
    from PIL import Image, ImageChops, ImageFilter

    W, H = OUT["short"]  # noqa: N806
    canvas = _fit(Image.open(io.BytesIO(design)).convert("RGB"), W, H).convert("RGBA")
    if person_png is not None:
        x0, y0, x1, y1 = SHORT_PHOTO_BOX
        person = Image.open(person_png).convert("RGBA")
        person = strip_frame_ring(_frame(person.crop(person.getbbox() or (0, 0, *person.size)), framing))
        close = (framing or "").lower().startswith("close")
        # size by the HEAD (the top of the cut-out — spread arms make the whole cut-out wide): the face is the same
        # size for the same framing on every cover and always fits the photo column
        head = person.getchannel("A").crop(
            (0, 0, person.width, max(1, round(person.height * (0.35 if close else 0.22))))
        )
        hb = head.point(lambda v: 255 if v > 128 else 0).getbbox() or (0, 0, person.width, 1)
        # fill the photo column from just under the label band down to the bottom strip, as in the reference, but
        # never with a face wider than the framing allows (it would be cut by the column edges)
        cap = 0.52 if close else 0.46 if (framing or "").lower().startswith("mid") else 0.40
        y_top = round(H * (0.16 if close else 0.15))
        bottom = round(H * y1)
        head_w = max(1, hb[2] - hb[0])
        scale = min((bottom - y_top) / person.height, W * cap / head_w)
        scale = max(scale, W * 0.30 / head_w)  # …and never a tiny face
        person = person.resize((round(person.width * scale), round(person.height * scale)), Image.LANCZOS)
        ph = person.height
        face_x = (hb[0] + hb[2]) / 2 * scale  # the face at ~76% of the width, as in the reference
        if y_top + ph > bottom or y_top + ph < H - 2:
            # cut at the frame's bottom, or (a shorter photo) ending above it: either way the cut-out's bottom
            # edge fades out instead of a hard line
            person = person.crop((0, 0, person.width, min(ph, bottom - y_top)))
            ph = person.height
            fade_h = round(ph * (0.06 if y_top + ph >= H - 2 else 0.14))
            ramp = (
                Image.linear_gradient("L").rotate(180).resize((person.width, fade_h))
            )  # 255 → 0, top → bottom
            mask = Image.new("L", person.size, 255)
            mask.paste(ramp, (0, ph - fade_h))
            person.putalpha(ImageChops.multiply(person.getchannel("A"), mask))
        x = round(W * 0.76 - face_x)
        left = round(W * (x0 - 0.01))
        if x < left:
            person = person.crop((left - x, 0, person.width, person.height))
            x = left
            fade_w = round(W * 0.05)
            edge = (
                Image.linear_gradient("L").rotate(90).resize((fade_w, person.height))
            )  # 0 → 255, left → right
            mask = Image.new("L", person.size, 255)
            mask.paste(edge, (0, 0))
            person.putalpha(ImageChops.multiply(person.getchannel("A"), mask))
        y = y_top  # head near the top; a shorter photo ends in its own soft fade above the strip
        person = person.crop((0, 0, min(person.width, W - x), person.height))
        rgb = tuple(int(accent.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
        glow = Image.new("RGBA", person.size, (*rgb, 0))
        a = person.getchannel("A").filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(26))
        glow.putalpha(a.point(lambda v: int(v * 0.7)))
        canvas.alpha_composite(glow, (x, y))
        canvas.alpha_composite(person, (x, y))
        # the design's bright text where the column meets the photo goes back ON TOP: a headline the model ran a
        # little long ("Code Execute|s") stays readable instead of disappearing behind the shoulder
        design_img = _fit(Image.open(io.BytesIO(design)).convert("RGB"), W, H)
        box = (round(W * 0.40), round(H * 0.08), round(W * 0.68), round(H * y1))
        text = (
            design_img.crop(box)
            .convert("L")
            .point(lambda v: 255 if v > 165 else 0)
            .filter(ImageFilter.MaxFilter(3))
        )
        canvas.paste(design_img.crop(box).convert("RGBA"), box[:2], text)
    buf = io.BytesIO()
    canvas.convert("RGB").save(buf, "JPEG", quality=90, optimize=True)
    return buf.getvalue()


def draw_short_cover(cover: dict, line: str, project: Project, profile, person_png: Path | None,
                     accent: str | None = None, framing: str = "mid", variation: str = "", design_out: Path | None = None) -> tuple[bytes, float, str]:  # fmt: skip
    """`line`: the cover's one line of text; `accent`: the series colour (one per series, so a series reads as a
    block in the grid); `framing`: close-up / mid / wide crop of the photo; `variation`: one small layout touch."""
    accent = accent if accent and re.fullmatch(r"#[0-9a-fA-F]{6}", accent) else style.accent(profile, project)
    prompt = short_cover_prompt(line, cover.get("highlight") or "", cover.get("visual") or "", accent,
                                faceless=person_png is None)  # fmt: skip
    if variation:
        prompt += f"\n\nOne small variation for this cover (keep the layout system): {variation}"
    best, cost, alias, state = None, 0.0, IMAGE_ALIAS, {}
    for attempt in range(2 if person_png is not None else 1):
        img, res = _image(prompt + (RETRY_NOTE if attempt else ""), "short", state)
        cost, alias = cost + res.cost_usd, res.alias
        busy = _busy_box(img, OUT["short"], SHORT_PHOTO_BOX) if person_png is not None else 0.0
        log.info("short cover attempt %d: photo-zone busy %.4f", attempt + 1, busy)
        if best is None or busy < best[1]:
            best = (img, busy)
        if busy <= ZONE_BUSY_MAX:
            break
    if (
        design_out is not None
    ):  # kept so the cover can be recomposed (new photo, placement) without a new drawing
        design_out.parent.mkdir(parents=True, exist_ok=True)
        design_out.write_bytes(best[0])
    return compose_short_cover(best[0], person_png, accent, framing), cost, alias


def _frame(person, framing: str):
    """Crop the cut-out (already trimmed to the person) to the planned framing: close-up = head and shoulders,
    mid = to the chest, wide = waist-up with the hands (the whole cut-out)."""
    keep = {"close-up": 0.55, "closeup": 0.55, "close": 0.55, "mid": 0.75}.get(
        (framing or "").lower().strip(), 1.0
    )
    return person.crop((0, 0, person.width, max(1, round(person.height * keep))))
