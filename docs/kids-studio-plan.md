# Kids Studio — build plan

Source spec: `SKILL-kids.md`. This file lists what changes, where, and how the spec is adapted to the current setup.

## Ground rules

- **Tech flow untouched.** All kids code lives in its own `kidsniche` folders:
  - backend: `backend/app/kidsniche/` (models, API, services, prompts, theme)
  - UI: `ui/src/kidsniche/` (pages, components, API hooks)
  - tests: `backend/tests/kidsniche/`, `ui/src/kidsniche/*.test.tsx`
- **Shared code is imported, never changed** for kids needs: LiteLLM client (`app.llm.client`), motion renderer client (`generation.renderer`), storage, auth, Celery app.
- **Only additive edits to shared files:** `main.py` (mount the kids router), `workers/celery_app.py` (include the kids task module), one new Alembic migration (`0009_kidsniche`, new `kids_*` tables only), `App.tsx` and `AppShell.tsx` (a Tech | Kids switch and the `/kids/*` routes).
- **Media** is stored under the storage prefix `kidsniche/<episode_id>/…`. Nothing goes in git.
- **No test calls a paid provider.**

## Adaptations to the spec (agreed direction)

| Spec | Here | Why |
|---|---|---|
| Image model keyframes + image-to-video motion | **Model writes HTML/SVG/GSAP scenes → the existing sandboxed motion renderer makes the MP4.** Characters are locked SVG rigs (one per character, drawn once in the Series Bible, injected into every scene, like the Tech "story" theme). | The creator's chosen strategy: no per-shot image/video API cost, deterministic, identical characters in every shot. Look is 2D illustrated, not 3D. An image-model keyframe path can be added later as an optional shot type. |
| ElevenLabs TTS default | **Voice from the LLM through LiteLLM** (`tts` alias, Gemini TTS by default). `TTSProvider` interface, the LiteLLM adapter is the default; delivery tags become natural-language direction. | The creator wants voices from the LLM. Gemini TTS speaks English and Hindi, and the provider can be switched in Settings → AI providers. |
| Consistency scorer (vision) on keyframes | Characters are the same SVG, so look consistency is by construction. A vision **frame check** (reuse later) looks for layout faults: off-screen, overlaps, text in the picture. | No generated faces to drift. |
| Shot types `motion / still_pan / reuse` | `motion` = animated HTML scene; `still_pan` = scene background + slow pan, drawn from a template (no LLM cost); `reuse` = cached establishing shot of a library location. | Same mix, same cost logic. |
| Existing usage table | There is none: costs live on takes. Kids get `kids_usage_events` (stage, provider type, alias, cost). | Spec asks for cost by stage and provider. |
| Lip-sync | Mouth flaps while the line plays; the scene is rendered **per language** (free, local), so the flaps match each voice track. Visual timing per shot = the longer language. | Identical visual timing, no language-specific lip-sync model. |

## Data model (`kids_*` tables, migration 0009)

`kids_series`, `kids_characters`, `kids_episodes`, `kids_scenes`, `kids_shots`, `kids_lines`, `kids_renders`, `kids_usage_events`. Fields follow SKILL-kids.md §3. The SVG rig, voice per language and the locked descriptor are on the character. Stage status, approvals and the stage outputs are on the episode (`stages` JSON).

## Phases (stop and report after each)

1. Tabs + `/kids` routing + data model + migration + CRUD API + UI skeleton (Series Bible form, Episodes list, Workspace stepper).
2. Series Bible wizard: LLM character design options (SVG), pick and lock, expression sheet, originality check (vision), voice casting (3 auditions per character × language).
3. Stages 1–4 (idea + variety check, outline, script EN + HI adaptation, shot list) with review gates, plus the safety pass after the script.
4. Scene drawing (HTML per shot) + location library + frame check.
5. Voice per line per language → shot durations → motion render per language.
6. Music bed + SFX + assembly (EN and HI, 1080p30, −14 LUFS, SRT).
7. Packaging: titles, description, tags, chapters, thumbnails, Made for Kids, export folders, HI audio-only track.
8. Cost dashboard, safety pass on packaging, polish.
