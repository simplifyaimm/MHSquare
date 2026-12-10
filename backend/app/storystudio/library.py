"""Starter cast and locations for a new story channel (editable in the Character / Location builders)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.storystudio import casting
from app.storystudio.models import StoryCharacter, StoryLocation

STARTER_CAST = [
    ("dadi", "Dadi", {"age": "elder", "gender": "female", "build": "average", "skin": "#c98f62",
                      "hair": {"style": "bun", "color": "#e8e4dc"}, "face": {"glasses": True, "bindi": True, "wrinkles": True},
                      "outfit": {"type": "saree", "color": "#f1e6cf", "color2": "#8c1c2b", "border": "#8c1c2b", "pattern": "border"},
                      "accessories": []},
     {"personality": "warm, wise, a little stubborn; tells stories from her village days", "relationships": {"dadaji": "husband", "papa": "son", "raju": "grandson", "pinki": "granddaughter"}}),
    ("dadaji", "Dadaji", {"age": "elder", "gender": "male", "build": "slim", "skin": "#c98f62",
                          "hair": {"style": "balding", "color": "#e8e4dc"}, "face": {"moustache": True, "wrinkles": True, "glasses": True},
                          "outfit": {"type": "kurta_pyjama", "color": "#f6f3ec", "color2": "#f6f3ec"}, "accessories": ["walking_stick", "shawl"]},
     {"personality": "quiet, gentle humour, values honesty above all", "relationships": {"dadi": "wife", "papa": "son"}}),
    ("papa", "Ramesh", {"age": "adult", "gender": "male", "build": "heavy", "skin": "#a9714a",
                        "hair": {"style": "short", "color": "#1f1613"}, "face": {"moustache": True},
                        "outfit": {"type": "kurta_pyjama", "color": "#1f8a8a", "color2": "#f6f3ec"}, "accessories": ["watch"]},
     {"personality": "hard-working shopkeeper, worries about money, softens quickly", "relationships": {"maa": "wife", "dadi": "mother"}}),
    ("maa", "Sunita", {"age": "adult", "gender": "female", "build": "average", "skin": "#e2b48a",
                       "hair": {"style": "braid", "color": "#1f1613"}, "face": {"bindi": True},
                       "outfit": {"type": "salwar_kurta", "color": "#c2307a", "color2": "#f2a72e", "border": "#f2d23a"}, "accessories": []},
     {"personality": "practical, sharp, the family's peacemaker", "relationships": {"papa": "husband", "dadi": "mother-in-law"}}),
    ("raju", "Raju", {"age": "child", "gender": "male", "build": "slim", "skin": "#c98f62",
                      "hair": {"style": "spiky", "color": "#1f1613"}, "face": {},
                      "outfit": {"type": "school_uniform", "color": "#f6f3ec", "color2": "#1f2f55"}, "accessories": ["bag"]},
     {"personality": "curious, mischievous, 9 years old", "relationships": {"pinki": "sister", "dadi": "grandmother"}}),
    ("pinki", "Pinki", {"age": "child", "gender": "female", "build": "slim", "skin": "#c98f62",
                        "hair": {"style": "ponytail", "color": "#1f1613"}, "face": {},
                        "outfit": {"type": "school_uniform", "color": "#f6f3ec", "color2": "#8c1c2b"}, "accessories": ["bag"]},
     {"personality": "bright, honest, 11 years old, protective of Raju", "relationships": {"raju": "brother"}}),
    # the hidden-identity series (decision #165): one hero in two looks, his wife and her family
    ("vikram", "Vikram", {"age": "adult", "gender": "male", "build": "average", "skin": "#b07a52",
                          "hair": {"style": "short", "color": "#1f1613"}, "face": {"moustache": True},
                          "outfit": {"type": "shirt_trousers", "color": "#9aa3a8", "color2": "#4a4440"}, "accessories": []},
     {"personality": "calm, dignified, speaks little; lives simply and hides who he really is (the episode decides what: owner of a big company, a decorated officer, a top surgeon...)",
      "relationships": {"kavya": "wife", "kamla": "mother-in-law", "bunty": "brother-in-law"}, "same_person_as": "vikram_ceo"}),
    ("vikram_ceo", "Vikram (asli roop)", {"age": "adult", "gender": "male", "build": "average", "skin": "#b07a52",
                                          "hair": {"style": "side_part", "color": "#1f1613"}, "face": {"moustache": True},
                                          "outfit": {"type": "suit", "color": "#1c2433", "color2": "#f6f3ec"}, "accessories": ["watch"]},
     {"personality": "the same Vikram after the reveal: his real identity and power, still calm",
      "same_person_as": "vikram", "use": "only from the reveal onwards"}),
    ("kavya", "Kavya", {"age": "adult", "gender": "female", "build": "slim", "skin": "#e2b48a",
                        "hair": {"style": "open_long", "color": "#2a1a12"}, "face": {"bindi": True},
                        "outfit": {"type": "saree", "color": "#7b2cbf", "color2": "#f2d23a", "border": "#f2d23a", "pattern": "border"}, "accessories": []},
     {"personality": "proud, status-conscious, sharp-tongued with Vikram; can change when she sees the truth", "relationships": {"vikram": "husband", "kamla": "mother", "bunty": "brother"}}),
    ("kamla", "Kamla Devi", {"age": "elder", "gender": "female", "build": "heavy", "skin": "#d9a679",
                             "hair": {"style": "bun", "color": "#6b6460"}, "face": {"bindi": True},
                             "outfit": {"type": "saree", "color": "#b5122e", "color2": "#e8b923", "border": "#e8b923", "pattern": "border"}, "accessories": ["shawl"]},
     {"personality": "rich, arrogant mother-in-law who calls Vikram 'nikamma'; judges people by money", "relationships": {"kavya": "daughter", "bunty": "son", "vikram": "son-in-law"}}),
    ("bunty", "Bunty", {"age": "adult", "gender": "male", "build": "slim", "skin": "#d9a679",
                        "hair": {"style": "curly", "color": "#1f1613"}, "face": {},
                        "outfit": {"type": "shirt_trousers", "color": "#e04f3a", "color2": "#22304a", "pattern": "stripes"}, "accessories": ["watch", "glasses"]},
     {"personality": "show-off brother-in-law, mocks Vikram in front of guests, always chasing a big deal", "relationships": {"kavya": "sister", "kamla": "mother", "vikram": "jija"}}),
    # helpers and leads for the other power-reveal sub-types (kindness rewarded, disguised protector, lost heir...)
    ("ananya", "Ananya", {"age": "adult", "gender": "female", "build": "slim", "skin": "#d9a679",
                          "hair": {"style": "braid", "color": "#1f1613"}, "face": {"bindi": True},
                          "outfit": {"type": "salwar_kurta", "color": "#f4a6a0", "color2": "#f6f3ec", "border": "#f6f3ec"}, "accessories": ["dupatta"]},
     {"personality": "kind, simple, self-respecting young woman; helps people others ignore"}),
    ("amma", "Amma", {"age": "elder", "gender": "female", "build": "slim", "skin": "#b07a52",
                      "hair": {"style": "bun", "color": "#d8d2c8"}, "face": {"wrinkles": True},
                      "outfit": {"type": "saree", "color": "#d98c1f", "color2": "#9b2c2c", "border": "#9b2c2c", "pattern": "border"}, "accessories": ["shawl"]},
     {"personality": "a quiet old woman people take for a beggar; often secretly rich or powerful (the episode decides)"}),
    ("aryan", "Aryan", {"age": "adult", "gender": "male", "build": "average", "skin": "#e2b48a",
                        "hair": {"style": "side_part", "color": "#2a1a12"}, "face": {},
                        "outfit": {"type": "suit", "color": "#5a1f2b", "color2": "#f6f3ec"}, "accessories": ["watch", "glasses"]},
     {"personality": "arrogant rich heir / rival who shows off money and looks down on the hero"}),
    ("assistant", "Neha (assistant)", {"age": "adult", "gender": "female", "build": "slim", "skin": "#c98f62",
                                        "hair": {"style": "bun", "color": "#1f1613"}, "face": {"glasses": True},
                                        "outfit": {"type": "office_wear", "color": "#1c2433", "color2": "#f6f3ec"}, "accessories": ["bag"]},
     {"personality": "the hero's efficient, respectful personal assistant; arrives with files, calls him 'Sir'"}),
    ("waiter", "Waiter", {"age": "adult", "gender": "male", "build": "slim", "skin": "#a9714a",
                          "hair": {"style": "short", "color": "#1f1613"}, "face": {"moustache": True},
                          "outfit": {"type": "shirt_trousers", "color": "#f6f3ec", "color2": "#1f1613"}, "accessories": []},
     {"personality": "hotel/restaurant waiter or house staff; serves, announces guests"}),
    # purana zamana (history_life format): a 1920s north Indian village family, used only in those episodes
    ("bhola_baba", "Bhola Baba", {"age": "elder", "gender": "male", "build": "slim", "skin": "#a9714a",
                                  "hair": {"style": "balding", "color": "#e8e4dc"}, "face": {"moustache": True, "wrinkles": True},
                                  "outfit": {"type": "kurta_pyjama", "color": "#efe6d2", "color2": "#efe6d2"}, "accessories": ["turban", "shawl", "walking_stick"]},
     {"look": "a lean village grandfather of about 70 in the 1920s, deep wrinkles, thick white moustache, a white cotton pagdi, a coarse off-white kurta and dhoti, a thick brown hand-woven woollen loi (blanket-shawl) wrapped over his shoulders, bare feet in old leather jootis, a bamboo lathi",
      "personality": "the family elder; knows every old trick to beat the cold; calm, teasing, wise", "use": "only in purana-zamana (history_life) episodes",
      "relationships": {"sukhiya_dadi": "wife", "ramdeen": "son"}}),
    ("sukhiya_dadi", "Sukhiya Dadi", {"age": "elder", "gender": "female", "build": "slim", "skin": "#a9714a",
                                      "hair": {"style": "bun", "color": "#d9d4cc"}, "face": {"wrinkles": True},
                                      "outfit": {"type": "saree", "color": "#e9e1cf", "color2": "#7a5c3a", "border": "#7a5c3a", "pattern": "border"}, "accessories": ["shawl"]},
     {"look": "a small village grandmother of about 65 in the 1920s, wrinkled kind face, grey hair under the edge of a faded off-white coarse cotton saree pulled over her head, a dark brown woollen shawl, silver kada on her wrist, bare feet",
      "personality": "practical, loving; stitches gudris from old clothes, keeps the chulha embers alive", "use": "only in purana-zamana (history_life) episodes",
      "relationships": {"bhola_baba": "husband", "ramdeen": "son", "parvati": "daughter-in-law"}}),
    ("ramdeen", "Ramdeen", {"age": "adult", "gender": "male", "build": "average", "skin": "#9a633f",
                            "hair": {"style": "short", "color": "#1f1613"}, "face": {"moustache": True},
                            "outfit": {"type": "kurta_pyjama", "color": "#d8ccb4", "color2": "#d8ccb4"}, "accessories": ["turban", "shawl"]},
     {"look": "a hard-working farmer of about 35 in the 1920s, sun-darkened skin, a black moustache, a faded saffron cotton pagdi, a coarse beige kurta and knee-length dhoti, a rough grey-brown kambal blanket over his shoulders, bare feet",
      "personality": "the father; quiet, strong, guards the cattle at night", "use": "only in purana-zamana (history_life) episodes",
      "relationships": {"parvati": "wife", "chhotu": "son", "munni": "daughter", "bhola_baba": "father"}}),
    ("parvati", "Parvati", {"age": "adult", "gender": "female", "build": "slim", "skin": "#a9714a",
                            "hair": {"style": "braid", "color": "#1f1613"}, "face": {"bindi": True},
                            "outfit": {"type": "saree", "color": "#2f4f7f", "color2": "#a3242b", "border": "#a3242b", "pattern": "border"}, "accessories": []},
     {"look": "a village mother of about 30 in the 1920s, a red bindi, a faded indigo coarse cotton saree with a red border pulled over her head as a ghoonghat, lac bangles, silver anklets, bare feet",
      "personality": "the mother; tireless, warm, cooks bajra roti with ghee and gur", "use": "only in purana-zamana (history_life) episodes",
      "relationships": {"ramdeen": "husband", "chhotu": "son", "munni": "daughter"}}),
    ("chhotu", "Chhotu", {"age": "child", "gender": "male", "build": "slim", "skin": "#9a633f",
                          "hair": {"style": "short", "color": "#1f1613"}, "face": {},
                          "outfit": {"type": "kurta_pyjama", "color": "#cbbf9f", "color2": "#cbbf9f"}, "accessories": ["shawl"]},
     {"look": "a thin 8-year-old village boy in the 1920s, big curious eyes, short black hair, a patched beige cotton kurta, a small brown woollen shawl tied around him, bare feet",
      "personality": "curious, asks why about everything", "use": "only in purana-zamana (history_life) episodes",
      "relationships": {"munni": "sister", "ramdeen": "father", "parvati": "mother"}}),
    ("munni", "Munni", {"age": "child", "gender": "female", "build": "slim", "skin": "#a9714a",
                        "hair": {"style": "braid", "color": "#1f1613"}, "face": {},
                        "outfit": {"type": "lehenga", "color": "#b5412e", "color2": "#d9a441"}, "accessories": ["shawl"]},
     {"look": "a little 6-year-old village girl in the 1920s, two thin oiled braids, a faded red cotton ghagra and a mustard choli, a small woollen shawl wrapped around her, bare feet",
      "personality": "sleepy, sweet, always cold", "use": "only in purana-zamana (history_life) episodes",
      "relationships": {"chhotu": "brother", "parvati": "mother"}}),
]  # fmt: skip


# chosen by ear-free measurement (pitch survey, 2026-12-06); anything not listed is auto-cast
STARTER_VOICES = {
    "vikram": {
        "provider": "sarvam",
        "model": "bulbul:v3",
        "speaker": "kabir",
        "settings": {"pace": 0.95},
    },  # 111 Hz, calm
    "vikram_ceo": {
        "provider": "sarvam",
        "model": "bulbul:v3",
        "speaker": "kabir",
        "settings": {"pace": 0.95},
    },
    "kavya": {"provider": "sarvam", "model": "bulbul:v3", "speaker": "kavya", "settings": {}},
    "kamla": {
        "provider": "sarvam",
        "model": "bulbul:v3",
        "speaker": "rupali",
        "settings": {"pace": 0.92, "pitch": -0.1},
    },
    "bunty": {
        "provider": "sarvam",
        "model": "bulbul:v3",
        "speaker": "rehan",
        "settings": {"pace": 1.05},
    },  # 146 Hz
    "ananya": {"provider": "sarvam", "model": "bulbul:v3", "speaker": "pooja", "settings": {}},
    "amma": {
        "provider": "sarvam",
        "model": "bulbul:v3",
        "speaker": "suhani",
        "settings": {"pace": 0.85, "pitch": -0.12},
    },
    "aryan": {"provider": "sarvam", "model": "bulbul:v3", "speaker": "varun", "settings": {}},
    "assistant": {"provider": "sarvam", "model": "bulbul:v3", "speaker": "shreya", "settings": {}},
    "waiter": {"provider": "sarvam", "model": "bulbul:v3", "speaker": "amit", "settings": {}},
}

STARTER_LOCATIONS = [
    ("living_room", "Ghar ka living room", "living_room"),
    ("village_courtyard", "Gaon ka aangan", "village_courtyard"),
    ("mansion_hall", "Haveli ka hall", "mansion_hall"),
    ("office", "Company ka office", "office"),
    ("city_street", "Shehar ki sadak", "city_street"),
    ("kitchen", "Rasoi", "kitchen"),
]


# Places power-reveal stories keep coming back to; painted (once per channel) the first time a story uses one. Each
# description names the furniture the set already has, so the director doesn't add a second copy as a prop.
STARTER_SETS = [
    ("bank_hall", "Bank ka hall", "office",
     "the customer hall of an Indian bank branch: a long wooden teller counter across the back with glass partitions "
     "and three counter windows, a row of steel waiting chairs at one side, a wall clock, a potted plant, a polished "
     "stone floor, plain blue wall panels, ceiling lights; no readable writing anywhere"),
    ("hospital_reception", "Hospital ka reception", "office",
     "the reception of a private hospital in an Indian city: a curved white reception desk, rows of blue waiting "
     "chairs, a water cooler, potted plants, glossy floor, soft clinical light; no readable writing anywhere"),
    ("shopping_mall", "Mall", "city_street",
     "the inside of a big shopping mall in an Indian city: shining tiled floor, glass shop fronts with colourful "
     "clothes on display, an escalator in the background, hanging lights; no readable writing anywhere"),
    ("restaurant", "Restaurant", "office",
     "a fancy family restaurant in an Indian city: tables with white cloths and chairs, warm hanging lamps, a wooden "
     "bar counter at the back, potted plants, big windows; no readable writing anywhere"),
    ("hotel_lobby", "Hotel ki lobby", "mansion_hall",
     "the lobby of a five-star hotel in India: marble floor, a long front desk at the back, a chandelier, sofas, "
     "tall flower vases, a revolving glass door; no readable writing anywhere"),
    # purana zamana: a 1920s north Indian village in winter
    ("village_lane_1920", "Gaon ki gali (1920)", "village_street",
     "a narrow lane of a north Indian village in the 1920s on a foggy winter night: mud-walled houses with thatched "
     "roofs, a bare neem tree, haystacks, a mud path, cow-dung cakes stacked on a wall, no electricity, no poles, "
     "no vehicles; no readable writing anywhere"),
    ("mud_hut_1920", "Kacha ghar andar (1920)", "living_room",
     "the inside of a 1920s north Indian village mud house at night: thick mud-plastered walls, a low ceiling of "
     "wooden beams and thatch, a cow-dung plastered floor, a clay chulha against one wall, a small oil diya glowing in "
     "a wall niche, a rope charpai, a tall clay grain bin, brass and clay pots on a shelf; no readable writing anywhere"),
    ("courtyard_alav_1920", "Angan aur alav (1920)", "village_courtyard",
     "the mud courtyard of a 1920s north Indian village home on a foggy winter night: an open fire (alav) of dry "
     "wood and cow-dung cakes in the middle, mud walls, a thatched verandah, a tulsi platform, a stack of firewood, "
     "a cattle trough; no readable writing anywhere"),
    ("cowshed_1920", "Pashuon ka ghera (1920)", "village_courtyard",
     "a 1920s north Indian village cattle shed (ghera) attached to a mud house on a winter night: two cows and a "
     "buffalo on a bed of dry straw, a thatched roof on wooden posts, mud troughs, sacks of fodder; no readable "
     "writing anywhere"),
]  # fmt: skip


def seed(db: Session, channel: str = "story") -> int:
    """Create the starter cast/locations that don't exist yet (voices auto-cast). Returns how many were added."""
    have = set(db.scalars(select(StoryCharacter.slug)))
    new = [
        {"slug": s, "traits": {"name": n, **t}, "voice": {}}
        for s, n, t, _ in STARTER_CAST
        if s not in have and s not in STARTER_VOICES
    ]
    # voices are cast per period: the 1920s family never shares a scene with the modern cast
    period = {slug for slug, _, _, bible in STARTER_CAST if "history_life" in str(bible.get("use", ""))}
    voices: dict = {}
    for group in ([c for c in new if c["slug"] not in period], [c for c in new if c["slug"] in period]):
        if group:
            voices |= casting.auto_cast(group)
    added = 0
    for slug, name, traits, bible in STARTER_CAST:
        if slug in have:
            continue
        db.add(StoryCharacter(channel=channel, slug=slug, name=name, traits={"name": name, **traits},
                              voice=STARTER_VOICES.get(slug) or voices.get(slug, {}), bible=bible))  # fmt: skip
        added += 1
    have_loc = set(db.scalars(select(StoryLocation.slug)))
    for slug, name, tpl in STARTER_LOCATIONS:
        if slug not in have_loc:
            db.add(StoryLocation(channel=channel, slug=slug, name=name, template=tpl, params={}))
            added += 1
    for slug, name, tpl, prompt in STARTER_SETS:
        if slug not in have_loc:
            db.add(
                StoryLocation(channel=channel, slug=slug, name=name, template=tpl, params={"prompt": prompt})
            )
            added += 1
    db.commit()
    return added
