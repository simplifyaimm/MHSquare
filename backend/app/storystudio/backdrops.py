"""Painted backdrops for Story Studio locations (engine2d `LocationSpec.image`).

Each location is painted once per lighting (day / night) by the Kids image model (Gemini via OpenRouter) in one
fixed house style, stored, and reused by every episode — a few cents per location, not per episode. The engine
draws characters on top; the drawn templates remain the fallback (and for `params.painted = false`)."""

from __future__ import annotations

import base64
import hashlib
import io
import logging
import tempfile
from pathlib import Path

from PIL import Image, ImageStat

from app.llm import client as llm
from app.storystudio import audio
from app.storystudio.models import StoryLocation

log = logging.getLogger(__name__)

ALIAS = "kids-image"
WIDTH, HEIGHT = 2400, 1080  # the engine's world for a 1920×1080 frame: 1.25 × the width
FLOOR = 0.87  # where the feet stand (fraction of the height)
USD = 0.04  # approx. per painting (estimate only)

STYLE = (
    "Background art for a 2D animated Hindi story on YouTube (Indian cartoon kahani style): a hand-painted digital "
    "illustration with clean shapes, soft dark outlines, rich believable detail, natural warm colours and soft "
    "shadows, slightly stylised like a modern Indian animated series. Wide 21:9 panorama, eye-level camera. "
    "EMPTY SET: no people, no animals, no text, letters, numbers or logos anywhere (signboards are blank). "
    "The floor / ground is flat, clear and continuous across the bottom quarter of the picture (characters will "
    "stand on it at about 87% of the height); nothing tall in the front; the centre of the floor stays open; the "
    "main features of the place are along the back and the sides."
)

DESCRIBE = {
    "village_courtyard": "the mud-plastered courtyard of a village home in North India: a neem tree, a charpai at "
                         "the side, clay pots, a tulsi planter, a wooden door, a low wall with fields beyond",
    "living_room": "the living room of a middle-class Indian home: a sofa against the back wall, framed family "
                   "photos, a window with curtains, a TV cabinet, a tiled floor",
    "mansion_hall": "the grand hall of a rich Indian family's mansion: marble floor, a crystal chandelier, a curved "
                    "staircase at one side, gold-framed paintings, tall arched windows, rich drapes",
    "kitchen": "an Indian home kitchen: steel utensils on wall shelves, a gas stove on a granite counter, spice "
               "jars, a small window",
    "village_street": "a lane in a North Indian village: brick and mud houses, some with thatched roofs, a hand "
                      "pump, trees, a bullock cart parked at the side, a dirt road",
    "city_street": "a busy Indian city street: shop fronts with blank signboards, tall buildings, a footpath, street "
                   "lamps, a road in front",
    "bedroom": "a bedroom in an Indian home: a double bed with a printed bedsheet against the back wall, a steel "
               "cupboard, a window with curtains, a side lamp",
    "office": "a modern corporate office cabin in India: a glass wall with a city skyline view, a large desk with a "
              "monitor, a leather chair, bookshelves, plants",
}  # fmt: skip


def lighting(time: str) -> str:
    return "night" if time == "night" else "day"


def describe(loc: StoryLocation) -> str:
    p = loc.params or {}
    return p.get("prompt") or DESCRIBE.get(loc.template, loc.name)


def prompt(loc: StoryLocation, light: str) -> str:
    when = (
        "At night: warm lamps and lights glowing, deep blue sky or dark windows, cosy pools of light."
        if light == "night"
        else "Daytime, soft natural light."
    )
    return f"{STYLE}\nThe place: {describe(loc)}.\n{when}"


def key_of(loc: StoryLocation, light: str) -> str | None:
    return ((loc.params or {}).get("images") or {}).get(light)


def wanted(loc: StoryLocation) -> bool:
    return (loc.params or {}).get("painted", True) is not False


def trim_bars(img: bytes) -> bytes:
    """Cut away letterbox bars (flat black or flat white) the model sometimes paints along the edges: they would show
    in wide shots."""
    im = Image.open(io.BytesIO(img)).convert("RGB")
    g = im.convert("L")
    w, h = g.size

    def dark(box) -> bool:  # a flat bar: black, or white (a painted ceiling has lights and shading)
        st = ImageStat.Stat(g.crop(box))
        return (st.mean[0] < 28 and st.stddev[0] < 14) or (st.mean[0] > 232 and st.stddev[0] < 6)

    top, bottom, left, right = 0, h, 0, w
    while top < h // 4 and dark((0, top, w, top + 1)):
        top += 1
    while bottom > h * 3 // 4 and dark((0, bottom - 1, w, bottom)):
        bottom -= 1
    while left < w // 6 and dark((left, top, left + 1, bottom)):
        left += 1
    while right > w * 5 // 6 and dark((right - 1, top, right, bottom)):
        right -= 1
    if (top, bottom, left, right) == (0, h, 0, w):
        return img
    pad = 3  # the soft edge of the bar
    box = (left + pad if left else 0, top + pad if top else 0, right - pad if right < w else w,
           bottom - pad if bottom < h else h)  # fmt: skip
    buf = io.BytesIO()
    im.crop(box).save(buf, "PNG")
    return buf.getvalue()


def paint(loc: StoryLocation, light: str, put) -> float:
    """Paint one lighting of a location; `put(key, path)` stores the file. Updates loc.params; returns the cost."""
    text = prompt(loc, light)
    img, res = llm.generate_image(ALIAS, text, size="1536x640", timeout=300,
                                  extra={"image_config": {"aspect_ratio": "21:9"}})  # fmt: skip
    stamp = hashlib.sha1(text.encode(), usedforsecurity=False).hexdigest()[:8]
    with tempfile.TemporaryDirectory() as td:
        raw, out = Path(td) / "raw.img", Path(td) / "plate.jpg"
        raw.write_bytes(trim_bars(img))
        audio._ffmpeg("-i", str(raw), "-vf", f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase:flags=lanczos,"
                      f"crop={WIDTH}:{HEIGHT}", "-q:v", "3", str(out))  # fmt: skip
        key = put(f"storystudio/locations/{loc.slug}-{light}-{stamp}.jpg", out)
    params = dict(loc.params or {})
    params["images"] = {**(params.get("images") or {}), light: key}
    loc.params = params
    return res.cost_usd or USD


def data_uri(path: Path) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode()
