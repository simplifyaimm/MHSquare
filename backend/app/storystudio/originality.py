"""Originality engine: keep every episode genuinely different (YouTube's "repetitive content" policy).

A premise is compared with the channel's last finished episodes by fingerprint-field overlap and logline word
overlap; rotation rules stop the same twist / ending / premise type coming back too soon; overused formulas are
allowed only rarely."""

from __future__ import annotations

import re

RECENT = 30
ROTATION = {"twist_type": 5, "ending_type": 3, "premise_type": 4}  # can't repeat within N episodes
FIELDS = ("premise_type", "core_conflict", "twist_type", "ending_type", "moral")
THRESHOLD = 0.62
FORMULAS = [
    {"id": "disguised_rich", "pattern": r"disguis|undercover|pretend(s|ing)? to be poor|hidden identity",
     "about": "rich person disguised as poor is mistreated, then reveals identity", "every": 10},
]  # fmt: skip


def _norm(s) -> str:
    return re.sub(r"[^a-z0-9 ]", " ", str(s or "").lower()).strip()


def _words(s: str) -> set[str]:
    stop = {
        "the",
        "a",
        "an",
        "and",
        "of",
        "to",
        "in",
        "is",
        "his",
        "her",
        "their",
        "with",
        "for",
        "on",
        "who",
        "but",
    }
    return {w for w in _norm(s).split() if len(w) > 2 and w not in stop}


def similarity(a: dict, b: dict) -> float:
    """0..1: share of matching fingerprint fields (60%) + logline/premise word overlap (40%)."""
    same = sum(1 for f in FIELDS if _norm(a.get(f)) and _norm(a.get(f)) == _norm(b.get(f)))
    wa, wb = (
        _words(f"{a.get('logline', '')} {a.get('core_conflict', '')}"),
        _words(f"{b.get('logline', '')} {b.get('core_conflict', '')}"),
    )
    jac = len(wa & wb) / len(wa | wb) if wa and wb else 0.0
    return round(0.6 * same / len(FIELDS) + 0.4 * min(1.0, jac * 2), 3)


def check(candidate: dict, past: list[dict], threshold: float = THRESHOLD) -> dict:
    """`past`: fingerprints of finished episodes, newest first. → {ok, reasons, closest, score}."""
    past = past[:RECENT]
    reasons: list[str] = []
    closest, best = None, 0.0
    for p in past:
        s = similarity(candidate, p)
        if s > best:
            closest, best = p, s
    if best >= threshold and closest:
        reasons.append(f"too close to “{closest.get('title', '?')}” (similarity {best:.2f})")
    for field, n in ROTATION.items():
        v = _norm(candidate.get(field))
        if v and any(_norm(p.get(field)) == v for p in past[:n]):
            reasons.append(
                f"same {field.replace('_', ' ')} (“{candidate.get(field)}”) used in the last {n} episodes"
            )
    text = " ".join(str(candidate.get(k, "")) for k in ("logline", "premise_type", "core_conflict", "hook"))
    for f in FORMULAS:
        if re.search(f["pattern"], text, re.I) and any(
            re.search(
                f["pattern"],
                " ".join(str(p.get(k, "")) for k in ("logline", "premise_type", "core_conflict")),
                re.I,
            )
            for p in past[: f["every"]]
        ):
            reasons.append(f"overused formula ({f['about']}): at most once per {f['every']} episodes")
    return {"ok": not reasons, "reasons": reasons, "score": best,
            "closest": (closest or {}).get("title") if best >= 0.3 else None}  # fmt: skip
