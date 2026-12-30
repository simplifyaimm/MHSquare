"""Scene templates: deterministic, validated, on-brand scenes from small JSON (no per-shot AI call)."""

import json
import re

import pytest

from app.services.generation import templates as T
from app.services.generation.icons import icons
from app.services.generation.lint import lint_icons
from app.services.generation.scene import check
from app.services.planner import PlanError, build_shots, validate_plan

LONG = dict(
    w=1920, h=1080, short=False, zones=[{"name": "face-cam", "x": 1498, "y": 842, "w": 422, "h": 238}]
)
SHORT = dict(w=1080, h=1440, short=True, zones=[])


def ctx(words=None, **canvas):
    c = canvas or LONG
    return T.Ctx(**c, duration=6.0, words=words or [], icons=frozenset(icons()),
                 entities={"robin": {"id": "robin", "label": "Robin", "icon": "user-round", "color": "accent",
                                     "note": "Java developer"}})  # fmt: skip


@pytest.mark.parametrize("name", list(T.TEMPLATES))
@pytest.mark.parametrize("canvas", [LONG, SHORT], ids=["long", "short"])
def test_every_template_builds_a_safe_scene_from_its_example(name, canvas):
    sc = T.build(name, T.TEMPLATES[name].example, ctx(**canvas))
    check(sc)  # the same security gate LLM scenes pass
    assert not lint_icons(sc, set(icons()))  # only library icons
    assert "tl.set({}, {}, D)" in sc.js and "window.__scene = tl" in sc.js
    assert ('id="ct"' in sc.html or 'id="win"' in sc.html) and "mh-bg" in sc.html  # box, or an app window


def test_content_box_avoids_footer_and_face_cam_zone():
    x, y, w, h = ctx().box(header=True)
    assert x == 120 and y == 90 + 190 and y + h <= 842 - 24 and x + w == 1800


def test_on_phrase_lands_on_the_spoken_word_else_staggers():
    words = [{"w": "Most", "t": 0.2}, {"w": "Java", "t": 0.5}, {"w": "devs", "t": 0.8}, {"w": "build", "t": 2.4},
             {"w": "with", "t": 2.6}, {"w": "models.", "t": 2.9}]  # fmt: skip
    b = T.Beats(ctx(words))
    assert b.at("build with", 0, 3) == pytest.approx(2.28)
    assert b.at("Models", 0, 3) == pytest.approx(2.78)  # case/punctuation-insensitive
    assert 0.2 < b.at("not spoken", 1, 3) < b.at("not spoken", 2, 3) < 6.0  # fallback stagger


def test_entity_supplies_label_icon_and_role():
    sc = T.build(
        "scenario", {"persona": {"entity": "robin"}, "items": [{"label": "Insurance client"}]}, ctx()
    )
    assert "Robin" in sc.html and "Java developer" in sc.html and 'data-icon="user-round"' in sc.html


def test_text_is_escaped_and_unknown_icons_fall_back():
    sc = T.build("checklist", {"items": [{"text": "<script>x</script>", "icon": "dragon"},
                                         {"text": "ok"}]}, ctx())  # fmt: skip
    assert "<script>x" not in sc.html and "&lt;script&gt;" in sc.html
    assert 'data-icon="dragon"' not in sc.html


@pytest.mark.parametrize(("name", "params", "msg"), [
    ("nope", {}, "unknown template"),
    ("steps", {"steps": [{"label": "only one"}]}, "steps"),
    ("compare", {"left": {"label": "A"}, "right": {"label": "B"}, "colour": "teal"}, "colour"),
    ("hub", {"center": {}, "spokes": [{"label": "a"}, {"label": "b"}]}, "label or an entity"),
    ("stat", {"label": "policy documents"}, "value"),  # required field missing
])  # fmt: skip
def test_validation_errors_are_specific(name, params, msg):
    with pytest.raises(T.TemplateError, match=msg):
        T.validate(name, params)


def test_prompt_round_trip_and_free_form_is_not_a_template():
    p = T.to_prompt("stat", {"value": "3×", "label": "faster"})
    assert p.startswith("@template stat\n") and T.parse(p) == ("stat", {"value": "3×", "label": "faster"})
    assert T.parse("A hub diagram with Kafka in the middle") is None
    with pytest.raises(T.TemplateError, match="not valid JSON"):
        T.parse("@template stat\n{oops")


def test_code_template_highlights_syntax_and_lines():
    sc = T.build("code", {"filename": "A.java", "lang": "java", "lines": ["public class A {", '  String s = "x"; // hi',
                          "}"], "highlights": [{"lines": [2], "kind": "bad"}]}, ctx())  # fmt: skip
    assert '<span class="kw">public</span>' in sc.html and '<span class="str">&quot;x&quot;</span>' in sc.html
    assert 'class="lnb bad" id="lb1"' in sc.html and "tl.to('#lb1'" in sc.js


def test_stat_counts_up_to_the_value():
    sc = T.build("stat", {"value": "50,000", "label": "docs"}, ctx())
    assert re.search(r"tl\.to\(o, \{v:50000\.0", sc.js) and "toLocaleString" in sc.js


# ---------------------------------------------------------------- planner integration

SG = {"summary": "x", "entities": [{"id": "robin", "label": "Robin", "icon": "user-round"}]}


def test_planner_template_becomes_the_canonical_prompt_and_brief_a_note():
    shot = {"from_segment": 1, "to_segment": 1, "visual_type": "code_animation", "theme": "tech",
            "prompt": "two worlds of AI", "template": {"name": "compare", "params": {
                "left": {"label": "World 1"}, "right": {"label": "World 2"}}}}  # fmt: skip
    plan = validate_plan({"style_guide": SG, "shots": [shot]}, 1, ["code_animation"], False)
    built = build_shots(plan, [{"n": 1, "start_ms": 0, "end_ms": 900, "text": "x"}],
                        [{"w": "x", "start_ms": 0, "end_ms": 900}], 1000)  # fmt: skip
    assert T.parse(built[0]["prompt"])[0] == "compare" and "brief: two worlds of AI" in built[0]["notes"]


def test_planner_rejects_invalid_template_params():
    shot = {"from_segment": 1, "to_segment": 1, "visual_type": "code_animation", "theme": "tech",
            "prompt": "a precise brief", "template": {"name": "steps", "params": {"steps": []}}}  # fmt: skip
    with pytest.raises(PlanError, match="template steps"):
        validate_plan({"style_guide": SG, "shots": [shot]}, 1, ["code_animation"], False)


def test_planner_prompt_lists_every_template():
    from app.services.planner.prompt import system_prompt

    sp = system_prompt()
    assert "{templates}" not in sp and all(f"- {n}:" in sp for n in T.TEMPLATES)
    json.loads(json.dumps(T.TEMPLATES["flow"].example))  # examples are plain JSON


def test_small_overshoots_are_trimmed_not_rejected():
    m = T.validate("scenario", {"persona": {"name": "Robin"}, "badge": "Java is more than enough for this",
                                "items": [{"label": f"item {k}"} for k in range(5)]})  # fmt: skip
    assert len(m.items) == 3 and len(m.badge) <= 28 and m.badge.endswith("…")


def test_flow_accepts_zero_based_actor_numbers():
    m = T.validate("flow", {"actors": [{"label": "App"}, {"label": "LLM"}],
                            "messages": [{"from": 0, "to": 1, "label": "prompt"},
                                         {"from": 1, "to": 0, "label": "answer", "kind": "response"}]})  # fmt: skip
    assert [(x.src, x.to) for x in m.messages] == [(1, 2), (2, 1)]


def test_converter_asks_for_variety_and_maps_content_shape_to_templates():
    from app.services.planner import templatize

    sp = templatize.system_prompt()
    assert "VARIETY IS REQUIRED" in sp and "→ timeline" in sp and "→ steps" in sp
    assert "{templates}" not in sp and "{icons}" not in sp


@pytest.mark.parametrize("n", [2, 3, 4, 5, 6])
def test_hub_spokes_never_overlap_the_centre_or_each_other_in_landscape(n):
    spokes = [{"label": f"spoke {k}", "icon": "bot"} for k in range(n)]
    sc = T.build("hub", {"title": "t", "center": {"label": "Hub"}, "spokes": spokes}, ctx())
    pos = {
        m[0]: (float(m[1]), float(m[2]))
        for m in re.findall(r'id="(n\d|hub)" style="left:(\d+)px;top:(\d+)px', sc.html)
    }
    half = {"hub": (190, 130)}  # rendered half-sizes (centre card, normal and compact spokes)
    spoke_half = (130, 72) if n >= 5 else (140, 95)
    ids = list(pos)
    for i, a in enumerate(ids):
        for b in ids[i + 1 :]:
            (ax, ay), (bx, by) = pos[a], pos[b]
            (aw, ah), (bw, bh) = half.get(a, spoke_half), half.get(b, spoke_half)
            assert abs(ax - bx) >= aw + bw or abs(ay - by) >= ah + bh, (a, b, pos[a], pos[b])


def test_long_code_stays_readable_and_clear_of_the_face_cam_zone():
    lines = [f"  line {k} = call(x);" for k in range(14)]
    sc = T.build("code", {"title": "t", "filename": "A.java", "lang": "java", "lines": lines}, ctx())
    fs = int(re.search(r'vsc-body" style="font-size:(\d+)px', sc.html).group(1))
    win_w = float(re.search(r'id="win" style="width:(\d+)px', sc.html).group(1))
    assert fs >= T.MIN_PX and 120 + win_w <= 1498 - 24  # left of the face-cam zone (x 1498)
    short = T.build("code", {"filename": "A.java", "lang": "java", "lines": lines[:6]}, ctx())
    assert "font-size:30px" in short.html and "width:1680px" in short.html  # short code keeps the full box


def test_every_scene_scales_an_overflowing_block_back_into_its_box():
    for name, tpl in T.TEMPLATES.items():
        sc = T.build(name, tpl.example, ctx(**SHORT))
        assert sc.js.startswith(T.FIT_BOX_JS) and "ct.children.length === 1" in sc.js, name


SERVER = ["from mcp.server import Server", "", 'app = Server("document-search")', "", "@app.list_tools()",
          "async def list_tools():", "    return []"]  # fmt: skip


def test_ide_types_only_the_new_lines_like_a_real_editor():
    """A live demo shot: earlier lines are already in the file, this shot's lines are typed character by character
    (indentation appears at once), with a caret, the unsaved dot, then the terminal command and its output."""
    p = {"project": "mcp-demo", "files": ["server.py", "requirements.txt"], "file": "server.py", "lang": "python",
         "lines": SERVER, "type_from": 5, "terminal": [{"text": "pip install mcp", "kind": "cmd"},
         {"text": "Successfully installed mcp", "kind": "ok"}], "note": "Step 1 · declare tools"}  # fmt: skip
    sc = T.build("ide", p, ctx())
    check(sc)
    typed = re.findall(r'class="ln tp-ln ty" id="cl(\d+)"', sc.html)
    assert typed == ["4", "5", "6"]  # lines 5–7 (1-based) are typed in this shot
    assert '<span class="ln tp-ln" id="cl0">' in sc.html and "Server</span>" in sc.html  # already written
    line6 = re.search(r'id="cl5">(.*?)<span class="car"', sc.html).group(1)
    assert "<b>a</b><b>s</b><b>y</b><b>n</b><b>c</b>" in line6  # typed per character, keyword-coloured
    line7 = re.search(r'id="cl6">(.*?)<span class="car"', sc.html).group(1)
    assert re.search(r"</span>    <span", line7)  # indentation is not typed
    assert "tl.set('#cl4', {display:'block'}" in sc.js and "stagger:" in sc.js and "#dirty" in sc.js
    assert "PS C:\dev\mcp-demo&gt; " in sc.html and "#t0 b" in sc.js  # the command is typed after the prompt
    assert sc.html.index("requirements.txt") and "EXPLORER" in sc.html and "Step 1 · declare tools" in sc.html
    assert "Visual Studio Code" in sc.html and "✕" in sc.html  # Windows title bar, controls on the right
    # typing finishes inside the shot: last typed char + the terminal command before the end
    starts = [float(x) for x in re.findall(r"\}, ([\d.]+)\);", sc.js)]
    assert max(starts) < 6.0


def test_ide_scrolls_to_what_is_typed_and_keeps_shorts_clear_of_the_face():
    long_file = [f"line_{k} = {k}" for k in range(1, 41)]
    sc = T.build("ide", {"file": "app.py", "lang": "python", "lines": long_file, "type_from": 38}, ctx())
    assert 'id="cl39"' in sc.html and 'id="cl0"' not in sc.html  # the end of the file is on screen
    short = T.build(
        "ide",
        {"file": "app.py", "lang": "python", "lines": SERVER},
        ctx(w=972, h=1368, short=True, zones=[{"name": "face", "x": 0, "y": 880, "w": 972, "h": 488}]),
    )
    assert "EXPLORER" not in short.html  # no room for the sidebar on a phone
    top, height = map(
        int,
        re.search(r'id="win" style="left:\d+px;top:(\d+)px;width:\d+px;height:(\d+)px', short.html).groups(),
    )
    assert top + height <= 880 - 24


def test_chat_types_sends_calls_the_tool_and_streams_the_answer():
    p = T.TEMPLATES["chat"].example
    sc = T.build("chat", p, ctx(words=[{"w": "calls", "t": 2.0}, {"w": "answer", "t": 3.5}]))
    check(sc)
    assert "Search my documents" in sc.html and "search_documents" in sc.html and "running…" in sc.html
    assert "#field b" in sc.js and "#um" in sc.js and "#call" in sc.js and "#ai .w" in sc.js
    # the conversation stays left of the face-cam circle
    pad = int(re.search(r'class="chat-main" style="padding-right:(\d+)px"', sc.html).group(1))
    assert 1920 - 40 - pad <= 1498


def test_demo_pass_rewrites_only_demo_shots_as_one_session():
    from types import SimpleNamespace

    from app.models import ShotState
    from app.services.planner import demo, has_demo

    class FakeDB:
        def refresh(self, s):
            pass

        def commit(self):
            pass

    def shot(i, state=ShotState.planned, vt="code_animation", prompt="a brief"):
        return SimpleNamespace(index=i, state=state, visual_type=vt, prompt=prompt, notes="", error=None)

    shots = [shot(1), shot(2, vt="text_card", prompt="chapter card"), shot(3, ShotState.accepted), shot(4)]
    ide = {"name": "ide", "params": {"file": "server.py", "lang": "python", "lines": SERVER, "type_from": 1}}
    reply = {
        "demo": [
            {"index": 1, "template": ide},
            {"index": 2, "template": ide},
            {"index": 3, "template": ide},  # approved by the creator: kept
            {"index": 4, "template": {"name": "ide", "params": {"lines": []}}},  # invalid: kept
            {"index": 9, "template": ide},  # not a shot
            {"index": 1, "template": {"name": "hub", "params": {}}},
        ]
    }  # only ide/chat here
    assert demo.apply(FakeDB(), shots, reply) == 2
    assert T.parse(shots[0].prompt)[0] == "ide" and "brief: a brief" in shots[0].notes
    assert shots[1].visual_type == "code_animation" and T.parse(shots[1].prompt)[0] == "ide"
    assert shots[2].prompt == "a brief" and shots[3].prompt == "a brief"
    assert "VERBATIM" in demo.system_prompt() and "type_from" in demo.system_prompt()
    assert has_demo("Okay let's build something real") and has_demo("```python\nx = 1\n```")
    assert not has_demo("Why Java developers do not need to switch to another language.")


def test_ide_accepts_a_single_highlight_line_and_long_files():
    lines = [f"x{k} = {k}" for k in range(60)]
    m = T.validate(
        "ide", {"file": "a.py", "lines": lines, "type_from": 45, "highlights": [{"line": 50, "on": "x"}]}
    )
    assert m.highlights[0].lines == [50] and len(m.lines) == 60


def test_ide_terminal_keeps_history_and_types_only_this_shots_commands():
    term = [{"text": "pip install mcp", "kind": "cmd"}, {"text": "Successfully installed mcp", "kind": "ok"},
            {"text": "python server.py", "kind": "cmd"}]  # fmt: skip
    sc = T.build(
        "ide",
        {"file": "server.py", "lang": "python", "lines": SERVER, "terminal": term, "term_from": 3},
        ctx(),
    )
    assert (
        'class="tl cmd old" id="t0"' in sc.html and "pip install mcp<span" in sc.html
    )  # history, not re-typed
    assert 'class="tl ok old" id="t1"' in sc.html
    assert "#t0 b" not in sc.js and "#t2 b" in sc.js and "<b>p</b><b>y</b>" in sc.html


def test_flow_has_numbered_steps_detail_lines_and_devices():
    """Flow mode draws actors as devices, numbers every step and shows the detail line; many rows under a title
    get tighter labels and stay inside the frame."""
    params = {"title": "What happens when you press Enter",
              "actors": [{"label": "You", "icon": "user-round"}, {"label": "App", "icon": "app-window"},
                         {"label": "API", "icon": "server"}, {"label": "Model", "icon": "brain"}],
              "messages": [{"from": 1, "to": 2, "label": "press Enter", "sub": "your message"},
                           {"from": 2, "to": 3, "label": "POST /chat"}, {"from": 3, "to": 4, "label": "tokens"},
                           {"from": 4, "to": 3, "label": "next token", "kind": "response"},
                           {"from": 3, "to": 2, "label": "stream", "kind": "response"}]}  # fmt: skip
    sc = T.build("flow", params, ctx(**{**LONG, "zones": []}))
    assert all(f'id="sn{k}"' in sc.html and f">{k + 1}</div>" in sc.html for k in range(5))
    assert "<small>your message</small>" in sc.html
    for kind in ("person", "win", "rack", "tile"):
        assert f"tp-dev {kind}" in sc.html
    assert "tp-msg request tight" in sc.html  # 5 rows under a title: compact labels
    lows = [float(y) for y in re.findall(r'class="lifed" id="lfd\d" x1="[\d.]+" y1="[\d.]+" x2="[\d.]+" y2="([\d.]+)"',
                                         sc.html)]  # fmt: skip
    box_h = T.Ctx(**{**LONG, "zones": []}, duration=6, words=[]).box(True)[3]
    assert lows and max(lows) <= box_h


def test_template_shots_render_in_their_own_mode():
    from types import SimpleNamespace

    from app.services.generation import _template_theme

    assert (
        _template_theme(SimpleNamespace(theme="flow")) == "flow"
    )  # was always "tech": flow scenes lost the look
    assert _template_theme(SimpleNamespace(theme="tech")) == "tech"
    assert _template_theme(SimpleNamespace(theme="story")) == "tech"


def test_blueprint_css_only_touches_the_flow_diagram():
    """The flow-mode stylesheet also loads for steps / hub / compare scenes in a flow project: its rules must target
    only the sequence diagram (they once shrank every steps card into a 34 px step circle and hid other wires)."""
    from pathlib import Path

    css = (Path(T.__file__).parent / "themes" / "modes" / "flow.css").read_text("utf-8")
    blueprint = css.split("blueprint look", 1)[1]
    assert "svg.tp-svg" not in blueprint and re.search(r"\.tp-step\b(?!no)", blueprint) is None
    flow = T.build("flow", {"actors": [{"label": "A"}, {"label": "B"}], "messages": [{"from": 1, "to": 2, "label": "x"}]},
                   ctx(**{**LONG, "zones": []}))  # fmt: skip
    assert 'class="tp-svg tp-seq"' in flow.html and 'class="tp-stepno request"' in flow.html
    steps = T.build("steps", {"steps": [{"label": "One"}, {"label": "Two"}, {"label": "Three"}]}, ctx(**LONG))
    assert "tp-seq" not in steps.html and "tp-stepno" not in steps.html


def test_a_long_stat_value_is_drawn_smaller_not_cut():
    sc = T.build("stat", {"value": "OAI-SearchBot", "label": "OpenAI's own crawler"}, ctx())
    assert "OAI-SearchBot<" in sc.html and "…" not in sc.html
    size = int(re.search(r'id="v" style="font-size:(\d+)px', sc.html).group(1))
    assert size < 260 and size * 0.5 * len("OAI-SearchBot") <= 1920 - 240
    assert "font-size:260px" in T.build("stat", {"value": "3×", "label": "faster"}, ctx()).html


def test_hinglish_cues_match_devanagari_words():
    b = T.Beats(
        ctx([{"w": "मान", "t": 0.2}, {"w": "लो,", "t": 0.5}, {"w": "तिल", "t": 1.4}, {"w": "है.", "t": 1.8}])
    )
    assert b.at("तिल", 0, 1) == round(
        1.4 - 0.12, 2
    )  # the matra-bearing word is kept, not stripped to nothing
    assert b.at("लो", 0, 1) == round(0.5 - 0.12, 2)
