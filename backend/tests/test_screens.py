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


@pytest.mark.parametrize("direction", [None, {}, {"kit": ""}, {"kit": "unknown"}])
def test_no_kit_adds_nothing(direction):
    p = SimpleNamespace(direction=direction)
    assert kits.kit_of(p) is None and not kits.css(p) and not kits.scene_doc(p) and not kits.planner_doc(p)


def test_bedrock_kit_brings_its_styles_and_facts():
    p = SimpleNamespace(direction={"kit": "bedrock"})
    assert ".bk-req" in kits.css(p) and "never set its width" in kits.scene_doc(p)
    assert "Converse" in kits.planner_doc(p)
