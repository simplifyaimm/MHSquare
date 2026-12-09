"""Painted characters: AI-drawn full-body poses that the engine plays instead of the parametric puppet.

Per character, once (stored in `bible["art"]`, reused by every episode):
- a base picture ("stand") drawn from the character's description — or, for a second look of the same person
  (`same_person_as`), from that person's base picture;
- each pose the scenes need, redrawn from the base picture by the Kids image model (Gemini via OpenRouter);
- for talking poses, a mouth-open twin: the same picture with only the mouth changed; the head band of the twin
  is pasted onto the pose so nothing else moves (lip-sync without jitter).
Pictures are drawn on flat green and keyed by flood fill from the borders (a green dress inside the outline is
safe), the ground shadow is removed, the figure is cropped and its feet located (the anchor).

Which poses a scene needs follows the engine's own table (scene schema "x-sprites")."""

from __future__ import annotations

import base64
import io
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from app.llm import client as llm
from app.storystudio import scene_check
from app.storystudio.models import StoryCharacter

log = logging.getLogger(__name__)

ALIAS = "kids-image"
USD = 0.04  # approx. per picture (estimate only; the real cost is recorded)
MAGIC = (255, 0, 255)
HEAD_BAND = 0.22  # the top share of the figure that a mouth-open twin replaces

STYLE = (
    "2D animated Hindi story character art (Indian cartoon kahani style, to match hand-painted backgrounds): a clean "
    "hand-drawn digital illustration, soft dark outlines, natural proportions (adults about 6.5 heads tall), cel "
    "shading with soft shadows, natural warm colours, expressive but believable face. FULL BODY from the top of the "
    "head to the feet with a little margin, nothing cropped. Plain flat pure green background (#00FF00) everywhere "
    "around the figure: no floor, no ground shadow, no other objects, no text."
)
FACING = "The body and face are turned toward the RIGHT edge of the picture (three-quarter view)."

POSES = {
    "stand": "standing relaxed, arms at the sides, calm neutral face, mouth closed",
    "talk": "talking calmly, one hand raised a little in a small explaining gesture, mouth closed",
    "angry": "angry, frowning hard, one hand raised in an angry scolding gesture, mouth closed",
    "point": "pointing accusingly with one arm stretched out toward the right, angry face, mouth closed",
    "hips": "hands on the hips, chin raised, arrogant smug look, mouth closed",
    "crossed": "arms crossed on the chest, annoyed disapproving look, mouth closed",
    "namaste": "hands folded in namaste in front of the chest, gentle respectful smile",
    "shocked": "shocked: eyes wide, eyebrows up, both hands raised near the face, mouth open in shock",
    "sad": "sad: head a little down, hands clasped in front, eyes downcast, mouth closed",
    "cry": "crying: tears on the cheeks, one hand wiping the eyes, sad face",
    "laugh": "laughing heartily: eyes squeezed, mouth wide open, one hand on the belly",
    "think": "worried and thinking: one hand on the chin, eyebrows drawn together, mouth closed",
    "bow": "bowing respectfully from the waist with hands folded, head lowered",
    "happy": "standing happily with a warm big smile, arms relaxed, mouth closed",
    "give": "holding out one open hand toward the right as if handing something over, the hand EMPTY (nothing in "
    "it, no paper, no envelope), polite face, mouth closed",
    "sit": "sitting on a plain wooden chair (draw the chair too, seen from the side), hands resting on the knees, "
    "calm face, mouth closed",
    "phone": "talking on a mobile phone: one hand holds a black smartphone to the ear, the other arm relaxed, "
    "mouth closed",
    "walk1": "walking toward the right, seen from the side, mid-stride with the left leg forward and arms swinging",
    "walk2": "walking toward the right, seen from the side, mid-stride with the right leg forward and arms swinging",
}
OPEN = ("Exactly the same picture as the reference: the same pose, framing, size, position and green background. "
        "The ONLY change: the mouth is open as if speaking a word. Nothing else changes.")  # fmt: skip


# ------------------------------------------------------------------ which pictures a scene needs (engine table)


def table() -> dict:
    return scene_check.schema("scene")["x-sprites"]


def sprite_for(pose: str, expression: str, tb: dict | None = None) -> str:
    tb = tb or table()
    own = tb["pose"].get(pose)
    if own:
        return own
    key = tb["expression"].get(expression, "stand")
    return "talk" if key == "stand" and pose in tb["gesture"] else key


def needed(scene: dict, slug: str, tb: dict | None = None) -> set[str]:
    """Keys (and `_open` twins) a scene asks for one character, at its pose/expression events."""
    tb = tb or table()
    cast = next((c for c in scene.get("cast", []) if c.get("char") == slug), None)
    if cast is None:
        return set()
    keys = {"stand", sprite_for(cast.get("pose", "stand"), cast.get("expression", "neutral"), tb)}
    pose, expr, speaks = cast.get("pose", "stand"), cast.get("expression", "neutral"), False
    for ev in sorted(scene.get("timeline", []), key=lambda e: e.get("t", 0)):
        if "line" in ev and ev.get("speaker") == slug:
            speaks = True
            keys.add(sprite_for(ev.get("pose") or pose, ev.get("expression") or expr, tb))
        p = ev.get("pose")
        if isinstance(p, dict) and p.get("char") == slug:
            pose, expr = p.get("pose", pose), p.get("expression") or expr
            keys.add(sprite_for(pose, expr, tb))
        mv = ev.get("move")
        if isinstance(mv, dict) and mv.get("char") == slug and mv.get("walk", True):
            keys |= {"walk1", "walk2"}
    if cast.get("enter"):
        keys |= {"walk1", "walk2"}
    if speaks:
        keys |= {f"{k}_open" for k in keys if k in tb["talkable"]}
    return keys


def resolve(have: set[str], want: set[str], tb: dict | None = None) -> set[str]:
    """The pictures to send for `want`: each key, or the nearest fallback the character has."""
    tb = tb or table()
    out = set()
    for k in want:
        base = k.removesuffix("_open")
        chain = [base, *tb["fallback"].get(base, []), "stand"]
        got = next((c for c in chain if c in have), None)
        if got:
            out.add(got)
            if k.endswith("_open") and f"{got}_open" in have:
                out.add(f"{got}_open")
    return out


# ------------------------------------------------------------------ describing a character for the image model

COLOURS = {
    "white": "#f6f3ec", "cream": "#f1e6cf", "beige": "#d9c7a5", "light grey": "#9aa3a8", "grey": "#6b6460",
    "charcoal": "#4a4440", "black": "#1d1d22", "navy blue": "#1c2433", "dark blue": "#1f2f55", "blue": "#2f6fb0",
    "sky blue": "#7fb8e0", "teal": "#1f8a8a", "green": "#2f8f4e", "olive": "#6b7a2f", "yellow": "#f2d23a",
    "mustard": "#e0b44a", "gold": "#e8b923", "orange": "#e8833a", "saffron": "#d98c1f", "red": "#b5122e",
    "bright red": "#e04f3a", "maroon": "#5a1f2b", "dark red": "#8c1c2b", "pink": "#f4a6a0", "magenta": "#c2307a",
    "purple": "#7b2cbf", "brown": "#6b4a32", "tan": "#b07a52", "rust": "#9b2c2c", "light pink": "#f6c6d0",
}  # fmt: skip
SKINS = {"fair": "#f1c9a5", "light wheatish": "#e2b48a", "wheatish": "#d9a679", "medium brown": "#c98f62",
         "brown": "#b07a52", "dusky brown": "#a9714a", "dark brown": "#7d4f33"}  # fmt: skip
OUTFITS = {
    "saree": "a saree in {c} with a {c2} blouse{b}", "salwar_kurta": "a {c} salwar kurta with {c2} salwar and dupatta{b}",
    "kurta_pyjama": "a {c} kurta with {c2} pyjama", "shirt_trousers": "a {c} shirt and {c2} trousers",
    "school_uniform": "a school uniform ({c} shirt, {c2} bottoms)", "suit": "a well-cut {c} business suit with a {c2} shirt",
    "lungi": "a {c} lungi with a {c2} vest", "sherwani": "a {c} sherwani with {c2} churidar",
    "lehenga": "a {c} lehenga with a {c2} blouse{b}", "office_wear": "smart office wear: a {c} blazer and {c2} trousers",
    "apron": "a {c} apron over {c2} clothes",
}  # fmt: skip
HAIR = {"bun": "hair tied in a bun", "braid": "hair in a long braid", "ponytail": "hair in a ponytail",
        "open_long": "long open hair", "bob": "a bob cut", "short": "short neat hair", "side_part": "short hair with a side parting",
        "curly": "curly hair", "spiky": "short spiky hair", "balding": "balding with hair at the sides", "bald": "bald"}  # fmt: skip
AGE = {
    "child": "a child of about 9",
    "teen": "a teenager",
    "adult": "an adult around 30",
    "elder": "an elderly person around 65",
}


def _name(hexc: str, table_: dict) -> str:
    try:
        r, g, b = (int(hexc.lstrip("#")[i : i + 2], 16) for i in (0, 2, 4))
    except (ValueError, AttributeError):
        return ""
    return min(table_, key=lambda n: sum((x - y) ** 2 for x, y in zip((r, g, b), (int(table_[n][i : i + 2], 16)
                                                                                   for i in (1, 3, 5)), strict=True)))  # fmt: skip


def appearance(c: StoryCharacter) -> str:
    """The character in words: the bible's own `look` if written, else from the engine traits."""
    if (c.bible or {}).get("look"):
        return f"{c.name}: {c.bible['look']}"
    t = c.traits or {}
    o = t.get("outfit", {})
    face = t.get("face", {})
    bits = [f"{c.name}: {AGE.get(t.get('age'), 'an adult')} Indian {'woman' if t.get('gender') == 'female' else 'man'}",
            f"{t.get('build', 'average')} build", f"{_name(t.get('skin', ''), SKINS)} skin",
            f"{_name(t.get('hair', {}).get('color', ''), COLOURS)} {HAIR.get(t.get('hair', {}).get('style'), '')}".strip()]  # fmt: skip
    if face.get("moustache") and not face.get("beard"):
        bits.append("a moustache and NO beard (clean-shaven chin)")
    elif face.get("beard"):
        bits.append("a beard and moustache")
    elif t.get("gender") == "male" and t.get("age") != "child":
        bits.append("clean-shaven")
    if face.get("glasses") or "glasses" in t.get("accessories", []):
        bits.append("glasses")
    if face.get("bindi"):
        bits.append("a bindi")
    if face.get("wrinkles"):
        bits.append("a few wrinkles")
    border = f" with a {_name(o['border'], COLOURS)} border" if o.get("border") else ""
    bits.append("wearing " + OUTFITS.get(o.get("type"), "everyday Indian clothes").format(
        c=_name(o.get("color", ""), COLOURS), c2=_name(o.get("color2", ""), COLOURS), b=border))  # fmt: skip
    acc = [a.replace("_", " ") for a in t.get("accessories", []) if a not in ("glasses",)]
    if acc:
        bits.append("with " + ", ".join(acc))
    who = (c.bible or {}).get("personality", "")
    return ", ".join(b for b in bits if b) + (f". Personality (show it in the face): {who}" if who else "")


# ------------------------------------------------------------------ keying


def bg_colour(im: Image.Image) -> tuple[int, int, int]:
    """The flat background the model actually painted (it asks for pure green but often paints a sage green)."""
    im = im.convert("RGB")
    w, h = im.size
    px = sorted(
        im.getpixel(xy) for xy in [(2, 2), (w - 3, 2), (2, h - 3), (w - 3, h - 3), (w // 2, 2), (2, h // 2)]
    )
    return px[len(px) // 2]


def screen_green(im: Image.Image, bg: tuple[int, int, int], tol: int = 26) -> Image.Image:
    """Mask of pixels in the background's own flat colour (inside holes the fill can't reach). Specks are dropped
    (an opening), so only real holes go; a drawn colour is rarely this exact flat tone."""
    diff = ImageChops.difference(im.convert("RGB"), Image.new("RGB", im.size, bg)).split()
    near = ImageChops.lighter(ImageChops.lighter(diff[0], diff[1]), diff[2]).point(
        lambda v: 255 if v < tol else 0
    )
    return near.filter(ImageFilter.MinFilter(7)).filter(ImageFilter.MaxFilter(9))


def clear_green(fig: Image.Image, bg: tuple[int, int, int]) -> Image.Image:
    """Re-key a stored figure: clear enclosed background holes (and their soft fringe)."""
    out = fig.copy()
    out.putalpha(ImageChops.subtract(fig.getchannel("A"), screen_green(fig, bg)))
    return out


def key_figure(png: bytes) -> tuple[Image.Image, float]:
    """Cut the figure off the flat background: flood fill from the borders, drop the green ground shadow, crop.
    Returns the RGBA figure and the anchor (feet centre across the crop, 0..1)."""
    im = Image.open(io.BytesIO(png)).convert("RGB")
    w, h = im.size
    work = im.copy()
    for xy in [
        (0, 0),
        (w - 1, 0),
        (0, h - 1),
        (w - 1, h - 1),
        (w // 2, 0),
        (w // 2, h - 1),
        (0, h // 2),
        (w - 1, h // 2),
    ]:
        if work.getpixel(xy) != MAGIC:
            ImageDraw.floodfill(work, xy, MAGIC, thresh=70)
    alpha = (
        ImageChops.difference(work, Image.new("RGB", work.size, MAGIC))
        .convert("L")
        .point(lambda v: 255 if v > 8 else 0)
    )
    bb = alpha.getbbox() or (0, 0, w, h)
    # the ground shadow: green-dominant pixels in the bottom tenth of the figure
    r, g, b = im.split()
    greenish = ImageChops.multiply(ImageChops.subtract(g, r).point(lambda v: 255 if v > 14 else 0),
                                   ImageChops.subtract(g, b).point(lambda v: 255 if v > 14 else 0))  # fmt: skip
    band = Image.new("L", (w, h), 0)
    band.paste(255, (0, bb[3] - (bb[3] - bb[1]) // 10, w, h))
    alpha = ImageChops.subtract(alpha, ImageChops.multiply(greenish, band))
    alpha = ImageChops.subtract(
        alpha, screen_green(im, bg_colour(im))
    )  # holes the fill can't reach (between a cane and a leg)
    alpha = alpha.filter(ImageFilter.MinFilter(3)).filter(ImageFilter.GaussianBlur(0.8))
    solid = alpha.point(lambda v: 255 if v > 128 else 0)
    bb = solid.getbbox() or (0, 0, w, h)
    out = im.convert("RGBA")
    out.putalpha(alpha)
    fig = out.crop(bb)
    fh = bb[3] - bb[1]
    feet = solid.crop((bb[0], bb[3] - max(4, fh // 16), bb[2], bb[3])).getbbox()
    ax = ((feet[0] + feet[2]) / 2 / (bb[2] - bb[0])) if feet else 0.5
    return fig, round(ax, 3)


def drop_green(fig: Image.Image) -> Image.Image:
    """Props: clear the green ground shadow the model paints under an object (anywhere, not only at the feet), then
    crop again. Clearly green pixels only, so a green object keeps its own shaded colours mostly intact."""
    r, g, b, a = fig.split()
    hi = ImageChops.lighter(r, b)  # green must stand clearly above both red and blue (dark shadow greens too)
    green = ImageChops.multiply(ImageChops.subtract(g, hi).point(lambda v: 255 if v > 9 else 0),
                                ImageChops.subtract(g, hi.point(lambda v: min(255, int(v * 1.12)))).point(
                                    lambda v: 255 if v > 0 else 0))  # fmt: skip
    out = fig.copy()
    out.putalpha(ImageChops.subtract(a, green.filter(ImageFilter.MaxFilter(3))))
    bb = out.getchannel("A").point(lambda v: 255 if v > 128 else 0).getbbox()
    return out.crop(bb) if bb else out


def hand_point(fig: Image.Image) -> tuple[float, float]:
    """The front hand (where a held prop goes): the figure's furthest point toward the right in the arm band."""
    a = fig.getchannel("A").point(lambda v: 255 if v > 128 else 0)
    w, h = a.size
    best = (0, h // 2)
    for y in range(int(h * 0.3), int(h * 0.7), max(1, h // 160)):
        bb = a.crop((0, y, w, y + 1)).getbbox()
        if bb and bb[2] > best[0]:
            best = (bb[2], y)
    return round(best[0] / w, 3), round(best[1] / h, 3)


def patch_mouth(base_png: bytes, open_png: bytes) -> Image.Image | None:
    """The base pose with the head band of its mouth-open twin (None when the twin isn't aligned)."""
    a = Image.open(io.BytesIO(base_png)).convert("RGB")
    b = Image.open(io.BytesIO(open_png)).convert("RGB")
    if b.size != a.size:
        b = b.resize(a.size, Image.LANCZOS)
    fa, _ = key_figure(base_png)
    buf = io.BytesIO()
    b.save(buf, "PNG")
    fb, _ = key_figure(buf.getvalue())
    if abs(fa.width - fb.width) > 0.03 * fa.width or abs(fa.height - fb.height) > 0.02 * fa.height:
        return None
    band = int(fa.height * HEAD_BAND)
    fb = fb.resize(fa.size, Image.LANCZOS) if fb.size != fa.size else fb
    mask = Image.new("L", fa.size, 0)
    feather = max(4, band // 6)
    for y in range(band):
        v = 255 if y < band - feather else int(255 * (band - y) / feather)
        mask.paste(v, (0, y, fa.width, y + 1))
    out = fa.copy()
    out.paste(fb, (0, 0), ImageChops.multiply(mask, fb.getchannel("A")))
    return out


def webp(im: Image.Image) -> bytes:
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=88, method=4)
    return buf.getvalue()


# ------------------------------------------------------------------ drawing


def _draw(prompt: str, ref: bytes | None) -> tuple[bytes, float]:
    if ref is None:
        img, res = llm.generate_image(ALIAS, prompt, size="1024x1536", timeout=300,
                                      extra={"image_config": {"aspect_ratio": "2:3"}})  # fmt: skip
    else:
        img, res = llm.edit_image(
            ALIAS, prompt, [("ref.png", ref, "image/png")], size="1024x1536", timeout=300
        )
    return img, res.cost_usd or USD


def base_prompt(c: StoryCharacter, same_as: str | None) -> str:
    if same_as:
        return (f"{STYLE}\nThe SAME person as the reference picture — identical face, age, skin, hair and facial hair — "
                f"in a different look: {appearance(c)}.\n{FACING} Pose: {POSES['stand']}.")  # fmt: skip
    return f"{STYLE}\nCharacter: {appearance(c)}.\n{FACING} Pose: {POSES['stand']}."


def pose_prompt(key: str) -> str:
    facing = "" if key.startswith("walk") else f" {FACING}"
    return (f"{STYLE}\nThe SAME character as the reference picture: identical face, age, hair, skin, facial hair, "
            f"clothes, colours and jewellery, the same drawing style and the same size in the frame.{facing} "
            f"Pose: {POSES[key]}.")  # fmt: skip


class Artist:
    """Draws and stores pictures. `put(key, path)` stores a file and returns its key; `read(key)` returns bytes."""

    def __init__(self, put, read, tmp: Path):
        self.put, self.read, self.tmp = put, read, tmp
        self.cost = 0.0

    def _store(self, slug: str, name: str, data: bytes, folder: str = "characters") -> str:
        p = self.tmp / f"{slug}-{name}"
        p.write_bytes(data)
        return self.put(f"storystudio/{folder}/{slug}/{name}", p)

    def draw_base(self, c: StoryCharacter, same_ref: bytes | None) -> dict:
        raw, cost = _draw(
            base_prompt(c, (c.bible or {}).get("same_person_as") if same_ref else None), same_ref
        )
        self.cost += cost
        return self._entry(c.slug, "stand", raw)

    def draw_pose(self, slug: str, key: str, base_raw: bytes) -> dict:
        raw, cost = _draw(pose_prompt(key), base_raw)
        self.cost += cost
        return self._entry(slug, key, raw)

    def draw_open(self, slug: str, key: str, pose_raw: bytes) -> dict | None:
        raw, cost = _draw(OPEN, pose_raw)
        self.cost += cost
        fig = patch_mouth(pose_raw, raw)
        if fig is None:
            log.warning("mouth twin of %s/%s did not line up: no lip-sync for that pose", slug, key)
            return None
        _, ax = key_figure(pose_raw)
        return {
            "key": self._store(slug, f"{key}_open.webp", webp(fig)),
            "w": fig.width,
            "h": fig.height,
            "ax": ax,
        }

    def _entry(self, slug: str, key: str, raw: bytes, folder: str = "characters") -> dict:
        fig, ax = key_figure(raw)
        if folder == "props":
            fig, ax = drop_green(fig), 0.5
        hx, hy = hand_point(fig)
        return {"key": self._store(slug, f"{key}.webp", webp(fig), folder),
                "raw": self._store(slug, f"{key}-raw.png", raw, folder),
                "w": fig.width, "h": fig.height, "ax": ax, "hx": hx, "hy": hy}  # fmt: skip

    def draw_prop(self, slug: str, desc: str, shape: str) -> dict:
        size, aspect = SHAPES.get(shape, SHAPES["square"])
        raw, res = llm.generate_image(ALIAS, prop_prompt(desc), size=size, timeout=300,
                                      extra={"image_config": {"aspect_ratio": aspect}})  # fmt: skip
        self.cost += res.cost_usd or USD
        return self._entry(slug, "pic", raw, "props")


def art_of(c: StoryCharacter) -> dict:
    return dict((c.bible or {}).get("art") or {})


def ensure(chars: list[StoryCharacter], want: dict[str, set[str]], artist: Artist, budget_left: float,
           workers: int = 3) -> dict[str, dict]:  # fmt: skip
    """Draw what's missing: base pictures first (a second look waits for its person's base), then every needed
    pose and its mouth twin, in parallel. Returns the new `art` per slug (the caller saves it)."""
    by = {c.slug: c for c in chars}
    arts = {s: art_of(c) for s, c in by.items()}
    raw = lambda key: artist.read(key)  # noqa: E731

    def spend(n: int) -> bool:
        return artist.cost + n * USD <= budget_left

    order = sorted(by, key=lambda s: 1 if (by[s].bible or {}).get("same_person_as") in by else 0)
    for s in order:
        if want.get(s) and "stand" not in arts[s].get("sprites", {}) and spend(1):
            mate = (by[s].bible or {}).get("same_person_as")
            mate_art = arts.get(mate) or (art_of(by[mate]) if mate in by else {})
            ref = (
                raw(mate_art["sprites"]["stand"]["raw"]) if mate_art.get("sprites", {}).get("stand") else None
            )
            try:
                arts[s] = {
                    **arts[s],
                    "sprites": {**arts[s].get("sprites", {}), "stand": artist.draw_base(by[s], ref)},
                }
            except Exception as e:  # noqa: BLE001 — that character stays a puppet
                log.warning("base picture of %s failed: %s", s, e)
    jobs = []
    for s, keys in want.items():
        sp = arts[s].get("sprites", {})
        if "stand" not in sp:
            continue
        for k in sorted(keys):
            base = k.removesuffix("_open")
            if base in POSES and base not in sp and base != "stand":
                jobs.append((s, base, k != base or f"{base}_open" in keys))
            elif k.endswith("_open") and k not in sp and base in sp and (s, base, True) not in jobs:
                jobs.append((s, base, True))
    jobs = list(dict.fromkeys(jobs))

    def run(job):
        s, base, twin = job
        sp = arts[s]["sprites"]
        out = {}
        if base not in sp:
            out[base] = artist.draw_pose(s, base, raw(sp["stand"]["raw"]))
        if twin and f"{base}_open" not in sp:
            pose_raw = raw((out.get(base) or sp[base])["raw"])
            o = artist.draw_open(s, base, pose_raw)
            if o:
                out[f"{base}_open"] = o
        return s, out

    jobs = [j for j in jobs if spend(2)][: max(0, int((budget_left - artist.cost) / USD / 2))]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for fut in [ex.submit(run, j) for j in jobs]:
            try:
                s, out = fut.result()
            except Exception as e:  # noqa: BLE001 — a missing pose falls back to a near one
                log.warning("pose picture failed: %s", e)
                continue
            arts[s] = {**arts[s], "sprites": {**arts[s].get("sprites", {}), **out}}
    return arts


def _sprite(entry: dict, read, hand: bool = True) -> dict:
    data = read(entry["key"])
    out = {"src": "data:image/webp;base64," + base64.b64encode(data).decode(), "w": entry["w"], "h": entry["h"],
           "ax": entry["ax"]}  # fmt: skip
    if hand:
        hx, hy = (entry["hx"], entry["hy"]) if "hx" in entry else hand_point(Image.open(io.BytesIO(data)))
        out.update(hx=hx, hy=hy)
    return out


def assets(c: StoryCharacter, keys: set[str], read) -> dict:
    """The engine's `sprites` for one character in one scene (only the pictures the scene can show)."""
    sp = art_of(c).get("sprites", {})
    send = resolve(set(sp), keys | {"stand"})
    return {k: _sprite(sp[k], read) for k in sorted(send)}


# ------------------------------------------------------------------ background extras (painted sets only)

STAFF = ("stand", "shocked", "bow")
EXTRAS: dict[str, list[dict]] = {
    "car_showroom": [
        {"desc": "a young male showroom salesman in a navy blazer, white shirt, grey trousers and a name badge",
         "x": 0.1, "depth": 0.5, "facing": "right", "poses": STAFF},
        {"desc": "a young female showroom receptionist in a maroon blazer uniform, hair in a neat bun",
         "x": 0.9, "depth": 0.65, "facing": "left", "poses": STAFF},
        {"desc": "a well-dressed middle-aged businessman customer in a light blue shirt holding a car brochure",
         "x": 0.32, "depth": 1.0, "facing": "right", "poses": ("stand",)},
        {"desc": "a young woman customer in a kurti and jeans with a handbag", "x": 0.75, "depth": 1.0,
         "facing": "left", "speed": 0.02},
    ],
    "bank_hall": [
        {"desc": "a bank security guard in a navy uniform and cap", "x": 0.06, "depth": 0.6, "facing": "right",
         "poses": STAFF},
        {"desc": "an elderly man customer in a white kurta waiting with a passbook", "x": 0.88, "depth": 0.8,
         "facing": "left", "poses": ("stand", "shocked")},
        {"desc": "a young woman customer in a salwar kameez with a handbag", "x": 0.3, "depth": 1.0,
         "facing": "right", "poses": ("stand", "shocked")},
    ],
    "city_street": [
        {"desc": "a middle-aged man in a checked shirt carrying a cloth bag", "x": 0.2, "depth": 0.85,
         "facing": "right", "speed": 0.03},
        {"desc": "a woman in a cotton saree carrying a vegetable basket", "x": 0.7, "depth": 1.0, "facing": "left",
         "speed": 0.022},
        {"desc": "a roadside tea seller in a vest and lungi holding a steel kettle", "x": 0.88, "depth": 0.6,
         "facing": "left", "poses": ("stand",)},
    ],
    "mansion_hall": [
        {"desc": "a male house servant in a white uniform with a tray", "x": 0.1, "depth": 0.6, "facing": "right",
         "poses": STAFF},
        {"desc": "a female house help in a simple cotton saree", "x": 0.9, "depth": 0.7, "facing": "left",
         "poses": STAFF},
    ],
    "village_street": [
        {"desc": "an old village man in a dhoti and turban with a walking stick", "x": 0.15, "depth": 0.8,
         "facing": "right", "speed": 0.015},
        {"desc": "a village woman in a colourful saree carrying a brass pot", "x": 0.8, "depth": 1.0,
         "facing": "left", "speed": 0.02},
    ],
}  # fmt: skip
EXTRA_STYLE = "A background extra (minor character) — "


def extras_plan(loc) -> list[dict]:
    p = loc.params or {}
    if p.get("extras") is False:
        return []
    return p.get("extras_cast") or EXTRAS.get(loc.slug) or EXTRAS.get(loc.template, [])


def extra_keys(e: dict) -> tuple[str, ...]:
    return ("walk1", "walk2") if e.get("speed") else tuple(e.get("poses") or ("stand",))


def ensure_extras(loc, artist: Artist, budget_left: float) -> dict | None:
    """Draw the location's missing extras (base picture from words, other poses from it). Returns the new
    `extras_art` ({desc: {key: entry}}) or None when nothing changed."""
    have = dict((loc.params or {}).get("extras_art") or {})
    changed = False
    for i, e in enumerate(extras_plan(loc)):
        got = dict(have.get(e["desc"]) or {})
        slug = f"extra-{loc.slug}-{i}"
        for k in extra_keys(e):
            if k in got:
                continue
            if artist.cost + USD > budget_left:
                return have if changed else None
            first = "walk1" if e.get("speed") else "stand"
            try:
                if k == first:
                    raw, cost = _draw(
                        f"{STYLE}\n{EXTRA_STYLE}{e['desc']}, Indian.\n{FACING} Pose: {POSES[k]}.", None
                    )
                else:
                    ref = artist.read(got[first]["raw"]) if first in got else None
                    if ref is None:
                        break
                    raw, cost = _draw(pose_prompt(k), ref)
            except Exception as ex:  # noqa: BLE001 — the set stays emptier
                log.warning("extra %s/%s failed: %s", slug, k, ex)
                break
            artist.cost += cost
            got[k] = artist._entry(slug, k, raw)
            changed = True
        have[e["desc"]] = got
    return have if changed else None


def extras_assets(loc, read) -> list[dict]:
    """The engine's `extras` for a painted location: only extras whose pictures are all drawn."""
    art = (loc.params or {}).get("extras_art") or {}
    out = []
    for e in extras_plan(loc):
        got = art.get(e["desc"]) or {}
        keys = [k for k in extra_keys(e) if k in got]
        if not keys or (e.get("speed") and len(keys) < 2):
            continue
        sp = {k: _sprite(got[k], read, hand=False) for k in keys}
        out.append({"sprites": sp, "x": e["x"], "depth": e.get("depth", 0.6), "facing": e.get("facing", "right"),
                    **({"speed": e["speed"]} if e.get("speed") else {})})  # fmt: skip
    return out


# ------------------------------------------------------------------ painted props (painted sets only)

PROP_STYLE = (
    "A prop for a 2D animated Hindi story (Indian cartoon kahani style, to match hand-painted backgrounds and "
    "hand-drawn characters): a clean hand-drawn digital illustration, soft dark outlines, cel shading with soft "
    "shadows, natural warm colours. ONE subject, whole, with a little margin, nothing cropped, seen at eye level "
    "from the side (three-quarter view), facing RIGHT. Plain flat pure green background (#00FF00) everywhere around "
    "it: no floor, no ground shadow, no other objects, no text, letters, numbers or logos."
)
SHAPES = {"wide": ("1536x1024", "3:2"), "tall": ("1024x1536", "2:3"), "square": ("1024x1024", "1:1")}
PROP_SIZE = (0.03, 2.5)  # a prop's height relative to a standing adult: a phone .. a bus


def prop_prompt(desc: str) -> str:
    return f"{PROP_STYLE}\nThe subject: {desc}."


def ensure_props(props: list, artist: Artist, budget_left: float, workers: int = 3) -> dict[str, dict]:
    """Draw the props that have no picture yet (in parallel, within the budget). Returns {slug: art}."""
    todo = [p for p in props if not (p.art or {}).get("key")]
    todo = todo[: max(0, int((budget_left - artist.cost) / USD))]

    def run(p):
        return p.slug, artist.draw_prop(p.slug, p.desc, p.shape)

    out = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for fut in [ex.submit(run, p) for p in todo]:
            try:
                slug, art = fut.result()
            except Exception as e:  # noqa: BLE001 — that thing is simply not shown
                log.warning("prop picture failed: %s", e)
                continue
            out[slug] = art
    return out


def props_assets(props: list, names: set[str], read) -> dict:
    """The engine's `props` for one scene: the painted pictures of the props it places."""
    return {p.slug: {**_sprite(p.art, read, hand=False), "size": p.size} for p in props
            if p.slug in names and (p.art or {}).get("key")}  # fmt: skip
