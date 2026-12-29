import asyncio

import httpx
import pytest

from app.config import get_settings
from app.models.schemas import verdict_for
from app.services import text_pipeline
from app.services.text_pipeline import analyze_style, analyze_text, check_known_claims, classify_rating, lookup_fact_checks


def run(text):
    return asyncio.run(analyze_text(text))


def test_known_hoax_is_fake():
    result = run("BREAKING: 5G towers are spreading the coronavirus!!! Share before it's deleted, they don't want you to know.")
    assert verdict_for(result["confidence"]) == "fake"
    assert any("debunked" in r for r in result["reasons"])


def test_vaccine_microchip_claim_matches():
    assert check_known_claims("The new vaccines contain a microchip to track you")["matches"]


def test_unrelated_mentions_do_not_match():
    assert not check_known_claims("Telecom companies expanded 5G coverage to 40 new cities this year.")["matches"]


def test_sourced_news_scores_well():
    text = (
        'According to the Reserve Bank of India, inflation eased to 4.2 percent in November. '
        '"Food prices have cooled," the governor said at a press conference, citing a report published on Friday '
        "(https://rbi.org.in)."
    )
    result = run(text)
    assert verdict_for(result["confidence"]) == "real"


def test_shouting_and_exclamations_are_penalised():
    calm = analyze_style("The city council approved the new park budget after a long debate on Tuesday evening.")
    loud = analyze_style("THE CITY COUNCIL IS HIDING THE TRUTH ABOUT THE PARK BUDGET!!! WAKE UP PEOPLE!!!")
    assert loud["score"] < calm["score"]
    assert loud["signals"]["caps_ratio"] > 0.9


def test_unsourced_long_claim_is_not_rated_real():
    text = (
        "Drinking hot water every morning removes all toxins from the body and doctors have known this for decades "
        "but nobody talks about it because the hospitals would lose money if people knew."
    )
    assert verdict_for(run(text)["confidence"]) in ("inconclusive", "suspicious", "fake")


def test_deterministic():
    text = "Scientists announced a new battery chemistry that charges in five minutes."
    assert run(text)["confidence"] == run(text)["confidence"]


@pytest.mark.parametrize(
    "rating,expected",
    [("False", "false"), ("Pants on Fire!", "false"), ("Mostly False", "mixed"), ("Misleading", "mixed"), ("True", "true"), ("Mostly True", "true"), ("Needs context", "unknown")],
)
def test_classify_rating(rating, expected):
    assert classify_rating(rating) == expected


def test_fact_check_lookup_disabled_without_key(monkeypatch):
    monkeypatch.setattr(get_settings(), "factcheck_api_key", "")
    result = asyncio.run(lookup_fact_checks("Some claim about something important happening"))
    assert result["enabled"] is False and result["verdict"] is None


def test_fact_check_false_rating_drives_score(monkeypatch):
    monkeypatch.setattr(get_settings(), "factcheck_api_key", "test-key")

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["key"] == "test-key"
        return httpx.Response(200, json={"claims": [{"text": "x", "claimReview": [{"publisher": {"name": "PolitiFact"}, "textualRating": "False"}]}]})

    original = text_pipeline.lookup_fact_checks

    async def fake_lookup(text, client=None):
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await original(text, c)

    monkeypatch.setattr(text_pipeline, "lookup_fact_checks", fake_lookup)
    result = run("According to officials, the city council said the bridge will reopen in 2027 after repairs.")
    assert verdict_for(result["confidence"]) == "fake"
    assert any("PolitiFact" in r for r in result["reasons"])


def test_fact_check_network_error_is_non_fatal(monkeypatch):
    monkeypatch.setattr(get_settings(), "factcheck_api_key", "test-key")

    def boom(request):
        raise httpx.ConnectError("down")

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(boom)) as c:
            return await lookup_fact_checks("A claim that should be checked online somewhere", c)

    assert asyncio.run(go())["verdict"] is None
