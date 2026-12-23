"""Prompts for the plot-driven story formats: `dialogue_drama`, `first_person_mystery` (decision #185) and
`devotional_katha` (decision #189)."""

from __future__ import annotations

from app.storystudio.prompts import RULES

ARCHETYPES = {
    "hidden_identity": "hidden identity",
    "sacrifice_discovered": "a sacrifice discovered late",
    "accusation_cleared": "a wrong accusation cleared",
    "property_dispute": "an inheritance or property dispute",
    "costly_promise": "a promise kept at a cost",
    "two_loyalties": "a choice between two loyalties",
    "kindness_repaid": "a stranger's kindness repaid",
    "second_chance": "a second chance refused, then earned",
}
KATHA_ARCHETYPES = {  # the devotional katha's own shapes (decision #189)
    "small_offering": "a poor devotee's small offering outweighs a rich one",
    "vow_kept": "a vow kept at a heavy cost",
    "pride_humbled": "a proud devotee humbled, a humble one raised",
    "faith_tested": "faith tested by loss, then answered",
    "service_seen": "quiet service to others seen by the divine",
}


def archetypes(fmt: str) -> dict[str, str]:
    return KATHA_ARCHETYPES if fmt == "devotional_katha" else ARCHETYPES


SPOKEN = """All text is natural SPOKEN Hindi in Devanagari: everyday words, short sentences, the way people really talk at
home, in an office, in a village (English loanwords people use are fine). Never bookish or shuddh Hindi, no slogans, no
speeches. Each person talks differently: their own words, rhythm and habits."""

BRIEF = {
    "dialogue_drama": f"""FORMAT — a DIALOGUE DRAMA for an animated Hindi YouTube channel. Its promise: a wrong done to an ordinary
person, a scheme behind it, and proof that comes out in front of everyone.
- The story is told by people TALKING. Narration is at most 10% of the words: one short line for a jump in time or
  place, never to describe a room, a mood or a feeling.
- The very first line is shouted or said at the height of the injustice. No scene-setting before it.
- Dramatic irony: within the first 90 seconds the VIEWER learns the secret the characters don't know (we overhear the
  wrongdoer, or see the proof). From then on we wait for it to come out.
- The wrongdoer has a SCHEME with a goal (fraud, theft, a forged paper, a false accusation, a planned eviction), not
  just bad manners, and a DEADLINE by which it succeeds unless stopped.
- The wronged person or their ally ACTS: at least three steps to get proof, one of which fails or is nearly discovered.
- Two to four supporting people, each with their own problem, settled at the end.
- Something new every 60–90 seconds: a fact, a decision or a setback, each discovery worse than the one before.
- Never the same insult twice. Inner thoughts are spoken as a muttered aside by the person themselves.
- The ending gives every wrongdoer a consequence and every helper a reward, costs the winner something, and closes on
  one quiet scene.
{SPOKEN}""",
    "first_person_mystery": f"""FORMAT — a FIRST-PERSON VILLAGE MYSTERY for an animated Hindi YouTube channel: a grown man remembers one
winter, monsoon or festival of his childhood, with its year and place.
- The narrator is that man ("मैं", "हम"). His child self is a character on screen with his own slug and short lines.
- The very first sentence is a contradiction the viewer can picture and COUNT ("तीन बच्चे थे, पर रजाई में पैर चार जोड़ी").
  No scene-setting before it.
- ONE object (a trunk, a quilt, a well rope, a lantern) carries the whole story: it is in nearly every scene.
- A test repeats with a change each time: every night or day the boy tries something new, and each try reveals more.
- An elder gives a warning; the children break it, and that costs something.
- In the middle (40–60%) the fear turns into grief, guilt or kindness: the mystery is a neglected person, a lost relative
  or an old debt. Never a real ghost, no possession, no gore, no child hurt on screen.
- The ending repairs the wrong with one small, exact gesture tied to the object, and answers the opening count.
- The last scenes turn the fear into grief, guilt or kindness: the story never ends on fright. Fear lives in faces,
  sounds, shadows and lamplight only: no blood, no corpse, no possession, no demon, no child struck or in danger.
- Something new at least every 90 seconds. Narration carries it, with short lines spoken by the people in it.
{SPOKEN}""",
    "devotional_katha": f"""FORMAT — a DEVOTIONAL KATHA for an animated Hindi YouTube channel, told by a warm kathavachak: a devotee is
tested, keeps faith at a real cost, and the payoff answers the opening.
- The very first sentence is a contradiction the viewer can picture ("दो पैसे ने वो किया जो सोना नहीं कर सका"). No
  scene-setting before it. The last scene answers it in the same words.
- It comes from a NAMED source: a Purana (with the book), the Durga Saptashati, another scripture, or a known folk
  tradition. A folk tradition is told as one ("कहते हैं…", "मान्यता है…"); never invent scripture.
- A real historical saint (Kabir, Meera, Tulsidas, Tukaram…) appears only in a folk tradition about them, told as a
  legend near the start; never present a miracle by a real saint as fact.
- Never compare faiths, sects, castes or gods, never mock a belief, no one's path is "truer" than another's.
- The test escalates two or three times; each time keeping faith costs more (money, pride, comfort, a loved thing).
- One turn where faith is kept when giving up would be easy; the divine answer is gentle and exact, never a show of
  power for its own sake, and arrives through people and small things as much as through wonders.
- Reverent but alive: real people with their own speech, humour and doubts; short lines; no sermons. The moral is
  shown, never preached; at most one line of it at the very end.
- Something new at least every 90 seconds. Narration carries it, with short lines spoken by the people in it.
{SPOKEN}""",
}  # fmt: skip

PLOT_JSON = {
    "dialogue_drama": """"plot": {"audience_knowledge": "dramatic_irony", "secret": "what the viewer learns in the first 90 s",
 "scheme": "who does what wrong, and to gain what", "deadline": "the exact time it succeeds unless stopped",
 "plan": [{"step": "...", "outcome": "works|fails|nearly_discovered"}], "ladder": ["each discovery, worse than the last"],
 "object": "the proof the story keeps returning to", "cost": "what the winner gives up",
 "payoffs": [{"who": "slug", "kind": "consequence|reward", "what": "..."}]}""",
    "first_person_mystery": """"plot": {"contradiction": "the countable first sentence, in Hindi", "year_place": "...",
 "object": "the one object", "object_words": ["Hindi words the script uses for it, 1-4"], "warning": "the elder's warning",
 "attempts": ["each test and what it reveals"], "turn": "what it is really about", "truth": "who / why",
 "repair": "the small gesture that mends it", "ending_feeling": "grief|guilt|kindness (what the fear becomes)",
 "payoffs": [{"who": "slug", "kind": "consequence|reward", "what": "..."}]}""",
    "devotional_katha": """"plot": {"contradiction": "the first sentence, in Hindi",
 "opening_words": ["the Hindi words of the contradiction the ending repeats, 1-3 (e.g. दो पैसे)"],
 "devotee": "slug", "deity": "...", "source": {"name": "e.g. Skanda Purana / Durga Saptashati / Braj folk tradition",
 "type": "scripture|folk_tradition", "reference": "the book, chapter or region"},
 "historical_figure": "a real saint in the story, or empty", "tests": ["each test, costlier than the last"],
 "cost": "what keeping faith costs", "faith_kept": "the moment faith is kept", "payoff": "the gentle, exact answer",
 "payoffs": [{"who": "slug", "kind": "consequence|reward", "what": "..."}]}""",
}  # fmt: skip

KINDS = {
    "dialogue_drama": ("fact", "decision", "setback", "payoff"),
    "first_person_mystery": ("fact", "attempt", "setback", "turn", "payoff"),
    "devotional_katha": ("fact", "test", "setback", "faith", "payoff"),
}
BEAT_KINDS = {"first_person_mystery": '"turn", "attempt" or ', "devotional_katha": '"test", "faith" or '}
BEAT_RULE = {
    "first_person_mystery": 'Exactly one beat is the "turn"; it starts between 42% and 58% of the running time.',
    "devotional_katha": 'Beat 0 opens on the contradiction; exactly one beat is "faith" (faith kept at its highest '
    'cost), after 50% of the running time; the last beat is the "payoff".',
}
DEFAULT_BEAT_RULE = (
    "Beat 0 opens on the injustice; beat 1 tells the viewer the secret (it must be told by second 80)."
)
NARRATOR = {
    "first_person_mystery": "The narrator is the grown man remembering: first person, warm, quiet.",
    "devotional_katha": "The narrator is the kathavachak: warm, reverent, unhurried, third person, like a grandparent "
    "telling it at night.",
}
DEFAULT_NARRATOR = "The narrator speaks rarely: only a jump in time or place, one short sentence."
JUDGE_OWN = {
    "first_person_mystery": "contradiction (first sentence is a countable contradiction), tests (each attempt reveals "
    "more), turn, repair, ending (the last scenes turn the fear into grief, guilt or kindness)",
    "devotional_katha": "contradiction (the first sentence), tests (each costs more), faith (kept at a real cost), "
    "payoff (gentle, exact, answers the opening), respect (reverent; no faith, sect or god "
    "compared or mocked; a folk tradition told as legend)",
}
DEFAULT_JUDGE_OWN = (
    "opening (starts at the height of the conflict), scheme (scheme, deadline and plan drive the "
    "scenes), proof (comes out in public, piece by piece), voices (each person talks differently)"
)
JUDGE_EXTRA = {
    "first_person_mystery": ', "ending_feeling": "grief|guilt|kindness|horror (what the last scenes leave the viewer '
    'with)"',
}
ROLES = ("victim", "wrongdoer", "helper", "other")


def premises(fmt: str, n: int, target_s: int, brief: str, past: str) -> str:
    return f"""{BRIEF[fmt]}
{RULES}

Propose {n} DIFFERENT stories for an episode of about {target_s // 60} minutes.
{f"The creator's direction: {brief}" if brief else ""}
Already told on this channel (do not repeat their situation, scheme or ending):
{past or "(none)"}

FORMAT: {{"premises": [{{"title": "Hindi title: the situation and the action, stopping before the result", "title_en": "...",
"genre": "...", "hook": "the first line, in Hindi", "logline": "3-4 sentences (English): the wrong, the scheme, the turn, the ending",
"premise_type": "short label", "core_conflict": "short label", "twist_type": "short label", "ending_type": "short label",
"setting": "short label", "moral": "one line (English)"}}]}}"""


def outline(fmt: str, premise: dict, target_s: int, beats: tuple[int, int], sets: str, ledger: str, max_sets: int) -> str:  # fmt: skip
    return f"""{BRIEF[fmt]}
{RULES}

The story: {premise}

Plan a {target_s}-second episode.
Already told on this channel — new names, and a different setting, scheme and way the truth comes out:
{ledger}

- "cast": 5-7 NEW people with ordinary Indian names from the right region and age. "slug": the first name in small Latin
  letters only. "look": one fixed description for an illustrator, in English: age, build, skin, hair, face (a man is
  "clean-shaven" or has "a moustache and no beard"), then ", wearing ..." with exact garments and colours. Give people who
  share scenes clearly different colours, builds and hair. Two people never have similar names.
- "sets": at most {max_sets} places in the whole story, reused often. Take existing ones where they fit: {sets}.
  Describe each new one ("desc", English): the empty place with its furniture, no people, no readable writing.
- "beats": {beats[0]}-{beats[1]} beats of 45-90 seconds, each a new thing the viewer learns ("fact"), someone's
  "decision", a "setback" or a {BEAT_KINDS.get(fmt, "")}"payoff". The last beats deliver every payoff.
  {BEAT_RULE.get(fmt, DEFAULT_BEAT_RULE)}
- Be brief: a "summary" is 1-2 sentences (at most 40 words), a "look" at most 45 words, every other text at most 25 words.
  Settle on one good plot and write it down; do not weigh many alternatives.

FORMAT: {{"title": "Hindi title: the situation and the action, stopping before the result", "title_en": "...",
"archetype": "{"|".join(archetypes(fmt))}",
{PLOT_JSON[fmt]},
"cast": [{{"slug": "...", "name": "Latin", "name_hi": "Devanagari", "role": "{"|".join(ROLES)}", "gender": "male|female",
 "age": "child|teen|adult|elder", "look": "...", "personality": "...", "speech": "how they talk", "problem": "their own problem",
 "settled": "how the ending settles it"}}],
"sets": [{{"slug": "small_latin", "name": "...", "desc": "... (new ones only)"}}],
"beats": [{{"name": "...", "kind": "{"|".join(KINDS[fmt])}", "summary": "exactly what happens and what is new (English)",
 "seconds": 60, "location": "set slug", "characters": ["slug"]}}],
"fingerprint": {{"premise_type": "", "core_conflict": "", "setting": "2-4 words", "scheme": "2-5 words",
 "resolution": "how the truth comes out, 2-5 words", "ending_type": "", "twist_type": "", "opening_style": "", "moral": ""}}}}"""


def _lines(emotions: str, actions: str, fmt: str) -> str:
    first = NARRATOR.get(fmt, DEFAULT_NARRATOR)
    return f"""Each line: {{"speaker": "slug or narrator", "text": "what is SAID, Devanagari, at most ~22 words", "emotion": "...",
"action": "...", "beat": n}}
- {first} A narrator line adds "focus": the slug the picture shows.
- "beat": the outline beat's number, ONLY on the one line where that beat's new thing lands. Every beat is marked once.
- "secret": true ONLY on the line where the viewer learns the secret.
- The lines alone must make sense to someone who only listens: people call each other by name and name the things they
  hold or hide. When someone comes in: "enters": ["slug"] on that line; when they leave: "exits": ["slug"].
- emotion = one of {emotions}; action = one of {actions}."""


def screenplay(
    fmt: str, outline_: dict, cast: str, part: dict, emotions: str, actions: str, avoid: str
) -> str:
    return f"""{BRIEF[fmt]}
{RULES}

The plan: {outline_}
People (use only these slugs):
{cast}

{f"The script so far — continue it. Never repeat a line, an insult or a piece of information from it:{chr(10)}{part['so_far']}" if part["so_far"] else "This is the opening."}

Write {f"part {part['n']} of {part['of']}: " if part["of"] > 1 else ""}ONLY these beats, each fully played out: {part["beats"]}
About {part["words"]} spoken words. {"End the story: every payoff, then the quiet closing scene." if part["n"] == part["of"] else "Do not end the story; stop on an open question or a danger."}
A scene is one place and time with 1-5 people on screen (never the narrator).
{_lines(emotions, actions, fmt)}
Worn-out phrases, each at most once in the whole story: {avoid}.

FORMAT: {{"scenes": [{{"location": "set slug", "time": "morning|noon|evening|night", "cast": ["slug"], "lines": [...]}}]}}"""


def judge(fmt: str, outline_: dict, script: str, past: str) -> str:
    own = JUDGE_OWN.get(fmt, DEFAULT_JUDGE_OWN)
    return f"""You are a strict script editor for a Hindi animated YouTube channel. Be honest: most first drafts are a 6.
{BRIEF[fmt]}
{RULES}

The plan: {outline_}
Earlier stories: {past or "(none)"}
The script (scene, line key, speaker, text):
{script}

Score 1-10: {own}, escalation (each discovery worse than the last), payoffs (every item of the payoff list is really
shown), dialogue (natural spoken Hindi, short, no speeches), emotion, pacing (no padding), logic (no holes, nobody knows
what they can't know), originality (unlike the earlier stories), content_rules.
FORMAT: {{"scores": {{"name": 0}}, "undelivered_payoffs": ["..."],
"weak_scenes": [{{"index": 0, "why": "the exact problem and how to fix it"}}] (0-based, worst first, at most 4), "notes": "..."{JUDGE_EXTRA.get(fmt, "")}}}"""


def rewrite(fmt: str, outline_: dict, script: str, index: int, note: str, cast: str, emotions: str, actions: str, marks: str) -> str:  # fmt: skip
    return f"""{BRIEF[fmt]}
{RULES}

The plan: {outline_}
People: {cast}
The whole script:
{script}

Rewrite ONLY scene {index} (0-based). Same place, time and story function; it must join the scenes around it.
Fix: {note}
Keep these marks on the lines where they land: {marks or "none"}.
{_lines(emotions, actions, fmt)}
FORMAT: {{"location": "set slug", "time": "...", "cast": ["slug"], "lines": [...]}}"""


def reuse_rule(new: int) -> str:
    """Added to the storyboard prompt: a talk cuts between a few paintings instead of a new one per line."""
    return f"""
CUTTING BACK — this scene is mostly people talking. Paint at most {new} NEW pictures for it and cut between them, as a film
cuts between two people in a talk. A shot may reuse an earlier picture of THIS scene: give "same_as": the 0-based number of
that shot (itself a new picture) and leave out "picture". Reuse only when the same person speaks or listens, in the same
place, with the same feeling and nothing new in anyone's hands; never twice in a row. Spend the new pictures on what
changes: an entrance, an object shown, a shock, a turn. Prefer medium and close pictures of the speaker with the
listener's reaction, so cutting back feels natural. A new shot every 3-8 seconds.
"""
