"""Originality engine: keep every episode genuinely different (YouTube's "repetitive content" policy).

A premise is compared with the channel's last finished episodes by fingerprint-field overlap and logline word
overlap; rotation rules stop the same twist / ending / premise type coming back too soon; overused formulas are
allowed only rarely.

A series FORMAT (decision #165) is the channel's chosen recurring shape, e.g. `hidden_identity`. Inside a format the
shape itself may repeat (its formula is not "overused" there), so variety is enforced on the format's own axes —
who the hero really is, who bullies him, how the truth comes out — and the format's shared words don't count as
logline overlap."""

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

FORMATS = {
    # the plot-driven formats (plot.py) keep their own ledger: names, setting, scheme, resolution, archetype
    "dialogue_drama": {"label": "Dialogue drama (a wrong, a scheme, a deadline, proof in public)",
                       "allows": ["disguised_rich"], "rotation": {}, "fields": (), "common": set()},
    "first_person_mystery": {"label": "Village mystery (a man remembers a childhood winter; fear turns to grief)",
                             "allows": [], "rotation": {}, "fields": (), "common": set()},
    "devotional_katha": {"label": "Devotional katha (a devotee tested, faith kept at a cost; named source)",
                         "allows": [], "rotation": {}, "fields": (), "common": set()},
    "family": {"label": "Family drama (any story)", "allows": [], "rotation": {}, "fields": (), "common": set()},
    "hidden_identity": {
        "label": "Power reveal (hidden identity, kindness rewarded, rise after rejection, second chance, lost heir)",
        "allows": ["disguised_rich"],
        # premise_type/twist_type are the format itself here: rotate the format's own axes instead
        "rotation": {"sub_type": 2, "true_identity": 3, "bullies": 2, "reveal_device": 4, "setting": 2, "ending_type": 3},
        "skip_rotation": ["premise_type", "twist_type"],
        "fields": ("sub_type", "true_identity", "bullies", "reveal_device", "setting"),
        "common": {"wife", "husband", "law", "laws", "mother", "brother", "family", "rich", "poor", "billionaire",
                   "secret", "secretly", "identity", "hidden", "reveal", "reveals", "revealed", "humiliate",
                   "humiliated", "humiliates", "insult", "insulted", "insults", "mock", "mocks", "mocked", "vikram",
                   "kavya", "kamla", "bunty", "useless", "truth", "real"},
    },
    "history_life": {
        "label": "Purana zamana (how people lived 100 years ago, told through one family)",
        "allows": [],
        "rotation": {"era": 2, "subject": 6},
        "skip_rotation": ["twist_type"],  # no twist here: the hook is a question about the past
        "fields": ("era", "subject"),
        "common": {"village", "family", "winter", "summer", "years", "ago", "old", "times", "people", "life",
                   "lived", "how", "without", "100", "1920", "zamana"},
    },
    "family_justice": {
        "label": "Emotional injustice & family betrayal (wronged mother/father/orphan/maid, justice at the end)",
        "allows": [],  # NOT a secret-owner reveal: that is hidden_identity's job
        "rotation": {"sub_type": 2, "victim": 3, "wrongdoers": 2, "setting": 2, "turning_point": 4, "ending_type": 3},
        "skip_rotation": ["premise_type", "twist_type"],
        "fields": ("sub_type", "victim", "wrongdoers", "setting", "turning_point"),
        "common": {"mother", "father", "son", "daughter", "family", "poor", "old", "insult", "insulted", "humiliated",
                   "humiliate", "betray", "betrayed", "justice", "house", "home", "truth", "everyone", "shocked"},
    },
}  # fmt: skip
DEFAULT_FORMAT = "dialogue_drama"


def _norm(s) -> str:
    return re.sub(r"[^a-z0-9 ]", " ", str(s or "").lower()).strip()


STOP = {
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


def _words(s: str, common: set[str] | frozenset[str] = frozenset()) -> set[str]:
    return {w for w in _norm(s).split() if len(w) > 2 and w not in STOP and w not in common}


def similarity(a: dict, b: dict, fmt: str = "family") -> float:
    """0..1: share of matching fingerprint fields (60%) + logline/premise word overlap (40%)."""
    f = FORMATS.get(fmt, FORMATS["family"])
    fields = [x for x in (*FIELDS, *f["fields"]) if x not in f.get("skip_rotation", [])]
    same = sum(1 for k in fields if _norm(a.get(k)) and _norm(a.get(k)) == _norm(b.get(k)))
    wa = _words(f"{a.get('logline', '')} {a.get('core_conflict', '')}", f["common"])
    wb = _words(f"{b.get('logline', '')} {b.get('core_conflict', '')}", f["common"])
    jac = len(wa & wb) / len(wa | wb) if wa and wb else 0.0
    return round(0.6 * same / len(fields) + 0.4 * min(1.0, jac * 2), 3)


def check(candidate: dict, past: list[dict], threshold: float = THRESHOLD, fmt: str = "family") -> dict:
    """`past`: fingerprints of finished episodes, newest first. → {ok, reasons, closest, score}."""
    f = FORMATS.get(fmt, FORMATS["family"])
    past = past[:RECENT]
    same_fmt = [p for p in past if p.get("format", "family") == fmt]
    reasons: list[str] = []
    closest, best = None, 0.0
    for p in past:
        s = similarity(candidate, p, fmt if p.get("format", "family") == fmt else "family")
        if s > best:
            closest, best = p, s
    if best >= threshold and closest:
        reasons.append(f"too close to “{closest.get('title', '?')}” (similarity {best:.2f})")
    rotation = {k: n for k, n in ROTATION.items() if k not in f.get("skip_rotation", [])}
    for field, n in rotation.items():
        v = _norm(candidate.get(field))
        if v and any(_norm(p.get(field)) == v for p in past[:n]):
            reasons.append(
                f"same {field.replace('_', ' ')} (“{candidate.get(field)}”) used in the last {n} episodes"
            )
    for field, n in f["rotation"].items():
        if field in rotation:
            continue
        v = _norm(candidate.get(field))
        if v and any(_norm(p.get(field)) == v for p in same_fmt[:n]):
            reasons.append(
                f"same {field.replace('_', ' ')} (“{candidate.get(field)}”) in the last {n} episodes of this format"
            )
    text = " ".join(str(candidate.get(k, "")) for k in ("logline", "premise_type", "core_conflict", "hook"))
    for fm in FORMULAS:
        if fm["id"] in f["allows"]:
            continue
        if re.search(fm["pattern"], text, re.I) and any(
            re.search(
                fm["pattern"],
                " ".join(str(p.get(k, "")) for k in ("logline", "premise_type", "core_conflict")),
                re.I,
            )
            for p in past[: fm["every"]]
        ):
            reasons.append(f"overused formula ({fm['about']}): at most once per {fm['every']} episodes")
    return {"ok": not reasons, "reasons": reasons, "score": best,
            "closest": (closest or {}).get("title") if best >= 0.3 else None}  # fmt: skip
