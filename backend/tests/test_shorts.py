"""Shorts from the long video: the model picks; code enforces whole shots, length, no overlap, series parts,
posting order and limits. Renders are faked (no renderer, no paid provider)."""

import json
from types import SimpleNamespace

import pytest

from app.llm import client
from app.services import shorts as SH
from tests.test_generation_flow import fakes, ready_project  # noqa: F401


def shot(i: int, start_s: float, end_s: float):
    return SimpleNamespace(index=i, start_ms=int(start_s * 1000), end_ms=int(end_s * 1000), transcript_text=f"t{i}",
                           duration_ms=int((end_s - start_s) * 1000))  # fmt: skip


SHOTS = [shot(i, i * 20, i * 20 + 20) for i in range(20)]  # 20 shots × 20 s


@pytest.fixture(autouse=True)
def _no_quality_gate(monkeypatch):
    """Most tests are about ranges, series and order: the score gate and the cap are tested on their own."""
    monkeypatch.setattr(SH, "MIN_SCORE", 0.0)
    monkeypatch.setattr(SH, "MAX_SHORTS", 99)


def pick(a, b, score=5, series=None, title="Title"):
    return SH.Pick.model_validate({"from": a, "to": b, "series": series, "hook": "Hook", "title": title,
                                   "description": "What you learn.", "hashtags": ["Java", "#AI", "shorts"],
                                   "score": score})  # fmt: skip


def test_clips_are_whole_shots_of_valid_length_without_overlap():
    out = SH.normalise([pick(0, 2, 9), pick(1, 3, 8),  # overlaps the stronger one → dropped
                        pick(5, 5, 7),  # 20 s: too short
                        pick(6, 14, 7),  # 180 s: too long
                        pick(10, 13, 6), pick(30, 31, 9)],  # 80 s ok; shot 30 doesn't exist
                       SHOTS, long_title="Long video")  # fmt: skip
    assert [(o["shot_from"], o["shot_to"]) for o in out] == [(0, 2), (10, 13)]
    first = out[0]
    assert (first["start_ms"], first["end_ms"], first["index"]) == (0, 60000, 1)
    assert first["hashtags"] == ["#Java", "#AI"] and first["description"].endswith("#Java #AI #Shorts")
    assert "Full video: “Long video”" in first["description"]


def test_series_parts_are_numbered_in_time_order_and_posted_on_consecutive_days():
    out = SH.normalise([pick(10, 12, 6, "RAG"), pick(0, 2, 6, "RAG"), pick(4, 6, 9),
                        pick(14, 16, 5, "Lonely series")],  # a 1-part series is just a clip
                       SHOTS)  # fmt: skip
    rows = {(o["shot_from"]): o for o in out}
    assert rows[4]["index"] == 1  # strongest first
    assert (rows[0]["part"], rows[10]["part"], rows[0]["parts"]) == (1, 2, 2)
    assert rows[10]["index"] == rows[0]["index"] + 1 and "(Part 2/2)" in rows[10]["title"]
    assert rows[14]["series"] is None and rows[14]["part"] is None


def test_existing_rendered_ranges_are_respected():
    out = SH.normalise([pick(0, 2, 9), pick(4, 6, 8)], SHOTS, taken=[(1, 3)])
    assert [(o["shot_from"], o["shot_to"]) for o in out] == [(4, 6)]


def test_captions_highlight_the_spoken_word_in_short_groups():
    words = [{"w": w, "start_ms": 1000 + k * 300, "end_ms": 1250 + k * 300}
             for k, w in enumerate("MCP is a standard. Build once {use} anywhere".split())]  # fmt: skip
    ass = SH.captions_ass(words, 1000, 5000, "#e63946")
    lines = [ln for ln in ass.splitlines() if ln.startswith("Dialogue")]
    assert len(lines) == len(words)  # one event per spoken word
    assert lines[0].startswith("Dialogue: 0,0:00:00.00,0:00:00.30") and "{\\c&H004639E6&}MCP" in lines[0]
    assert "standard." in lines[3] and "Build" not in lines[3]  # a sentence end closes the group
    assert "(use)" in ass and "{use}" not in ass  # braces can't inject ASS tags
    assert f",{SH.H - SH.CAPTION_BOTTOM},1" in ass and "PlayResY: 1920" in ass


def test_edit_validates_and_marks_a_changed_hook_for_re_render():
    c = SimpleNamespace(hook="Old", title="t", description="d", hashtags=[], status="done", meta={})
    SH.edit(c, {"hook": "What is MCP?", "hashtags": "java, #AI"})
    assert c.hook == "What is MCP?" and c.meta["stale"] and c.hashtags == ["#java", "#AI"]
    with pytest.raises(SH.PlanError):
        SH.edit(c, {"title": ""})
    with pytest.raises(SH.PlanError):
        SH.edit(c, {"description": "a <b>"})


def test_plan_and_render_through_the_api(fakes, ready_project, monkeypatch, tmp_path):  # noqa: F811
    c, csrf, pid = ready_project
    h = {"X-CSRF-Token": csrf}
    assert c.post(f"/api/projects/{pid}/shorts/plan", headers=h).status_code == 409  # no shots yet
    c.post(f"/api/projects/{pid}/plan", headers=h)

    def chat(alias, messages, *, system=None, **kw):
        assert "Shorts" in system and "[0:00" in messages[0]["content"]
        return json.dumps({"shorts": [{"from": 0, "to": 1, "hook": "Why Kafka?", "title": "Kafka in 5 seconds",
                                       "description": "Learn it.", "hashtags": ["#Kafka"], "score": 8}]}), \
            client.CallResult(alias=alias, cost_usd=0.02)  # fmt: skip

    monkeypatch.setattr(client, "chat", chat)
    monkeypatch.setattr(SH, "MIN_MS", 1000)  # the test project is only 5 s long
    from app.workers.celery_app import celery_app

    celery_app.conf.task_always_eager = True
    try:
        assert c.post(f"/api/projects/{pid}/shorts/plan", headers=h).status_code == 202
        d = c.get(f"/api/projects/{pid}/shorts").json()
        assert (
            d["status"]["status"] == "done"
            and len(d["shorts"]) == 1
            and d["layout"]["face_zone"] == [64, 1240, 600, 620]
        )
        s = d["shorts"][0]
        assert s["hook"] == "Why Kafka?" and s["status"] == "planned" and s["url"] is None
        e = c.put(f"/api/shorts/{s['id']}", json={"title": "Kafka, simply"}, headers=h).json()
        assert e["title"] == "Kafka, simply"

        # render: the stage segments and the still frame are faked; ffmpeg composes the real 9:16 file
        import subprocess

        def fake_segment(db, p, profile, shot, cache, words, with_face=True):
            out = tmp_path / f"seg{shot.index}.mp4"
            n = round(shot.end_ms * p.fps / 1000) - round(shot.start_ms * p.fps / 1000)
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",  # noqa: S603, S607
                            f"color=c=0x203040:s=1080x1000:r={p.fps}", "-frames:v", str(n), "-pix_fmt", "yuv420p",
                            str(out)], check=True)  # fmt: skip
            return out

        def fake_chrome(p, profile, clip):
            from PIL import Image

            f = tmp_path / "chrome.png"
            Image.new("RGB", (1080, 1920), (6, 11, 20)).save(f)
            return f

        monkeypatch.setattr(SH, "stage_segment", fake_segment)
        monkeypatch.setattr(SH, "chrome_png", fake_chrome)
        ends = []

        def fake_end(p, profile, clip, nxt, long_title, cache, with_face=True):
            ends.append((clip.hook, nxt, long_title))
            out = tmp_path / "end.mp4"
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",  # noqa: S603, S607
                            f"color=c=0x00ff00:s=1080x880:r={p.fps}:d=3", "-pix_fmt", "yuv420p", str(out)],
                           check=True)  # fmt: skip
            return out

        monkeypatch.setattr(SH, "end_card_video", fake_end)
        assert c.post(f"/api/projects/{pid}/shorts/render", headers=h).json()["queued"] == 1
        s = c.get(f"/api/projects/{pid}/shorts").json()["shorts"][0]
        assert s["status"] == "done", s["error"]
        r = c.get(s["url"])
        assert r.status_code == 200 and r.headers["content-type"] == "video/mp4"
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height,codec_type",  # noqa: S603, S607
                                "-of", "json", "-"], input=r.content, capture_output=True, check=True)  # fmt: skip
        streams = json.loads(probe.stdout)["streams"]
        assert {"codec_type": "video", "width": 1080, "height": 1920} in streams
        assert any(x["codec_type"] == "audio" for x in streams)
        assert s["with_face"] is False  # no face-cam yet: the zone stays empty for the creator

        # with a face-cam recording, the same moment fills the zone below the animation
        import uuid as _uuid

        from app.core.db import get_sessionmaker
        from app.models import Asset, AssetKind
        from app.services.storage import get_storage

        with get_sessionmaker()() as db:
            key = get_storage().new_key(_uuid.UUID(pid), "mp4")
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",  # noqa: S603, S607
                            "color=c=0xf0c8a0:s=640x360:r=30:d=6", "-pix_fmt", "yuv420p",
                            str(get_storage().path(key))], check=True)  # fmt: skip
            db.add(Asset(project_id=_uuid.UUID(pid), kind=AssetKind.facecam_final, storage_key=key, sha256="x",
                         size=1, mime="video/mp4", meta={}))  # fmt: skip
            db.commit()
        assert c.post(f"/api/shorts/{s['id']}/render", headers=h).status_code == 202
        s = c.get(f"/api/projects/{pid}/shorts").json()["shorts"][0]
        assert s["status"] == "done" and s["with_face"] is True, s["error"]
        mp4 = tmp_path / "face.mp4"
        mp4.write_bytes(c.get(s["url"]).content)

        def pixel(y: int) -> tuple[int, ...]:
            raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", "0.5", "-i", str(mp4), "-frames:v",  # noqa: S603, S607
                                  "1", "-vf", f"crop=2:2:540:{y}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                 capture_output=True, check=True).stdout  # fmt: skip
            return tuple(raw[:3])

        assert pixel(1600)[0] > 200  # the (skin-tone) face-cam fills the bottom zone
        assert pixel(700)[0] < 80  # the animation stage above is untouched

        # a face-cam exported with its background removed (exact black): the person sits on the themed backdrop
        # in the face box, not on plain black
        with get_sessionmaker()() as db:
            key = get_storage().new_key(_uuid.UUID(pid), "mp4")
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i",  # noqa: S603, S607
                            "color=c=black:s=640x360:r=30:d=6", "-vf",
                            "drawbox=x=270:y=120:w=100:h=240:c=0xf0c8a0:t=fill", "-pix_fmt", "yuvj420p",
                            "-qp", "0", str(get_storage().path(key))], check=True)  # fmt: skip
            db.add(Asset(project_id=_uuid.UUID(pid), kind=AssetKind.facecam_final, storage_key=key, sha256="y",
                         size=1, mime="video/mp4", meta={}))  # fmt: skip
            db.commit()
        assert c.post(f"/api/shorts/{s['id']}/render", headers=h).status_code == 202
        s = c.get(f"/api/projects/{pid}/shorts").json()["shorts"][0]
        assert s["status"] == "done" and s["with_face"] is True, s["error"]
        mp4.write_bytes(c.get(s["url"]).content)

        def at(x: int, y: int) -> tuple[int, ...]:
            raw = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-ss", "0.5", "-i", str(mp4), "-frames:v",  # noqa: S603, S607
                                  "1", "-vf", f"crop=2:2:{x}:{y}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                 capture_output=True, check=True).stdout  # fmt: skip
            return tuple(raw[:3])

        person, beside = at(364, 1654), at(150, 1400)
        assert person[0] > 200, person  # the (skin-tone) person
        assert beside[2] > beside[0] and beside[2] > 25, beside  # the dark-blue backdrop, not plain black
        assert c.delete(f"/api/shorts/{s['id']}", headers=h).status_code == 204
        assert c.get(f"/api/projects/{pid}/shorts").json()["shorts"] == []
    finally:
        celery_app.conf.task_always_eager = False


def test_end_card_points_to_the_next_part_or_to_more():
    part1 = SimpleNamespace(series="Two worlds of AI", part=1, parts=3, hook="Where does it come from?")
    part2 = SimpleNamespace(series="Two worlds of AI", part=2, parts=3, hook="Use models <without> training")
    html, js = SH.end_card(part1, part2, "Java devs: do you need Python?")
    assert 'Part <span class="hl">2</span> next' in html and "Follow so you don" in html
    assert "Use models &lt;without&gt; training" in html  # escaped
    assert 'data-icon="bell-ring"' in html and "tl.set({}, {}, D)" in js and "const D = 3.0" in js
    last = SimpleNamespace(series="Two worlds of AI", part=3, parts=3, hook="h")
    html, _ = SH.end_card(last, None, "Java devs: do you need Python?")
    assert "for more" in html and "Full video: Java devs" in html
    alone = SimpleNamespace(series=None, part=None, parts=None, hook="h")
    assert "for more" in SH.end_card(alone, None, "")[0]


def test_bell_icons_are_in_the_library():
    from app.services.generation.icons import icons

    assert {"bell", "bell-ring", "user-plus"} <= set(icons())


def test_worker_boot_fails_a_short_that_died_mid_render(ready_project):  # noqa: F811
    import uuid as _uuid

    from app.core.db import get_sessionmaker
    from app.models import ShortClip

    _, _, pid = ready_project
    with get_sessionmaker()() as db:
        db.add(ShortClip(project_id=_uuid.UUID(pid), index=1, shot_from=0, shot_to=0, start_ms=0, end_ms=1000,
                         status="rendering", hashtags=[], meta={}))  # fmt: skip
        db.add(ShortClip(project_id=_uuid.UUID(pid), index=2, shot_from=1, shot_to=1, start_ms=1000, end_ms=2000,
                         status="queued", hashtags=[], meta={}))  # fmt: skip
        db.commit()
    assert SH.recover_interrupted() == 1
    with get_sessionmaker()() as db:
        st = {
            c.index: (c.status, c.error)
            for c in db.query(ShortClip).filter(ShortClip.project_id == _uuid.UUID(pid))
        }
    assert st[1][0] == "failed" and "Interrupted" in st[1][1] and st[2] == ("queued", None)


def _w(text: str) -> list[dict]:
    return [{"w": w, "start_ms": k * 300, "end_ms": k * 300 + 250} for k, w in enumerate(text.split())]


def test_captions_fix_misheard_tech_terms_from_the_script_only():
    script = ("Now you can call Claude from Java. Run models locally with Ollama, and then use LangChain4j. That is it. "
              "X has fifty thousand policy documents and the team ships it.")  # fmt: skip
    heard = _w("Now you can call Cloud from Java. Run models locally with Olama, and then use Lang chain 4G. That is it. "
               "Robin has 50,000 policy documents and the system ships it.")  # fmt: skip
    out = [w["w"] for w in SH.correct_words(heard, script)]
    assert "Claude" in out and "Ollama," in out and "LangChain4j." in out
    assert "Robin" in out and "X" not in out  # the script's placeholder never replaces the spoken name
    assert "50,000" in out and "fifty" not in out  # numbers stay as spoken
    assert "system" in out  # an ordinary word the creator chose stays
    fixed = SH.correct_words(heard, script)
    assert all(a["start_ms"] <= b["start_ms"] for a, b in zip(fixed, fixed[1:], strict=False))


def test_strategist_order_and_numbered_titles_are_kept():
    picks = [pick(10, 13, 6, "Skills", "RAG in 4 steps | Skills 1/2"), pick(14, 17, 6, "Skills", "Evals | Skills 2/2"),
             pick(0, 3, 9, None, "Standalone")]  # fmt: skip
    for p_, d in zip(picks, (2, 3, 1), strict=True):
        p_.day = d
    out = SH.normalise(picks, SHOTS)
    assert [o["shot_from"] for o in out] == [0, 10, 14]  # the given posting order, series together
    assert out[1]["title"] == "RAG in 4 steps | Skills 1/2"  # no duplicate "(Part 1/2)"


def test_pick_keeps_context_line_cover_and_pinned_comment():
    pk = SH.Pick.model_validate({"from": 1, "to": 3, "hook": "h", "title": "t", "context_line": "AI interview Q: " + "x" * 80,
                                 "pinned_comment": "Which part next?", "cover": {"headline": "RAG In 4 Steps",
                                 "points": ["a", "b", "c", "d", "e"], "junk": 1}})  # fmt: skip
    assert len(pk.context_line) <= 64 and pk.pinned_comment == "Which part next?"
    assert (
        pk.cover["headline"] == "RAG In 4 Steps" and len(pk.cover["points"]) == 4 and "junk" not in pk.cover
    )
    row = SH.normalise([pk.model_copy(update={"src": 0, "to": 3})], SHOTS)[0]
    assert row["meta"]["context_line"].startswith("AI interview Q") and row["meta"]["cover"]["headline"]


def test_cover_art_direction_is_planned_and_made_consistent():
    """Every planned Short gets a cover plan: one accent per series, a palette colour each, varied framing."""

    def plan_of(cp):
        base = {"from": 0, "to": 2, "hook": "h", "title": "t"}
        return SH.Pick.model_validate({**base, "cover_plan": cp}).cover_plan

    def art(a, b, series, accent, framing, day):
        cp = plan_of({"accent": accent, "framing": framing, "layout_variation": "glow"})
        return pick(a, b, 6, series).model_copy(update={"day": day, "cover_plan": cp})

    raw = plan_of({"accent": "#FF00FF", "framing": "Close-up shot", "junk": 1})
    assert raw["accent"] == "" and raw["framing"] == "close-up" and "junk" not in raw  # off-palette: dropped
    out = SH.normalise([art(0, 2, "Skills", "#48cae4", "wide", 1),
                        art(4, 6, "Skills", "#e63946", "wide", 2),  # a series never changes colour
                        art(8, 10, None, "#bogus", "mid", 3),  # no valid colour → one from the palette
                        art(12, 14, None, "#9d4edd", "mid", 4)], SHOTS)  # fmt: skip
    plans = [o["meta"]["cover_plan"] for o in out]
    assert plans[0]["accent"] == plans[1]["accent"] == "#48cae4"
    assert all(p_["accent"] in SH.ACCENTS for p_ in plans) and plans[3]["accent"] == "#9d4edd"
    framings = [p_["framing"] for p_ in plans]
    assert all(f in SH.FRAMINGS for f in framings)
    assert all(x != y for x, y in zip(framings, framings[1:], strict=False))  # no framing twice in a row
    assert plans[0]["layout_variation"] == "glow"
    assert "#9d4edd" in SH.PLAN_SYSTEM.format(brand="b", tagline="t", accents=", ".join(SH.ACCENTS))


def test_short_cover_prompt_and_photo_compositing(tmp_path):
    from PIL import Image

    from app.services import covers_ai as AI

    # one line of text (the Short's subject from its title), a diagram, the photo: nothing else
    line = AI.cover_line("LLM Ticket Classification: What Breaks at 2 Lakh Messages a Day", "hook")
    assert line == "LLM Ticket Classification"
    assert AI.cover_line("", "Why one word breaks") == "Why one word breaks"
    p = AI.short_cover_prompt(line, "Ticket", "tickets → decision model → 5 scores → route", "#e63946")
    assert f'"{line}" in white' in p and 'the word "Ticket" in bold #e63946' in p and "ONE line" in p
    assert "tickets → decision model" in p and "EMPTY" in p and "never a phrase" in p
    assert "ONLY text" in p and "no handle" in p and "no subline" in p
    design = tmp_path / "d.png"
    Image.new("RGB", (1088, 1920), (5, 5, 10)).save(design)
    person = tmp_path / "me.png"
    ring = Image.new("RGBA", (800, 1000), (0, 0, 0, 0))
    for y in range(100, 1000):
        for x in range(200, 600):
            ring.putpixel((x, y), (180, 150, 130, 255))  # skin-ish person
    for x in range(800):
        ring.putpixel((x, 990), (60, 120, 255, 255))  # a blue frame-ring line
    ring.save(person)
    jpg = AI.compose_short_cover(design.read_bytes(), person, "#e63946")
    img = Image.open(__import__("io").BytesIO(jpg)).convert("RGB")
    assert img.size == (1080, 1920)
    x0, y0, x1, y1 = AI.SHORT_PHOTO_BOX
    face = img.getpixel((round(1080 * 0.78), round(1920 * (y0 + 0.2))))
    assert face[0] > 120  # the photo sits in the zone, its centre at ~78% of the width
    assert max(img.getpixel((20, 960))) < 40  # the text column stays the design


def test_render_and_cover_jobs_never_overwrite_each_others_fields(ready_project):  # noqa: F811
    import uuid as _uuid

    from app.core.db import get_sessionmaker
    from app.models import ShortClip

    _, _, pid = ready_project
    with get_sessionmaker()() as db:
        c = ShortClip(project_id=_uuid.UUID(pid), index=1, shot_from=0, shot_to=0, start_ms=0, end_ms=1000,
                      hashtags=[], meta={"context_line": "ctx", "stale": True})  # fmt: skip
        db.add(c)
        db.commit()
        sid = c.id
    with get_sessionmaker()() as render_db, get_sessionmaker()() as cover_db:
        stale_copy = render_db.get(ShortClip, sid)  # the render job loaded the row first…
        _ = stale_copy.meta
        cover = cover_db.get(ShortClip, sid)  # …then the cover job saved its result
        cover.meta = SH._merge_meta(cover_db, sid, {"cover_asset_id": "abc", "cover_status": "done"})
        cover_db.commit()
        stale_copy.meta = SH._merge_meta(render_db, sid, {"rendered_at": "now"}, drop=("stale",))
        render_db.commit()
    with get_sessionmaker()() as db:
        meta = db.get(ShortClip, sid).meta
    assert meta == {
        "context_line": "ctx",
        "cover_asset_id": "abc",
        "cover_status": "done",
        "rendered_at": "now",
    }


def test_cover_headshot_matches_the_planned_expression():
    heads = [SimpleNamespace(id=k, original_name=n) for k, n in enumerate([
        "Friendly YouTuber Explaining in a Modern Studio-1.png", "Aha Moment with Raised Finger-3.png",
        "Man Raising Hand in Stop Gesture-6.png", "Expressive Presenter Pointing Right-4.png",
        "Thoughtful Studio Portrait with Silver Bracelet-1.png", "Skeptical Portrait in Soft Studio Light-6.png"])]  # fmt: skip
    pick = SH.pick_headshot
    assert pick(heads, {"pose_gesture": "counting on fingers for numbered content"}, 1).id == 1
    assert (
        pick(heads, {"expression": "firm, a warning about a common myth", "pose_gesture": "stop hand"}, 1).id
        == 2
    )
    assert pick(heads, {"expression": "questioning, curious"}, 1).id == 4
    assert pick(heads, {"expression": "confident", "pose_gesture": "arms loosely crossed"}, 1).id == 5
    # never the photo pointing away from the headline; not yesterday's photo when another fits as well
    assert all(pick(heads, {"pose_gesture": "pointing"}, i).id != 3 for i in range(1, 7))
    assert pick(heads, {"pose_gesture": "raised finger"}, 1, previous_id="1").id != 1
    assert pick([], {}, 1) is None


def test_faceless_shorts_use_more_of_the_panel_and_lower_captions():
    with_face, faceless = SH.geometry(True), SH.geometry(False)
    assert faceless[0] > with_face[0] and faceless[1] > with_face[1]  # more content room, captions lower
    assert faceless[1] < SH.STAGE_Y + SH.STAGE_H  # captions stay on the panel
    words = [{"w": "Hi", "start_ms": 0, "end_ms": 300}]
    assert f",{SH.H - faceless[1]},1" in SH.captions_ass(words, 0, 1000, "#e63946", with_face=False)


def test_faceless_short_cover_prompt_has_no_photo_column():
    from app.services import covers_ai as AI

    p = AI.short_cover_prompt(
        "Query Fan-Out", "Fan-Out", "question → 3 queries → index", "#48cae4", faceless=True
    )
    assert "FACELESS" in p and "no people" in p and "EMPTY" not in p and "photo" not in p
    assert '"Query Fan-Out" in white' in p and "question → 3 queries" in p


def test_only_the_strongest_few_shorts_are_made(monkeypatch):
    monkeypatch.setattr(SH, "MIN_SCORE", 8.0)
    monkeypatch.setattr(SH, "MAX_SHORTS", 2)
    out = SH.normalise([pick(0, 2, 9), pick(4, 6, 7.5), pick(8, 10, 8), pick(12, 14, 10)], SHOTS)
    assert sorted((o["shot_from"], o["score"]) for o in out) == [(0, 9.0), (12, 10.0)]  # 7.5 fails; the cap keeps 2
    # rendered Shorts count towards the cap
    assert [o["shot_from"] for o in SH.normalise([pick(0, 2, 9), pick(4, 6, 9)], SHOTS, taken=[(8, 10)])] == [0]


def test_a_short_never_runs_over_a_mistake_cut_from_the_long_video():
    out = SH.normalise([pick(0, 2, 9), pick(4, 6, 9)], SHOTS, cuts=[[90_000, 93_000]])  # inside shots 4–6
    assert [o["shot_from"] for o in out] == [0]


def test_planner_asks_for_a_two_second_hook_and_a_harsh_score():
    text = SH.PLAN_SYSTEM.format(brand="b", tagline="t", accents="x")
    assert "FIRST 2 SECONDS" in text and "2–4 clips" in text and "first_line" in text


def test_a_short_can_drop_a_soft_lead_in_and_start_at_the_strong_line():
    said = "Now, one detail that confuses people. The model never actually runs GetPayment."
    words = [{"w": w, "start_ms": 10_000 + k * 400, "end_ms": 10_300 + k * 400} for k, w in enumerate(said.split())]
    start = SH.start_at(words, "The model never actually runs", 10_000, 20_000)
    assert start == 10_000 + 6 * 400 - 120  # just before "The"
    assert SH.start_at(words, "", 10_000, 20_000) == 10_000  # nothing to drop
    assert SH.start_at(words, "words that were never said", 10_000, 20_000) == 10_000  # not found: the shot's start
    pk = SH.Pick.model_validate({"from": 0, "to": 2, "hook": "h", "title": "t", "start_words": "The model never"})
    assert SH.normalise([pk], SHOTS)[0]["meta"]["start_words"] == "The model never"


def test_a_long_hook_is_never_cut_on_a_dangling_word():
    assert SH.Pick.model_validate({"from": 0, "to": 1, "title": "t",
                                   "hook": "What really happens when an agent uses a tool"}).hook == (
        "What really happens when an agent uses")  # fmt: skip


def test_a_context_line_that_repeats_the_hook_is_not_shown():
    def clip(hook, ctx):
        return SimpleNamespace(hook=hook, meta={"context_line": ctx})

    assert SH.context_line(clip("When a plain workflow beats an AI agent",
                                "Choosing between an AI workflow and an AI agent")) == ""  # fmt: skip
    ctx = "Support agent for a grocery app checks a customer's payments"
    assert SH.context_line(clip("Your AI agent never runs the tool. Who does?", ctx)) == ctx
