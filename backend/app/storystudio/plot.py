"""The plot-driven story formats (decision #185): premise, outline (plot, new cast, places, beat sheet) and
screenplay (written with the whole script so far in view, then checked, judged and repaired once).

Older formats keep their own runners in pipeline.py. Every story brings its own people: the ledger of recent
stories bans their names, settings, schemes and endings for a while."""

from __future__ import annotations

import json
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.storystudio import casting, lint, strategy
from app.storystudio import plot_prompts as PP
from app.storystudio.models import Story, StoryCharacter, StoryLocation

FORMATS = ("dialogue_drama", "first_person_mystery", "devotional_katha")
WORDS_S = 2.3  # spoken words per second of finished video, pauses included
SLUG = re.compile(r"^[a-z]{2,20}$")
SET = re.compile(r"^[a-z][a-z0-9_]{2,30}$")
MAX_CAST = 5
MAX_REWRITES = 4
# older stories' sub_type → archetype, so the rotation counts them too
OLD_ARCHETYPE = {
    "hidden_identity": "hidden_identity", "disguised_protector": "hidden_identity", "lost_heir": "hidden_identity",
    "kindness_rewarded": "kindness_repaid", "kindness_returned": "kindness_repaid",
    "thrown_out_then_rises": "hidden_identity", "second_chance": "second_chance",
    "injustice_witnessed": "sacrifice_discovered", "family_betrayal": "property_dispute",
    "falsely_accused": "accusation_cleared",
}  # fmt: skip
GENERIC = {"amma", "maa", "dadi", "dadaji", "papa", "waiter", "narrator", "assistant"}  # roles, not names
MISHEARD = {"dev", "rohan", "advait_hi_character"}  # male voices the pitch survey files under "female"
CHILD = {"male": [("bulbul:v3", "rohan"), ("bulbul:v4-flash", "advait_hi_character")],
         "female": [("bulbul:v4-flash", "chhavi_hi_kids"), ("bulbul:v4-flash", "ritu_hi_kids")]}  # fmt: skip


def own(st: Story) -> str:
    return f"story:{getattr(st, 'id', None)}"


def owner(x) -> str | None:
    """The story a character / set was made for, or None for the shared library."""
    data = getattr(x, "bible", None) or getattr(x, "params", None) or {}
    use = str(data.get("use", ""))
    return use if use.startswith("story:") else None


# ------------------------------------------------------------------ ledger


def ledger(db: Session, st: Story) -> list[dict]:
    """What the channel has told, newest first: every finished story and every approved script."""
    from app.storystudio import pipeline as P

    names = {c.slug: c.name.split()[0].lower() for c in P.cast_of(db, st.channel)}
    out = []
    for r in db.scalars(select(Story).where(Story.channel == st.channel, Story.id != st.id)
                        .order_by(Story.created_at.desc()).limit(60)):  # fmt: skip
        if not (r.finished or P.status(r, "screenplay") == "approved"):
            continue
        fp = r.fingerprint or {}
        used = {ln["speaker"] for sc in (r.screenplay or {}).get("scenes", []) for ln in sc.get("lines", [])}
        people = fp.get("names") or sorted(names[u] for u in used if u in names and u not in GENERIC)
        out.append({"title": r.title, "names": people, "logline": (r.premise or {}).get("logline", ""),
                    "archetype": fp.get("archetype") or OLD_ARCHETYPE.get(fp.get("sub_type", ""), ""),
                    **{k: fp.get(k) or "" for k in ("setting", "scheme", "ending_type")},
                    "resolution": fp.get("resolution") or fp.get("reveal_device") or fp.get("turning_point") or ""})  # fmt: skip
    return out


STOP = {"the", "a", "an", "of", "in", "at", "by", "to", "and", "his", "her", "is", "with", "on", "s", "from"}


def alike(a: str, b: str) -> bool:
    """Two short labels say the same thing (more than half of the shorter one's words)."""
    wa, wb = ({w for w in re.findall(r"[a-z0-9]+", str(x).lower()) if w not in STOP} for x in (a, b))
    return bool(wa and wb) and len(wa & wb) / min(len(wa), len(wb)) > 0.5


def ledger_errors(d: dict, past: list[dict], cfg: dict) -> list[str]:
    errs = []
    banned = {n for p in past[: cfg["story.ledger.names"]] for n in p["names"]}
    for c in d.get("cast") or []:
        n = str(c.get("name", "")).split()[0].lower() if str(c.get("name", "")).strip() else ""
        if n in banned:
            errs.append(f"the name {c['name']} was used recently: choose another")
    fp = d.get("fingerprint") or {}
    for k in ("setting", "scheme", "resolution"):
        for p in past[: cfg["story.ledger.setting"]]:
            if alike(fp.get(k, ""), p.get(k, "")):
                errs.append(f"{k} “{fp.get(k)}” is too close to “{p[k]}” ({p['title'][:40]}): change it")
    a = d.get("archetype")
    recent = past[: cfg["story.ledger.archetype_window"] - 1]
    if a and sum(1 for p in recent if p["archetype"] == a) >= cfg["story.ledger.archetype_max"]:
        errs.append(f"archetype {a} was used too often lately: choose another")
    return errs


def _ledger_text(past: list[dict]) -> str:
    rows = [f"- {p['title']}: setting {p['setting']}; scheme {p['scheme'] or '-'}; truth came out by {p['resolution']}"
            for p in past[:10]]  # fmt: skip
    names = sorted({n for p in past[:15] for n in p["names"]})
    return ("\n".join(rows) or "(nothing yet)") + (
        f"\nNames already used: {', '.join(names)}" if names else ""
    )


# ------------------------------------------------------------------ premise


def run_premise(db: Session, st: Story) -> None:
    from app.storystudio import pipeline as P

    fmt = P.fmt_of(st)
    d = P._llm(db, st, "premise", PP.premises(fmt, 6, st.target_s, st.brief, _ledger_text(ledger(db, st))),
               validate=lambda d: [] if d.get("premises") else ["no premises"])  # fmt: skip
    cfg = lint.settings(st.channel)  # never a near-copy of a competitor's video (decision #189)
    st.premises = [{**p, "originality": strategy.originality(p, cfg)} for p in d["premises"][:10]]


# ------------------------------------------------------------------ outline


def beat_range(target_s: int) -> tuple[int, int]:
    return max(3, round(target_s / 80)), max(4, round(target_s / 55))


def outline_errors(d: dict, fmt: str, target_s: int, library: set[str], taken: set[str], cfg: dict) -> list[str]:  # fmt: skip
    plot, cast, beats = d.get("plot") or {}, d.get("cast") or [], d.get("beats") or []
    errs = []
    if d.get("archetype") not in PP.archetypes(fmt):
        errs.append(f"archetype must be one of {', '.join(PP.archetypes(fmt))}")
    errs += [f"plot.{k} is missing" for k in NEED[fmt] if not plot.get(k)]
    slugs = [c.get("slug") for c in cast]
    if not 3 <= len(cast) <= 8 or len(set(slugs)) != len(slugs):
        errs.append("cast: 3-8 people with different slugs")
    for c in cast:
        if not SLUG.match(str(c.get("slug", ""))) or c["slug"] == casting.NARRATOR_SLUG:
            errs.append(f"cast slug {c.get('slug')!r}: small Latin letters only")
        elif c["slug"] in taken:
            errs.append(f"cast slug {c['slug']!r} is taken: use a different name")
        if not str(c.get("name", "")).strip():
            errs.append(f"{c.get('slug')}: needs a name")
        if c.get("gender") not in ("male", "female") or c.get("age") not in ("child", "teen", "adult", "elder"):  # fmt: skip
            errs.append(f"{c.get('slug')}: gender male|female, age child|teen|adult|elder")
        if "wearing" not in str(c.get("look", "")):
            errs.append(f"{c.get('slug')}: look needs ', wearing ...'")
    if fmt == "dialogue_drama":
        plan = plot.get("plan") or []
        if len(plan) < 3 or all(p.get("outcome") == "works" for p in plan):
            errs.append("plan: at least 3 steps, one of them fails or is nearly_discovered")
        paid = {p.get("who") for p in plot.get("payoffs") or []}
        errs += [f"payoffs: nothing for {c['slug']} ({c['role']})" for c in cast
                 if c.get("role") in ("wrongdoer", "helper") and c.get("slug") not in paid]  # fmt: skip
        if sum(1 for c in cast if c.get("problem")) < 2:
            errs.append("at least two supporting people need their own problem")
    new = {s.get("slug") for s in d.get("sets") or [] if s.get("desc")}
    errs += [f"set slug {s!r}: small Latin letters, digits and _" for s in new if not SET.match(str(s))]
    known = library | new
    used = {b.get("location") for b in beats}
    errs += [f"beat location {x!r} is not a known set" for x in sorted(map(str, used - known))]
    if len(used) > cfg["story.max_locations"]:
        errs.append(f"{len(used)} places: use at most {cfg['story.max_locations']}")
    lo, _ = beat_range(target_s)
    if len(beats) < lo:
        errs.append(f"only {len(beats)} beats: at least {lo}")
    for i, b in enumerate(beats):
        if b.get("kind") not in PP.KINDS[fmt]:
            errs.append(f"beat {i}: kind must be one of {', '.join(PP.KINDS[fmt])}")
        errs += [f"beat {i}: unknown person {c!r}" for c in b.get("characters") or [] if c not in slugs]
    if fmt == "first_person_mystery" and beats:
        turns = [i for i, b in enumerate(beats) if b.get("kind") == "turn"]
        if len(turns) != 1:
            errs.append("exactly one beat is the turn")
        else:
            total = sum(int(b.get("seconds") or 0) for b in beats) or 1
            at = sum(int(b.get("seconds") or 0) for b in beats[: turns[0]]) / total
            if not 0.38 <= at <= 0.6:
                errs.append(f"the turn starts at {at:.0%} of the running time: move it to 42-58%")
    if fmt == "first_person_mystery" and plot.get("ending_feeling") not in ("grief", "guilt", "kindness"):
        errs.append("plot.ending_feeling: grief, guilt or kindness (the story never ends on fright)")
    if fmt == "devotional_katha":
        errs += katha_errors(d, cfg)
    return errs


NEED = {
    "dialogue_drama": ("secret", "scheme", "deadline", "plan", "ladder", "object", "payoffs"),
    "first_person_mystery": ("contradiction", "object", "object_words", "warning", "attempts", "turn", "truth", "repair"),
    "devotional_katha": ("contradiction", "opening_words", "devotee", "deity", "source", "tests", "cost", "faith_kept",
                         "payoff"),
}  # fmt: skip


def saints_in(text: str, cfg: dict) -> list[str]:
    t = f" {lint.norm(text)} "
    return [s for s in cfg["story.katha.saints"] if f" {lint.norm(s)} " in t]


def katha_errors(d: dict, cfg: dict) -> list[str]:
    """A named source (scripture, or a folk tradition marked as one); real saints only as folk tradition."""
    plot, beats, errs = d.get("plot") or {}, d.get("beats") or [], []
    src = plot.get("source") if isinstance(plot.get("source"), dict) else {}
    if not str(src.get("name", "")).strip():
        errs.append("plot.source.name: name the Purana, scripture or folk tradition the story comes from")
    if src.get("type") not in ("scripture", "folk_tradition"):
        errs.append(
            'plot.source.type: "scripture" or "folk_tradition" (anything not in a scripture is folk_tradition)'
        )
    told = {
        k: v for k, v in plot.items() if k not in ("devotee", "payoffs")
    }  # slugs are first names, not saints
    who = " ".join(
        [
            str(plot.get("historical_figure") or ""),
            json.dumps(told, ensure_ascii=False),
            str(d.get("title", "")),
            str(d.get("title_en", "")),
        ]
    )  # cast names may be ordinary first names
    saints = saints_in(who, cfg)
    if (saints or plot.get("historical_figure")) and src.get("type") != "folk_tradition":
        errs.append(f"a real saint ({', '.join(saints) or plot.get('historical_figure')}) appears: tell it as a folk "
                    'tradition (source.type "folk_tradition"), never as fact')  # fmt: skip
    if saints and not plot.get("historical_figure"):
        errs.append(f"plot.historical_figure: name the real saint ({saints[0]})")
    if plot.get("devotee") and plot["devotee"] not in {c.get("slug") for c in d.get("cast") or []}:
        errs.append("plot.devotee must be a cast slug")
    faith = [i for i, b in enumerate(beats) if b.get("kind") == "faith"]
    if len(faith) != 1:
        errs.append('exactly one beat is "faith"')
    elif beats:
        total = sum(int(b.get("seconds") or 0) for b in beats) or 1
        if sum(int(b.get("seconds") or 0) for b in beats[: faith[0]]) / total < 0.5:
            errs.append('the "faith" beat comes after half the running time')
    if beats and beats[-1].get("kind") != "payoff":
        errs.append('the last beat is the "payoff"')
    return errs


def scaled(beats: list[dict], target_s: int) -> list[dict]:
    """The beats with their seconds scaled to add up to the target length."""
    total = sum(int(b.get("seconds") or 60) for b in beats) or 1
    return [{**b, "seconds": max(20, round(int(b.get("seconds") or 60) * target_s / total))} for b in beats]


def traits(c: dict) -> dict:
    """Plain engine traits (the pictures follow the written `look`; the schema only needs a valid person)."""
    male, age = c["gender"] == "male", c["age"]
    hair = {"style": "short" if male else "bun" if age == "elder" else "braid",
            "color": "#e8e4dc" if age == "elder" else "#1f1613"}  # fmt: skip
    outfit = {"type": "kurta_pyjama" if male else "salwar_kurta" if age in ("child", "teen") else "saree",
              "color": "#f1e6cf", "color2": "#8c1c2b"}  # fmt: skip
    return {"name": c["name"][:40], "age": age, "gender": c["gender"], "build": "average", "skin": "#c98f62",
            "hair": hair, "face": {"wrinkles": age == "elder"}, "outfit": outfit, "accessories": []}  # fmt: skip


def voices_for(cast: list[dict], survey: dict, narrator: str) -> dict[str, dict]:
    """A different voice for everyone: lower ones for elders, higher ones for the young, never the narrator's."""
    used, out = {narrator}, {}  # "simran" and "simran_hi_latenight" are one person: compared by first name
    want = {"elder": 0.1, "adult": 0.45, "teen": 0.85}
    for c in cast:
        if c["age"] == "child":
            opts = CHILD[c["gender"]]
            model, spk = next(((m, s) for m, s in opts if s not in used), opts[0])
            out[c["slug"]] = {"provider": "sarvam", "model": model, "speaker": spk, "settings": {"pace": 1.0}}
            used.add(spk)
            continue
        v = casting.default_voice({"gender": c["gender"], "age": c["age"]}, used)
        pool = sorted(((k, x["f0"]) for k, x in survey.items()
                       if x["gender"] == c["gender"] and x["f0"]
                       and not re.search("_kids|narration|devotional|stories", k)
                       and k.split(":")[-1] not in MISHEARD
                       and k.split(":")[-1].split("_")[0] not in {u.split("_")[0] for u in used}), key=lambda x: x[1])  # fmt: skip
        if pool:
            model, spk = pool[min(len(pool) - 1, int(len(pool) * want[c["age"]]))][0].rsplit(":", 1)
            v = {"provider": "sarvam", "model": model, "speaker": spk,
                 "settings": {"pace": 0.92 if c["age"] == "elder" else 1.0}}  # fmt: skip
        used.add(v["speaker"])
        out[c["slug"]] = v
    return out


def save_people(db: Session, st: Story, d: dict) -> None:
    """The outline's new cast and sets join the library, marked as this story's own. A person whose look stays the
    same on a re-run keeps their pictures."""
    from app.storystudio import pipeline as P

    mine = {c.slug: c for c in P.cast_of(db, st.channel) if owner(c) == own(st)}
    slugs = {c["slug"] for c in d["cast"]}
    for slug, c in mine.items():
        if slug not in slugs:
            db.delete(c)
    voices = voices_for(
        d["cast"], casting.survey_data(), casting.narrator_voice(st.channel).get("speaker", "")
    )
    for c in d["cast"]:
        row = mine.get(c["slug"])
        look = c["look"].strip().rstrip(".")
        bible = {"use": own(st), "look": look, "personality": c.get("personality", ""), "name_hi": c.get("name_hi", ""),
                 "speech": c.get("speech", ""), "role": c.get("role", "")}  # fmt: skip
        if row is None:
            db.add(StoryCharacter(channel=st.channel, slug=c["slug"], name=c["name"][:80], traits=traits(c),
                                  voice=voices[c["slug"]], bible=bible))  # fmt: skip
            continue
        if (row.bible or {}).get("look") == look and "art" in row.bible:
            bible["art"] = row.bible["art"]
        row.name, row.traits, row.voice, row.bible = c["name"][:80], traits(c), voices[c["slug"]], bible
    have = {loc.slug: loc for loc in P.locations_of(db, st.channel)}
    for s in d.get("sets") or []:
        if not s.get("desc") or s["slug"] in have:
            continue
        desc = s["desc"].strip().rstrip(".") + "; no readable writing anywhere"
        db.add(StoryLocation(channel=st.channel, slug=s["slug"], name=str(s.get("name") or s["slug"])[:80],
                             template="living_room", params={"prompt": desc, "use": own(st)}))  # fmt: skip
    db.flush()


def run_outline(db: Session, st: Story) -> None:
    from app.storystudio import pipeline as P

    fmt, cfg, past = P.fmt_of(st), lint.settings(st.channel), ledger(db, st)
    taken = {c.slug for c in db.scalars(select(StoryCharacter)) if owner(c) != own(st)}
    locs = {x.slug for x in P.for_story(st, P.locations_of(db, st.channel))}
    d = P._llm(db, st, "outline",
               PP.outline(fmt, st.premise, st.target_s, beat_range(st.target_s), ", ".join(sorted(locs)),
                          _ledger_text(past), cfg["story.max_locations"]),
               max_tokens=32000,
               validate=lambda d: outline_errors(d, fmt, st.target_s, locs, taken, cfg)
               + ledger_errors(d, past, cfg))  # fmt: skip
    d["beats"] = scaled(d["beats"], st.target_s)
    save_people(db, st, d)
    st.outline = d
    st.title = d.get("title") or st.title


# ------------------------------------------------------------------ screenplay


def script_text(sp: dict, keys: bool = True) -> str:
    out = []
    for i, sc in enumerate(sp.get("scenes") or []):
        out.append(
            f"## scene {i} — {sc.get('location')}, {sc.get('time')}; {', '.join(sc.get('cast') or [])}"
        )
        for j, ln in enumerate(sc.get("lines") or []):
            key = f"s{i + 1:02d}_l{j + 1:02d} " if keys else ""
            out.append(f"{key}{ln.get('speaker')}: {ln.get('text')}")
    return "\n".join(out)


def _plan(outline: dict) -> dict:
    """The outline as the writers see it (numbered beats; looks are for the illustrator)."""
    return {"title": outline.get("title"), "plot": outline.get("plot"),
            "beats": [{"n": i, **{k: b.get(k) for k in ("kind", "summary", "seconds", "location", "characters")}}
                      for i, b in enumerate(outline.get("beats") or [])]}  # fmt: skip


def _people(outline: dict) -> str:
    return "\n".join(
        f"- {c['slug']}: {c.get('name_hi') or c['name']} ({c['name']}), {c['gender']} {c['age']}, {c.get('role')}; "
        f"{c.get('personality', '')}; talks: {c.get('speech', '')}; problem: {c.get('problem', '')}; "
        f"settled: {c.get('settled', '')}"
        for c in outline.get("cast") or []
    )


def _voices(db: Session, st: Story) -> dict[str, str]:
    from app.storystudio import pipeline as P

    out = {c.slug: (c.voice or {}).get("speaker", "") for c in P.cast_of(db, st.channel)}
    return {**out, lint.NARRATOR: casting.narrator_voice(st.channel).get("speaker", "narrator")}


def run_screenplay(db: Session, st: Story) -> None:
    from app.storystudio import pipeline as P

    fmt, cfg, past = P.fmt_of(st), lint.settings(st.channel), ledger(db, st)
    outline, plan, people = st.outline, _plan(st.outline), _people(st.outline)
    slugs = {c["slug"] for c in outline["cast"]}
    lslugs = {b["location"] for b in outline["beats"]}
    emotions, actions = P._enum("expression"), P._enum("pose")
    emo, act = ", ".join(emotions), ", ".join(actions)

    def errors(scenes: list[dict]) -> list[str]:
        out = []
        for i, sc in enumerate(scenes):
            out += P._scene_errors(sc, i, slugs, lslugs, emotions, actions, max_cast=MAX_CAST)
        return out[:20] or ([] if scenes else ["no scenes"])

    parts = P._parts(plan["beats"], st.target_s)
    sp: dict = {"scenes": [], "title": outline.get("title"), "title_en": outline.get("title_en")}
    for n, (beats, secs) in enumerate(parts, 1):
        part = {"n": n, "of": len(parts), "beats": beats, "words": int(secs * WORDS_S),
                "so_far": script_text(sp, keys=False)}  # fmt: skip
        piece = P._llm(db, st, "screenplay",
                       PP.screenplay(fmt, plan, people, part, emo, act, ", ".join(cfg["story.lint.crutches"])),
                       max_tokens=26000, validate=lambda d: errors(d.get("scenes") or []))  # fmt: skip
        sp["scenes"] += piece["scenes"]
    st.screenplay = json.loads(json.dumps(sp))  # kept even if the review below stops on the budget
    db.commit()

    voices = _voices(db, st)
    before = "; ".join(f"{p['title']}: {p['logline'][:200]}" for p in past[:10])

    def review() -> tuple[list[dict], dict]:
        try:
            verdict = _judge()
        except P.Paused as e:  # out of credit: the script still reaches the creator, with the free checks
            verdict = {"notes": f"The editor's review did not run: {e}"[:400]}
        return lint.check(sp, outline, fmt, voices, cfg) + judged(verdict, sp), verdict

    def _judge() -> dict:
        return P._llm(db, st, "screenplay", PP.judge(fmt, plan, script_text(sp), before), max_tokens=6000,
                         temperature=0.2,
                         validate=lambda d: [] if isinstance(d.get("scores"), dict) else ["missing scores"])  # fmt: skip

    issues, verdict = review()
    done = 0
    for i, note in repairs(issues, verdict, len(sp["scenes"])).items():
        marks = "; ".join(f"beat {x['beat']}" + (" + secret" if x.get("secret") else "") for x in sp["scenes"][i]["lines"]
                          if isinstance(x.get("beat"), int))  # fmt: skip
        try:
            sp["scenes"][i] = P._llm(db, st, "screenplay",
                                     PP.rewrite(fmt, plan, script_text(sp), i, note, people, emo, act, marks),
                                     validate=lambda d: errors([d]))  # fmt: skip
        except (ValueError, P.Paused):
            continue  # the scene as it was is valid
        done += 1
    if done:
        issues, verdict = review()
    st.screenplay = json.loads(json.dumps(sp))
    st.judge = {**verdict, "rewrites": done, "lint": issues}
    st.title = sp.get("title") or st.title
    st.fingerprint = {**(outline.get("fingerprint") or {}), "archetype": outline.get("archetype"), "format": fmt,
                      "names": [c["name"].split()[0].lower() for c in outline["cast"]],
                      "logline": (st.premise or {}).get("logline", "")}  # fmt: skip
    P.sync_lines(db, st)


def judged(verdict: dict, sp: dict) -> list[dict]:
    """The editor's verdicts that fail the script like a check: a mystery that ends on fright."""
    if str(verdict.get("ending_feeling", "")).lower() != "horror":
        return []
    last = len(sp.get("scenes") or []) - 1
    return [
        {
            "level": "fail",
            "check": "ending_horror",
            "lines": [],
            "scenes": [max(0, last)],
            "detail": "the editor says the ending stays pure horror: turn the fear into grief, guilt or kindness",
        }
    ]


def repairs(issues: list[dict], verdict: dict, n: int) -> dict[int, str]:
    """scene → what to fix, from the failed checks first, then the editor's weak scenes."""
    out: dict[int, list[str]] = {}
    for x in issues:
        if x["level"] == "fail":
            for i in x["scenes"]:
                out.setdefault(i, []).append(x["detail"])
    missing = verdict.get("undelivered_payoffs") or []
    if missing:
        out.setdefault(n - 1, []).append("show these payoffs: " + "; ".join(map(str, missing)))
    low = (
        min((v for v in (verdict.get("scores") or {}).values() if isinstance(v, int | float)), default=10) < 7
    )
    for w in (verdict.get("weak_scenes") or []) if low else []:
        if isinstance(w.get("index"), int) and 0 <= w["index"] < n:
            out.setdefault(w["index"], []).append(str(w.get("why", "")))
    return {i: " | ".join(v) for i, v in list(out.items())[:MAX_REWRITES]}


def recheck(db: Session, st: Story) -> list[dict]:
    """Run the free checks again (after a line was edited by hand)."""
    from app.storystudio import pipeline as P

    issues = lint.check(st.screenplay, st.outline, P.fmt_of(st), _voices(db, st), lint.settings(st.channel))
    st.judge = {**(st.judge or {}), "lint": issues}
    return issues
