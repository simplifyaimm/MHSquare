"""Audio for Story Studio: line normalisation, the lip-sync envelope, pitch (voice casting) and the scene track.

All dialogue is kept as 24 kHz mono 16-bit WAV so mixing a scene is plain sample arithmetic."""

from __future__ import annotations

import array
import io
import math
import subprocess
import wave
from pathlib import Path

RATE = 24000
ENV_STEP_MS = 40  # engine2d's envelope step


def _ffmpeg(*args: str) -> None:
    r = subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args], capture_output=True, text=True,
                       timeout=600)  # fmt: skip
    if r.returncode:
        raise RuntimeError(f"ffmpeg failed: {r.stderr[-400:]}")


def normalise(src: Path, dst: Path) -> None:
    """24 kHz mono, leading/trailing silence trimmed, loudness-matched (-18 LUFS per line).
    ffmpeg's reverse/trim graph occasionally trips an internal assertion: retry, then skip the trim."""
    trim = "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.05"
    out = ["-ar", str(RATE), "-ac", "1", "-sample_fmt", "s16", str(dst)]
    graphs = [f"{trim},areverse,{trim},areverse,loudnorm=I=-18:TP=-2:LRA=11"] * 2 + [
        "loudnorm=I=-18:TP=-2:LRA=11"
    ]
    for n, graph in enumerate(graphs):
        try:
            _ffmpeg("-i", str(src), "-af", graph, *out)
            return
        except RuntimeError:
            if n == len(graphs) - 1:
                raise


def samples(wav_bytes: bytes) -> array.array:
    with wave.open(io.BytesIO(wav_bytes)) as w:
        if w.getsampwidth() != 2 or w.getnchannels() != 1:
            raise ValueError("expected 16-bit mono WAV")
        a = array.array("h")
        a.frombytes(w.readframes(w.getnframes()))
        return a


def envelope(pcm: array.array, rate: int = RATE) -> list[float]:
    """RMS per 40 ms, scaled so loud speech is ~1 (0..1, 2 decimals) — engine2d maps it to mouth shapes."""
    step = int(rate * ENV_STEP_MS / 1000)
    rms = []
    for i in range(0, len(pcm), step):
        chunk = pcm[i : i + step]
        rms.append(math.sqrt(sum(x * x for x in chunk) / max(1, len(chunk))))
    if not rms:
        return []
    ref = sorted(rms)[int(len(rms) * 0.95)] or 1.0
    return [round(min(1.0, r / ref), 2) for r in rms]


def pitch_hz(pcm: array.array, rate: int = RATE) -> float:
    """Median fundamental frequency of the voiced frames (autocorrelation, 70–400 Hz). 0 if none found."""
    dec = 3  # 8 kHz is plenty for F0
    x = [pcm[i] for i in range(0, len(pcm), dec)]
    r = rate // dec
    frame, hop = 400, 400
    lo, hi = r // 400, r // 70
    f0s = []
    for s in range(0, len(x) - frame - hi, hop):
        seg = x[s : s + frame + hi]
        energy = sum(v * v for v in seg[:frame])
        if energy < frame * 400**2:  # quiet: unvoiced or silence
            continue
        cs = [sum(seg[i] * seg[i + k] for i in range(0, frame, 2)) for k in range(lo, hi)]
        best = max(cs)
        if best <= 0.3 * energy / 2:
            continue
        # the first strong peak is the period; later peaks at 2T, 3T… are sub-harmonics
        for j in range(1, len(cs) - 1):
            if cs[j] >= 0.85 * best and cs[j] >= cs[j - 1] and cs[j] >= cs[j + 1]:
                f0s.append(r / (lo + j))
                break
    f0s.sort()
    return round(f0s[len(f0s) // 2], 1) if f0s else 0.0


def mix_track(placements: list[tuple[int, bytes]], duration_ms: int, out: Path) -> None:
    """Place line WAVs (24 kHz mono s16) at their start times (ms) into one track of `duration_ms`."""
    n = int(RATE * duration_ms / 1000)
    buf = array.array("i", bytes(4 * n))
    for start_ms, wav_bytes in placements:
        pcm = samples(wav_bytes)
        o = int(RATE * start_ms / 1000)
        for i, v in enumerate(pcm[: max(0, n - o)]):
            buf[o + i] += v
    clipped = array.array("h", (max(-32768, min(32767, v)) for v in buf))
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(clipped.tobytes())
