"""Prompts for the Story Studio pipeline. Every reply is one JSON object (see each `FORMAT`)."""

GENRES = [
    "family drama", "saas–bahu / in-law dynamics", "sibling story", "rich/poor and class", "workplace story",
    "village vs city", "friendship and betrayal", "elder care", "honesty and karma tale", "festival story",
    "light comedy",
]  # fmt: skip

RULES = """Content rules (never break): no graphic violence, no self-harm, no sexual content, no harm to children shown,
no real public figures, no real brands as villains, no caste- or religion-based targeting, no medical/financial/legal
advice stated as fact. Tone: emotional but not exploitative; every episode ends with an earned resolution and a
clear moral, said by a character."""

STYLE = """Channel: animated Hindi family and moral drama (YouTube). Dialogue is natural SPOKEN Hindi in Devanagari,
the way families actually talk at home — short sentences, everyday words (English loanwords people really use are
fine: phone, office, school, sorry). Never bookish or shuddh Hindi. Structure: a hook (conflict or question) in the
first 20 seconds, setup, 2–3 escalation beats, a twist, resolution, moral."""

SYSTEM = "You are the head writer of an Indian animated drama channel. Reply with ONE JSON object and nothing else."


def premise(n: int, target_s: int, brief: str, cast: str, recent: str, banned: str) -> str:
    return f"""{STYLE}
{RULES}

Propose {n} DIFFERENT premises for an episode of about {target_s} seconds. Rotate genres: {", ".join(GENRES)}.
{f"My direction for this episode: {brief}" if brief else ""}

Recurring cast you may use (prefer them; continuity across episodes is good):
{cast}

Recent episodes (do NOT repeat their premise, conflict, twist or ending):
{recent or "(none yet)"}
{banned}

FORMAT: {{"premises": [{{"title": "Hindi title (Devanagari)", "title_en": "...", "genre": "...",
"hook": "the first-20-seconds hook, one sentence (English)", "logline": "2-3 sentences (English)",
"premise_type": "short label", "core_conflict": "short label", "twist_type": "short label",
"ending_type": "short label", "moral": "one line (English)", "cast": ["slug", ...]}}]}}"""


def outline(premise: dict, target_s: int, cast: str, locations: str, bible: str) -> str:
    return f"""{STYLE}
{RULES}

Premise: {premise}

Write the outline for a {target_s}-second episode: beats whose seconds add up to {target_s}. Very short episodes
(under 60 s) need only 2–4 beats: hook, turn, resolution with the moral.
Use only these characters (slugs): {cast}
Use only these locations (slugs): {locations}
Series bible (refer to past events where natural): {bible or "(new series)"}

FORMAT: {{"title": "Hindi title", "title_en": "...", "beats": [{{"name": "hook|setup|escalation|twist|resolution|moral",
"summary": "what happens (English)", "seconds": 10, "location": "slug", "characters": ["slug"]}}]}}"""


def screenplay(premise: dict, outline: dict, target_s: int, cast: str, locations: str, emotions: str,
               actions: str) -> str:  # fmt: skip
    words = max(20, int(target_s * 2.1))
    return f"""{STYLE}
{RULES}

Premise: {premise}
Outline: {outline}

Write the screenplay. About {words} spoken Hindi words in total (≈2.1 words/second) so it runs ~{target_s} s.
Group lines into scenes; a scene is one location and time of day with 1–4 characters present.
Characters (slug: description): {cast}
Locations (slug): {locations}
Each line: speaker = a character slug present in the scene; text = what they SAY in natural spoken Hindi
(Devanagari, no stage directions, no quotes, at most ~25 words); emotion = one of {emotions};
action = one of {actions} (the body gesture while speaking).
No narrator: everything is told through dialogue. The last scene states the moral in a character's words.

Also give the story fingerprint (short English labels) for the originality registry.

FORMAT: {{"title": "Hindi title", "title_en": "...", "scenes": [{{"location": "slug", "time": "morning|noon|evening|night",
"cast": ["slug"], "lines": [{{"speaker": "slug", "text": "...", "emotion": "...", "action": "..."}}]}}],
"fingerprint": {{"premise_type": "", "core_conflict": "", "protagonist": "", "antagonist": "", "settings": [""],
"twist_type": "", "ending_type": "", "moral": "", "characters": [""]}}}}"""


def fix(errors: list[str]) -> str:
    return "Your JSON had these problems — return the corrected full JSON object:\n- " + "\n- ".join(errors)


def judge(screenplay: dict, target_s: int) -> str:
    return f"""You are a strict script editor for a Hindi animated drama channel.
{RULES}
Score this ~{target_s}-second screenplay 1–10 on: hook, emotional_arc, twist, originality, dialogue (natural spoken
Hindi, NOT bookish; flag any shuddh/formal line), moral, pacing, content_rules (10 = fully compliant).
List the indexes (0-based) of scenes that need a rewrite and say why.

Screenplay: {screenplay}

FORMAT: {{"scores": {{"hook": 0, "emotional_arc": 0, "twist": 0, "originality": 0, "dialogue": 0, "moral": 0,
"pacing": 0, "content_rules": 0}}, "weak_scenes": [{{"index": 0, "why": "..."}}], "notes": "..."}}"""


def rewrite_scene(screenplay: dict, index: int, note: str, emotions: str, actions: str) -> str:
    return f"""{STYLE}
{RULES}
Rewrite scene {index} (0-based) of this screenplay. Keep the same location, time, cast and story function.
Note: {note}
Emotions allowed: {emotions}. Actions allowed: {actions}.

Screenplay: {screenplay}

FORMAT: {{"location": "slug", "time": "...", "cast": ["slug"], "lines": [{{"speaker": "slug", "text": "...",
"emotion": "...", "action": "..."}}]}}"""


def scene_json(scene: dict, lines: list[dict], suggested: dict, poses: str, expressions: str, props: str,
               note: str) -> str:  # fmt: skip
    return f"""You direct a 2D animated scene. Write its Scene JSON for the engine2d renderer.

Screenplay scene: {scene}
Voice lines (ids, speaker, audio length in ms, suggested start): {lines}
A valid draft you may improve (timings already fit the audio): {suggested}
{f"Director's note: {note}" if note else ""}

Rules:
- Keep every line event, with its id, speaker and a start t so lines NEVER overlap (t + length ≤ next line's t)
  and the last line ends before duration_ms. Keep the line order.
- Camera: open wide (optionally push_in), then medium/closeup on the speaker for important lines and a reaction
  shot on the listener for emotional beats; don't cut more often than every ~2.5 s.
- Poses: {poses}. Expressions: {expressions}. Props (optional, only these): {props}.
- x is 0..1 across the location; speakers face each other.
- End with a "fade" transition about 400 ms before the end.

Return ONLY the Scene JSON object (scene_id, location, duration_ms, cast, props, timeline)."""
