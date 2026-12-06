# Sarvam AI — Bulbul text-to-speech (vendor notes)

Confirmed from docs.sarvam.ai on **2026-12-06**. No page showed a version or publish date. The adapter is
`backend/app/llm/tts/sarvam.py`. Re-check these facts before changing it.

Pages read:
- REST reference: https://docs.sarvam.ai/api-reference-docs/text-to-speech/convert (source of truth)
- Bulbul models: https://docs.sarvam.ai/api-reference-docs/getting-started/models/bulbul
- Voices: https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/voices
- Pricing and rate limits: https://docs.sarvam.ai/api/getting-started/pricing

## Request

- `POST https://api.sarvam.ai/text-to-speech`, JSON body.
- Auth header: `api-subscription-key: <key>`. It is not a Bearer token.

| Field | Notes |
|---|---|
| `text` | required. 1–2,500 characters. Code-mixed Hindi/English is fine; write Indic words in native script. |
| `language_code` | required. `hi-IN`, `en-IN`, … The field is `language_code`, **not** `target_language_code`. |
| `model` | `bulbul:v3` (the default if omitted) or `bulbul:v4-flash` (recommended for new integrations). |
| `speaker` | lowercase and case-sensitive. Must belong to the chosen model, otherwise the API returns 400. |
| `pitch` | −0.5…0.5 |
| `pace` | 0.5…2.0 |
| `loudness` | 0.1…2.5 |
| `temperature` | 0.01…1.0, default 0.6. Higher is more expressive and can add artifacts. |
| `speech_sample_rate` | 8000, 16000, 22050 (default), 24000, 32000, 44100, 48000 |
| `output_audio_codec` | defaults to `wav` |
| `enable_preprocessing` | default false. Normalises numbers, dates and English words. |
| `dict_id` | a pronunciation dictionary (`p_` followed by 8 hex characters) |

## Response and errors

- Response: `{ "request_id": "...", "audios": ["<base64 wav>", ...] }`.
- Errors:
  - 400: bad field or wrong speaker for the model;
  - 403: bad key;
  - 422;
  - 429: rate limited;
  - 500 and 503;
  - 402 `insufficient_quota_error`: credits exhausted.
- Rate limit on Pay as you go: 150 requests/min.
- There is no endpoint to list voices and none for the credit balance. The balance is on the dashboard.

## Prices (INR per 10K characters, Pay as you go, before GST)

- `bulbul:v3`: ₹30
- `bulbul:v4-flash`: ₹20
- New accounts get ₹100 of free credit.

mhsquare records its own Sarvam spend (characters × price), converted at `MHSQUARE_INR_PER_USD`.

## Speakers

- bulbul:v3 has 37 voices: shubh, aditya, ritu, priya, neha, rahul, pooja, rohan, simran, kavya, amit, dev, ishita, shreya, ratan, varun, manan, sumit, roopa, kabir, aayan, ashutosh, advait, anand, tanya, tarun, sunny, mani, gokul, vijay, shruti, suhani, mohit, kavitha, rehan, soham, rupali.
- bulbul:v4-flash has persona IDs of the form `<name>_<lang>_<style>`, 116 of them for Hindi. Examples:
  - `shubh_hi_stories_dramatic`
  - `ashok_hi_character`
  - `mukul_hi_suspense`
  - `chhavi_hi_kids`
  - `simran_hi_narration`
  - `ratan_hi_customer_expressive`
- The docs give genders for only two voices: shubh is male, ishita is female.
  - mhsquare measures each voice's pitch from a test line and uses it to suggest a cast (`app/storystudio/casting.py`).
  - You confirm the cast by listening.
- The docs warn that `varun` (v3) has a deep, dramatic tone suited to villains, so it is not a neutral default.

## How mhsquare uses it

- The key is `MHSQUARE_SARVAM_API_KEY` in `local/llmconfig.env` (gitignored), entered in Settings → AI providers.
  - Only the worker and the API read it.
  - It is never returned to the UI, beyond the last 4 characters.
- Sarvam is not a LiteLLM provider, so it is called directly (decision #162).
- One request per line.
  - A line over 2,500 characters is split at `।`, `?`, `!` or `.` and joined with a short pause.
  - Lines are never cut mid-word.
- Each line is cached by `sha256(provider, model, speaker, settings, language, text)`, so an unchanged line costs nothing.
- Retries:
  - 429: backoff;
  - 5xx: retried 3 times;
  - other 4xx: the line is marked as needing an edit, and the provider's message is shown.
- There is no silent voice switching.
