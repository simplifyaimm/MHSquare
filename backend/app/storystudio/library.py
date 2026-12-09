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
]  # fmt: skip


def seed(db: Session, channel: str = "story") -> int:
    """Create the starter cast/locations that don't exist yet (voices auto-cast). Returns how many were added."""
    have = set(db.scalars(select(StoryCharacter.slug)))
    new = [
        {"slug": s, "traits": {"name": n, **t}, "voice": {}}
        for s, n, t, _ in STARTER_CAST
        if s not in have and s not in STARTER_VOICES
    ]
    voices = casting.auto_cast(new) if new else {}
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
