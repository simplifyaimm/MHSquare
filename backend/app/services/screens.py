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
import logging
import re
from urllib.parse import urlparse

import httpx
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Asset, Project
from app.services.storage import get_storage

log = logging.getLogger(__name__)

KIND = "screen"
# official documentation sites a video may show, subdomains included (page-capture's CAPTURE_HOSTS adds the hosts
# their pages load styles and fonts from). Official docs only: never blogs or forums.
HOSTS = (
    "docs.aws.amazon.com", "aws.amazon.com", "spring.io", "docs.oracle.com", "docs.anthropic.com", "docs.claude.com",
    "platform.claude.com", "platform.openai.com", "developers.openai.com", "docs.langchain.com",
    "python.langchain.com", "docs.docker.com", "kubernetes.io", "docs.python.org", "developer.mozilla.org",
    "docs.github.com", "learn.microsoft.com", "cloud.google.com",
)  # fmt: skip
# Shorts and Instagram reels talk about what is happening in the market right now: besides the docs above they may
# show the announcement itself (a company's own blog or newsroom) or reputable tech/business news (user, 2026-12-25).
# Long videos keep official documentation only.
NEWS_HOSTS = (
    "openai.com", "anthropic.com", "claude.com", "blog.google", "deepmind.google", "ai.meta.com", "about.fb.com",
    "blogs.microsoft.com", "news.microsoft.com", "blogs.nvidia.com", "nvidianews.nvidia.com", "huggingface.co",
    "mistral.ai", "x.ai", "apple.com", "github.blog", "techcrunch.com", "theverge.com", "reuters.com",
    "bloomberg.com", "cnbc.com", "wired.com", "arstechnica.com", "venturebeat.com", "theinformation.com",
    "businessinsider.com", "forbes.com", "bbc.com", "bbc.co.uk", "economictimes.indiatimes.com", "livemint.com",
    "moneycontrol.com", "business-standard.com", "thehindu.com", "indianexpress.com", "hindustantimes.com",
    "ndtv.com", "indiatoday.in", "inc42.com", "yourstory.com", "medianama.com", "abcnews.com", "apnews.com",
    "seattletimes.com", "cnn.com", "theguardian.com", "nytimes.com", "axios.com", "engadget.com", "digitaltrends.com",
    "fortune.com", "zdnet.com",
)  # fmt: skip
SECONDS_PER_SCREEN = 105  # the rhythm: about one real page every 1½–2 minutes of video
MAX_AUTO = 8  # pages captured for one video (script links first, then the ones the picker suggests)
_URL = re.compile(r"https://[A-Za-z0-9.-]+(?:/[^\s)\]>\"'`|]*)?")
REF = re.compile(r"SCREEN\[([a-z0-9-]{2,60})\]")
MAX_PER_SHOT = 2
CROP_H = 1500  # CSS px of the page embedded per shot (scrolling stays inside it)
EMBED_W = 1300  # device px width of the embedded crop (sharp at the size a scene shows it)


class ScreenError(RuntimeError):
    pass


def hosts_for(short: bool = False) -> tuple[str, ...]:
    """Sites a video may show: official docs; a Short/reel also the announcement and news pages."""
    return HOSTS + NEWS_HOSTS if short else HOSTS


def urls_in(text: str, hosts: tuple[str, ...] = HOSTS) -> list[str]:
    """Links a script mentions on allow-listed hosts, in order, without duplicates or fragments."""
    out: list[str] = []
    for m in _URL.finditer(text or ""):
        url = m.group(0).rstrip(".,;:").split("#")[0].split("?")[0]
        if re.search(
            r"/[a-z]{2}_[a-z]{2}/", url
        ):  # a translated copy (es_es, he_il…): the English page is listed too
            continue
        host = (urlparse(url).hostname or "").lower()
        if any(host == h or host.endswith("." + h) for h in hosts) and url not in out:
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


# ---------------------------------------------------------------- pages picked for the video

SUGGEST_SYSTEM = """You choose official documentation pages to show on screen in a tech YouTube video, as proof of
what the narrator says (an API name, a parameter, a limit, a table, a code sample, a definition).

Rules:
- Only pages on these official documentation sites: {hosts}. Never blogs, forums, GitHub repos or marketing pages.
- Give exact, current English URLs you are confident exist (https, no #fragments, no query strings). A wrong URL is
  simply skipped, so prefer the well-known stable page (the reference or user-guide page for that feature).
- One page per idea the script explains; pick the pages that show the idea best. Spread them over the whole script.
- Most important first.
Reply with ONLY JSON: {{"pages": [{{"url": "https://...", "shows": "what on the page proves which point"}}]}}"""


SUGGEST_SHORT_SYSTEM = """You choose real web pages to show on screen in a 60-second tech/business Short (Instagram
reel and YouTube Short) about something happening in the market right now, as proof of what the narrator says (the
announcement itself, the report, a number, a quote, a headline).

Rules:
- Only pages on these sites: {hosts}. Prefer the primary source (the company's own announcement, blog post or
  report), then a reputable news article about it, then official documentation. Never forums, social media or
  aggregators.
- Give exact English URLs you are confident exist (https, no #fragments, no query strings). A wrong URL is simply
  skipped. Use the links in the script first; they are the sources the script was written from.
- One page per claim; the most important first.
Reply with ONLY JSON: {{"pages": [{{"url": "https://...", "shows": "what on the page proves which point"}}]}}"""
SECONDS_PER_SCREEN_SHORT = 20  # a Short shows a real page about every 20 seconds (2–3 in a minute)
MAX_SHORT = 3


def target_count_short(duration_ms: int) -> int:
    return max(1, min(MAX_SHORT, round(duration_ms / 1000 / SECONDS_PER_SCREEN_SHORT)))


def target_count(duration_ms: int) -> int:
    """Pages a video should show: about one every 1½–2 minutes (at least 2, at most MAX_AUTO)."""
    return max(2, min(MAX_AUTO, round(duration_ms / 1000 / SECONDS_PER_SCREEN)))


def suggest(script: str, want: int, have: list[str], short: bool = False) -> tuple[list[str], float]:
    """Page URLs for the script's ideas (allow-listed hosts only, none already captured), and the cost."""
    from app.llm import client as llm
    from app.services import routing
    from app.services.planner import extract_json

    cfg = routing.load()
    have_note = ("\n\nALREADY ON SCREEN (do not repeat):\n" + "\n".join(have)) if have else ""
    text, res = llm.chat(
        cfg.planner.model,
        [{"role": "user", "content": f"SCRIPT:\n{script.strip()[:24000]}{have_note}\n\nGive up to {want + 3} pages."}],
        system=(SUGGEST_SHORT_SYSTEM if short else SUGGEST_SYSTEM).format(hosts=", ".join(hosts_for(short))),
        fallbacks=cfg.planner.fallbacks, max_tokens=3000,
        temperature=0.2,
    )  # fmt: skip
    try:
        pages = extract_json(text).get("pages") or []
    except ValueError:
        return [], res.cost_usd
    raw = " ".join(str(x.get("url", "")) for x in pages if isinstance(x, dict))
    return [u for u in urls_in(raw, hosts_for(short)) if u not in have], res.cost_usd


def prepare(db: Session, p: Project, script: str, duration_ms: int, short: bool = False) -> float:
    """Capture the pages a video shows before it is planned: the script's own documentation links first, then pages
    the picker suggests, until the video has its target count. Never fails the planning: a page that does not load
    (moved, 404, no readable text) is skipped. Returns the AI cost."""
    want = target_count_short(duration_ms) if short else target_count(duration_ms)
    hosts = hosts_for(short)
    got = {(a.meta or {}).get("url") for a in screens_of(db, p)}
    cost = 0.0
    for url in urls_in(script, hosts)[: MAX_SHORT if short else MAX_AUTO]:
        if url not in got:
            try:
                got.add(capture(db, p, url).meta["url"])
            except ScreenError as e:
                log.info("script link skipped: %s", e)
    if len(got) >= want:
        return cost
    try:
        urls, cost = suggest(script, want - len(got), sorted(u for u in got if u), short)
    except Exception as e:  # noqa: BLE001 — the video is still planned without suggested pages
        log.warning("documentation pages not suggested: %s", e)
        return cost
    for url in urls:
        if len(got) >= want:
            break
        try:
            got.add(capture(db, p, url).meta["url"])
        except ScreenError as e:
            log.info("suggested page skipped: %s", e)
    return cost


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


def _sentences(blocks: list[dict], n: int = 10) -> list[str]:
    """A news or blog page proves its point in the article's sentences, not its headings: the paragraphs' sentences
    (each an exact on-page substring), those with numbers or quotes first, in page order otherwise."""
    out: list[str] = []
    for b in blocks:
        if b["tag"] != "p" or len(b["t"]) < 60:
            continue
        for s in re.split(r"(?<=[.!?\"”])\s+", b["t"]):
            s = s.strip().strip('"“”').strip()  # stray quote marks off: still exact on-page text
            if 30 <= len(s) <= 180 and s not in out:
                out.append(s)
    ranked = sorted(out, key=lambda s: (not re.search(r"\d|[\"“”]", s), out.index(s)))
    return ranked[:n]


def planner_block(db: Session, p: Project, duration_ms: int = 0, short: bool = False) -> str:
    rows = []
    for a in screens_of(db, p):
        m = a.meta or {}
        blocks = m.get("blocks") or []
        marks = " · ".join(f'"{t}"' for t in _landmarks(blocks, 8 if short else 28))
        row = f"- SCREEN[{m['slug']}] — {m.get('title', '')} ({m['url']})\n  text on it: {marks}"
        if short and (
            lines := _sentences(blocks)
        ):  # a Short circles the article's own sentence (the quote, the number)
            row += "\n  sentences on it (circle one, copied exactly):\n" + "\n".join(
                f'    "{t}"' for t in lines
            )
        rows.append(row)
    if not rows:
        return ""
    rhythm = ""
    if duration_ms and short:
        n = min(target_count_short(duration_ms), len(rows))
        rhythm = (f"PAGES IN A SHORT (decision #199): if this Short reports news, a launch, a number or a claim from a "
                  f"source, exactly {n} shots MUST put a real page on screen (the proof makes a reel credible), at the "
                  "moments where the narration states what the page says. If it explains how something works, show "
                  "at most 1 page and only where seeing it makes a beginner trust the point; otherwise none, because "
                  "drawings explain better. Never in the first 3 seconds, never two in a row, each at least 3 "
                  "seconds. A page shot is a free code_animation (never an @template): the page fills most of the "
                  "vertical frame, scrolls to the sentence and circles it, with a short headline above. ")  # fmt: skip
    elif duration_ms:
        n = min(target_count(duration_ms), len(rows) * 2)
        rhythm = (f"RHYTHM: put a real page on screen in about {n} shots, spread evenly through the video (about one "
                  "every 1½–2 minutes, never two in a row, none in the first 20 seconds), each long enough to read the "
                  "circled line (at least 5 seconds). ")  # fmt: skip
    source = (
        "the source's own announcement, news or documentation pages"
        if short
        else "the official documentation"
    )
    return (f"## REAL SCREENS (captured from {source} — use them, viewers trust the real page)\n"
            + rhythm +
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
        texts = re.findall(r"[\"“]([^\"”]{1,200})[\"”]", parts[i + 1])  # a Short circles a whole sentence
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
