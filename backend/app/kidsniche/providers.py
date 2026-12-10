"""Kids Studio model calls. LiteLLM for text, pictures and voices; fal.ai (Kling) for motion clips (decision 133).

Every paid call is logged to `kids_usage_events` by the caller via `record()`.
"""

import base64
import json
import re
import time
import uuid
from pathlib import Path

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.kidsniche.models import KidsEpisode, KidsUsageEvent
from app.llm import client as llm
from app.llm.errors import ErrorKind, LLMError

PLANNER = "planner-llm"  # Opus 5.5: ideas, story, script, shot list, packaging
CHECKER = "code-llm"  # cheaper model: safety pass
PICTURE = "kids-image"
VOICE = "kids-tts"
KLING = "fal-ai/kling-video/v2.5-turbo/pro/image-to-video"
KLING_USD = {5: 0.35, 10: 0.70}  # fal list price per clip (approx.)
# image-to-video models on fal.ai: action shots use Kling, calm shots a cheaper model (approx. list prices per second)
VIDEO_MODELS = {
    "action": {"id": KLING, "usd_s": 0.07, "label": "fal/kling-2.5-turbo-pro", "extra": {}},
    "calm": {"id": "fal-ai/bytedance/seedance/v1/lite/image-to-video", "usd_s": 0.036, "label": "fal/seedance-lite",
             "extra": {"resolution": "720p"}},
}  # fmt: skip
NO_PROPS = ("Only the characters already in the picture. Hands stay empty unless they already hold something in the "
            "picture; pretend objects stay pretend. Never add objects, microphones, phones, cables or text. Every body "
            "stays normal and intact: nobody melts, stretches, shrinks, merges with objects or changes shape; clothes "
            "stay on and in place. Objects stay in a hand or rest on a surface — nothing floats; a character puts a "
            "held object down before clapping or waving.")  # fmt: skip


def video_usd(kind: str, seconds: int) -> float:
    return round(VIDEO_MODELS[kind]["usd_s"] * seconds, 3)


PICTURE_USD = (
    0.04  # estimate (Gemini 2.5 Flash Image; Pro is ~0.14) for budgeting (actual cost comes from LiteLLM)
)
OUT_OF_CREDIT = ("exceed your available credits", "requires more credits", "insufficient credits", "no credits",
                 "credit balance")  # fmt: skip
BACKOFF_S = (15, 30, 60, 90, 120)


class ProviderPaused(RuntimeError):
    """A provider is out of credit / quota: pause the stage, resume later from the same item."""


def record(
    db: Session, ep: KidsEpisode | None, stage: str, ptype: str, alias: str, cost: float, **meta
) -> None:
    db.add(KidsUsageEvent(episode_id=ep.id if ep else None, series_id=ep.series_id if ep else meta.pop("series_id", None),
                          stage=stage, provider_type=ptype, alias=alias, cost_usd=round(cost, 5), meta=meta))  # fmt: skip
    if ep is not None:
        ep.cost_usd = round((ep.cost_usd or 0.0) + cost, 5)


def _paused(e: Exception) -> bool:
    return isinstance(e, LLMError) and e.kind == ErrorKind.budget


def parse_json(text: str) -> dict | list:
    m = re.search(r"```(?:json)?\s*\n(.*?)```", text, re.S)
    body = m.group(1) if m else text[min(i for i in (text.find("{"), text.find("[")) if i >= 0) :]
    return json.loads(body)


def chat_json(
    system: str, user: str, *, alias: str = PLANNER, max_tokens: int = 16000
) -> tuple[dict, float, str]:
    """One JSON-returning call; a reply that isn't valid JSON gets one repair round."""
    msgs = [{"role": "user", "content": user}]
    cost = 0.0
    for attempt in range(2):
        try:
            text, res = llm.chat(alias, msgs, system=system, max_tokens=max_tokens, temperature=0.7,
                                 fallbacks=[PLANNER] if alias != PLANNER else ["code-llm"])  # fmt: skip
        except LLMError as e:
            if _paused(e):
                raise ProviderPaused(str(e)) from e
            raise
        cost += res.cost_usd
        try:
            return parse_json(text), cost, res.alias
        except (ValueError, json.JSONDecodeError) as e:
            if attempt:
                raise
            msgs += [{"role": "assistant", "content": text},
                     {"role": "user", "content": f"That was not valid JSON ({e}). Reply with the JSON only."}]  # fmt: skip
    raise AssertionError("unreachable")


def picture(prompt: str, refs: list[Path], size: str = "1536x1024") -> tuple[bytes, float]:
    """Picture from a prompt + reference images. The image model sometimes returns nothing (its safety filter):
    retried; the caller may then try another set of references."""
    files = [(f"ref{i}.jpg", p.read_bytes(), "image/jpeg") for i, p in enumerate(refs)]
    cost, empty, waits = 0.0, 0, 0
    while True:
        try:
            text = prompt + ("" if not empty else " Generate the image now.")
            if files:
                img, res = llm.edit_image(PICTURE, text, files, size=size, timeout=300)
            else:  # nothing to keep the same (a present-day aside): a plain picture from the prompt
                img, res = llm.generate_image(PICTURE, text, size=size, timeout=300,
                                              extra={"image_config": {"aspect_ratio": "3:2"}})  # fmt: skip
            return img, cost + res.cost_usd
        except LLMError as e:
            msg = str(e).lower()
            if _paused(e) or e.status == 402 or any(w in msg for w in OUT_OF_CREDIT):
                raise ProviderPaused(f"image provider out of credit: {str(e)[:300]}") from e
            if (e.kind in (ErrorKind.rate_limit, ErrorKind.transient) or "rate limit" in msg) and waits < len(
                BACKOFF_S
            ):
                time.sleep(
                    BACKOFF_S[waits]
                )  # provider request-rate caps (new accounts) clear within a minute or two
                waits += 1
                continue
            if "no image" in msg and empty < 1:
                empty += 1
                continue
            if "no image" in msg:
                raise LLMError(ErrorKind.invalid, "the image model returned no picture (filtered)") from e
            raise


def voice(text: str, voice_id: str) -> tuple[bytes, float]:
    try:
        audio, res = llm.speech(
            VOICE, text, voice_id, timeout=180, extra={"response_format": "mp3_44100_192"}
        )
    except LLMError as e:
        if _paused(e):
            raise ProviderPaused(str(e)) from e
        raise
    return audio, res.cost_usd


def _fal_key() -> str:
    for line in Path(get_settings().llmconfig_path).read_text("utf-8").splitlines():
        if line.startswith("FAL_AI_API_KEY="):
            return line.split("=", 1)[1].strip()
    raise ProviderPaused("fal.ai key is not set (Settings → AI providers)")


def video_submit(kind: str, image: bytes, prompt: str, seconds: int = 5) -> dict:
    m = VIDEO_MODELS[kind]
    uri = "data:image/jpeg;base64," + base64.b64encode(image).decode()
    body = {"prompt": f"{prompt} {NO_PROPS}", "image_url": uri, "duration": str(seconds), **m["extra"]}
    if kind == "action":
        body["negative_prompt"] = (
            "blur, distortion, low quality, extra fingers, morphing faces, text, watermark, extra objects"
        )
    r = httpx.post(f"https://queue.fal.run/{m['id']}", headers={"Authorization": f"Key {_fal_key()}"}, timeout=60,
                   json=body)  # fmt: skip
    if r.status_code in (402, 403) or "balance" in r.text.lower() or "credit" in r.text.lower():
        raise ProviderPaused(f"fal.ai: {r.text[:300]}")
    r.raise_for_status()
    return r.json()


def kling_submit(image: bytes, prompt: str, seconds: int = 5) -> dict:
    return video_submit("action", image, prompt, seconds)


def video_wait(job: dict, timeout_s: int = 1200) -> bytes:
    h = {"Authorization": f"Key {_fal_key()}"}
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        st = httpx.get(job["status_url"], headers=h, timeout=30).json()
        if st.get("status") == "COMPLETED":
            out = httpx.get(job["response_url"], headers=h, timeout=60).json()
            if "video" not in out:
                raise RuntimeError(f"fal.ai: {str(out)[:300]}")
            return httpx.get(out["video"]["url"], timeout=300).content
        if st.get("status") in ("FAILED", "ERROR"):
            raise RuntimeError(f"fal.ai job failed: {str(st)[:300]}")
        time.sleep(8)
    raise RuntimeError("fal.ai clip timed out")


kling_wait = video_wait


def new_id() -> str:
    return uuid.uuid4().hex[:10]
