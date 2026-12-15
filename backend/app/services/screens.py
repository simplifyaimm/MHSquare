"""Real screens for explainer videos: documentation pages captured from the web (and later console screenshots).

A screen is an Asset (kind "screen") holding a tall JPEG of a page's main content plus a map of its text blocks
(`meta.blocks`: text, tag and box in CSS px of the page). Scenes never see the page itself: the planner names a
screen in a shot prompt as SCREEN[slug] followed by the exact on-page text to show ("Flex", "Batch"), and the
scene code uses runtime helpers (mhScreen, mhScreenScroll, mhScreenMark, mhScreenZoom) that find that text in the
map. Only the part of the page the shot needs is embedded (the render request has a size cap).

Captures run in the page-capture service (allow-listed doc hosts only), never in the scene renderer.
"""

import base64
import html as htmllib
import io
import json
import re
from urllib.parse import urlparse

import httpx
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Asset, Project
from app.services.storage import get_storage

KIND = "screen"
HOSTS = (
    "docs.aws.amazon.com",
    "aws.amazon.com",
)  # what a script's links may point to (page-capture allow-list)
_URL = re.compile(r"https://[A-Za-z0-9.-]+(?:/[^\s)\]>\"'`|]*)?")
REF = re.compile(r"SCREEN\[([a-z0-9-]{2,60})\]")
MAX_PER_SHOT = 2
CROP_H = 1500  # CSS px of the page embedded per shot (scrolling stays inside it)
EMBED_W = 1300  # device px width of the embedded crop (sharp at the size a scene shows it)


class ScreenError(RuntimeError):
    pass


def urls_in(text: str) -> list[str]:
    """Documentation links a script mentions (allow-listed hosts), in order, without duplicates or fragments."""
    out: list[str] = []
    for m in _URL.finditer(text or ""):
        url = m.group(0).rstrip(".,;:").split("#")[0].split("?")[0]
        if re.search(
            r"/[a-z]{2}_[a-z]{2}/", url
        ):  # a translated copy (es_es, he_il…): the English page is listed too
            continue
        host = (urlparse(url).hostname or "").lower()
        if any(host == h or host.endswith("." + h) for h in HOSTS) and url not in out:
            out.append(url)
    return out


def slug_for(url: str, taken: set[str]) -> str:
    path = [s for s in urlparse(url).path.split("/") if s]
    base = re.sub(r"\.html?$", "", path[-1] if path else "page").lower()
    base = re.sub(r"[^a-z0-9-]+", "-", base).strip("-")[:40] or "page"
    if base in ("pricing", "faqs", "faq", "index", "latest", "userguide") and len(path) > 1:
        base = re.sub(r"[^a-z0-9-]+", "-", f"{path[-2]}-{base}".lower()).strip("-")[:40]
    s, n = base, 2
    while s in taken:
        s, n = f"{base}-{n}", n + 1
    return s


def screens_of(db: Session, p: Project) -> list[Asset]:
    """A language version shows its English project's screens."""
    pid = p.source_project_id or p.id
    return list(db.scalars(select(Asset).where(Asset.project_id == pid, Asset.kind == KIND)
                           .order_by(Asset.created_at)))  # fmt: skip


def capture(db: Session, p: Project, url: str) -> Asset:
    """Capture one page (or return the existing capture of that URL)."""
    for a in screens_of(db, p):
        if (a.meta or {}).get("url") == url:
            return a
    try:
        r = httpx.post(f"{get_settings().page_capture_url}/capture", json={"url": url}, timeout=180).json()
    except (httpx.HTTPError, ValueError) as e:
        raise ScreenError(f"page capture unreachable: {e}") from e
    if not r.get("ok"):
        raise ScreenError(f"{url}: {r.get('error')}")
    storage = get_storage()
    key = storage.new_key(p.id, "jpg")
    data = base64.b64decode(r["jpg_b64"])
    storage.path(key).parent.mkdir(parents=True, exist_ok=True)
    storage.path(key).write_bytes(data)
    taken = {(a.meta or {}).get("slug") for a in screens_of(db, p)}
    title = re.sub(r"\s+", " ", str(r.get("title") or "")).strip()[:160]
    a = Asset(project_id=p.id, kind=KIND, storage_key=key, sha256="", size=len(data), mime="image/jpeg",
              original_name=url[:255], meta={"slug": slug_for(url, taken), "url": url, "title": title,
              "source": "capture", "w": r["width"], "h": r["height"], "scale": r["scale"], "cut": r.get("cut"),
              "blocks": r["blocks"]})  # fmt: skip
    db.add(a)
    db.commit()
    return a


def capture_script_links(db: Session, p: Project, script: str) -> tuple[list[Asset], list[str]]:
    """Capture every documentation link in the script. Returns (screens, errors)."""
    got, errors = [], []
    for url in urls_in(script):
        try:
            got.append(capture(db, p, url))
        except ScreenError as e:
            errors.append(str(e)[:300])
    return got, errors


# ---------------------------------------------------------------- planner brief


def _landmarks(blocks: list[dict], n: int = 28) -> list[str]:
    """Short, distinctive texts a shot can point at: headings first, then table cells / list items / terms."""
    seen: set[str] = set()
    heads = [b["t"] for b in blocks if b["tag"] in ("h1", "h2", "h3")]
    short = [
        b["t"]
        for b in blocks
        if b["tag"] in ("th", "td", "li", "dt", "b", "strong", "code") and 2 < len(b["t"]) <= 48
    ]
    out = []
    for t in heads + short:
        k = t.lower()
        if k not in seen:
            seen.add(k)
            out.append(t)
    return out[:n]


def planner_block(db: Session, p: Project) -> str:
    rows = []
    for a in screens_of(db, p):
        m = a.meta or {}
        marks = " · ".join(f'"{t}"' for t in _landmarks(m.get("blocks") or []))
        rows.append(f"- SCREEN[{m['slug']}] — {m.get('title', '')} ({m['url']})\n  text on it: {marks}")
    if not rows:
        return ""
    return ("## REAL SCREENS (captured from the official documentation — use them, viewers trust the real page)\n"
            "Where the narration talks about something one of these pages shows, put the page on screen: write "
            'SCREEN[slug] in the shot prompt followed by the exact on-page text to scroll to and circle, e.g. '
            'SCREEN[bedrock-pricing] "Flex" "Batch". Use only texts listed below (they are what is really on the '
            f"page). At most {MAX_PER_SHOT} screens per shot; not every shot — where the page proves or shows the "
            "point (a pricing tier, an API name, a feature list, a limit, a code sample).\n" + "\n".join(rows))  # fmt: skip


# ---------------------------------------------------------------- scene embedding


def refs(prompt: str) -> list[tuple[str, list[str]]]:
    """SCREEN[slug] mentions in a shot prompt with the quoted texts after each (up to the next SCREEN[...])."""
    out = []
    parts = REF.split(prompt or "")
    for i in range(1, len(parts), 2):
        texts = re.findall(r"[\"“]([^\"”]{1,80})[\"”]", parts[i + 1])
        if parts[i] not in [s for s, _ in out]:
            out.append((parts[i], texts))
    return out[:MAX_PER_SHOT]


def find(blocks: list[dict], text: str) -> dict | None:
    """The smallest block containing the text (case-insensitive)."""
    t = text.lower().strip()
    hits = [b for b in blocks if t and t in b["t"].lower()]
    return min(hits, key=lambda b: (b["w"] * b["h"], b["y"])) if hits else None


def _crop(a: Asset, texts: list[str]) -> tuple[bytes, dict]:
    """The page region around the shot's texts (or its top) as a JPEG + the blocks inside it, page px."""
    m = a.meta or {}
    blocks = m.get("blocks") or []
    hits = [b for t in texts if (b := find(blocks, t))]
    page_h = int(m["h"])
    top = max(0, min(b["y"] for b in hits) - 260) if hits else 0
    top = max(0, min(top, page_h - CROP_H))
    bottom = min(page_h, top + CROP_H)
    img = Image.open(get_storage().path(a.storage_key)).convert("RGB")
    k = img.width / float(m["w"])
    part = img.crop((0, round(top * k), img.width, round(bottom * k)))
    if part.width > EMBED_W:
        part = part.resize((EMBED_W, round(part.height * EMBED_W / part.width)), Image.LANCZOS)
    buf = io.BytesIO()
    part.save(buf, "JPEG", quality=80, optimize=True)
    inside = [{**b, "y": b["y"] - top} for b in blocks if b["y"] >= top and b["y"] + b["h"] <= bottom]
    return buf.getvalue(), {"slug": m["slug"], "url": m["url"], "title": m.get("title", ""), "w": m["w"],
                            "h": bottom - top, "top": top, "blocks": inside, "texts": texts}  # fmt: skip


def embed(db: Session, p: Project, prompt: str) -> tuple[str, list[dict]]:
    """(<template> html for the renderer, metadata the scene prompt lists) for the screens a shot names."""
    by_slug = {(a.meta or {}).get("slug"): a for a in screens_of(db, p)}
    html, used = [], []
    for slug, texts in refs(prompt):
        a = by_slug.get(slug)
        if a is None:
            continue
        jpg, meta = _crop(a, texts)
        b64 = base64.b64encode(jpg).decode()
        html.append(f'<template id="mh-screen-{slug}" data-meta="{htmllib.escape(json.dumps(meta))}">'
                    f'<img src="data:image/jpeg;base64,{b64}" alt=""></template>')  # fmt: skip
        used.append({"slug": slug, "url": meta["url"], "title": meta["title"], "texts": texts,
                     "found": [t for t in texts if find(meta["blocks"], t)]})  # fmt: skip
    return "".join(html), used


def embed_for(p: Project, prompt: str) -> tuple[str, list[dict]]:
    """embed() with its own session (render helpers run outside a request)."""
    if not REF.search(prompt or ""):
        return "", []
    from app.core.db import get_sessionmaker

    with get_sessionmaker()() as db:
        q = db.get(Project, p.id) or p
        return embed(db, q, prompt)
