"""Sarvam AI Bulbul TTS (direct REST; Sarvam is not a LiteLLM provider). Facts: docs/vendors/sarvam.md."""

from __future__ import annotations

import base64
import random
import time

import httpx

from app.core.config import get_settings
from app.llm import settings_store
from app.llm.tts import TtsError, TtsResult, VoiceRef, duration_ms, join_wavs, split_text

KEY_VAR = "MHSQUARE_SARVAM_API_KEY"
MAX_CHARS = 2500  # per request, both models
PRICE_INR_PER_10K = {"bulbul:v3": 30.0, "bulbul:v4-flash": 20.0}
DEFAULT_MODEL = "bulbul:v3"
SAMPLE_RATE = 24000

V3_SPEAKERS = (
    "shubh aditya ritu priya neha rahul pooja rohan simran kavya amit dev ishita shreya ratan varun manan sumit "
    "roopa kabir aayan ashutosh advait anand tanya tarun sunny mani gokul vijay shruti suhani mohit kavitha rehan "
    "soham rupali"
).split()
# Hindi personas named in the docs (v4-flash has ~116; these are the drama/narration-relevant ones we know exist)
V4_HINDI = (
    "shubh_hi_stories_dramatic shubh_hi_stories_mixed ashok_hi_character advait_hi_character mukul_hi_suspense "
    "chhavi_hi_kids kunal_hi_kids ritu_hi_kids simran_hi_narration roopa_hi_narration shilpa_hi_narration "
    "tanya_hi_narration ratan_hi_customer_expressive ratan_hi_latenight_warm ratan_hi_latenight "
    "roopa_hi_companion suman_hi_companion shalini_hi_companion aarti_hi_customer aparna_hi_customer "
    "sanchita_hi_romantic ishita_hi_ads ishita_hi_devotional simran_hi_latenight"
).split()

RATE_TRIES = 5
SERVER_TRIES = 3
_sleep = time.sleep  # patched in tests


def api_key() -> str:
    return settings_store.read_raw().get(KEY_VAR, "")


def configured() -> bool:
    return bool(api_key())


def cost_usd(chars: int, model: str) -> float:
    inr = chars / 10_000 * PRICE_INR_PER_10K.get(model, PRICE_INR_PER_10K[DEFAULT_MODEL])
    return round(inr / get_settings().inr_per_usd, 6)


def _post(body: dict) -> bytes:
    key = api_key()
    if not key:
        raise TtsError("auth", "Sarvam is not set up: add the API key in Settings → AI providers")
    url = f"{get_settings().sarvam_url.rstrip('/')}/text-to-speech"
    rate = server = 0
    while True:
        try:
            r = httpx.post(url, json=body, headers={"api-subscription-key": key}, timeout=120)
        except httpx.HTTPError as e:
            r = None
            err = TtsError("transient", f"Sarvam unreachable: {type(e).__name__}")
        if r is not None:
            if r.status_code == 200:
                audios = (r.json() or {}).get("audios") or []
                if not audios:
                    raise TtsError("transient", "Sarvam returned no audio")
                return base64.b64decode("".join(audios))
            msg = _message(r)
            if r.status_code == 429:
                err = TtsError("rate_limit", f"Sarvam rate limit: {msg}")
            elif r.status_code >= 500:
                err = TtsError("transient", f"Sarvam HTTP {r.status_code}: {msg}")
            elif r.status_code == 402:
                raise TtsError("quota", f"Sarvam credits are used up: {msg}")
            elif r.status_code in (401, 403):
                raise TtsError("auth", f"Sarvam rejected the API key: {msg}")
            else:
                raise TtsError("needs_edit", f"Sarvam HTTP {r.status_code}: {msg}")
        if err.kind == "rate_limit" and rate < RATE_TRIES - 1:
            rate += 1
            _sleep(min(60, 2**rate) + random.uniform(0, 1))  # noqa: S311 - jitter
            continue
        if err.kind == "transient" and server < SERVER_TRIES - 1:
            server += 1
            _sleep(2 * server)
            continue
        raise err


def _message(r: httpx.Response) -> str:
    try:
        e = r.json().get("error", r.json())
        return str(e.get("message") if isinstance(e, dict) and e.get("message") else e)[:400]
    except ValueError:
        return r.text[:400]


class SarvamProvider:
    name = "sarvam"

    def synthesize(self, text: str, voice: VoiceRef, language: str) -> TtsResult:
        parts = split_text(text, MAX_CHARS)
        if not parts:
            raise TtsError("needs_edit", "nothing to say")
        model = voice.model or DEFAULT_MODEL
        s = voice.settings or {}
        clips = []
        for p in parts:
            body = {"text": p, "language_code": language, "model": model, "speaker": voice.speaker,
                    "speech_sample_rate": SAMPLE_RATE, "output_audio_codec": "wav", "enable_preprocessing": True}  # fmt: skip
            for k, lo, hi in (("pitch", -0.5, 0.5), ("pace", 0.5, 2.0), ("loudness", 0.1, 2.5), ("temperature", 0.01, 1.0)):  # fmt: skip
                if s.get(k) is not None:
                    body[k] = max(lo, min(hi, float(s[k])))
            clips.append(_post(body))
        audio = clips[0] if len(clips) == 1 else join_wavs(clips)
        chars = sum(len(p) for p in parts)
        return TtsResult(audio=audio, sample_rate=SAMPLE_RATE, duration_ms=duration_ms(audio), chars_billed=chars,
                         cost_usd=cost_usd(chars, model), meta={"parts": len(parts), "model": model})  # fmt: skip

    def list_voices(self, language: str | None = None) -> list[dict]:
        out = [{"speaker": s, "model": "bulbul:v3"} for s in V3_SPEAKERS]
        if language in (None, "hi-IN"):
            out += [{"speaker": s, "model": "bulbul:v4-flash"} for s in V4_HINDI]
        return out

    def estimate_cost_usd(self, text: str, model: str) -> float:
        return cost_usd(len(text), model)


def provider(name: str = "sarvam") -> SarvamProvider:
    if name != "sarvam":
        raise TtsError("needs_edit", f"TTS provider {name!r} is not enabled")
    return SarvamProvider()
