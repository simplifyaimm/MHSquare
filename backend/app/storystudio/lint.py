"""Script checks for the plot-driven story formats (decision #185): free, deterministic, run before any voice or
picture is paid for. Times are estimated from the word count (measured on delivered episodes: 2.7 words a second)."""

from __future__ import annotations

import json
import re
import unicodedata

from app.services.storage import get_storage

NARRATOR = "narrator"
WORDS_S, LINE_GAP_S = 2.7, 0.4
SETTINGS_KEY = "storystudio/{channel}/settings.json"  # overrides of DEFAULTS, one file per story channel

DEFAULTS: dict = {
    "story.max_narration_ratio": 0.15,
    "story.max_secret_s": 105,  # "within 90 s", with room for the estimate's error
    "story.max_locations": 6,
    "story.new_picture_every_s": 12,  # a new painting at most this often; cut-backs between are free
    "story.ledger.names": 15,
    "story.ledger.setting": 5,
    "story.ledger.archetype_window": 6,
    "story.ledger.archetype_max": 2,
    "story.lint.max_gap_s": 120,
    "story.lint.replay": 0.4,  # share of a line's 4-grams already heard in the opening
    "story.lint.repeat": 0.6,  # the same between any two scenes
    "story.lint.object_share": 0.7,
    "story.lint.turn": [0.4, 0.6],
    "story.lint.crutches": [
        "किसी को नहीं पता था", "किसी को पता नहीं था", "पूरी दुनिया हिलने वाली", "असली कहानी तो अब शुरू",
        "पैरों तले ज़मीन खिसक", "सबके होश उड़",
    ],
}  # fmt: skip


def settings(channel: str = "story") -> dict:
    st, key = get_storage(), SETTINGS_KEY.format(channel=channel)
    if st.exists(key):
        with st.open(key) as f:
            return {**DEFAULTS, **json.load(f)}
    return dict(DEFAULTS)


def norm(text: str) -> str:
    """Devanagari folded for matching: one spelling for nukta letters, nasal marks and joiners; no punctuation."""
    t = unicodedata.normalize("NFD", str(text or "")).replace("\u093c", "").replace("\u0901", "\u0902")
    t = re.sub("[\u200b-\u200d\ufeff]", "", t).lower()
    return " ".join(re.sub(r"[^\w\u0900-\u0963\u0966-\u097f]+", " ", t.replace("_", " ")).split())


def grams(text: str, n: int = 4) -> set[tuple[str, ...]]:
    w = norm(text).split()
    return {tuple(w[i : i + n]) for i in range(len(w) - n + 1)}


def rows(sp: dict) -> list[dict]:
    """Every line with its key, scene and estimated start/end in seconds."""
    out, t = [], 0.0
    for i, sc in enumerate(sp.get("scenes") or []):
        for j, ln in enumerate(sc.get("lines") or []):
            d = len(str(ln.get("text", "")).split()) / WORDS_S
            out.append({**ln, "key": f"s{i + 1:02d}_l{j + 1:02d}", "scene": i, "t": t, "end": t + d})
            t += d + LINE_GAP_S
    return out


def _issue(level: str, check: str, detail: str, keys=(), scenes=()) -> dict:
    return {
        "level": level,
        "check": check,
        "detail": detail,
        "lines": list(keys),
        "scenes": sorted(set(scenes)),
    }


def narration_ratio(ls: list[dict]) -> float:
    words = [(len(str(x["text"]).split()), x["speaker"] == NARRATOR) for x in ls]
    total = sum(n for n, _ in words)
    return sum(n for n, narr in words if narr) / total if total else 0.0


def _repeats(ls: list[dict], cfg: dict) -> list[dict]:
    out = []
    g = [grams(x["text"]) for x in ls]
    seen_opening, seen = [], []
    for b, x in enumerate(ls):
        if len(g[b]) < 2:
            continue
        for a in range(b):
            if ls[a]["scene"] == x["scene"] or len(g[a]) < 2:
                continue
            share = len(g[a] & g[b]) / min(len(g[a]), len(g[b]))
            opening = ls[a]["scene"] == 0
            if share > cfg["story.lint.replay" if opening else "story.lint.repeat"]:
                (seen_opening if opening else seen).append(x)
                break
    for hits, check, what in ((seen_opening, "opening_replayed", "repeats the opening"),
                              (seen, "line_repeated", "repeats an earlier scene")):  # fmt: skip
        if hits:
            out.append(_issue("fail", check, "; ".join(f"“{x['text'][:60]}” {what}" for x in hits[:4]),
                              [x["key"] for x in hits], [x["scene"] for x in hits]))  # fmt: skip
    return out


def _crutches(ls: list[dict], cfg: dict) -> list[dict]:
    out = []
    for phrase in cfg["story.lint.crutches"]:
        p = norm(phrase)
        hits = [x for x in ls if p in norm(x["text"])]
        if len(hits) > 1:
            out.append(_issue("fail", "crutch_phrase", f"“{phrase}” is used {len(hits)} times (at most once)",
                              [x["key"] for x in hits], [x["scene"] for x in hits[1:]]))  # fmt: skip
    return out


def _beats(ls: list[dict], beats: list[dict], cfg: dict) -> list[dict]:
    out = []
    at = {}
    for x in ls:
        if isinstance(x.get("beat"), int):
            at.setdefault(x["beat"], x)
    missing = [i for i in range(len(beats)) if i not in at]
    if missing:
        out.append(_issue("fail", "beats_missing", "outline beats never reached: " + ", ".join(map(str, missing))))  # fmt: skip
    marks = [0.0, *sorted(x["t"] for x in at.values()), ls[-1]["end"]]
    for a, b in zip(marks, marks[1:], strict=False):
        if b - a > cfg["story.lint.max_gap_s"]:
            sc = [x["scene"] for x in ls if a <= x["t"] < b]
            out.append(_issue("fail", "slow_stretch", f"{b - a:.0f} s with nothing new ({a:.0f}–{b:.0f} s)", (), sc[-1:]))  # fmt: skip
    return out


def check(sp: dict, outline: dict, fmt: str, voices: dict[str, str], cfg: dict) -> list[dict]:
    """All deterministic checks → issues, worst first. `voices`: character slug → speaker."""
    ls = rows(sp)
    if not ls:
        return [_issue("fail", "empty", "the script has no lines")]
    out = _repeats(ls, cfg) + _crutches(ls, cfg) + _beats(ls, outline.get("beats") or [], cfg)
    plot = outline.get("plot") or {}
    total = ls[-1]["end"]
    for i, sc in enumerate(sp["scenes"]):
        used: dict[str, str] = {}
        for c in {x["speaker"] for x in sc.get("lines") or []}:
            v = voices.get(c)
            if not v:
                out.append(_issue("fail", "voice_missing", f"{c} has no voice", (), [i]))
            elif v in used:
                out.append(_issue("fail", "voice_shared", f"{c} and {used[v]} share a voice", (), [i]))
            else:
                used[v] = c
    if fmt == "dialogue_drama":
        if ls[0]["speaker"] == NARRATOR:
            out.append(_issue("fail", "opening", "the first line must be spoken by a character", [ls[0]["key"]], [0]))  # fmt: skip
        r, cap = narration_ratio(ls), cfg["story.max_narration_ratio"]
        if r > cap:
            narr = [x for x in ls if x["speaker"] == NARRATOR]
            by: dict[int, int] = {}
            for x in narr:
                by[x["scene"]] = by.get(x["scene"], 0) + len(x["text"].split())
            worst = sorted(by, key=lambda k: -by[k])[:3]
            out.append(_issue("fail", "narration", f"{r:.0%} of the words are narration (cap {cap:.0%})",
                              [x["key"] for x in narr], worst))  # fmt: skip
        told = next((x for x in ls if x.get("secret")), None)
        if plot.get("audience_knowledge", "dramatic_irony") == "dramatic_irony":
            if told is None:
                out.append(_issue("fail", "secret", "the viewer is never told the secret", (), [0]))
            elif told["t"] > cfg["story.max_secret_s"]:
                out.append(_issue("fail", "secret", f"the viewer learns the secret only at {told['t']:.0f} s", [told["key"]], [0]))  # fmt: skip
        for i, sc in enumerate(sp["scenes"]):
            if len({x["speaker"] for x in sc["lines"]} - {NARRATOR}) < 2:
                out.append(_issue("warn", "one_voice", f"scene {i + 1} has fewer than two speakers", (), [i]))
    if fmt == "first_person_mystery":
        words = [norm(w) for w in plot.get("object_words") or [] if norm(w)]
        text = [norm(" ".join(x["text"] for x in sc["lines"])) for sc in sp["scenes"]]
        has = [any(w in t for w in words) for t in text]
        if words and sum(has) / len(has) < cfg["story.lint.object_share"]:
            out.append(_issue("fail", "object", f"the {plot.get('object', 'object')} is in only {sum(has)} of {len(has)} scenes",
                              (), [i for i, h in enumerate(has) if not h][:3]))  # fmt: skip
        if words and not has[-1]:
            out.append(_issue("fail", "ending", "the ending never returns to the opening's object", (), [len(has) - 1]))  # fmt: skip
        turn = next((i for i, b in enumerate(outline.get("beats") or []) if b.get("kind") == "turn"), None)
        hit = next((x for x in ls if turn is not None and x.get("beat") == turn), None)
        lo, hi = cfg["story.lint.turn"]
        if hit and not lo - 0.03 <= hit["t"] / total <= hi + 0.03:
            out.append(_issue("fail", "turn", f"the turn comes at {hit['t'] / total:.0%} (should be {lo:.0%}–{hi:.0%})", [hit["key"]]))  # fmt: skip
    return sorted(out, key=lambda x: x["level"] != "fail")
