"""Script checks for the plot-driven story formats (decision #185): free, deterministic, run before any voice or
picture is paid for. Times are estimated from the word count (measured on delivered episodes: 2.7 words a second)."""

from __future__ import annotations

import io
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
    # ---- channel strategy (decision #189), editable in Story settings
    "story.format_mix": {"first_person_mystery": 65, "devotional_katha": 25, "dialogue_drama": 10, "case_study": 0},
    "story.default_format": "first_person_mystery",
    "story.mix_window": 20,  # the last N episodes the mix is measured on
    "story.lengths": {"devotional_katha": [720, 1080, 1500]},
    "story.default_length": {"devotional_katha": 1080},
    "story.picture_pace_reference_s": 840,  # longer episodes space their new pictures out, to stay in the $10 budget
    "story.festivals": [],  # [{"name": "दिवाली", "date": "2027-10-29"}]
    "story.festival_lead_days": [14, 21],  # a devotional episode goes out 2-3 weeks before the festival
    "story.competitor_titles": [],  # premise research: titles of other channels' videos, never to be copied
    "story.competitor_threshold": 0.6,
    "story.made_for_kids": {"first_person_mystery": False},  # the publish kit's audience setting, per format
    # ---- village mystery: the ending must turn fear into grief, guilt or kindness; no gore, possession, harm to children
    "story.lint.ending_share": 0.15,
    "story.lint.fear_words": [
        "डर", "भूत", "चुड़ैल", "साया", "साये", "चीख", "सिहर", "काँप", "कांप", "ख़ौफ़", "दहशत", "भयानक", "भय",
        "रोंगटे", "परछाई", "सन्नाटा", "आहट", "प्रेत", "आत्मा",
    ],
    "story.lint.feeling_words": [
        "रोया", "रोई", "रोए", "रोने", "रोते", "रो पड़", "आँसू", "आंसू", "यादें", "याद आ", "याद कर", "याद में", "दुख", "दुःख", "ग़म", "शोक", "बिछड़",
        "अकेल", "माफ़", "क्षमा", "शर्मिंद", "शर्म आ", "शर्म से", "पछता", "ग़लती", "गलती", "अफ़सोस", "प्यार", "ममता", "गले लगा", "सहारा",
        "मदद", "दया", "करुणा", "आशीर्वाद", "सुकून", "चैन", "शांति मिल", "श्रद्धांजलि", "मुस्कुरा", "मुस्कान", "धन्यवाद",
        "शुक्रिया", "अपनापन",
    ],
    "story.lint.blocked": [
        "ख़ून से लथपथ", "खून की धार", "ख़ून बह", "ख़ून टपक", "लहूलुहान", "कटा हुआ सिर", "कटा सिर", "सिर धड़ से",
        "आँखें निकाल", "अंतड़ि", "लाश के टुकड़े", "भूत सवार", "आत्मा सवार", "प्रेत सवार", "चुड़ैल सवार",
        "शरीर में घुस", "बदन में घुस", "आत्मा घुस", "भूत उतार", "बच्चे को मार", "बच्ची को मार", "बच्चे को पीट",
        "बच्ची को पीट", "बच्चे का गला", "बच्ची का गला", "बच्चे को जला", "बच्ची को जला", "बच्चे को डुबो",
        "बच्ची को डुबो", "बच्चे को फेंक", "बच्ची को फेंक",
    ],
    "story.picture.blocked": [
        "blood", "bloody", "bleeding", "gore", "gory", "corpse", "dead body", "severed", "wound", "injured",
        "possessed", "possession by", "demon", "exorcis", "noose", "hanged", "skeleton", "skull", "strangl",
        "beaten", "slapping", "stabb",
    ],
    # ---- devotional katha: real saints only as folk tradition told as legend; never compare faiths or sects
    "story.katha.saints": [
        "kabir", "tulsidas", "surdas", "mirabai", "meerabai", "meera bai", "raidas", "ravidas", "tukaram", "namdev", "dnyaneshwar",
        "gyaneshwar", "chaitanya", "narsinh mehta", "narsi mehta", "eknath", "ramananda", "vallabhacharya",
        "shankaracharya", "ramakrishna", "vivekananda", "sai baba", "guru nanak", "bulleh shah", "nizamuddin",
        "samarth ramdas", "jalaram", "कबीर", "तुलसीदास", "सूरदास", "मीराबाई", "मीरा बाई", "रैदास", "रविदास", "तुकाराम", "नामदेव",
        "ज्ञानेश्वर", "चैतन्य", "नरसी मेहता", "नरसिंह मेहता", "एकनाथ", "रामानंद", "वल्लभाचार्य", "शंकराचार्य",
        "रामकृष्ण", "विवेकानंद", "साईं बाबा", "गुरु नानक", "बुल्ले शाह", "निज़ामुद्दीन", "समर्थ रामदास", "जलाराम",
    ],
    "story.katha.legend_marks": ["कहते हैं", "मान्यता है", "लोककथा", "लोक कथा", "किंवदंती", "बताते हैं", "सुनते हैं",
                                 "लोग कहते", "कथा है"],
    "story.katha.compare": [
        "दूसरे धर्म", "दूसरा धर्म", "दूसरी जाति", "दूसरे पंथ", "दूसरे संप्रदाय", "असली भगवान", "झूठा भगवान",
        "झूठे भगवान", "सच्चा धर्म", "झूठा धर्म", "से बड़ा भगवान", "से बड़े भगवान", "से बड़ी देवी", "से बड़ा देवता",
        "से बड़ा धर्म", "से ऊँचा धर्म", "उनके भगवान", "उनका भगवान", "हमारा धर्म बड़ा",
    ],
    # model routes per stage (#190): provider anthropic | gemini | sarvam | openrouter (the old shared route);
    # batch = the provider's batch API at half price (the stage waits, then resumes by itself)
    "story.models": {
        **{s: {"provider": "anthropic", "model": "claude-opus-5-5", "batch": False}
           for s in ("premise", "outline", "screenplay", "scenes", "hero", "illustrate")},
        "scene_plan": {"provider": "anthropic", "model": "claude-sonnet-5-5", "batch": False,
                       "effort": "medium", "thinking": "off"},  # per act (#191); layout needs less thinking than writing (#193)
        "publish": {"provider": "anthropic", "model": "claude-haiku-5-5", "batch": False},  # titles, description (#191)
        "pictures": {"provider": "gemini", "model": "gemini-2.5-flash-image", "batch": True},
        "thumbnails": {"provider": "gemini", "model": "gemini-2.5-flash-image", "batch": False},
    },
    "story.images.keyframe_mode": "batch",  # "batch": all shots in one half-price job after the shot list is approved
    "story.clips_per_episode": 3,  # animated clips: hook, turn, climax (an episode can change its own number)
    "story.subtle_clips": 4,  # short small-movement clips spread through the middle (#193), only when pictures are funded
    "story.max_repaints": 2,
    "story.packaging_reserve_usd": 0.30,  # kept back from painting for titles and thumbnail art (#191)  # per shot, counting refused-picture retries and asked-for repaints
    "story.ab_keyframes": 10,  # the A/B test paints this many shots with each picture model
    "story.ab_picture_models": [{"provider": "gemini", "model": "gemini-2.5-flash-image"},
                                {"provider": "openrouter_direct", "model": "google/gemini-3-pro-image"}],
    "story.batch_max_wait_h": 26,  # a batch still running after this is cancelled and the stage does the rest itself
    "story.blind_test_models": [{"provider": "anthropic", "model": "claude-opus-5-5"},
                                {"provider": "sarvam", "model": "sarvam-105b"},
                                {"provider": "anthropic", "model": "claude-haiku-5-5"}],
}  # fmt: skip
EDITABLE = ("story.format_mix", "story.default_format", "story.mix_window", "story.lengths", "story.default_length",
            "story.festivals", "story.festival_lead_days", "story.competitor_titles", "story.competitor_threshold",
            "story.made_for_kids", "story.picture_pace_reference_s", "story.models", "story.batch_max_wait_h",
            "story.blind_test_models", "story.images.keyframe_mode", "story.clips_per_episode", "story.subtle_clips", "story.max_repaints",
            "story.ab_keyframes", "story.ab_picture_models", "story.packaging_reserve_usd")  # fmt: skip
LIMITS = {
    "story.packaging_reserve_usd": (0.0, 2.0),
    "story.clips_per_episode": (0, 6),
    "story.subtle_clips": (0, 10),
    "story.max_repaints": (0, 5),
    "story.ab_keyframes": (2, 20),
}


def merge_models(saved: dict) -> dict:
    """Saved routes over the defaults. A saved route on the default model keeps the default's extra fields (effort,
    thinking) it doesn't name, so a setting added later reaches stories whose routes were saved before (#193)."""
    out = dict(DEFAULTS["story.models"])
    for stage, r in saved.items():
        d = out.get(stage) or {}
        same = (
            isinstance(r, dict)
            and r.get("model") == d.get("model")
            and r.get("provider") == d.get("provider")
        )
        out[stage] = {**d, **r} if same else r
    return out


def settings(channel: str = "story") -> dict:
    st, key = get_storage(), SETTINGS_KEY.format(channel=channel)
    if st.exists(key):
        with st.open(key) as f:
            saved = json.load(f)
        # a stage added later keeps its default model when older saved settings don't name it
        return {
            **DEFAULTS,
            **saved,
            "story.models": merge_models(saved.get("story.models") or {}),
        }
    return dict(DEFAULTS)


def save_settings(changes: dict, channel: str = "story") -> dict:
    """Store new values for editable settings (each must keep its default's type) → all settings."""
    bad = [k for k in changes if k not in EDITABLE]
    if bad:
        raise ValueError(f"not an editable setting: {', '.join(bad)}")
    for k, v in changes.items():
        want = type(DEFAULTS[k])
        if not (isinstance(v, want) or (want is float and isinstance(v, int) and not isinstance(v, bool))):
            raise ValueError(f"{k} must be {want.__name__}")
    for k, (lo, hi) in LIMITS.items():
        if k in changes and not lo <= changes[k] <= hi:
            raise ValueError(f"{k} must be {lo}-{hi}")
    if changes.get("story.images.keyframe_mode", "batch") not in ("batch", "live"):
        raise ValueError("story.images.keyframe_mode must be batch or live")
    if "story.models" in changes:
        from app.storystudio import providers

        errs = providers.route_errors(changes["story.models"])
        if errs:
            raise ValueError("; ".join(errs))
        changes = {**changes, "story.models": {**DEFAULTS["story.models"], **changes["story.models"]}}
    st, key = get_storage(), SETTINGS_KEY.format(channel=channel)
    old = {}
    if st.exists(key):
        with st.open(key) as f:
            old = json.load(f)
    st.put_stream(key, io.BytesIO(json.dumps({**old, **changes}, ensure_ascii=False, indent=1).encode()))
    return settings(channel)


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


def hits(text: str, words: list[str]) -> int:
    """How many words of the text start with one of the stems (a stem with a space is matched as a phrase)."""
    t = norm(text)
    toks, stems = t.split(), [norm(w) for w in words if norm(w)]
    return sum(1 for w in toks if any(" " not in s and w.startswith(s) for s in stems)) + sum(
        t.count(s) for s in stems if " " in s
    )


def phrases(ls: list[dict], words: list[str]) -> list[tuple[dict, str]]:
    """Lines containing one of the phrases, with the phrase."""
    out = []
    for x in ls:
        t = f" {norm(x['text'])} "
        p = next((w for w in words if norm(w) and f" {norm(w)}" in t), None)
        if p:
            out.append((x, p))
    return out


def _blocked(ls: list[dict], words: list[str], check_: str, why: str) -> list[dict]:
    found = phrases(ls, words)
    if not found:
        return []
    return [_issue("fail", check_, f"{why}: " + "; ".join(f"“{p}” in “{x['text'][:50]}”" for x, p in found[:4]),
                   [x["key"] for x, _ in found], [x["scene"] for x, _ in found])]  # fmt: skip


def ending_feeling(ls: list[dict], cfg: dict) -> tuple[int, int, list[dict]]:
    """Fear and feeling words in the last part of the script (by time) → (fear, feeling, those lines)."""
    total = ls[-1]["end"]
    tail = [x for x in ls if x["end"] >= total * (1 - cfg["story.lint.ending_share"])] or ls[-1:]
    text = " ".join(x["text"] for x in tail)
    return hits(text, cfg["story.lint.fear_words"]), hits(text, cfg["story.lint.feeling_words"]), tail


def _mystery_safety(ls: list[dict], cfg: dict) -> list[dict]:
    out = _blocked(ls, cfg["story.lint.blocked"], "not_allowed", "gore, possession or harm to a child")
    fear, feeling, tail = ending_feeling(ls, cfg)
    if feeling == 0 or fear > feeling:
        out.append(_issue("fail", "ending_horror",
                          f"the ending stays fearful ({fear} fear words, {feeling} of grief, guilt or kindness in the "
                          "last part): turn the fear into grief, guilt or kindness",
                          [x["key"] for x in tail][-3:], [tail[-1]["scene"]]))  # fmt: skip
    return out


def _katha(ls: list[dict], sp: dict, plot: dict, cfg: dict) -> list[dict]:
    out = _blocked(ls, cfg["story.katha.compare"], "compares_faiths", "never compare faiths, sects or gods")
    words = [norm(w) for w in plot.get("opening_words") or [] if norm(w)]
    first = norm(" ".join(x["text"] for x in ls if x["scene"] == 0))
    last = norm(" ".join(x["text"] for x in ls if x["scene"] == ls[-1]["scene"]))
    if words and not any(w in first for w in words):
        out.append(_issue("fail", "opening", "the opening never says its contradiction (" + ", ".join(words) + ")",
                          [ls[0]["key"]], [0]))  # fmt: skip
    if words and not any(w in last for w in words):
        out.append(_issue("fail", "ending", "the payoff never answers the opening (" + ", ".join(words) + ")",
                          (), [ls[-1]["scene"]]))  # fmt: skip
    src = plot.get("source") or {}
    if src.get("type") == "folk_tradition" or plot.get("historical_figure"):
        early = [x for x in ls if x["scene"] <= 1]
        if not phrases(early, cfg["story.katha.legend_marks"]):
            out.append(_issue("fail", "legend", "a folk tradition (or a real saint's story) must be told as a legend "
                              "near the start: “कहते हैं…”, “मान्यता है…”", (), [0]))  # fmt: skip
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
        out += _mystery_safety(ls, cfg)
    if fmt == "devotional_katha":
        out += _katha(ls, sp, plot, cfg)
    return sorted(out, key=lambda x: x["level"] != "fail")
