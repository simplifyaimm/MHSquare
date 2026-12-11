"""The "notebook" look (ref: sample/tech "Video Project 74"): a per-video skin, chosen in the creative direction,
that re-skins every explanation mode as light lecture-notes paper. Covers and Shorts chrome keep the brand kit."""

from app.core.db import get_sessionmaker
from app.models import Project
from app.services import direction as DIR
from app.services import style as S
from app.services.generation import _lint
from app.services.generation.scene import Scene
from tests.test_generation_flow import fakes, ready_project  # noqa: F401


def _p(look: str | None = None, pillar: str = "series") -> Project:
    return Project(name="x", content_type="long_form", pillar=pillar,
                   direction={"primary_mode": "tech", "modes": ["tech"], "look": look} if look else None)  # fmt: skip


def test_a_notebook_video_gets_paper_ink_and_the_slab_headline_on_every_mode():
    with get_sessionmaker()() as db:
        prof = S.active(db)
        cv = S.canvas(prof, _p())
        for mode in ("tech", "flow", "lecture", "sketch", "scenario"):
            css = S.theme_css(prof, _p("notebook"), mode, cv)
            assert ".nb-file" in css and "--paper:#f7f5ee" in css and "'Roboto Slab'" in css
            assert css.index(".mh-footer{") < css.index(".nb-file")  # loaded last: it wins over the mode
            assert "--accent:#2f5bd3" in css  # the cyan series colour would wash out on paper
        brand = S.theme_css(prof, _p(), "tech", cv)
        assert ".nb-file" not in brand and "--accent:#48cae4" in brand and "'Oswald'" in brand
        # the legacy cartoon theme and the cover/Shorts chrome keep their own look
        assert ".nb-file" not in S.theme_css(prof, _p("notebook"), "story", cv)
        assert ".nb-file" not in S.theme_css(prof, _p("notebook"), "tech", cv, brand_only=True)
        # captions and covers use the brand colour whatever the look
        assert S.accent(prof, _p("notebook")) == "#48cae4"


def test_the_scene_rules_describe_the_notebook_only_for_notebook_videos():
    with get_sessionmaker()() as db:
        prof = S.active(db)
        cv = S.canvas(prof, _p())
        nb = S.animation_rules(prof, _p("notebook"), "sketch", cv)
        assert "LOOK: NOTEBOOK" in nb and "Roboto Slab" in nb and "nb-sticky" in nb and "#2f5bd3" in nb
        assert "LOOK: NOTEBOOK" not in S.animation_rules(prof, _p(), "sketch", cv)


def test_the_lint_accepts_notebook_colours_and_fonts_only_in_a_notebook_video():
    sc = Scene(html='<div class="mh-bg"></div>', js="window.__scene = tl",
               css=".a{color:#fbe9a0;font-family:'Roboto Slab',serif}")  # fmt: skip
    with get_sessionmaker()() as db:
        prof = S.active(db)
        assert _lint(sc, prof, "tech", _p("notebook")) == []
        issues = _lint(sc, prof, "tech", _p())
    assert any("colours" in i for i in issues) and any("fonts" in i for i in issues)


def test_the_look_is_a_direction_choice_defaulting_to_brand(ready_project):  # noqa: F811
    with get_sessionmaker()() as db:
        prof = S.active(db)
        assert DIR.normalise({"primary_mode": "tech", "modes": ["tech"]}, prof).look == "brand"
        assert DIR.normalise({"primary_mode": "tech", "modes": ["tech"], "look": "Notebook"}, prof).look == "notebook"
        assert DIR.normalise({"primary_mode": "tech", "modes": ["tech"], "look": "neon"}, prof).look == "brand"
        assert "brand" in DIR._system(prof) and "notebook" in DIR._system(prof)
    assert S.look(None) == "brand" and S.look(_p()) == "brand" and S.look(_p("notebook")) == "notebook"
    assert "NOTEBOOK" in DIR.brief({"primary_mode": "tech", "modes": ["tech"], "look": "notebook"})
    assert "NOTEBOOK" not in DIR.brief({"primary_mode": "tech", "modes": ["tech"]})


def test_the_creator_switches_the_look_through_the_api(ready_project):  # noqa: F811
    c, csrf, pid = ready_project
    h = {"X-CSRF-Token": csrf}
    r = c.put(f"/api/projects/{pid}/direction", headers=h, json={"look": "notebook"})
    assert r.status_code == 200 and r.json()["look"] == "notebook" and r.json()["source"] == "edited"
    assert c.put(f"/api/projects/{pid}/direction", headers=h, json={"look": "neon"}).status_code == 422
    r = c.put(f"/api/projects/{pid}/direction", headers=h, json={"pacing": "calm"})
    assert r.json()["look"] == "notebook"  # other edits keep the look
