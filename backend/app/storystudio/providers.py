"""Story Studio's own model routes (decision #190): each story stage can call a provider directly — the Anthropic API,
the Gemini API or Sarvam — or keep the old shared LiteLLM route ("openrouter"), and pictures and some text can go
through the providers' batch APIs at half price. Story only: Tech and Kids keep the shared LiteLLM aliases.

Keys are the ones saved in Settings → AI providers (local/llmconfig.env); they are read here, never written or
returned. Direct calls don't pass through LiteLLM's daily key budget, so their cost is worked out here from the
reply's token counts and charged to the story (whose own budget still caps every call)."""

from __future__ import annotations

import base64
import io
import json
import logging
import time
from pathlib import Path

import httpx
from PIL import Image

from app.llm import settings_store
from app.llm.errors import ErrorKind, LLMError

log = logging.getLogger(__name__)

ANTHROPIC = "https://api.anthropic.com/v1"
GEMINI = "https://generativelanguage.googleapis.com"
SARVAM = "https://api.sarvam.ai/v1"
OLD = "openrouter"  # the shared LiteLLM route as it was before #190 (planner-llm / kids-image aliases)
PROVIDERS = ("anthropic", "gemini", "sarvam", OLD, "openrouter_direct")  # the last: pictures only (A/B tests)
TEXT_STAGES = ("premise", "outline", "screenplay", "scenes", "hero", "scene_plan", "illustrate", "publish")
OPENROUTER = "https://openrouter.ai/api/v1"
REFUSAL_FALLBACK = (
    "claude-opus-5-5"  # a cheaper Claude that declines a dark scene gets one try on Opus (#191)
)
CHEAP_CACHE_READS = ("claude-opus-5-5", "claude-opus-5-6", "claude-sonnet-5-5", "claude-sonnet-5-6")
PICTURE_STAGES = ("pictures", "thumbnails")  # scene keyframes; outfit references + thumbnail art
BATCH_OK = {"anthropic", "gemini"}

# list prices, USD per million tokens (in, out); pictures per image. Batch = half price on both providers.
PRICES = {
    "claude-opus-5-6": (4.0, 20.0), "claude-opus-5-5": (4.0, 20.0), "claude-sonnet-5-6": (2.0, 10.0),
    "claude-sonnet-5-5": (2.0, 10.0), "claude-haiku-5-5": (0.10, 0.50),
    "gemini-2.5-pro": (1.25, 10.0), "gemini-2.5-flash": (0.30, 2.50),
}  # fmt: skip
PICTURE_PRICES = {
    "gemini-2.5-flash-image": 0.039,
    "gemini-3-pro-image-preview": 0.134,
    "google/gemini-3-pro-image": 0.134,
    "google/gemini-2.5-flash-image": 0.039,
}
UNPRICED = (
    "sarvam-105b",
    "sarvam-105b-conversations",
)  # Sarvam's price isn't published per token: counted as $0
KEYS = {
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "sarvam": "MHSQUARE_SARVAM_API_KEY",
    "openrouter_direct": "OPENROUTER_API_KEY",
}
DOWN = ("credit", "balance", "billing", "quota", "api key", "api_key", "authentication", "permission", "not_found",
        "overloaded", "resource_exhausted", "payment")  # fmt: skip


class Batched(RuntimeError):
    """The stage's work was sent to a provider's batch API: the stage waits ("batched") and resumes by itself."""

    def __init__(self, job: dict):
        super().__init__(f"waiting for a {job['provider']} batch of {job['count']} item(s)")
        self.job = job


def key(provider: str) -> str:
    k = settings_store.read_raw().get(KEYS.get(provider, ""), "")
    if not k:
        raise LLMError(ErrorKind.invalid, f"no {provider} API key: add it in Settings → AI providers")
    return k


def route(cfg: dict, stage: str) -> dict:
    r = dict((cfg.get("story.models") or {}).get(stage) or {})
    return {
        "provider": r.get("provider") or OLD,
        "model": r.get("model") or "",
        "batch": bool(r.get("batch")),
        **{k: r[k] for k in ("effort", "thinking") if r.get(k)},  # how the model thinks (#193)
    }


def text_usd(model: str, usage_in: int, usage_out: int, batch: bool = False, cache_read: int = 0,
             cache_write: int = 0) -> float:  # fmt: skip
    """Cached input is billed apart: reads at a tenth (5% on Opus/Sonnet 5.5+) of the input price, writes at 1.25x."""
    pin, pout = PRICES.get(model, (0.0, 0.0))
    read = 0.05 if model.startswith(CHEAP_CACHE_READS) else 0.1  # Opus/Sonnet 5.5+: reads at 5% of input
    tokens_in = usage_in + cache_read * read + cache_write * 1.25
    return round((tokens_in * pin + usage_out * pout) / 1e6 * (0.5 if batch else 1.0), 6)


def anthropic_usd(model: str, u: dict, batch: bool = False) -> float:
    return text_usd(model, u.get("input_tokens") or 0, u.get("output_tokens") or 0, batch,
                    u.get("cache_read_input_tokens") or 0, u.get("cache_creation_input_tokens") or 0)  # fmt: skip


def picture_usd(model: str, batch: bool = False) -> float:
    return round(PICTURE_PRICES.get(model, 0.039) * (0.5 if batch else 1.0), 5)


def _raise(provider: str, r: httpx.Response) -> None:
    try:
        err = r.json().get("error") or {}
        msg = err.get("message") if isinstance(err, dict) else str(err)
    except ValueError:
        msg = r.text
    msg = f"{provider}: {msg or r.text}"[:1500]
    quota = any(w in msg.lower() for w in ("quota", "billing", "credit", "precondition"))
    kind = (ErrorKind.budget if quota else ErrorKind.rate_limit if r.status_code == 429
            else ErrorKind.transient if r.status_code >= 500
            else ErrorKind.budget if r.status_code in (401, 402, 403) else ErrorKind.invalid)  # fmt: skip
    raise LLMError(kind, msg, r.status_code)


_DOWN: dict[str, float] = {}  # provider -> when it last couldn't serve us
DOWN_FOR_S = 1800


def mark_down(provider: str) -> None:
    _DOWN[provider] = time.time()


def is_down(provider: str) -> bool:
    """Down in the last half hour: go straight to the old route (no wasted request per call)."""
    return time.time() - _DOWN.get(provider, 0) < DOWN_FOR_S


def down(e: Exception) -> bool:
    """The direct provider can't serve us (key, credit, quota, outage): the old route may still work."""
    if not isinstance(e, LLMError):
        return isinstance(e, httpx.HTTPError)
    return e.kind in (ErrorKind.budget, ErrorKind.transient, ErrorKind.rate_limit) or any(
        w in str(e).lower() for w in DOWN
    )


def _post(provider: str, url: str, body: dict, headers: dict, timeout: float = 900) -> dict:
    for attempt in range(4):
        try:
            r = httpx.post(url, json=body, headers=headers, timeout=timeout)
        except httpx.HTTPError as e:
            if attempt == 3:
                raise LLMError(ErrorKind.transient, f"{provider} unreachable: {e}") from e
            time.sleep(5 * (attempt + 1))
            continue
        if r.status_code < 400:
            return r.json()
        out_of_quota = r.status_code == 429 and any(
            w in r.text.lower() for w in ("quota", "billing", "credit")
        )
        if r.status_code in (429, 500, 502, 503, 529) and attempt < 3 and not out_of_quota:
            time.sleep(15 * (attempt + 1))
            continue
        _raise(provider, r)
    raise AssertionError("unreachable")


# ------------------------------------------------------------------ text


def _anthropic_headers() -> dict:
    return {
        "x-api-key": key("anthropic"),
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }


def anthropic_body(model: str, system: str | None, messages: list[dict], max_tokens: int,
                   prefix: str | None = None, effort: str | None = None, thinking: str | None = None) -> dict:  # fmt: skip
    """Claude 5.x models take no temperature (400) and think adaptively by default. A prefix (the cast, places and
    rules every call of a stage shares) goes first in the system prompt, marked for caching."""
    body = {"model": model, "max_tokens": max_tokens, "messages": messages}
    if effort:  # how hard the model thinks (low … max); a layout task needs less than writing (#193)
        body["output_config"] = {"effort": effort}
    if thinking == "off" and model.startswith("claude-sonnet-5-5"):  # Sonnet 5.5 turns thinking off this way
        body["thinking"] = {"type": "between_tools"}  # (no tools here, so: no hidden thinking at all, #193)
    if prefix:
        body["system"] = [{"type": "text", "text": prefix, "cache_control": {"type": "ephemeral"}}] + (
            [{"type": "text", "text": system}] if system else []
        )
    elif system:
        body["system"] = system
    return body


def server_fallback(model: str) -> bool:
    """Anthropic's own refusal fallback (sync calls only: the Batches API rejects it; Haiku has none)."""
    return model.startswith(("claude-opus-5", "claude-sonnet-5"))


def anthropic_text(msg: dict) -> str:
    if msg.get("stop_reason") == "refusal":
        raise LLMError(ErrorKind.invalid, "anthropic: the model declined this request (refusal)")
    return "".join(b.get("text", "") for b in msg.get("content") or [] if b.get("type") == "text")


def _anthropic(
    model, system, messages, max_tokens, prefix=None, effort=None, thinking=None
) -> tuple[str, float, str]:
    cost = 0.0
    headers = _anthropic_headers()
    if server_fallback(model):
        headers["anthropic-beta"] = "server-side-fallback-2026-07-01"
    for _ in range(2):  # thinking counts against max_tokens: a cut-off reply gets one roomier retry
        body = anthropic_body(model, system, messages, max_tokens, prefix, effort, thinking)
        if server_fallback(model):
            body["fallbacks"] = "default"
        msg = _post("anthropic", f"{ANTHROPIC}/messages", body, headers)
        cost += anthropic_usd(msg.get("model") or model, msg.get("usage") or {})
        u = msg.get("usage") or {}
        log.info("story anthropic/%s: %s in (+%s cached), %s out, %s, $%.4f", msg.get("model") or model,
                 u.get("input_tokens"), u.get("cache_read_input_tokens"), u.get("output_tokens"),
                 msg.get("stop_reason"), cost)  # fmt: skip
        if msg.get("stop_reason") != "max_tokens":
            try:
                return anthropic_text(msg), cost, f"anthropic/{msg.get('model') or model}"
            except LLMError as e:
                e.cost_usd = cost  # a refusal before any output may still be billed
                raise
        tail = "".join(b.get("text", "") for b in msg.get("content") or [] if b.get("type") == "text")[-400:]
        log.warning("story anthropic/%s cut off at %s tokens; reply ends: %s", model, max_tokens, tail)
        if max_tokens >= 64000:
            break
        max_tokens = min(64000, max_tokens * 2)
    e = LLMError(ErrorKind.invalid, f"anthropic/{model}: reply cut off at max_tokens={max_tokens}")
    e.cost_usd = cost  # the cut-off replies were billed: the story counts them (#193)
    raise e


def _gemini_text(model, system, messages, max_tokens, temperature) -> tuple[str, float, str]:
    body = {"contents": [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                         for m in messages],
            "generationConfig": {"maxOutputTokens": max_tokens, "temperature": temperature}}  # fmt: skip
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    d = _post(
        "gemini", f"{GEMINI}/v1beta/models/{model}:generateContent", body, {"x-goog-api-key": key("gemini")}
    )
    parts = ((d.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
    u = d.get("usageMetadata") or {}
    out = (u.get("candidatesTokenCount") or 0) + (u.get("thoughtsTokenCount") or 0)
    return ("".join(p.get("text", "") for p in parts if not p.get("thought")),
            text_usd(model, u.get("promptTokenCount") or 0, out), f"gemini/{model}")  # fmt: skip


def _sarvam(model, system, messages, max_tokens, temperature) -> tuple[str, float, str]:
    msgs = ([{"role": "system", "content": system}] if system else []) + messages
    d = _post("sarvam", f"{SARVAM}/chat/completions",
              {"model": model, "messages": msgs, "max_tokens": max_tokens, "temperature": temperature},
              {"api-subscription-key": key("sarvam")})  # fmt: skip
    text = ((d.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    u = d.get("usage") or {}
    return (
        text,
        text_usd(model, u.get("prompt_tokens") or 0, u.get("completion_tokens") or 0),
        f"sarvam/{model}",
    )


def _old_text(system, messages, max_tokens, temperature) -> tuple[str, float, str]:
    from app.llm import client
    from app.services import routing

    cfg = routing.load()
    text, res = client.chat(cfg.planner.model, messages, system=system, fallbacks=cfg.planner.fallbacks,
                            max_tokens=max_tokens, temperature=temperature)  # fmt: skip
    return text, res.cost_usd, res.alias


def call_text(r: dict, system: str | None, messages: list[dict], *, max_tokens: int = 8000,
              temperature: float = 0.7, fallback: bool = True, prefix: str | None = None) -> tuple[str, float, str]:  # fmt: skip
    """One reply on route r → (text, cost, "provider/model"). A direct provider that's down falls back to the old
    route (so a story never stops because one account is out of credit). A prefix is cached where the provider
    caches (Anthropic) and simply put first elsewhere."""
    p, m = r["provider"], r["model"]
    if prefix and p != "anthropic":
        system, prefix = prefix + ("\n\n" + system if system else ""), None
    if fallback and is_down(p):
        return _old_text(
            system if not prefix else prefix + "\n\n" + (system or ""), messages, max_tokens, temperature
        )
    try:
        if p == "anthropic":
            try:
                return _anthropic(m, system, messages, max_tokens, prefix, r.get("effort"), r.get("thinking"))
            except LLMError as e:
                if "refusal" not in str(e) or m == REFUSAL_FALLBACK:
                    raise
                log.warning("story anthropic/%s declined: one try on %s", m, REFUSAL_FALLBACK)
                text, cost, used = _anthropic(
                    REFUSAL_FALLBACK, system, messages, max_tokens, prefix, r.get("effort")
                )
                return text, cost + (getattr(e, "cost_usd", 0.0) or 0.0), used
        if p == "gemini":
            return _gemini_text(m, system, messages, max_tokens, temperature)
        if p == "sarvam":
            return _sarvam(m, system, messages, max_tokens, temperature)
    except LLMError as e:
        if not (fallback and down(e)):
            raise
        mark_down(p)
        log.warning("story %s/%s unavailable (%s): using the old route", p, m, str(e)[:200])
    if prefix:
        system = prefix + "\n\n" + (system or "")
    return _old_text(system, messages, max_tokens, temperature)


# ------------------------------------------------------------------ pictures


def ref_part(path: Path, side: int = 1280) -> dict:
    """A reference picture as an inline part, scaled down (the model works at about 1K anyway; keeps batches small)."""
    im = Image.open(path).convert("RGB")
    im.thumbnail((side, side))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90)
    return {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}}


def picture_request(prompt: str, refs: list[Path], aspect: str = "3:2") -> dict:
    return {"contents": [{"role": "user", "parts": [{"text": prompt}, *[ref_part(p) for p in refs]]}],
            "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": aspect}}}  # fmt: skip


def picture_of(resp: dict) -> bytes:
    for c in resp.get("candidates") or []:
        for p in (c.get("content") or {}).get("parts") or []:
            d = p.get("inlineData") or p.get("inline_data")
            if d and d.get("data"):
                return base64.b64decode(d["data"])
    reason = ((resp.get("candidates") or [{}])[0].get("finishReason") or
              (resp.get("promptFeedback") or {}).get("blockReason") or "no image")  # fmt: skip
    raise LLMError(ErrorKind.invalid, f"the image model returned no picture (filtered: {reason})")


def _openrouter_picture(model: str, prompt: str, refs: list[Path], aspect: str) -> tuple[bytes, float]:
    """A picture from any OpenRouter image model, called directly with the saved OpenRouter key (Story's A/B test
    of picture models, #191: no new shared LiteLLM alias)."""
    parts = [{"type": "text", "text": prompt}] + [
        {
            "type": "image_url",
            "image_url": {"url": "data:image/jpeg;base64," + ref_part(p)["inline_data"]["data"]},
        }
        for p in refs
    ]
    d = _post("openrouter", f"{OPENROUTER}/chat/completions",
              {"model": model, "messages": [{"role": "user", "content": parts}], "modalities": ["image", "text"],
               "image_config": {"aspect_ratio": aspect}, "usage": {"include": True}},
              {"Authorization": f"Bearer {key('openrouter_direct')}"}, timeout=300)  # fmt: skip
    msg = (d.get("choices") or [{}])[0].get("message") or {}
    for im in msg.get("images") or []:
        url = (im.get("image_url") or {}).get("url") or ""
        if url.startswith("data:"):
            return base64.b64decode(url.split(",", 1)[1]), float(
                (d.get("usage") or {}).get("cost") or picture_usd(model)
            )
    raise LLMError(
        ErrorKind.invalid, f"the image model returned no picture (filtered: {str(msg.get('content'))[:120]})"
    )


def call_picture(r: dict, prompt: str, refs: list[Path], aspect: str = "3:2") -> tuple[bytes, float]:
    """A picture on route r (sync). Gemini direct falls back to the old route when the account is down."""
    from app.kidsniche import providers as X

    if r["provider"] == "openrouter_direct":
        return _openrouter_picture(r["model"], prompt, refs, aspect)

    if r["provider"] == "gemini" and not is_down("gemini"):
        m = r["model"] or "gemini-2.5-flash-image"
        try:
            empty = 0
            while True:
                d = _post("gemini", f"{GEMINI}/v1beta/models/{m}:generateContent",
                          picture_request(prompt + (" Generate the image now." if empty else ""), refs, aspect),
                          {"x-goog-api-key": key("gemini")}, timeout=300)  # fmt: skip
                try:
                    return picture_of(d), picture_usd(m)
                except LLMError:
                    if empty:
                        raise
                    empty += 1
        except LLMError as e:
            if "filtered" in str(e) or not down(e):
                raise
            mark_down("gemini")
            log.warning("story pictures: gemini direct unavailable (%s): using the old route", str(e)[:200])
    return X.picture(prompt, refs)


# ------------------------------------------------------------------ batches


def submit_text_batch(r: dict, items: dict[str, dict]) -> dict:
    """items: custom_id -> {"system", "messages", "max_tokens"} → a job (Anthropic Message Batches)."""
    reqs = [{"custom_id": cid, "params": anthropic_body(r["model"], it.get("system"), it["messages"],
                                                        it.get("max_tokens", 8000), it.get("prefix"))}
            for cid, it in items.items()]  # fmt: skip
    d = _post(
        "anthropic", f"{ANTHROPIC}/messages/batches", {"requests": reqs}, _anthropic_headers(), timeout=300
    )
    return {"provider": "anthropic", "kind": "text", "id": d["id"], "model": r["model"], "count": len(items), "keys": list(items),
            "submitted_at": time.time()}  # fmt: skip


def _upload_jsonl(lines: list[str], name: str) -> str:
    data = ("\n".join(lines) + "\n").encode()
    h = {"x-goog-api-key": key("gemini")}
    start = httpx.post(f"{GEMINI}/upload/v1beta/files", timeout=60, json={"file": {"display_name": name}},
                       headers={**h, "X-Goog-Upload-Protocol": "resumable", "X-Goog-Upload-Command": "start",
                                "X-Goog-Upload-Header-Content-Length": str(len(data)),
                                "X-Goog-Upload-Header-Content-Type": "application/jsonl"})  # fmt: skip
    if start.status_code >= 400:
        _raise("gemini", start)
    url = start.headers.get("x-goog-upload-url")
    up = httpx.post(url, content=data, timeout=600, headers={**h, "Content-Length": str(len(data)),
                    "X-Goog-Upload-Offset": "0", "X-Goog-Upload-Command": "upload, finalize"})  # fmt: skip
    if up.status_code >= 400:
        _raise("gemini", up)
    return up.json()["file"]["name"]


def submit_picture_batch(r: dict, items: dict[str, tuple[str, list[Path]]], name: str) -> dict:
    """items: key -> (prompt, refs) → a job (Gemini Batch, input as an uploaded JSONL file)."""
    m = r["model"] or "gemini-2.5-flash-image"
    lines = [json.dumps({"key": k, "request": picture_request(p, refs)}) for k, (p, refs) in items.items()]
    file_name = _upload_jsonl(lines, name)
    d = _post("gemini", f"{GEMINI}/v1beta/models/{m}:batchGenerateContent",
              {"batch": {"display_name": name, "input_config": {"file_name": file_name}}},
              {"x-goog-api-key": key("gemini")}, timeout=120)  # fmt: skip
    return {"provider": "gemini", "kind": "pictures", "id": d.get("name") or d["metadata"]["name"], "model": m,
            "count": len(items), "submitted_at": time.time(), "input_file": file_name}  # fmt: skip


def _get(url: str, headers: dict) -> httpx.Response:
    r = httpx.get(url, headers=headers, timeout=300, follow_redirects=True)
    if r.status_code >= 400:
        _raise("batch", r)
    return r


def poll(job: dict) -> dict | None:
    """None while the batch runs; when it has ended: {key: {"ok": bytes|str, "cost": float} | {"error": str}}.
    A batch that failed, expired or was cancelled ends with every item an error (the stage then does them itself)."""
    if job["provider"] == "anthropic":
        h = _anthropic_headers()
        st = _get(f"{ANTHROPIC}/messages/batches/{job['id']}", h).json()
        if st.get("processing_status") != "ended":
            return None
        out = {}
        for line in _get(st["results_url"], h).text.splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            res = row.get("result") or {}
            if res.get("type") == "succeeded":
                msg, u = res["message"], res["message"].get("usage") or {}
                try:
                    out[row["custom_id"]] = {"ok": anthropic_text(msg), "cut": msg.get("stop_reason") == "max_tokens",
                                             "cost": anthropic_usd(job["model"], u, batch=True)}  # fmt: skip
                except LLMError as e:
                    out[row["custom_id"]] = {"error": str(e)}
            else:
                out[row["custom_id"]] = {"error": json.dumps(res)[:300]}
        return out
    h = {"x-goog-api-key": key("gemini")}
    st = _get(f"{GEMINI}/v1beta/{job['id']}", h).json()
    state = st.get("state") or (st.get("metadata") or {}).get("state") or ""
    if not st.get("done") and not any(
        state.endswith(s) for s in ("SUCCEEDED", "FAILED", "CANCELLED", "EXPIRED")
    ):
        return None
    if not state.endswith("SUCCEEDED"):
        return {"*": {"error": f"gemini batch ended: {state or st.get('error')}"}}
    resp = st.get("response") or st.get("dest") or (st.get("metadata") or {}).get("output") or {}
    fname = resp.get("responsesFile") or resp.get("fileName") or resp.get("file_name")
    rows = []
    if fname:
        rows = [json.loads(x) for x in _get(f"{GEMINI}/download/v1beta/{fname}:download?alt=media", h).text.splitlines()
                if x.strip()]  # fmt: skip
    else:
        inl = resp.get("inlinedResponses") or {}
        rows = inl.get("inlinedResponses", inl) if isinstance(inl, dict) else inl
    out = {}
    for i, row in enumerate(rows):
        k = row.get("key") or (row.get("metadata") or {}).get("key") or str(i)
        if row.get("error"):
            out[k] = {"error": json.dumps(row["error"])[:300]}
            continue
        try:
            out[k] = {
                "ok": picture_of(row.get("response") or {}),
                "cost": picture_usd(job["model"], batch=True),
            }
        except LLMError as e:
            out[k] = {"error": str(e)}
    return out


def cancel(job: dict) -> None:
    try:
        if job["provider"] == "anthropic":
            httpx.post(
                f"{ANTHROPIC}/messages/batches/{job['id']}/cancel", headers=_anthropic_headers(), timeout=60
            )
        else:
            httpx.post(
                f"{GEMINI}/v1beta/{job['id']}:cancel", headers={"x-goog-api-key": key("gemini")}, timeout=60
            )
    except (httpx.HTTPError, LLMError) as e:
        log.warning("cancelling batch %s failed: %s", job.get("id"), e)


def route_errors(models: dict) -> list[str]:
    """What's wrong with a story.models value (Settings → Story)."""
    import re

    errs = []
    for stage, r in models.items():
        if stage not in TEXT_STAGES + PICTURE_STAGES:
            errs.append(f"unknown stage {stage}")
            continue
        if not isinstance(r, dict) or r.get("provider") not in PROVIDERS:
            errs.append(f"{stage}: provider must be one of {', '.join(PROVIDERS)}")
            continue
        p = r["provider"]
        if r.get("thinking") not in (None, "off"):
            errs.append(f"{stage}: thinking can only be off (or left out)")
        if r.get("effort") not in (None, "low", "medium", "high", "xhigh", "max"):
            errs.append(f"{stage}: effort must be low, medium, high, xhigh or max")
        if p != OLD and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/:-]{1,80}", str(r.get("model") or "")):
            errs.append(f"{stage}: give a model id")
        if stage in PICTURE_STAGES and p not in ("gemini", OLD, "openrouter_direct"):
            errs.append(f"{stage}: pictures can use gemini, openrouter or openrouter_direct")
        if stage in TEXT_STAGES and p == "openrouter_direct":
            errs.append(f"{stage}: openrouter_direct is for pictures only")
        if r.get("batch") and (p not in BATCH_OK or stage in ("thumbnails",)):
            errs.append(f"{stage}: batch works with anthropic or gemini" + (" (not for thumbnails)"
                                                                            if stage == "thumbnails" else ""))  # fmt: skip
        if r.get("batch") and stage in PICTURE_STAGES and p != "gemini":
            errs.append(f"{stage}: picture batches need gemini")
        if r.get("batch") and stage in TEXT_STAGES and p != "anthropic":
            errs.append(f"{stage}: text batches need anthropic")
    return errs
