"""Prompts for the Story Studio pipeline. Every reply is one JSON object (see each `FORMAT`).

Stories are narration-led (decision #165): a strong male narrator tells the story; characters speak only the lines
that hit hardest (taunts, the reveal, the apology)."""

GENRES = [
    "family drama", "saas–bahu / in-law dynamics", "sibling story", "rich/poor and class", "workplace story",
    "village vs city", "friendship and betrayal", "elder care", "honesty and karma tale", "festival story",
    "light comedy",
]  # fmt: skip

RULES = """Content rules (never break): no graphic violence, no physical abuse shown (humiliation is verbal only),
no self-harm, no sexual content, no harm to children shown, no real public figures, no real brands or real
companies, no caste- or religion-based targeting, no medical/financial/legal advice stated as fact. Tone: emotional
but not exploitative; every episode ends with an earned resolution and a clear moral."""

STYLE = """Channel: animated Hindi drama (YouTube), told by a STRONG MALE NARRATOR — a deep, dramatic storyteller's
voice. The narrator carries the story (about 60–70% of the words): third person, vivid, short punchy sentences,
building tension, cliffhanger lines before each turn ("लेकिन किसी को नहीं पता था कि..."). Characters speak only the
lines that hit hardest — the taunt, the insult, the shock, the reveal, the apology — 1–2 short sentences each.
All text is natural SPOKEN Hindi in Devanagari — everyday words (English loanwords people really use are fine:
phone, office, company, sorry); never bookish or shuddh Hindi. Structure: a hook in the first 15 seconds, setup,
2–3 escalation beats, the twist/reveal, the payoff, the moral (said by the narrator)."""

NARRATOR = "narrator"

FORMAT_BRIEFS = {
    "family": "",
    "hidden_identity": """SERIES FORMAT — "power reveal" dramas: the underestimated person who is (or becomes) powerful.
Pick ONE sub_type per episode and rotate them:
- hidden_identity: a man (or woman) with a powerful hidden background lives simply (by choice, a promise, a test);
  the wife and her family — or relatives, colleagues — humiliate him as poor and useless; a crisis only his real
  identity can solve; the reveal; the bullies' shock and shame.
- kindness_rewarded: a kind, ordinary person helps someone everyone else despises (an old woman taken for a beggar,
  a poor-looking stranger); that person turns out to be a crorepati / the owner; the kind one is rewarded, the cruel
  ones lose out.
- thrown_out_then_rises: dumped or thrown out for being poor (by the wife, the in-laws, a fiancée who chose a rich
  heir); through skill, honest work and grit he builds an empire; the people who mocked him come asking for help.
- second_chance: betrayed by the people closest to him and ruined, he wakes up on the day it all began (or gets a
  second chance) and, knowing what is coming, outsmarts them honestly and protects the people who were good to him.
- disguised_protector: a heroine hires a driver / bodyguard / servant who is secretly someone powerful who loves or
  owes her (her missing fiancé, the heir she was promised to); he protects her while her family mocks him.
- lost_heir: the "poor" boy everyone bullies is the lost heir of a big business family; the family finds him.
The hero stays calm and dignified; humiliation is verbal; the payoff is satisfying but never cruel or violent
(forgiveness, a lesson, a fair business win, walking away with respect). No crime glamour: no mafia, no killings.
EVERY episode must differ on these axes (state them in the JSON):
- sub_type (above);
- true_identity: who the hero really is or becomes (owner of the company where the bully works, a decorated army
  officer, the district's IPS officer, a top surgeon, the hotel chain owner, a famous writer under a pen name, a
  self-made tech founder...) — invent new ones, plausible, never a real person or company;
- bullies: who leads the humiliation (wife, mother-in-law, brother-in-law, sister-in-law, ex-fiancée, rich
  relatives, the wife's friends, colleagues);
- setting: where it happens (in-laws' mansion, a wedding, a party, the office, a hospital, a restaurant, the street);
- reveal_device: how the truth comes out (a call, staff bowing, a convoy, a news report, a cheque, a nameplate, the
  chief guest turns out to be him...);
- ending_type: forgiveness, a lesson taught, the wife standing by him, he walks away, etc.
Titles: one long, curiosity-driven Hindi line that tells the twist, like "भिखारी समझकर जिस बुढ़िया को खिलाया खाना,
वही निकली करोड़पति की मालकिन!" or "जिसे निकम्मा कहकर घर से निकाला, वही निकला अरबों की कंपनी का मालिक!".""",
    "family_justice": """SERIES FORMAT — emotional injustice and family betrayal, ending in justice. NOT a secret-owner story:
nobody turns out to be a hidden crorepati, chairman or owner (that is a different format) — the power of the ending
comes from love, loyalty, conscience and the truth coming out.
Pick ONE sub_type per episode and rotate them:
- injustice_witnessed: a vulnerable person (a poor mother, an elderly father, an orphan child, a maid, a farmer) is
  insulted in public — at a wedding, a hotel, a hospital, a society function; someone close to the people in power
  (the groom, the bride, the son, the owner's child) sees it and stands up; the truth of who she/he is TO THEM comes
  out (the poor woman is the groom's own mother who raised him alone; the old man is the one who paid for the
  bride's education...); the guilty are shamed in front of everyone.
- family_betrayal: sons/daughters-in-law/relatives grab the property or throw out the old parent; a will, an old
  letter, a witness or the parent's quiet planning turns it around; the betrayers lose what they grabbed, the one who
  stayed loyal is honoured.
- falsely_accused: a servant / maid / poor relative is called a thief or liar; the real truth (CCTV, a child's
  honest words, the lost thing found, the real culprit's slip) clears them, and the accusers apologise in public.
- kindness_returned: someone everyone ignores is helped by one kind person; years later that help comes back in an
  honest, believable way (the child grown into a doctor/officer by his own effort, a debt of gratitude) — earned,
  not a hidden fortune.
Build the first 2 minutes so the viewer is ANGRY on the victim's behalf (a vivid, specific insult in front of many
people), keep tension high through 2–3 escalations, then a big emotional turn by someone with moral authority, and a
satisfying, fair payoff: public apology, the wrongdoers lose face or what they grabbed, the victim honoured — never
cruel revenge, never violence. Physical abuse is never shown: people are blocked, ordered out, pointed at, mocked.
EVERY episode must differ on these axes (state them in the JSON):
- sub_type (above);
- victim: who is wronged (poor widowed mother, elderly father, orphan boy, old maid, farmer, grandmother...);
- wrongdoers: who leads the injustice (the rich in-laws, the sons and their wives, the hotel manager and guests,
  the society secretary, greedy relatives...);
- setting: where the public insult happens (wedding entrance, engagement party, hotel lobby, hospital reception,
  housing-society function, the family's own courtyard...);
- turning_point: who/what turns it (the groom, the bride, the grandson, a will, a letter, a CCTV clip, a guest who
  recognises her...);
- ending_type: public apology, property returned, wrongdoers walk out in shame, family reunited, etc.
Titles: one long Hindi line that states the injustice AND promises the turn, like "शादी में गरीब माँ को सबके सामने
बेइज़्ज़त करके निकाला, फिर दूल्हे ने जो किया पूरा परिवार हैरान रह गया!".""",
    "history_life": """SERIES FORMAT — "purana zamana": how ordinary Indians really lived about 100 years ago (one era, one
subject per episode: surviving a winter without a quilt, summer without electricity, a wedding, the monsoon,
cooking, light at night, travel, a doctor-less village...), told as an immersive story of ONE village family over
one night or one day. This format replaces the drama structure above: there is no villain, no humiliation and no
reveal. The narrator speaks like a grandparent who saw it all — warm, vivid, slow when it is cold and dark, with
sounds and sensations (the fog, the crackle of the fire, the smell of smoke and jaggery).
Structure: a hook QUESTION in the first 15 seconds ("सोचिए... आज से सौ साल पहले, न रजाई, न हीटर — फिर भी लोग कैसे
बचते थे?"); then the family's night/day step by step; EACH step shows one real practice of the time and why it worked
(in one simple line), e.g. a paddy-straw bed under a coarse blanket, an alav of cow-dung cakes and dry wood,
animals' warmth in the house, thick mud walls, hot bajra roti with ghee and jaggery, a sigdi of embers, old clothes
stitched into a gudri; small human moments between the steps (a child's question, grandma's trick, the father
guarding the cattle); a curiosity line before each new step ("लेकिन असली कमाल तो रात के तीसरे पहर होता था..."); an
emotional close that compares it with today and a gentle message (gratitude, resilience, sharing).
Facts: only practices that really were common; no invented numbers, dates, names of real people or claims of
"science proves". Characters speak short, natural village Hindi lines.
State in the JSON: era (e.g. "1920s north Indian village") and subject (e.g. "winter nights without a quilt").
Titles: one curiosity question in Hindi about that life, e.g. "100 साल पहले बिना बिजली के गर्मी की रातें कैसे कटती थीं?".""",
}

SYSTEM = "You are the head writer of an Indian animated drama channel. Reply with ONE JSON object and nothing else."

LINE_RULES = """Each line is either NARRATION or DIALOGUE:
- narration: {{"speaker": "narrator", "text": "...", "focus": "slug of the character the picture shows meanwhile",
  "emotion": "that character's face", "action": "that character's gesture"}}
- dialogue: {{"speaker": "slug (a character present in the scene)", "text": "...", "emotion": "...", "action": "..."}}
text = what is SAID aloud, natural spoken Hindi (Devanagari, no stage directions, no quotes), at most ~25 words.
emotion = one of {emotions}; action = one of {actions}.
About 60–70% of all words are narration; the scene's first line is usually narration. Dialogue lines are short and
sharp. Never put two characters' words in one line.
SHOW WHAT THE NARRATOR SAYS: the picture must match the words. When narration says someone comes in, add
"enters": ["slug"] to that line (they must be in the scene's cast) and make them the focus with the matching action
(walk, bow, give_object, namaste...); when someone leaves, add "exits": ["slug"]. A character who enters must not
speak before that line. Use helper characters (assistant, waiter, guests...) from the cast list when the story needs
someone to arrive, serve or announce."""


AXES = {  # each format's own fields in a premise / screenplay reply
    "hidden_identity": '"sub_type": "", "true_identity": "", "bullies": "", "setting": "", "reveal_device": "", ',
    "history_life": '"era": "", "subject": "", ',
    "family_justice": '"sub_type": "", "victim": "", "wrongdoers": "", "setting": "", "turning_point": "", ',
}


def _format(fmt: str) -> str:
    return FORMAT_BRIEFS.get(fmt, "")


def premise(
    n: int, target_s: int, brief: str, cast: str, recent: str, banned: str, fmt: str = "family"
) -> str:
    axes = AXES.get(fmt, "")
    rotate = "" if fmt in AXES else f"Rotate genres: {', '.join(GENRES)}."
    return f"""{STYLE}
{RULES}
{_format(fmt)}

Propose {n} DIFFERENT premises for an episode of about {target_s} seconds. {rotate}
{f"My direction for this episode: {brief}" if brief else ""}

Recurring cast you may use (prefer them; continuity across episodes is good):
{cast}

Recent episodes (do NOT repeat their premise, conflict, twist or ending):
{recent or "(none yet)"}
{banned}

FORMAT: {{"premises": [{{"title": "Hindi title (Devanagari)", "title_en": "...", "genre": "...",
"hook": "the first-15-seconds hook, one sentence (English)", "logline": "2-3 sentences (English)",
"premise_type": "short label", "core_conflict": "short label", "twist_type": "short label",
"ending_type": "short label", {axes}"moral": "one line (English)", "cast": ["slug", ...]}}]}}"""


def outline(premise: dict, target_s: int, cast: str, locations: str, bible: str, fmt: str = "family") -> str:
    return f"""{STYLE}
{RULES}
{_format(fmt)}

Premise: {premise}

Write the outline for a {target_s}-second episode: beats whose seconds add up to {target_s}. Very short episodes
(under 60 s) need only 2–4 beats: hook, turn, payoff with the moral.
Use only these characters (slugs): {cast}
Use only these locations (slugs): {locations}
Series bible (refer to past events where natural): {bible or "(new series)"}

FORMAT: {{"title": "Hindi title", "title_en": "...", "beats": [{{"name": "hook|setup|escalation|twist|resolution|moral",
"summary": "what happens (English)", "seconds": 10, "location": "slug", "characters": ["slug"]}}]}}"""


def screenplay(premise: dict, outline: dict, target_s: int, cast: str, locations: str, emotions: str,
               actions: str, fmt: str = "family", part: dict | None = None) -> str:  # fmt: skip
    """`part` (long episodes): {"n", "of", "beats", "seconds", "so_far"} — write only those beats' scenes."""
    words = max(20, int((part["seconds"] if part else target_s) * 2.1))
    axes = AXES.get(fmt, "")
    return f"""{STYLE}
{RULES}
{_format(fmt)}

Premise: {premise}
Outline: {outline}

{_part_text(part, words) if part else f"Write the screenplay. About {words} spoken Hindi words in total (≈2.1 words/second) so it runs ~{target_s} s."}
Group lines into scenes; a scene is one location and time of day with 1–4 characters present on screen
(the narrator is a voice, never in the cast).
Characters (slug: description): {cast}
Locations (slug): {locations}
{LINE_RULES.format(emotions=emotions, actions=actions)}
The narrator states the moral at the end.

Also give the story fingerprint (short English labels) for the originality registry.

FORMAT: {{"title": "Hindi title", "title_en": "...", "scenes": [{{"location": "slug", "time": "morning|noon|evening|night",
"cast": ["slug"], "lines": [{{"speaker": "narrator", "focus": "slug", "text": "...", "emotion": "...", "action": "..."}},
{{"speaker": "slug", "text": "...", "emotion": "...", "action": "..."}}]}}],
"fingerprint": {{"premise_type": "", "core_conflict": "", "protagonist": "", "antagonist": "", "settings": [""],
"twist_type": "", "ending_type": "", {axes}"moral": "", "characters": [""]}}}}"""


def _part_text(part: dict, words: int) -> str:
    return f"""This is a LONG episode written in parts. Write ONLY part {part["n"]} of {part["of"]}: the scenes for these
outline beats: {part["beats"]}
About {words} spoken Hindi words for this part (≈2.1 words/second, ~{part["seconds"]} s).
{"Story so far (do not repeat it; continue from here): " + part["so_far"] if part["so_far"] else "This is the opening part."}
{"This is the LAST part: end with the payoff and the narrator's moral." if part["n"] == part["of"] else "Do NOT end the story; end this part on a cliffhanger line."}"""


def fix(errors: list[str]) -> str:
    return "Your JSON had these problems — return the corrected full JSON object:\n- " + "\n- ".join(errors)


def judge(screenplay: dict, target_s: int, fmt: str = "family") -> str:
    twist = (
        "\nThis is a purana-zamana episode with no twist: score 'twist' as CURIOSITY — does each step end with a pull "
        "to the next and does the opening question pay off? Score accuracy inside 'originality': penalise "
        "invented facts or numbers."
        if fmt == "history_life"
        else ""
    )
    return f"""You are a strict script editor for a narrated Hindi animated drama channel.
{RULES}{twist}
Score this ~{target_s}-second screenplay 1–10 on: hook, emotional_arc, twist, originality, narration (a strong,
gripping storyteller voice carrying most of the story; natural spoken Hindi, NOT bookish), dialogue (few, sharp,
natural lines; flag any shuddh/formal line), moral, pacing, content_rules (10 = fully compliant).
List the indexes (0-based) of scenes that need a rewrite and say why.

Screenplay: {screenplay}

FORMAT: {{"scores": {{"hook": 0, "emotional_arc": 0, "twist": 0, "originality": 0, "narration": 0, "dialogue": 0,
"moral": 0, "pacing": 0, "content_rules": 0}}, "weak_scenes": [{{"index": 0, "why": "..."}}], "notes": "..."}}"""


def rewrite_scene(
    screenplay: dict,
    index: int,
    note: str,
    emotions: str,
    actions: str,
    locations: str = "",
    fmt: str = "family",
) -> str:
    return f"""{STYLE}
{RULES}
{_format(fmt)}
Rewrite scene {index} (0-based) of this screenplay. Keep the same location, time, cast and story function.
Note: {note}
{f"Locations (use only these slugs): {locations}" if locations else ""}
{LINE_RULES.format(emotions=emotions, actions=actions)}

Screenplay: {screenplay}

FORMAT: {{"location": "slug", "time": "...", "cast": ["slug"], "lines": [{{"speaker": "narrator|slug", "focus": "slug (narration only)",
"text": "...", "emotion": "...", "action": "..."}}]}}"""


SHOW_WHAT_IS_SAID = """SHOW WHAT IS SAID — the most important rule. The viewer must SEE what each line talks about, while it
plays. First go through every line (narration and dialogue) and write in "visuals" what must be on screen for it:
objects touched, used, given or looked at (a car and its bonnet, a glass of water, a phone, a mop, files, money),
a vehicle that arrives, a place like a tea stall. Then stage the scene so every one of them is really there:
- Each such thing is a prop {"asset": name, "x": ...}. Reuse a name from the prop library when it fits. Otherwise
  invent a short snake_case name and describe it in "new_props": {name: {"desc": "<what to draw, in English: ONE
  object with colours and details, e.g. 'a shiny white luxury sedan car', 'a roadside tea stall with a kettle and
  glasses on its counter'>", "size": <its height relative to a standing adult: car 0.75, tea stall 1.2, counter 0.6,
  chair 0.6, mop 0.8, file 0.12, glass 0.09, phone 0.08>, "shape": "wide" | "tall" | "square"}}.
- A prop is a THING, never a person: no people (or parts of people) in a prop, ever. Everyone who acts, speaks or
  is talked about while on screen is in the cast; the set's background people stand in for crowds.
- No writing in props: no signs, boards, name plates, labels, logos, letters or numbers (they come out garbled and
  mirror when flipped). Say "a plain blue board", never "a board reading ...".
- The set already has its own furniture (an office set has its desk, a bank hall its teller counter): never place
  a second copy of what the set already has; add only what the lines need on top of it.
- Whoever touches or uses a thing stands right next to it (x within 0.10-0.15 of a car or stall, facing it), from the
  line that mentions it. Big things (cars, stalls) stand behind or beside the characters, never in front of a face.
- A thing in a hand: "held_by" the character, with "from"/"until" (ms) so it appears when picked up and passes from
  hand to hand (two entries: held_by the giver until t, held_by the receiver from t); the giver uses give_object
  and the receiver receive_object at that moment.
- Only big things stand on the floor (no "y"). Things on a wall (a clock, a picture, a chart) get "y" 0.25-0.4.
  A small thing nobody holds rests ON a table, counter or stall placed in the same scene: {"asset": "files", "x":
  same x as the table, "on": "<that table's asset>"} (no "y"); with no such surface, hand it to someone or leave it
  out. Never add a table, stand or easel only to put something on it, and never set furniture in the middle of a
  room or a road. Nothing small lies on the floor unless the story drops it there.
- Something that arrives (a car pulling up): "from" = when the line says it, "from_x" 1.3 (or -0.3) to slide in.
  "flip": true makes a prop face left.
- Poses: sit (the picture includes a chair) when someone sits; phone_call for a phone talk.
- While a line is about a thing, frame it in: a wide or two_shot on the character next to it, not a closeup."""


def scene_json(scene: dict, lines: list[dict], suggested: dict, poses: str, expressions: str, props: str,
               note: str, library: str | None = None, set_desc: str = "") -> str:  # fmt: skip
    """`library` (painted stories): the painted prop library as text; the director may add new props. `set_desc`:
    what the painted set already shows (its furniture is not added again as props)."""
    props_rule = (f"- Props: see SHOW WHAT IS SAID below. Prop library: {library or '(empty)'}."
                  if library is not None else f"- Props (optional, only these): {props}.")  # fmt: skip
    show = f"\n\n{SHOW_WHAT_IS_SAID}" if library is not None else ""
    out = ('Return ONLY one JSON object: "visuals" ([{"line": id, "show": [...]}]), "new_props" ({} if none) and the '
           "Scene JSON fields (scene_id, location, duration_ms, cast, props, timeline)."
           if library is not None else
           "Return ONLY the Scene JSON object (scene_id, location, duration_ms, cast, props, timeline).")  # fmt: skip
    return f"""You direct a 2D animated scene. Write its Scene JSON for the engine2d renderer.

Screenplay scene: {scene}
Voice lines (ids, speaker, audio length in ms, suggested start): {lines}
A valid draft you may improve (timings already fit the audio): {suggested}
{f"The painted set already shows: {set_desc}." if set_desc else ""}
{f"Director's note: {note}" if note else ""}

Rules:
- Keep every line event, with its id, speaker and a start t so lines NEVER overlap (t + length ≤ next line's t)
  and the last line ends before duration_ms. Keep the line order.
- Camera: open wide (optionally push_in), then medium/closeup on the speaker for important lines and a reaction
  shot on the listener for emotional beats; don't cut more often than every ~2.5 s.
- Entrances/exits in the draft (cast "enter"/"enter_at", moves to x below 0 or above 1) follow the screenplay:
  keep them.
- speaker "narrator" is the storyteller's voice: never in the cast, no look_at, nobody's lips move. While the
  narrator speaks, the picture shows the line's focus character acting it out: add a pose event
  {{"t": ..., "pose": {{"char": focus, "pose": ..., "expression": ...}}}} and frame the focus (wide/push_in to set a
  scene, medium or closeup for feelings, reaction for a listener's hurt or shock).
- Poses: {poses}. Expressions: {expressions}.
{props_rule}
- x is 0..1 across the location; speakers face each other.
- End with a "fade" transition about 400 ms before the end.
- Bystanders (staff, customers, passers-by) may stand in the background of busy places: {{"t": ..., "crowd":
  "shocked"}} when they react to a public insult or a reveal, {{"t": ..., "crowd": "bow"}} when they bow to someone
  (a reveal of the owner), {{"t": ..., "crowd": "idle"}} to calm them again. Use it only at such moments.{show}

{out}"""


# ------------------------------------------------------------------ publish pack (titles, description, thumbnails, Shorts)
CTR_RULES = """What makes a Hindi drama get clicked (YouTube, India, mobile first) — power reveals, emotional injustice, family
betrayal alike:
- Title: ONE Hindi curiosity line (55–90 characters, Devanagari; a few English words people really use are fine): who
  was wronged and how + the turn, and STOP at the action, before its result, with the strongest words in the first ~45
  characters (mobile cuts the rest): "बहू ने नौकरानी पर लगाया हार चोरी का इल्ज़ाम, फिर CCTV चला...", "अस्पताल ने बूढ़ी माँ को
  बाहर लिटाया, रात की नर्स ने तोड़ा एक नियम". Name a concrete place or object (तहसील, चिट्ठी, CCTV, वसीयत). Never end on
  "वही निकला/निकली ... मालिक", never "सबके होश उड़ गए", never a "| Hindi Kahani" tail. Never a lie about the story, no ALL CAPS English, no
  emoji spam, no "Part 1" unless it is one.
- Thumbnail: 2–4 huge Hindi words with ONE highlighted word, at most a 2-word sub-hook in a yellow box (6 words in all), max two
  characters with big readable faces and opposite emotions (arrogant ↔ calm, cruel ↔ hurt, shocked ↔ dignified), one
  place/status symbol in the background (wedding gate, hotel entrance, office tower, car), warm glowing light, high
  contrast. EVERY character's face is fully visible, lit and expressive — never a silhouette, never a dark or
  featureless figure, never seen from behind: the face is what gets the click. The thumbnail words and the title must
  not repeat each other — the thumbnail is the emotional payoff in 2–4 words, the title tells the setup; together
  they complete the story.
- Description: the first two lines (≤ 150 characters) repeat the hook in other words; then a 3–5 line teaser that
  does NOT give away the twist; chapters; a short call to like/comment/subscribe; 3–5 hashtags.
- Shorts: 30–58 seconds, starts on a line that hooks with no context needed (a taunt, a shock), builds, ends on the
  payoff or a cliffhanger that sends people to the full episode."""


DRAMA_THUMBS = """ "thumbs": [3 DIFFERENT, one of each layout in this order: "confrontation" (accuser and accused face to face), "evidence"
   (ONE shocked face large on one side, the object that proves it held up beside the face; the other side dark and empty
   for the words), "before_after" (the same person humiliated on the left half, standing tall on the right half) ×
   {"layout", "idea" (one line), "moment_line": index of the line whose picture best shows the moment,
   "characters": [1–2 slugs], "art": "for an illustrator: who is where (left/right), pose, expression, the status
   symbol and background, lighting", "headline": "2–4 Hindi words, true to the story (call people what they are in it: a decorator is not a maid)", "highlight": "ONE word of the headline",
   "sub": "2–3 Hindi words", "sub_side": "left|right" (the side WITHOUT the main face)}],"""
# the village mystery's packaging (decision #189): a countable contradiction, "| <object> का रहस्य", a child's fear
MYSTERY_CTR = """What makes a Hindi village mystery get clicked (YouTube, India, mobile first; the audience also watches horror
cartoons, but this channel is never gory):
- Title: a COUNTABLE contradiction the viewer can picture, at most ONE emoji, then " | <the central object> का रहस्य":
  "तीन बच्चे सोए, सुबह रजाई में चार जोड़ी पैर 😨 | पुरानी रजाई का रहस्य", "हर रात कुएँ से सात बाल्टी पानी कम | कुएँ की
  रस्सी का रहस्य". A real number (digits or a Hindi number word) in the first part; the object named exactly as in the
  story; 55–90 characters. Never a lie about the story, no ALL CAPS English, never "सच्ची घटना" or "real ghost".
- Thumbnail: ONE child's frightened face, big and lit, beside the central object, in lamplight and shadow; 3–5 Hindi
  words in all (headline + sub), one highlighted word. Fear only through the face, shadow and light: no blood, no
  monster, no corpse, no child hurt. The face is fully visible, never a silhouette. The words and the title don't repeat
  each other: the thumbnail is the question, the title the contradiction.
- Description: the first two lines (≤ 150 characters) repeat the hook in other words; then a 3–5 line teaser that
  does NOT give away what the mystery really is; chapters; a short call to like/comment/subscribe; 3–5 hashtags.
- Shorts: 30–58 seconds, starts on the eeriest line that needs no context, builds, ends on the question that sends
  people to the full episode (never on the reveal)."""
MYSTERY_THUMBS = """ "thumbs": [3 DIFFERENT: the FIRST is layout "fear_object" (ONE child's frightened face large on one side, the central
   object big beside it; the other side dark and empty for the words); the other two "fear_object" (another moment or
   child) or "evidence" (ONE startled face large on one side with the object that explains it held up beside the face) ×
   {"layout", "idea" (one line), "moment_line": index of the line whose picture best shows the moment,
   "characters": [1–2 slugs; a "fear_object" thumbnail names the child], "art": "for an illustrator: who is where
   (left/right), pose, expression, the object, the background, lamplight and shadow", "headline": "2–4 Hindi words,
   true to the story", "highlight": "ONE word of the headline", "sub": "1–2 Hindi words (headline + sub = 3–5 words)",
   "sub_side": "left|right" (the side WITHOUT the main face)}],"""


def publish(
    title: str, premise: dict, cast: str, timeline: str, scenes: str, duration_s: int, fmt: str = ""
) -> str:
    mystery = fmt == "first_person_mystery"
    rules, thumbs = (MYSTERY_CTR, MYSTERY_THUMBS) if mystery else (CTR_RULES, DRAMA_THUMBS)
    channel = "village mystery" if mystery else "drama"
    return f"""You are the packaging lead of a Hindi animated {channel} channel (YouTube) — titles, thumbnails, description and
Shorts that maximise click-through and watch time WITHOUT misleading.
{rules}

Episode: {title}  ({duration_s // 60} min {duration_s % 60} s)
Premise: {premise}
Characters (slug: who): {cast}
Scenes (index @ start time, location): {scenes}
Lines (index [start-end s] speaker: text):
{timeline}

Return JSON:
{{"titles": [5 × {{"text", "ctr" (your honest 1–10 click-through estimate), "why" (one line)}}] — best first,
 "description": "the full description WITHOUT the chapter list and WITHOUT hashtags (they are added after it)",
 "chapters": [6–12 × {{"line": index of the line where it starts (the first is 0), "title": "2–5 Hindi words"}}],
 "tags": [15–25 search tags, Hindi and Hinglish/English mixed],
 "hashtags": [3–5, e.g. "#hindikahani"],
{thumbs}
 "shorts": [3 × {{"from_line", "to_line" (inclusive; 30–58 s together), "title": "Hindi Short title ≤ 70 chars",
   "hook": "≤ 6 Hindi words shown on screen the whole time"}}]}}"""


def publish_check(title: str, description: str, premise: dict) -> str:
    return f"""You are a YouTube packaging reviewer for a Hindi animated drama channel.
{CTR_RULES}

Premise: {premise}
Title to check: {title}
Description to check:
{description}

Score honestly and return JSON:
{{"title_score": 1–10, "description_score": 1–10,
 "checks": [{{"name", "ok": true|false, "note"}}] (length, first 45 characters, curiosity, contrast, status symbol,
   honesty, description hook, no spoiler, chapters, call to action, hashtags),
 "better_titles": [3 improved titles],
 "description_fixes": [up to 4 concrete edits]}}"""


def hero_moments(title: str, logline: str, candidates: list[dict], n: int) -> str:
    """Pick the beats worth animating with a video model (narration lines only, so no lip-sync is needed)."""
    rows = "\n".join(
        f"{c['id']} [scene {c['scene'] + 1}, {c['ms'] / 1000:.1f}s; on screen: "
        f"{', '.join(c.get('on_screen') or []) or 'the set only'}] {c['text']}"
        for c in candidates
    )
    return f"""Episode: {title}
{logline}

These narration lines each play over a still-posed 2D painted picture. Choose up to {n} of them where real motion
would hold the viewer most: the opening hook, the cruellest humiliation, the moment of the reveal, the bullies'
shock, the emotional ending. Spread them across the episode; never two in the same scene unless it is the reveal.

For each, write a short image-to-video prompt (English, 1-2 sentences) for the picture on screen while the line plays:
what the people visibly do over 5 seconds (a slow turn of the head, tears welling, a proud smile spreading, a crowd
stepping back, a hand resting on a car), plus at most one gentle camera move (slow push in / slow pan).
Move ONLY who and what is listed "on screen" for that line (people by name; things in brackets): never bring in
anyone else (no clerk, crowd or passer-by who is not listed), never let anyone walk into or through a building or
a prop — small movements in place (head, face, hands, a step) are safest. No speaking, no text.
Mark exactly one moment "big": true — the single most important beat (usually the reveal).

Candidates (id [scene, length; on screen] text):
{rows}

Reply: {{"moments": [{{"line": "<id>", "prompt": "...", "big": false}}, ...]}}"""


def story_outfits(title: str, cast: str, scenes: str) -> str:
    """Who wears special clothes in which scenes: painted once as references, so they never change shot to shot."""
    return f"""Episode: {title}
The cast and their usual clothes:
{cast}
The story, scene by scene:
{scenes}

You are the costume designer of a Hindi animated drama. Each character is always drawn in their usual clothes unless you
list an outfit here. List an outfit ONLY where the story clearly needs other clothes: a bride and a groom at their
wedding, a uniform, a changed status, mourning white. Most characters keep their usual clothes; an empty list is fine.
Rules:
- "char": a slug from the list; "scenes": every scene number where they wear it in the story's present (a ceremony that
  runs over several scenes keeps the same outfit in ALL of them); never for flashbacks
- "look": the full outfit in English, exact garments, colours and jewellery, one fixed choice ("a cream sherwani with gold
  embroidery, cream churidar and a maroon stole with a gold border"), modest, no words like "or"
Also list the OBJECTS that come back in several scenes (the story's central object above all: a trunk, a letter, a bell,
a shawl): "name" in English and ONE fixed "look" — material, colour, size, marks ("a dark green tin trunk with brass
corners, a brass latch and a small padlock"), taken from what the story says; at most 6.
Reply: {{"outfits": [{{"char": "...", "scenes": [0, 1], "look": "..."}}], "objects": [{{"name": "...", "look": "..."}}]}}"""


SHOT_RULES = """You are the storyboard artist of a Hindi animated drama told by a narrator. Break each scene into shots;
each shot is ONE painted picture on screen while its lines play. Every line belongs to exactly one shot, in order; a shot
covers the lines and seconds its scene allows, unless it is a single long line.
SHOW WHAT IS SAID — the most important rule: each picture shows exactly the moment its lines describe — the action, the
people, the objects and the place. "He told the whole queue" → the queue of customers is there, turning to look. "A
voice answered from inside" → we see the inside, who answers. A flashback shows the past (younger, poorer, the old
shop), a phone call shows the phone at the ear. Never a generic picture of people standing while the line describes
something else.
For each shot give:
- "lines": [ids]
- "characters": slugs of the named characters visible (only from the scene's list; the speaker of a dialogue line is
  visible, facing whom they speak to). One person may have two slugs for two looks: use the slug whose look matches
  what the story says he wears AT THIS MOMENT
- write clothes in "picture" only as the cast list or the scene's outfit gives them; an object from the OBJECTS list is
  drawn with exactly its words every time (never "a wooden box" for the green tin trunk)
- unnamed people who come back (the manager, the postman) keep one look all scene: describe them the same way every time
- "camera": wide | medium | close — vary it: two shots in a row never have the same framing and pose
- "picture": the picture for an illustrator, in English, 2-3 sentences: who is where, doing what, their expressions,
  the objects, background people if the moment has them (unnamed, not from the list). No writing anywhere in the
  picture: no signs, labels, names or numbers.
- "flashback": true when the shot shows the past (years earlier); then "picture" says how each person looked then
- "today": true when a period story's narrator steps out to show the present day; such a shot shows unnamed modern
  people only ("characters": []) in its own modern place, never the story's set
- "hero": true only in a scene that allows animated clips, for at most that many shots, where real movement matters
  most (a shock, a reveal, tears, a bow); otherwise false
- "motion": for hero shots only: what visibly moves over 5 seconds, small and natural, never anyone new appearing"""


def scene_plan_prefix(title: str, cast: str, objects: str) -> str:
    """What every act's storyboard call shares (cached, #191): the rules, the cast with their looks, the objects."""
    return f"""{SHOT_RULES}

Episode: {title}
The cast (slug: name — usual look):
{cast}
OBJECTS that come back (draw each exactly like this, every time):
{objects or "(none listed)"}"""


def act_shots(scenes: list[dict]) -> str:
    """Storyboard for one act: several scenes in one reply (#191)."""
    from app.storystudio.plot_prompts import reuse_rule

    parts = []
    for sc in scenes:
        parts.append(f"""=== Scene {sc["index"]} ===
Place: {sc["place"]}
Characters you may show: {", ".join(sc["slugs"]) or "(none: unnamed people only)"}
{sc["outfits"]}A shot covers {sc["pace"]["lines"]} lines and lasts at most about {sc["pace"]["max_s"]} seconds.
Animated clips allowed in this scene: {sc["clips"]}
{reuse_rule(sc["new"]).strip() if sc["new"] else ""}
Lines (id [speaker, seconds] text):
{sc["lines"]}""")
    return (
        "Storyboard these scenes, following the rules above.\n\n"
        + "\n\n".join(parts)
        + """

Reply: {"scenes": [{"scene": <number>, "shots": [{"lines": [...], "characters": [...], "camera": "...", "picture": "...", "flashback": false, "today": false, "hero": false, "motion": "", "same_as": null}]}]}"""
    )


def illustrated_shots(
    title: str,
    place: str,
    cast: str,
    lines: str,
    max_heroes: int,
    pace: dict | None = None,
    new: int | None = None,
) -> str:
    """Shot list for an illustrated scene: one painted picture per beat, each showing exactly what its lines say."""
    from app.storystudio.plot_prompts import reuse_rule

    pace = pace or {"lines": "1-3", "max_s": 10}
    return f"""Episode: {title}
Place of this scene: {place}
Characters you may show (slug: name — look):
{cast}
The scene's voice lines in order (id [speaker, seconds] text):
{lines}

You are the storyboard artist of a Hindi animated drama told by a narrator. Break the scene into shots; each shot is
ONE painted picture on screen while its lines play. Every line belongs to exactly one shot, in order; a shot covers {pace["lines"]}
consecutive lines and lasts at most about {pace["max_s"]} seconds unless it is a single long line.
SHOW WHAT IS SAID — the most important rule: each picture shows exactly the moment its lines describe — the action, the
people, the objects and the place. "He told the whole queue" → the queue of customers is there, turning to look. "A
voice answered from inside" → we see the inside, who answers. A flashback shows the past (younger, poorer, the old
shop), a phone call shows the phone at the ear. Never a generic picture of people standing while the line describes
something else.
For each shot give:
- "lines": [ids]
- "characters": slugs of the named characters visible (only from the list; the speaker of a dialogue line is visible,
  facing whom they speak to). One person may have two slugs for two looks (e.g. vikram in his plain clothes and
  vikram_ceo in a suit): use the slug whose look matches what the story says he wears AT THIS MOMENT, not the slug
  that speaks the line ("in the same old shirt" → the plain-clothes slug, even after the reveal)
- write clothes in "picture" only as the list gives them for this scene; an object that comes back (a gift, a shawl, a
  letter) keeps one colour and pattern in every shot
- unnamed people who come back (the manager, the guard, the teller) keep one look all scene: describe them the same
  way every time (e.g. "the bald branch manager in a white shirt and dark tie")
- "camera": wide | medium | close — vary it: two shots in a row never have the same framing and pose
- "picture": the picture for an illustrator, in English, 2-3 sentences: who is where, doing what, their expressions,
  the objects, background people if the moment has them (customers, staff, a crowd — unnamed, not from the list).
  No writing anywhere in the picture: no signs, labels, names or numbers (a shop or bank front has a blank board).
- "flashback": true when the shot shows the past (years earlier) rather than the story's present; then "picture"
  says how each person looked then (e.g. "Vikram at 20: slim, boyish, thin first moustache, worn cotton shirt")
- "today": true when a period story's narrator steps out to show the present day (a modern room, a heater, a phone);
  such a shot shows unnamed modern people only ("characters": []) in its own modern place, never the story's set
- "hero": true for at most {max_heroes} shots of the whole scene where real movement matters most (an insult landing, a
  shock, a reveal, tears, a bow); otherwise false
- "motion": for hero shots only: what visibly moves over 5 seconds, small and natural (a head turns, tears fall, a hand
  trembles, people step back), never anyone new appearing
{reuse_rule(new) if new else ""}Reply: {{"shots": [{{"lines": [...], "characters": [...], "camera": "...", "picture": "...", "flashback": false, "today": false, "hero": false, "motion": ""}}]}}"""
