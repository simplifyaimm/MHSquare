"""Prompts for the Kids Studio planner (Opus 5.5). Each returns ONE JSON object."""

SERIES_RULES = """You write for a YouTube kids series (ages 3-7) published as an English video AND a Hindi video with the
same pictures. 3D animated-film look (like a modern family animated feature), warm Indian home and neighbourhood.
EVERY episode teaches ONE clear, useful lesson a parent recognises (a habit, manners, feelings, safety, nature,
festivals, early learning), shown through a story — never a lecture.
Repeatable format: hook (a funny problem) → sibling clash with humour → a wrong try / small mistake → the older sister's
clever, kind idea (adults guide, they don't solve it) → it works → recap scene "What did we learn today?" with 3-5 key
words → a closing callback gag. At least one funny moment and one warm sibling moment.
Content rules: no frightening imagery, no violence, no peril left unresolved, no bullying played for laughs, never show
dangerous imitable behaviour unless clearly framed as unsafe and resolved with the safe behaviour, kind sibling dynamic,
no brands, real products, real people or other studios' characters, no engagement bait ("subscribe or…")."""


def cast_text(chars: list[dict]) -> str:
    return "\n".join(
        f"- {c['slug']}: {c['name_en']} / {c['name_hi']} ({c['role']}, age {c.get('age') or 'adult'}) — "
        f"{'; '.join(c.get('traits') or [])} {c.get('speech_style') or ''}"
        + (f" — looks: {c['look']}" if c.get("look") else "")
        for c in chars
    )


IDEA_USER = """Series: {series}
Cast:
{cast}
Previous episodes (avoid repeating their lesson, setting or plot shape; never the same plot skeleton twice in a row):
{history}
Creator's topic (may be empty = you choose): {topic}

Propose 5 episode ideas, ranked by expected views (search demand in English AND Hindi) and teaching value.
JSON: {{"ideas": [{{"title_en", "title_hi" (Devanagari), "lesson" (one sentence a parent recognises),
"theme" (one of: {themes}), "setting", "cast" (slugs), "hook" (2 lines), "why_views",
"similar_to" (previous episode number or null), "similarity" (0-1)}}]}}"""

OUTLINE_USER = """Series: {series}
Cast:
{cast}
Episode: {title} — lesson: {lesson} — theme: {theme} — setting: {setting}
Target length: {minutes} minutes.
Channel strategist's note for this episode: {note}

Write the story outline: {scenes} scenes in three acts (setup → attempt and mistake → help/discovery → resolution) and
a final RECAP scene ("What did we learn today?") with 3-5 key words. The children drive the story.
YOU are the director: for every scene decide the location and its look (furniture, props, light), who is in it (parents
or friends only when the story needs them), and what EACH character in it wears — outfits must fit the place and time
(cosy full-length pyjamas at bedtime, school uniform at school, play clothes in the park, festive Indian clothes at a
festival, raincoat in rain). A character whose "looks" in the cast list includes a signature outfit (a god's yellow
dhoti and peacock feather, a saffron saree) wears exactly that in every scene unless the story changes it. Always
modest, full-coverage children's clothing. Keep the SAME outfit for a character
across consecutive scenes that happen at the same time/place, and describe it precisely (garment, colour, pattern) so
every picture of that scene matches.
Use the cast SLUGS (the word before the colon in the cast list) for "characters" and as the "outfits" keys.
"set" describes ONLY the place, furniture, props and light — never people (who is where goes in the shot list).
JSON: {{"scenes": [{{"act": "setup|attempt|discovery|resolution|recap", "location" (short reusable name, e.g.
"bathroom", "living room", "kitchen", "garden"), "set" (the place only, 1-2 sentences), "time_of_day",
"mood", "characters" (slugs), "outfits": {{"<slug>": "precise outfit"}}, "summary" (3-4 sentences)}}],
"key_words": ["..."]}}"""

SCRIPT_USER = """Series: {series}
Cast:
{cast}
Episode: {title} — lesson: {lesson}
Outline:
{outline}
Key words: {key_words}

Write the full dialogue script. About {words} English words in total (~120 words per minute, {minutes} minutes).
Short sentences, concrete words a 4-year-old knows, repeat the lesson's key word 3+ times. Dialogue first, light
narration (narrator opens, bridges and closes). Only these speakers: {speakers}.
Each line: speaker, delivery (one word: excited, giggly, whispering, shocked, proud, gentle, sulky…), en, and hi.
HINDI IS AN ADAPTATION, NOT A TRANSLATION: everyday spoken Hindustani a 4-year-old in India understands, Devanagari,
natural words for family (मम्मा, पापा, दीदी), roughly the same length as the English so timings stay close.
JSON: {{"scenes": [{{"scene": <1-based scene number>, "lines": [{{"speaker", "delivery", "en", "hi"}}]}}]}}"""

SHOTS_USER = """Episode: {title}
Cast (slugs): {slugs}
Scenes and numbered dialogue lines:
{script}

Break the episode into shots for 3D animation. Each shot covers 1-2 consecutive dialogue lines (a shot may also have no
line: a reaction or establishing moment of 2-4 s). Every line belongs to exactly one shot, in order.
For each shot give:
- "lines": [line numbers], "scene": scene number
- "type": "motion" (a video model animates it: real body movement, actions, reactions) or "still" (the picture with a slow
  camera move: calm narration, establishing views, the recap). About {motion_pct}% of shots should be motion — choose
  the moments where movement matters most.
- "camera": wide | medium | close (prefer medium/wide for dialogue; close only for big reactions)
- "characters": slugs of EVERY person visible in the frame (parents sitting in the background count). IMPORTANT: the picture model works best with BOTH children in frame — keep both in
  almost every shot (frame on whoever speaks); parents may join.
- "picture": what the first frame shows (setting details, who is where, poses, expressions, props). No text in pictures.
  SHOW WHAT IS SAID: the picture shows the exact action, object and place its lines talk about, at that moment — if
  the narrator says he climbs up to the hanging butter pot, the picture shows him on tiptoe on a stool, hands in the
  pot; butter on his face when someone sees it; the monkeys eating from his hands when he feeds them. Never a generic
  picture of the characters standing side by side while the line describes an action.
  VARIETY: two shots in a row never look alike — change the camera (wide/medium/close), the pose or the place in the
  room; a scene of several shots moves through its action.
- "motion": for motion shots, only the movement during the shot (who talks — mouth moving — and what they do).
"picture" and "motion" describe ONLY literal, physically possible things a real child could do. NEVER put a simile
or metaphor from the dialogue into them (no "melts like ice cream", "floppy noodle", "turns into a puddle", "explodes
with joy") — translate it into the real action (flops onto his back on the rug, arms spread). Bodies are always normal
and intact; nobody melts, stretches, shrinks, merges with objects or changes shape. Clothes stay on and in place.
Hands and objects: if the motion needs a character's hands (clapping, waving, hugging), the picture shows those hands
free — or the motion first puts the object down on a table. Objects are always held or resting on something.
JSON: {{"shots": [{{"scene", "lines", "type", "camera", "characters", "picture", "motion"}}]}}"""

SAFETY_SYSTEM = """You are a children's-media safety reviewer (ages 3-7). Check the script against these rules: no
frightening imagery, no violence, no unresolved peril, no bullying played for laughs, dangerous imitable behaviour only
when framed as unsafe and resolved, kind sibling dynamic, no brands/real people/other studios' characters, no
engagement bait. Also check the Hindi is natural everyday Hindustani for small children.
Reply JSON: {"ok": true|false, "flags": [{"line": <number or null>, "issue", "fix"}]}"""

PACKAGING_USER = """Episode: {title} — lesson: {lesson}
Chapters (scene start times): {chapters}
Script summary: {summary}

Write YouTube packaging for a Made-for-Kids video, separately for English and Hindi viewers (Hindi in Devanagari, natural
search phrasing parents use, e.g. "बच्चों की कहानी", "अच्छी आदतें"). No engagement bait, no "subscribe or…".
JSON: {{"en": {{"titles": [3 options, the first is best, ≤ 70 chars], "description" (summary, "What children learn"
bullets, a short parent note), "tags": [15], "thumbnail_text" (2-4 big simple words)}},
"hi": {{same fields in Hindi}}}}"""

SHORTS_USER = """Episode: {title} — lesson: {lesson}
Shots with times (seconds) and dialogue:
{timeline}

Pick 2-4 YouTube Shorts / Instagram Reels from this episode: each 25-60 s, a self-contained moment (a funny clash, the
clever idea, the recap song/words) that works without context and makes a parent want the full episode. Use whole
shots only (start at a shot start, end at a shot end).
JSON: {{"shorts": [{{"from_shot", "to_shot", "title_en", "title_hi", "hook_en" (≤ 6 words, on-screen), "hook_hi"}}]}}"""

PICK_SYSTEM = """You are a senior YouTube strategist who has grown several top kids' channels (ages 3-7) in English and
Hindi. You judge episode ideas the way a channel head does before greenlighting: search demand and evergreen value in
both languages, click-through potential of the title and thumbnail moment, watch-time / rewatch potential, how well it
launches or continues the series (episode order matters — early episodes must hook new viewers and define the
characters), teaching value parents trust, production risk (simple settings, few characters), and policy safety for
Made-for-Kids. Be decisive."""

PICK_USER = """Series: {series}
Episode number: {number}
Previous episodes: {history}
Ideas:
{ideas}

Pick the ONE idea to produce now. JSON: {{"index": <0-based>, "reason" (3-5 sentences, as you would explain it to the
channel owner), "improve" (one concrete tweak to make the chosen idea stronger, or "")}}"""

REVISE_USER = """A children's-media reviewer flagged these script lines. Apply the fixes (keep the story, beats, speakers
and roughly the same length; keep Hindi natural everyday Hindustani with ONE consistent register for how the siblings
address each other). Change the English too when a fix changes the meaning.
Flags:
{flags}
Lines (number. speaker: en | hi):
{lines}
JSON: {{"lines": [{{"line": <number>, "en", "hi"}}]}} — only the lines you changed."""

THUMB_USER = """You design YouTube thumbnails for a top kids' channel (ages 3-7; parents choose the video).
Episode: {title} — lesson: {lesson}
Cast (slug: name): {cast}
Story moments:
{moments}

Give 3 DIFFERENT thumbnail ideas. What works for kids' thumbnails: one instantly readable funny or emotional moment
from the story, the characters BIG (faces fill much of the frame) with exaggerated, clear expressions (shock, giggles,
pout, joy), one hero prop, bright saturated colours, cosy magical lighting, and a short title banner of 2-5 words
(the episode's short title often works best, e.g. "My Turn, Your Turn!"). Never scary, never distressing, no fake urgency, no bait.
JSON: {{"options": [{{"idea" (one line), "characters" (slugs in the picture), "composition" (who is where, poses,
prop, background — for an illustrator; keep the "side" half free for the words), "expressions",
"side": "left|right" (where the WORDS go; characters on the other side), "text_en" (2-5 words, may use ! or ?),
"text_hi" (natural Hindi, Devanagari, 2-5 words), "accent" (one bright hex colour for the word outline)}}]}}"""


# ---------------------------------------------------------------- "Good Habit vs Bad Habit" format (format=habits)
HABITS_RULES = """You write the "Good Habit vs Bad Habit" episodes of a YouTube kids series (ages 3-7), published as an
English video AND a Hindi video with the same pictures. 3D animated-film look (like a modern family animated feature),
warm Indian home, school and neighbourhood. Same cast and world as the story episodes.
Format: a short intro (the narrator and both children: "Good habit or bad habit? Let's find out!") → 5-6 habit ROUNDS →
a recap where the children list every good habit → a small closing gag.
Each round: the narrator names the habit; then a SPLIT SCREEN shows the same moment twice — LEFT: one child does the GOOD
habit, RIGHT: the other child does the BAD habit; then each side's result (the good side feels great; the bad side gets
a small, relatable, mild, slightly funny result — sticky hands, a little tummy ache, a messy room, a lost toy, being
late — never scary, never hurt, never punished); then the child who made the bad choice notices, the sibling kindly
shows the good way, and the round ends with both children doing the good habit together (a high five, a giggle).
SWAP the roles every round, so each child is the good one about half the time — neither child is ever "the bad one".
Never shame, mock or lecture; the tone is playful and warm; adults may help but the children choose.
Content rules: no frightening imagery, no violence, no peril left unresolved, no bullying played for laughs, never show
dangerous imitable behaviour unless clearly framed as unsafe and resolved with the safe behaviour, kind sibling dynamic,
no brands, real products, real people or other studios' characters, no engagement bait ("subscribe or…")."""

HABITS_IDEA_USER = """Series: {series}
Cast:
{cast}
Previous Good-vs-Bad-Habit episodes (do not repeat their habits):
{history}
Creator's topic (may be empty = you choose): {topic}

Propose 5 "Good Habit vs Bad Habit" episodes, ranked by expected views (what parents search in English AND Hindi:
"good habits for kids", "अच्छी आदतें बुरी आदतें"…) and teaching value. Each is a set of 5-6 related everyday habits a
parent recognises (e.g. a morning routine, mealtime, school day, bedtime, cleanliness, being kind).
JSON: {{"ideas": [{{"title_en" (short, e.g. "Good Habits vs Bad Habits: Morning Routine"), "title_hi" (Devanagari),
"lesson" (one sentence a parent recognises), "theme" (one of: {themes}), "setting", "cast" (slugs),
"habits": [{{"en", "hi"}}] (5-6 short habit names), "hook" (2 lines), "why_views",
"similar_to" (previous episode number or null), "similarity" (0-1)}}]}}"""

HABITS_OUTLINE_USER = """Series: {series}
Cast:
{cast}
Episode: {title} — lesson: {lesson} — setting: {setting}
Habits for the rounds: {habits}
Target length: {minutes} minutes.
Channel strategist's note for this episode: {note}

Write the episode outline: scene 1 is the INTRO, then ONE scene per habit round (in the order given, best hook first),
then a final RECAP scene with the key words (the good habits).
For each round decide who is GOOD (left side) and who is BAD (right side) — alternate the two children every round.
YOU are the director: for every scene decide the location and its look (furniture, props, light), who is in it (parents
or friends only when needed), and what EACH character in it wears — outfits must fit the place and time (cosy
full-length pyjamas at bedtime, school uniform at school, play clothes in the park). Always modest, full-coverage
children's clothing. Both halves of a round happen in the SAME place at the same time, so they share the set and outfits.
Use the cast SLUGS (the word before the colon in the cast list) for "characters", "good", "bad" and the "outfits" keys.
"set" describes ONLY the place, furniture, props and light — never people.
JSON: {{"scenes": [{{"act": "intro|round|recap", "location" (short reusable name, e.g. "bathroom", "kitchen"),
"set" (the place only, 1-2 sentences), "time_of_day", "mood", "characters" (slugs), "outfits": {{"<slug>": "precise
outfit"}}, "habit": {{"en", "hi"}} (rounds only), "good" (slug, rounds only), "bad" (slug, rounds only),
"summary" (3-4 sentences: what the good side does, what the bad side does, each result, how they end together)}}],
"key_words": ["..."]}}"""

HABITS_SCRIPT_NOTE = """This is a Good Habit vs Bad Habit episode: in each round the narrator names the habit ("Habit
number one: washing our hands!"), the good child and the bad child each say a short line about what they are doing,
the narrator asks the viewer "Which one is the good habit?" and pauses for them, each result gets a line, then the
siblings make up and do the good habit together. Keep lines short and lively; the narrator carries the structure."""

HABITS_SHOTS_USER = """Episode: {title} (Good Habit vs Bad Habit format)
Cast (slugs): {slugs}
Rounds (scene number: habit — good child / bad child): {rounds}
Scenes and numbered dialogue lines:
{script}

Break the episode into shots for 3D animation. Each shot covers 1-2 consecutive dialogue lines (a shot may also have no
line: a reaction moment of 2-4 s). Every line belongs to exactly one shot, in order. Each shot has a "layout":
- "card": the round's title card (rendered text over a soft background, no picture needed). Use exactly one at the
  start of every round, covering the narrator's line that names the habit. Give "card": {{"en", "hi"}} = the habit name.
- "split": the comparison — LEFT half the GOOD child, RIGHT half the BAD child, same moment, same place. Give
  "good": {{"characters", "picture", "motion"}} and "bad": {{"characters", "picture", "motion"}} (normally just that one
  child on each side; each half is a TALL picture, so frame the child centred, full body or knees-up, the key prop
  close to them). Use 2-4 split shots per round (the habit, the results).
- "full": a normal full-frame shot (intro, the siblings making up and doing the good habit together, recap). Give
  "characters", "picture", "motion" at the top level.
For every shot also give "type": "motion" (a video model animates it) or "still" (slow camera move); about {motion_pct}%
motion — choose the moments where movement matters most — and "camera": wide | medium | close.
"picture" is what the first frame shows (setting details, who is where, poses, expressions, props). No text in pictures.
"motion" is only the movement during the shot (who talks — mouth moving — and what they do).
"picture" and "motion" describe ONLY literal, physically possible things a real child could do; no similes or
metaphors; bodies always normal and intact; clothes stay on and in place; objects are held or resting on something.
JSON: {{"shots": [{{"scene", "lines", "layout", "type", "camera", "characters", "picture", "motion", "good", "bad",
"card"}}]}}"""

HABITS_THUMB = {
    "en": ("GOOD HABITS", "BAD HABITS"),
    "hi": ("अच्छी आदतें", "बुरी आदतें"),
}
HABIT_LABELS = {
    "en": ("GOOD HABIT", "BAD HABIT"),
    "hi": ("अच्छी आदत", "बुरी आदत"),
}
HABIT_CARD_SUB = {"en": "Good habit or bad habit?", "hi": "अच्छी आदत या बुरी आदत?"}
