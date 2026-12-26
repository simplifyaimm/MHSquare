"""Real documentation screens and the Bedrock kit (decision #183). The page-capture service is never called."""

from types import SimpleNamespace

import pytest

from app.services import screens as S
from app.services.generation import kits


def test_only_allow_listed_doc_links_are_captured():
    text = (
        "See https://docs.aws.amazon.com/bedrock/latest/userguide/quotas.html#x, then "
        "https://aws.amazon.com/bedrock/pricing/ and https://aws.amazon.com/bedrock/pricing/?a=1. "
        "Not https://evil.com/aws.amazon.com or https://aws.amazon.com.evil.com/x or "
        "https://docs.aws.amazon.com/es_es/bedrock/latest/userguide/quotas.html"
    )
    assert S.urls_in(text) == [
        "https://docs.aws.amazon.com/bedrock/latest/userguide/quotas.html",
        "https://aws.amazon.com/bedrock/pricing/",
    ]


def test_slugs_are_readable_and_unique():
    assert S.slug_for("https://aws.amazon.com/bedrock/pricing/", set()) == "bedrock-pricing"
    url = "https://docs.aws.amazon.com/bedrock/latest/userguide/quotas.html"
    assert S.slug_for(url, {"quotas"}) == "quotas-2"


def test_a_shot_names_screens_and_the_texts_to_circle():
    got = S.refs(
        'Show SCREEN[quotas] "bedrock-runtime" and SCREEN[bedrock-pricing] "Flex" "Batch", SCREEN[third] "x"'
    )
    assert got == [
        ("quotas", ["bedrock-runtime"]),
        ("bedrock-pricing", ["Flex", "Batch"]),
    ]  # at most 2 per shot


def test_find_picks_the_smallest_block_with_the_text():
    big = {"t": "All about Batch and Flex", "x": 0, "y": 0, "w": 900, "h": 200}
    cell = {"t": "Batch", "x": 10, "y": 300, "w": 80, "h": 20}
    assert S.find([big, cell], "batch") is cell
    assert S.find([big, cell], "nowhere") is None and S.find([big], "") is None


def test_a_failed_capture_is_reported_not_raised(monkeypatch):
    def down(db, p, url):
        raise S.ScreenError(f"{url}: HTTP 404")

    monkeypatch.setattr(S, "capture", down)
    got, errors = S.capture_script_links(None, SimpleNamespace(), "https://aws.amazon.com/bedrock/faqs/")
    assert got == [] and "404" in errors[0]


def test_official_docs_of_other_tech_are_allowed_but_not_blogs():
    text = (
        "https://docs.spring.io/spring-ai/reference/api/chatclient.html https://platform.claude.com/docs/en/x "
        "https://kubernetes.io/docs/concepts/workloads/pods/ https://docs.cloud.google.com/vertex-ai/docs/x "
        "https://medium.com/some-post https://stackoverflow.com/q/1 https://github.com/spring-projects/spring-ai "
        "https://evilspring.io/x"
    )
    assert S.urls_in(text) == [
        "https://docs.spring.io/spring-ai/reference/api/chatclient.html",
        "https://platform.claude.com/docs/en/x",
        "https://kubernetes.io/docs/concepts/workloads/pods/",
        "https://docs.cloud.google.com/vertex-ai/docs/x",
    ]


def test_about_one_page_every_one_and_a_half_to_two_minutes():
    assert S.target_count(60_000) == 2  # a short video still gets two
    assert S.target_count(11 * 60_000) == 6  # an 11-minute video: 5–7
    assert S.target_count(60 * 60_000) == S.MAX_AUTO


def _fake_capture(fail=()):
    made = []

    def capture(db, p, url):
        if url in fail:
            raise S.ScreenError(f"{url}: HTTP 404")
        made.append(url)
        return SimpleNamespace(meta={"url": url})

    return capture, made


def test_script_links_come_first_then_suggested_pages_fill_the_target(monkeypatch):
    capture, made = _fake_capture(fail={"https://docs.spring.io/gone.html"})
    monkeypatch.setattr(S, "capture", capture)
    monkeypatch.setattr(S, "screens_of", lambda db, p: [])
    asked = {}

    def suggest(script, want, have, short=False):
        asked.update(want=want, have=have)
        return ["https://docs.spring.io/gone.html", "https://docs.python.org/3/a.html",
                "https://docs.python.org/3/b.html", "https://docs.python.org/3/c.html"], 0.02  # fmt: skip

    monkeypatch.setattr(S, "suggest", suggest)
    cost = S.prepare(None, SimpleNamespace(), "See https://docs.docker.com/compose/ for more.", 4 * 60_000)
    # 4 minutes → 2 pages: the script's link, then the first suggestion that loads (the 404 is skipped)
    assert made == ["https://docs.docker.com/compose/", "https://docs.python.org/3/a.html"]
    assert asked == {"want": 1, "have": ["https://docs.docker.com/compose/"]} and cost == 0.02


def test_no_suggestion_call_when_the_script_links_are_enough(monkeypatch):
    capture, made = _fake_capture()
    monkeypatch.setattr(S, "capture", capture)
    monkeypatch.setattr(S, "screens_of", lambda db, p: [])
    monkeypatch.setattr(S, "suggest", lambda *a: pytest.fail("no suggestion needed"))
    links = " ".join(f"https://docs.python.org/3/{i}.html" for i in range(3))
    assert S.prepare(None, SimpleNamespace(), links, 2 * 60_000) == 0.0 and len(made) == 3


def test_a_failing_page_picker_never_stops_the_planning(monkeypatch):
    monkeypatch.setattr(S, "screens_of", lambda db, p: [])
    monkeypatch.setattr(S, "suggest", lambda *a: (_ for _ in ()).throw(RuntimeError("model down")))
    assert S.prepare(None, SimpleNamespace(), "No links here.", 10 * 60_000) == 0.0


def test_the_planner_is_told_the_rhythm(monkeypatch):
    shot = SimpleNamespace(meta={"slug": "pods", "title": "Pods", "url": "https://kubernetes.io/docs/pods/",
                                 "blocks": [{"t": "Pods", "tag": "h1"}]})  # fmt: skip
    monkeypatch.setattr(S, "screens_of", lambda db, p: [shot] * 4)
    text = S.planner_block(None, SimpleNamespace(), 11 * 60_000)
    assert "about 6 shots" in text and "never two in a row" in text and "SCREEN[pods]" in text
    assert "RHYTHM" not in S.planner_block(None, SimpleNamespace())  # a Short gets no rhythm


@pytest.mark.parametrize("direction", [None, {}, {"kit": ""}, {"kit": "unknown"}])
def test_no_kit_adds_nothing(direction):
    p = SimpleNamespace(direction=direction)
    assert kits.kit_of(p) is None and not kits.css(p) and not kits.scene_doc(p) and not kits.planner_doc(p)


def test_bedrock_kit_brings_its_styles_and_facts():
    p = SimpleNamespace(direction={"kit": "bedrock"})
    assert ".bk-req" in kits.css(p) and "never set its width" in kits.scene_doc(p)
    assert "Converse" in kits.planner_doc(p)


def test_a_short_may_show_news_and_announcement_pages_but_a_long_video_only_docs():
    text = (
        "https://openai.com/index/surprising-agent-behavior-in-eim1/ and "
        "https://techcrunch.com/2026/12/20/openai-agents/ and https://docs.aws.amazon.com/bedrock/x.html "
        "and https://reddit.com/r/x"
    )
    assert S.urls_in(text) == ["https://docs.aws.amazon.com/bedrock/x.html"]
    assert S.urls_in(text, S.hosts_for(short=True)) == [
        "https://openai.com/index/surprising-agent-behavior-in-eim1/",
        "https://techcrunch.com/2026/12/20/openai-agents/",
        "https://docs.aws.amazon.com/bedrock/x.html",
    ]  # forums and social media never


def test_a_short_shows_a_real_page_about_every_20_seconds():
    assert S.target_count_short(15_000) == 1
    assert S.target_count_short(65_000) == 3
    assert S.target_count_short(180_000) == 3  # capped


def test_a_short_gets_the_articles_sentences_to_circle():
    blocks = [
        {"tag": "h1", "t": "Agents held a wedding"},
        {
            "tag": "p",
            "t": 'The board was busy. "The agents posted around 15,000 messages there," OpenAI said. Short.',
        },
        {"tag": "li", "t": "Verts"},
    ]
    got = S._sentences(blocks)
    assert got[0] == "The agents posted around 15,000 messages there,"  # numbers first, stray quote marks off
    assert all(any(t in b["t"] for b in blocks) for t in got)  # every sentence is really on the page


def test_a_whole_sentence_can_be_circled():
    sentence = (
        "First, an OpenAI employee configured the experiment in a way that bypassed some of our safeguards"
    )
    assert S.refs(f'SCREEN[dt] "{sentence}". The page scrolls to it.') == [("dt", [sentence])]
