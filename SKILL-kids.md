---
name: mhsquare-kids-studio
description: Use when adding or changing the Kids tab in mhsquare — the pipeline that turns a story idea into a 5–10 min animated kids episode (brother + sister leads) rendered in English and Hindi with AI voices. Covers UI, data model, pipeline stages, providers, cost guardrails and content rules.
---

# mhsquare — Kids Studio

## 0. Before writing any code

1. Read the existing mhsquare repo end to end: UI module, backend module, LiteLLM wiring, usage/cost tracking, the chunk review + regenerate flow, and the pause-on-credits / resume logic.
2. **Reuse, don't fork.** The Kids tab must use the same backend patterns, job queue, review gates, LiteLLM routing, usage table, dark theme and component library as the Tech flow. New code goes in `kids/` sub-modules on both UI and backend.
3. The existing Tech flow must keep working unchanged. Add regression tests for it before touching shared code.
4. Write a short plan (`docs/kids-studio-plan.md`) listing files to add/change, then build in the phase order in section 12.

## 1. What this feature does

Produces one story-driven animated episode (5–10 min, target 6–8) for children aged roughly 3–7, then renders it **twice**: an English cut and a Hindi cut. Same visuals, different voice track, on-screen text and metadata. Everything (story, script, images, motion, voices, music, assembly, title/description/thumbnail) is generated inside mhsquare, with a human review gate at every stage.

Every episode stars the same two recurring leads — an older sister and a younger brother. Supporting characters (parents, grandparents, friends, teacher, animals, community helpers) can vary per episode.

## 2. UI

- Top-level tabs on the main page: **Tech** | **Kids**. Tech = the existing flow, untouched. The tab choice persists per user.
- Kids tab has three areas:
  1. **Series Bible** — leads, recurring supporting cast, art style, voice cast, locked prompts. Edited rarely; changes are versioned.
  2. **Episodes** — list with status per stage, cost so far, language renders, published flags.
  3. **Episode Workspace** — a stepper for the pipeline stages in section 5. Each stage shows outputs, lets me edit text inline, regenerate one item or the whole stage, and must be explicitly approved before the next stage unlocks.
- A language toggle (EN / HI) in the workspace previews either cut at any stage after Voice.
- A cost bar at the top of the workspace: estimated cost for the next stage, actual spend so far, episode budget remaining.

## 3. Data model (adapt names to the repo's conventions)

- `Series` — name, target age band, art style spec, style prompt block, negative prompt block, default music mood, languages `[en, hi]`.
- `Character` — id, name (en + hi spelling), role (`lead_sister`, `lead_brother`, `supporting`), age, personality traits, speech style, catchphrase(s), **locked visual descriptor** (one paragraph reused verbatim in every image prompt), outfit variants, reference images (turnaround sheet: front, 3/4, side, back + 4–6 expressions), voice id per language + voice settings, `recurring: bool`.
- `Episode` — number, title (en/hi), learning objective, theme category, setting(s), cast list, status per stage, budget, cost, created/updated.
- `Scene` — episode id, order, location, time of day, summary, characters present.
- `Shot` — scene id, order, duration target, shot type (`motion`, `still_pan`, `reuse`), camera (wide/medium/close), action description, characters in frame, keyframe image(s), video clip, approval status, regen count.
- `Line` — shot id, speaker (character id or `narrator`), text_en, text_hi, emotion/delivery tag, audio_en, audio_hi, durations.
- `Render` — episode id, language, file path, duration, captions file, thumbnail, title, description, tags, made_for_kids flag.
- `UsageEvent` — reuse the existing usage table; add provider types `image`, `video`, `tts`, `music`, `sfx`.

Store media under a per-episode folder; never commit media or keys to git.

## 4. Series Bible setup (one-time wizard)

1. **Leads**: generate 3–4 design options per lead from my text description, I pick one, then generate the turnaround + expression sheet from the chosen image. Lock it. All later image calls attach these reference images.
2. **Style lock**: one art-style prompt block (e.g. "soft 3D animated feature style, warm lighting, rounded shapes, expressive large eyes, clean backgrounds") plus a negative block. Store and reuse verbatim.
3. **Originality check**: characters and style must be original. Run an LLM vision check on the chosen designs: flag any resemblance to known studio, franchise or competitor-channel characters (e.g. famous animated princesses, mascots). Block locking until I acknowledge the check.
4. **Voice cast**: for each character × language, audition 3 voices, I pick one, store voice id + settings. Include a **narrator** voice per language.

## 5. Episode pipeline (each stage = review gate)

### Stage 1 — Idea & lesson
- Inputs: optional topic from me, or "suggest".
- LLM proposes 5 ideas, each with: learning objective (one sentence a parent would recognise), theme category (see section 9), setting, supporting cast, 2-line hook.
- **Variety check**: compare against all previous episodes (titles, objectives, settings, plot shape). Reject ideas too similar to any of the last 15 episodes, and avoid using the same plot skeleton twice in a row. Show the similarity score.

### Stage 2 — Story outline
- 6–10 scenes, three acts: setup (problem/curiosity) → attempt and mistake → help/discovery → resolution → **recap scene** ("What did we learn today?") with 3–5 key words or a simple rule.
- The leads must drive the story; adults guide, they don't solve everything.
- Each episode includes at least one moment of humour and one of warmth between the siblings.

### Stage 3 — Script (English master, then Hindi adaptation)
- Pacing for kids: ~110–130 spoken words per minute; 6–8 min ≈ 750–950 words. Short sentences, concrete words, repetition of the key word 3+ times.
- Dialogue-first with light narration. Each line tagged with speaker + delivery (`[excited]`, `[whispering]`, `[giggles]`).
- **Hindi is an adaptation, not a translation**: everyday spoken Hindi a 4-year-old in India understands (Hindustani, not shuddh), Devanagari script for TTS, culturally natural names for food, festivals, relatives (Dadi, Nana, etc.) where the scene allows. Keep the same beats and roughly the same line length so timings stay close.
- Show EN and HI side by side for review; editing one line flags the other as "needs re-sync".

### Stage 4 — Shot list
- Break scenes into shots of 4–8 s (≈ 60–100 shots per episode).
- Mix: ~50–60 % `motion` (image-to-video), ~30–40 % `still_pan` (keyframe + slow pan/zoom), ~5–10 % `reuse` (establishing shots of recurring locations from the asset library).
- Prefer medium/wide framing for dialogue so mouth movement doesn't need language-specific lip-sync. Limit tight talking close-ups.
- No text inside generated images. All on-screen text is overlaid later, per language.

### Stage 5 — Keyframes
- Image model call per shot with: style block + each in-frame character's locked descriptor + their reference images + setting description + action + camera + negative block.
- **Consistency scorer**: a vision LLM compares each keyframe against the character reference sheets (face, hair, outfit, proportions) and scores 0–10. Auto-regenerate below threshold (configurable, default 7) up to N times, then surface to me.
- Location library: first approved image of a location becomes its reference for later shots in the same location and later episodes.

### Stage 6 — Motion
- Image-to-video from the approved keyframe, silent output (audio is ours). Prompt describes only the motion.
- Duration = the shot's audio duration in the **longer** of the two languages, rounded up to the model's allowed length; pad with a hold frame if needed.
- `still_pan` shots rendered locally with ffmpeg (no API cost).
- Review grid: play each clip, approve/regenerate/convert-to-still.

### Stage 7 — Voice
- `TTSProvider` interface with an ElevenLabs adapter as default and at least one alternative adapter (configurable) so voices can be switched without code changes.
- Generate per line, per language, using the cast's voice ids and the delivery tags.
- Per-line audio review: play, regenerate, edit text, adjust speed. Show the EN vs HI duration difference per shot and warn above 30 %.
- If a provider refuses or restricts a voice, surface the error clearly and let me recast that character — don't silently fall back.

### Stage 8 — Music & SFX
- Background music bed per scene mood (generated or from a licensed library folder), ducked under dialogue.
- SFX from short prompts per shot (footsteps, door, birds, splash). Same tracks for both languages.

### Stage 9 — Assembly (per language)
- ffmpeg timeline: clips in order, dialogue on top, music ducked (-18 to -22 dB under voice), SFX.
- Overlays per language: episode title card, key-word cards in the recap scene, intro/outro with the series sting.
- Burned-in subtitles off by default; export `.srt` per language.
- Output 1920×1080, 30 fps, loudness-normalised (−14 LUFS).
- Preview player with chapter markers per scene.

### Stage 10 — Packaging
- Per language: 3 title options, description (summary + what children learn + parent note), tags, chapters, thumbnail (generated from a keyframe with large, simple overlay text in that language).
- **Made for Kids** flag default ON in the export metadata.
- Export folder: `episode_XX/en/`, `episode_XX/hi/` with video, srt, thumbnail, metadata.json.
- Also export a separate Hindi audio-only track (`.wav`/`.m4a`) matching the English video exactly, so the Hindi version can optionally be uploaded as a YouTube multi-language audio track instead of (or in addition to) a separate video.

## 6. Providers & routing

- All LLM calls (ideas, outline, script, shot list, consistency scoring, metadata) go through the existing LiteLLM setup; let the router pick the model per task like the Tech flow does.
- Image, video, TTS, music, SFX: thin adapter interfaces (`ImageProvider`, `VideoProvider`, `TTSProvider`, `MusicProvider`, `SfxProvider`), each logging to the shared usage table with cost.
- Provider + model per stage is chosen in Settings, not hard-coded.
- Keys in `.env` / the existing secrets mechanism, never in git.
- Reuse pause-on-credit-exhaustion: if any provider returns a quota/credit error, pause the episode job at that item and resume from there later.

## 7. Cost guardrails

- Per-episode budget (default configurable). Before each stage, show estimated cost; block if it would exceed budget unless I override.
- Track regenerations per shot; after 3 regens suggest converting to `still_pan`.
- Episode dashboard: cost by stage and provider; average cost per finished minute.

## 8. Content rules (enforced by a safety-review LLM pass after Stage 3 and Stage 10)

- Age-appropriate for 3–7: no frightening imagery, no violence, no peril left unresolved, no bullying played for laughs.
- Never show children doing something dangerous and imitable (climbing, playing with fire/electricity, leaving home alone, talking to strangers) without the story clearly framing it as unsafe and resolving it with the safe behaviour.
- Kind, respectful sibling dynamic; mistakes are allowed, cruelty isn't.
- No brand names, real products, real people, or characters/IP from other studios or channels.
- No manipulative engagement bait (fake urgency, "subscribe or…", distressing thumbnails).
- Flagged items appear as review comments on the stage; I resolve before approval.

## 9. Variety system (avoid templated, mass-produced output)

Rotate theme categories and track them per episode:
- Manners & feelings (sharing, saying sorry, patience, anger, fear of dark)
- Safety (road, strangers, getting lost, kitchen)
- Health & habits (brushing, vegetables, sleep, washing hands)
- Nature & science (bees, rain, plants, moon, animals)
- Festivals & culture (Diwali, Holi, Raksha Bandhan, Christmas, Eid — respectful, simple)
- Everyday adventures (market, train, doctor visit, school day, birthday)
- Early learning woven into story (counting, colours, opposites, new words)

Also vary settings, supporting cast, plot skeleton, and the recap format. The Stage 1 variety check uses this history.

## 10. Non-functional

- Every generated asset has: prompt, provider, model, seed (if any), cost, timestamp, approval state — visible on hover.
- Stages are resumable and idempotent; re-running a stage only regenerates unapproved items unless "regenerate all" is chosen.
- Background jobs via the existing queue; UI shows per-item progress.
- Mobile-friendly review screens (I review from my phone).

## 11. Acceptance criteria

- Tech tab behaves exactly as before (tests pass).
- I can create the Series Bible, lock both leads, and cast voices in both languages.
- One full episode can go Idea → Packaging with review at every stage, producing EN and HI MP4s of identical visual timing, SRTs, thumbnails, metadata and a standalone HI audio track.
- Leads look the same across all approved shots (consistency score ≥ threshold).
- A credit/quota error mid-run pauses and later resumes from the failed item.
- Cost per episode is visible by stage and provider.

## 12. Build order

1. Tabs + Kids routing + data model + migrations.
2. Series Bible wizard (character design, reference sheets, style lock, voice casting).
3. Stages 1–4 (text-only, cheap) with review gates and variety check.
4. Stage 5 keyframes + consistency scorer + location library.
5. Stage 7 voice (needed to know shot durations) → Stage 6 motion.
6. Stages 8–9 assembly for both languages.
7. Stage 10 packaging + exports.
8. Cost dashboard, safety pass, polish.

Stop after each phase, run it end to end on a 1-minute test episode, and report what works before continuing.
