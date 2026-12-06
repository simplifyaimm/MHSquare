"""Voice casting for the story cast (Sarvam Bulbul).

The docs give no gender or age per speaker, so casting works in two steps:
1. Defaults from the docs' Hindi recommendations (male: shubh, ashutosh; female: priya, suhani) and the kids /
   narration personas, with pace and pitch shaping age (elders a little slower and lower).
2. `survey()` (once the key is set; ~₹8 for all candidates) speaks one test line per candidate and measures its
   pitch. `auto_cast()` then gives every character a distinct voice of the right register. I confirm by ear.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from app.llm.tts import TtsError, VoiceRef, sarvam
from app.services.storage import get_storage
from app.storystudio import audio

SURVEY_KEY = "storystudio/casting/survey.json"
TEST_LINE = "अरे बेटा, ज़रा इधर आओ। आज मैं तुम्हें एक बहुत ज़रूरी बात बताना चाहती हूँ।"

# register = how high the voice sits; elders are shaped with pace/pitch on top
DEFAULTS: dict[tuple[str, str], dict] = {
    ("male", "adult"): {"model": "bulbul:v3", "speaker": "shubh", "settings": {"pace": 1.0}},
    ("female", "adult"): {"model": "bulbul:v3", "speaker": "priya", "settings": {"pace": 1.0}},
    # measured 2026-12-06 (pitch survey): suhani 235 Hz / ashutosh 151 Hz sat too high for elders
    ("male", "elder"): {
        "model": "bulbul:v4-flash",
        "speaker": "ashok_hi_character",
        "settings": {"pace": 0.88, "pitch": -0.15},
    },
    ("female", "elder"): {
        "model": "bulbul:v3",
        "speaker": "roopa",
        "settings": {"pace": 0.88, "pitch": -0.1},
    },
    ("male", "teen"): {"model": "bulbul:v3", "speaker": "aayan", "settings": {"pace": 1.05}},
    ("female", "teen"): {"model": "bulbul:v3", "speaker": "ishita", "settings": {"pace": 1.05}},
    # kunal_hi_kids measures 127 Hz (an adult man for kids' content); rohan lifted +0.3 sits ~230 Hz, a boy
    ("male", "child"): {"model": "bulbul:v3", "speaker": "rohan", "settings": {"pace": 1.05, "pitch": 0.3}},
    ("female", "child"): {
        "model": "bulbul:v4-flash",
        "speaker": "chhavi_hi_kids",
        "settings": {"pace": 1.05, "pitch": 0.15},
    },
}
# the channel's storyteller: the deepest Hindi voice measured (89 Hz), made for dramatic stories
NARRATOR = {"model": "bulbul:v4-flash", "speaker": "shubh_hi_stories_dramatic", "settings": {"pace": 0.95}}
NARRATOR_SLUG = "narrator"
NARRATOR_KEY = "storystudio/{channel}/narrator.json"
ALTERNATES = {  # a second voice when two characters share a register
    ("male", "adult"): {"model": "bulbul:v3", "speaker": "rahul", "settings": {}},
    ("female", "adult"): {"model": "bulbul:v3", "speaker": "neha", "settings": {}},
    ("male", "elder"): {"model": "bulbul:v3", "speaker": "ratan", "settings": {"pace": 0.88, "pitch": -0.05}},
    ("female", "elder"): {
        "model": "bulbul:v3",
        "speaker": "suhani",
        "settings": {"pace": 0.88, "pitch": -0.12},
    },
}


def default_voice(traits: dict, used: set[str] | None = None) -> dict:
    key = (traits.get("gender", "male"), traits.get("age", "adult"))
    v = DEFAULTS.get(key, DEFAULTS[("male", "adult")])
    if used and v["speaker"] in used and key in ALTERNATES:
        v = ALTERNATES[key]
    return {"provider": "sarvam", **json.loads(json.dumps(v))}


def survey_data() -> dict:
    st = get_storage()
    if not st.exists(SURVEY_KEY):
        return {}
    with st.open(SURVEY_KEY) as f:
        return json.load(f)


def survey(speakers: list[tuple[str, str]] | None = None) -> tuple[dict, float]:
    """Speak TEST_LINE with each (model, speaker); measure pitch. Returns ({model:speaker → {f0}}, cost_usd)."""
    prov = sarvam.SarvamProvider()
    if speakers is None:
        speakers = [(v["model"], v["speaker"]) for v in prov.list_voices("hi-IN")]
    data, cost = survey_data(), 0.0
    with tempfile.TemporaryDirectory() as td:
        for model, spk in speakers:
            k = f"{model}:{spk}"
            if k in data:
                continue
            try:
                res = prov.synthesize(TEST_LINE, VoiceRef("sarvam", spk, model), "hi-IN")
                cost += res.cost_usd
                raw, norm = Path(td) / "a.wav", Path(td) / "b.wav"
                raw.write_bytes(res.audio)
                audio.normalise(raw, norm)
                f0 = audio.pitch_hz(audio.samples(norm.read_bytes()))
            except TtsError as e:
                if e.kind in ("auth", "quota"):
                    raise
                continue  # one odd voice doesn't stop the survey
            except RuntimeError:
                continue
            data[k] = {"f0": f0, "gender": "female" if f0 >= 165 else "male"}
            _save(data, Path(td))
    return data, cost


def _save(data: dict, td: Path) -> None:
    out = td / "survey.json"
    out.write_text(json.dumps(data, indent=1), "utf-8")
    get_storage().put_file(SURVEY_KEY, out)


def auto_cast(chars: list[dict]) -> dict[str, dict]:
    """slug → voice for characters without a locked voice. Uses the pitch survey when present: within a gender,
    lower voices go to elders/adults and the highest to children; every character gets a different speaker."""
    data = survey_data()
    used: set[str] = {c["voice"]["speaker"] for c in chars if c.get("voice", {}).get("speaker")}
    out: dict[str, dict] = {}
    for c in chars:
        if c.get("voice", {}).get("speaker"):
            continue
        t = c["traits"]
        v = default_voice(t, used)
        if data and t.get("age") != "child":
            pool = sorted(((k, d["f0"]) for k, d in data.items() if d["gender"] == t.get("gender") and d["f0"]
                           and k.split(":", 2)[-1] not in used and "_kids" not in k), key=lambda x: x[1])  # fmt: skip
            if pool:
                want = {"elder": 0.15, "adult": 0.4, "teen": 0.8}.get(t.get("age", "adult"), 0.4)
                k, _ = pool[min(len(pool) - 1, int(len(pool) * want))]
                model, spk = k.rsplit(":", 1)
                v = {"provider": "sarvam", "model": model, "speaker": spk, "settings": v["settings"]}
        used.add(v["speaker"])
        out[c["slug"]] = v
    return out


def narrator_voice(channel: str = "story") -> dict:
    """The channel's narrator voice (Settings in the Cast tab); NARRATOR until changed."""
    st = get_storage()
    key = NARRATOR_KEY.format(channel=channel)
    if st.exists(key):
        with st.open(key) as f:
            return json.load(f)
    return {"provider": "sarvam", **json.loads(json.dumps(NARRATOR))}


def save_narrator_voice(voice: dict, channel: str = "story") -> None:
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "narrator.json"
        out.write_text(json.dumps(voice), "utf-8")
        get_storage().put_file(NARRATOR_KEY.format(channel=channel), out)
