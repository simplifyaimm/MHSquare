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
]  # fmt: skip

STARTER_LOCATIONS = [
    ("living_room", "Ghar ka living room", "living_room"),
    ("village_courtyard", "Gaon ka aangan", "village_courtyard"),
    ("mansion_hall", "Haveli ka hall", "mansion_hall"),
]


def seed(db: Session, channel: str = "story") -> int:
    """Create the starter cast/locations that don't exist yet (voices auto-cast). Returns how many were added."""
    have = set(db.scalars(select(StoryCharacter.slug)))
    new = [
        {"slug": s, "traits": {"name": n, **t}, "voice": {}} for s, n, t, _ in STARTER_CAST if s not in have
    ]
    voices = casting.auto_cast(new) if new else {}
    added = 0
    for slug, name, traits, bible in STARTER_CAST:
        if slug in have:
            continue
        db.add(StoryCharacter(channel=channel, slug=slug, name=name, traits={"name": name, **traits},
                              voice=voices.get(slug, {}), bible=bible))  # fmt: skip
        added += 1
    have_loc = set(db.scalars(select(StoryLocation.slug)))
    for slug, name, tpl in STARTER_LOCATIONS:
        if slug not in have_loc:
            db.add(StoryLocation(channel=channel, slug=slug, name=name, template=tpl, params={}))
            added += 1
    db.commit()
    return added
