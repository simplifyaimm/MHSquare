"""Text-to-speech adapter: one interface, pluggable providers (Sarvam Bulbul is the Story Studio default).

Providers return WAV bytes; callers cache by `cache_key` so an unchanged line is never paid for twice.
"""

from __future__ import annotations

import hashlib
import io
import json
import re
import wave
from dataclasses import dataclass, field
from typing import Protocol


class TtsError(RuntimeError):
    """kind: rate_limit | transient | needs_edit (the text or settings were rejected) | auth | quota."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


@dataclass(frozen=True)
class VoiceRef:
    provider: str
    speaker: str
    model: str
    settings: dict = field(default_factory=dict)  # pitch, pace, loudness, temperature


@dataclass
class TtsResult:
    audio: bytes  # WAV
    sample_rate: int
    duration_ms: int
    chars_billed: int
    cost_usd: float
    meta: dict = field(default_factory=dict)


class TtsProvider(Protocol):
    name: str

    def synthesize(self, text: str, voice: VoiceRef, language: str) -> TtsResult: ...

    def list_voices(self, language: str | None = None) -> list[dict]: ...

    def estimate_cost_usd(self, text: str, model: str) -> float: ...


def cache_key(voice: VoiceRef, language: str, text: str) -> str:
    raw = json.dumps([voice.provider, voice.model, voice.speaker, voice.settings, language, text.strip()],
                     sort_keys=True, ensure_ascii=False)  # fmt: skip
    return hashlib.sha256(raw.encode()).hexdigest()


_SENTENCE = re.compile(r"(?<=[।?!.])\s+")


def split_text(text: str, limit: int) -> list[str]:
    """Split at sentence ends (। ? ! .) into parts of at most `limit` chars; a sentence that is still too long
    is split between words. Never cuts a word."""
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return [text] if text else []
    parts: list[str] = []
    cur = ""
    for sent in _SENTENCE.split(text):
        pieces = [sent]
        if len(sent) > limit:  # one huge sentence: fall back to word boundaries
            pieces, w = [], ""
            for word in sent.split(" "):
                if len(word) > limit:
                    raise TtsError("needs_edit", f"a single word is longer than {limit} characters")
                if w and len(w) + 1 + len(word) > limit:
                    pieces.append(w)
                    w = word
                else:
                    w = f"{w} {word}".strip()
            if w:
                pieces.append(w)
        for p in pieces:
            if cur and len(cur) + 1 + len(p) > limit:
                parts.append(cur)
                cur = p
            else:
                cur = f"{cur} {p}".strip()
    if cur:
        parts.append(cur)
    return parts


def wav_info(data: bytes) -> tuple[int, int, int, int, bytes]:
    """(sample_rate, channels, sample_width, n_frames, pcm) of a WAV."""
    with wave.open(io.BytesIO(data)) as w:
        return (
            w.getframerate(),
            w.getnchannels(),
            w.getsampwidth(),
            w.getnframes(),
            w.readframes(w.getnframes()),
        )


def join_wavs(clips: list[bytes], pause_ms: int = 250) -> bytes:
    """Concatenate WAVs of the same format with a short silence between them."""
    rate, ch, sw, _, _ = wav_info(clips[0])
    gap = b"\x00" * (int(rate * pause_ms / 1000) * ch * sw)
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(sw)
        w.setframerate(rate)
        for i, c in enumerate(clips):
            r2, c2, s2, _, pcm = wav_info(c)
            if (r2, c2, s2) != (rate, ch, sw):
                raise TtsError("transient", "provider returned clips in different formats")
            if i:
                w.writeframes(gap)
            w.writeframes(pcm)
    return out.getvalue()


def duration_ms(data: bytes) -> int:
    rate, _, _, frames, _ = wav_info(data)
    return round(frames * 1000 / rate)
