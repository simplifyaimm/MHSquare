"""The Stories channel's strategy (decision #189): its format mix, festival calendar, competitor premises (never
copied), the village mystery's picture guard and packaging rules, and the devotional katha's source line.

Settings live in the Story settings file (lint.settings / lint.save_settings); nothing here is used by Tech or Kids."""

from __future__ import annotations

import re
from collections import Counter
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.storystudio.lint import norm
from app.storystudio.models import Story

MYSTERY, KATHA = "first_person_mystery", "devotional_katha"
LABELS = {"case_study": "Case study (not made yet)"}  # mix entries with no format behind them

# ------------------------------------------------------------------ format mix


def mix(cfg: dict, formats: dict) -> dict[str, float]:
    """The active formats and their target shares (0..1): known formats with a weight above zero."""
    w = {k: float(v) for k, v in (cfg.get("story.format_mix") or {}).items() if k in formats and v and v > 0}
    total = sum(w.values())
    return {k: v / total for k, v in w.items()} if total else {}


def mix_status(db: Session, channel: str, cfg: dict, formats: dict, today: date | None = None) -> dict:
    """What the last episodes were, which format should come next, and a warning for each format that would go
    against the mix."""
    from app.storystudio import pipeline as P

    target = mix(cfg, formats)
    window = int(cfg["story.mix_window"])
    rows = db.scalars(select(Story).where(Story.channel == channel).order_by(Story.created_at.desc())
                      .limit(window)).all()  # fmt: skip
    counts = Counter(P.fmt_of(r) for r in rows)
    n = len(rows)
    default = cfg["story.default_format"] if cfg["story.default_format"] in target else next(iter(target), "")
    gap = {k: share - (counts[k] / n if n else 0.0) for k, share in target.items()}
    suggested = max(gap, key=lambda k: (round(gap[k], 6), k == default)) if gap and n else default
    alerts = festival_alerts(cfg, today or date.today(), db, channel)
    why = "the most behind its share of the mix" if n else "the channel's default"
    if KATHA in target and any(a["status"] in ("due", "soon") and not a["planned"] for a in alerts):
        suggested, why = KATHA, "a festival is coming"
    warnings = {}
    for k in formats:
        if k not in target:
            warnings[k] = "not in this channel's format mix"
            continue
        after = (counts[k] + 1) / (n + 1)
        if n and after > target[k] + 0.10:
            warnings[k] = (f"would make {counts[k] + 1} of the last {n + 1} episodes ({after:.0%}); "
                           f"the mix says {target[k]:.0%}")  # fmt: skip
    return {"mix": {k: round(v * 100) for k, v in target.items()}, "counts": dict(counts), "window": n,
            "suggested": suggested, "why": why, "default": default, "warnings": warnings, "festivals": alerts}  # fmt: skip


# ------------------------------------------------------------------ festival calendar


def festival_alerts(cfg: dict, today: date, db: Session | None = None, channel: str = "story") -> list[dict]:
    """Upcoming festivals with the window (2-3 weeks before) a devotional episode should go out in.
    status: soon (window opens within 30 days) | due (in the window now) | late (window passed, festival not yet)."""
    lo, hi = (int(x) for x in cfg["story.festival_lead_days"])
    kathas = []
    if db is not None:
        from app.storystudio import pipeline as P

        kathas = [r.created_at.date() for r in db.scalars(select(Story).where(Story.channel == channel))
                  if P.fmt_of(r) == KATHA and r.created_at]  # fmt: skip
    out = []
    for f in cfg.get("story.festivals") or []:
        try:
            day = date.fromisoformat(str(f.get("date")))
        except ValueError:
            continue
        start, end = day - timedelta(days=hi), day - timedelta(days=lo)
        if today > day:
            continue
        status = "due" if start <= today <= end else "late" if today > end else "soon" if (start - today).days <= 30 else "later"  # fmt: skip
        planned = any(day - timedelta(days=60) <= c <= day for c in kathas)
        out.append({"name": str(f.get("name", "")), "date": day.isoformat(), "from": start.isoformat(),
                    "to": end.isoformat(), "status": status, "planned": planned})  # fmt: skip
    return sorted(out, key=lambda a: a["date"])


# ------------------------------------------------------------------ competitor premises (never copied)

STOP = set(norm("का की के है हैं में ने को से और एक यह वह था थी थे पर भी तो ही हो जो कि वो ये ना नहीं").split()) | {
    "the", "a", "an", "of", "in", "and", "to", "is", "his", "her", "who", "with", "for", "on", "at", "story",
    "kahani", "कहानी", "hindi",
}  # fmt: skip


def _toks(s: str) -> set[str]:
    return {w for w in norm(s).split() if len(w) > 1 and w not in STOP and not w.isdigit()}


def competitor_match(premise: dict, titles: list[str], threshold: float) -> tuple[str, float] | None:
    """The competitor title a premise copies, if any: three or more shared words that make up most of the shorter
    one (title, English title or hook compared with each saved title)."""
    best: tuple[str, float] | None = None
    mine = [_toks(premise.get(k, "")) for k in ("title", "title_en", "hook", "logline")]
    for t in titles:
        theirs = _toks(t)
        if len(theirs) < 3:
            continue
        for m in mine:
            same = len(m & theirs)
            if same < 3 or len(m) < 3:
                continue
            score = same / min(len(m), len(theirs))
            if score >= threshold and (best is None or score > best[1]):
                best = (t, round(score, 2))
    return best


def originality(premise: dict, cfg: dict) -> dict:
    hit = competitor_match(
        premise, cfg.get("story.competitor_titles") or [], cfg["story.competitor_threshold"]
    )
    if not hit:
        return {"ok": True, "reasons": [], "closest": None, "score": 0}
    return {"ok": False, "reasons": [f"near-copy of a competitor's video “{hit[0]}” (similarity {hit[1]:.2f})"],
            "closest": hit[0], "score": hit[1]}  # fmt: skip


# ------------------------------------------------------------------ pictures


PICTURE_GUARD = {
    MYSTERY: "A gentle mystery for a family audience: never blood, wounds, corpses, skeletons, possession, demons or "
             "monsters; no child is hurt, struck or in danger on screen; fear shows only through faces, shadows and "
             "lamplight.",
}  # fmt: skip


def picture_guard(fmt: str) -> str:
    return PICTURE_GUARD.get(fmt, "")


def picture_errors(fmt: str, shots: list[dict], cfg: dict) -> list[str]:
    """Storyboard shots that ask for something the format never shows (checked before any picture is paid for)."""
    if fmt != MYSTERY:
        return []
    bad = [w for w in cfg["story.picture.blocked"] if w]
    errs = []
    for i, s in enumerate(shots):
        text = str(s.get("picture", "")).lower()
        w = next((w for w in bad if re.search(r"\b" + re.escape(w.lower()), text)), None)
        if w:
            errs.append(f"shot {i}: “{w}” is never shown in this channel's mysteries; show fear through faces, "
                        "shadows and light instead")  # fmt: skip
    return errs


# ------------------------------------------------------------------ packaging


NUMBER_WORDS = set(norm("एक दो तीन चार पांच पाँच छह छः सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह बीस तीस चालीस पचास सौ हज़ार "
                        "आधा आधी दोनों तीनों चारों पहला पहली दूसरा दूसरी तीसरा तीसरी").split())  # fmt: skip
EMOJI = re.compile("[\U0001f000-\U0001faff\u2600-\u27bf\u2b00-\u2bff]")


def counted(text: str) -> bool:
    return bool(re.search(r"\d", text)) or bool(set(norm(text).split()) & NUMBER_WORDS)


def title_errors(text: str) -> list[str]:
    """A mystery title: a countable contradiction, at most one emoji, then "| <object> का रहस्य"."""
    errs = []
    head, bar, tail = text.rpartition("|")
    if not bar or not norm(tail).endswith(norm("का रहस्य")) or len(norm(tail).split()) < 3:
        errs.append("must end with “| <object> का रहस्य”")
    if not counted(head if bar else text):
        errs.append("must open with a countable contradiction (a number: “तीन बच्चे, चार जोड़ी पैर”)")
    if len(EMOJI.findall(text)) > 1:
        errs.append("at most one emoji")
    return errs


def plan_errors(fmt: str, data: dict, children: set[str]) -> list[str]:
    """Format rules for the publish plan (titles and thumbnails), on top of publish.validate_plan."""
    if fmt != MYSTERY:
        return []
    errs = []
    for k, t in enumerate(data.get("titles") or []):
        errs += [f"titles[{k}] {e}" for e in title_errors(str(t.get("text", "")))]
    thumbs = data.get("thumbs") or []
    if thumbs and thumbs[0].get("layout") != "fear_object":
        errs.append('thumbs[0].layout must be "fear_object"')
    for k, t in enumerate(thumbs):
        n = len(f"{t.get('headline', '')} {t.get('sub', '')}".split())
        if not 3 <= n <= 5:
            errs.append(f"thumbs[{k}]: headline + sub must be 3–5 words together (now {n})")
        if t.get("layout") == "fear_object" and children and not set(t.get("characters") or []) & children:
            errs.append(f"thumbs[{k}]: fear_object shows one CHILD's frightened face: characters must name a child "
                        f"({', '.join(sorted(children))})")  # fmt: skip
    return errs


def source_line(outline: dict) -> str:
    """The devotional katha's source, for the description: "कथा का स्रोत: … (लोक परंपरा)"."""
    src = ((outline or {}).get("plot") or {}).get("source") or {}
    name = str(src.get("name", "")).strip()
    if not name:
        return ""
    ref = str(src.get("reference", "")).strip()
    folk = " (लोक परंपरा)" if src.get("type") == "folk_tradition" else ""
    return f"📖 कथा का स्रोत: {name}{f', {ref}' if ref else ''}{folk}"
