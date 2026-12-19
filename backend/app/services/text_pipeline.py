"""FakeShield Backend — Text Credibility Pipeline.

Scores a passage for signs of misinformation with explainable, deterministic
checks, and (optionally) real fact-checks:

1. Known debunked claims: a curated list of widely fact-checked falsehoods.
2. Fact-check lookup (optional): Google Fact Check Tools API, when
   FACTCHECK_API_KEY is set. Published ratings from fact-checkers such as
   PolitiFact or AFP move the score and are cited by name.
3. Writing style: sensational phrases, ALL-CAPS shouting, stacked
   exclamation marks, urgency ("share before it's deleted").
4. Sourcing: links, "according to", named organisations (spaCy NER when the
   model is installed), quotes and specific figures.

The result is a *credibility score* (1.0 = reads as credible, 0.0 = reads as
misinformation) with a reason for every check that moved it. The same text
always gets the same score.
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Optional

import httpx

from app.config import get_settings

logger = logging.getLogger(__name__)

PIPELINE_VERSION = "text-2"

_nlp = None  # spaCy model, loaded at startup if available

# Widely fact-checked false claims: regex → short correction.
KNOWN_FALSE_CLAIMS: dict[str, str] = {
    r"\b5g\b.*\b(covid\w*|corona\w*|virus\w*|cancer|kills?|causes?|spread\w*)\b|\b(covid\w*|corona\w*|virus\w*)\b.*\b5g\b":
        "WHO and national health agencies have found no link between 5G and COVID-19 or other illness.",
    r"\bflat earth\b|\bearth is flat\b":
        "Earth's roughly spherical shape is confirmed by satellite imagery, physics and navigation.",
    r"\bmicro ?chips?\b.*\bvaccines?\b|\bvaccines?\b.*\bmicro ?chips?\b":
        "No vaccine contains a microchip; the ingredients are published and independently tested.",
    r"\bvaccines?\b.*\bcause[sd]?\b.*\bautism\b":
        "Large studies covering millions of children find no link between vaccines and autism.",
    r"\bclimate change\b.*\b(hoax|scam|fake)\b|\bclimate hoax\b":
        "The scientific consensus, including NASA and the IPCC, is that recent warming is real and human-caused.",
    r"\bmoon landings?\b.*\b(fake|faked|staged|hoax)\b":
        "The Apollo landings are backed by returned samples, retroreflectors and independent tracking.",
    r"\bchemtrails?\b":
        "Contrails are condensed water vapour; studies find no evidence of a secret spraying programme.",
    r"\bdrink(ing)?\b.*\bbleach\b|\bbleach\b.*\b(cure|kills? (the )?virus)\b":
        "Health agencies warn that drinking bleach is dangerous and cures nothing.",
}
_COMPILED_CLAIMS = [(re.compile(p, re.IGNORECASE | re.DOTALL), c) for p, c in KNOWN_FALSE_CLAIMS.items()]

SENSATIONAL_PHRASES = (
    "breaking:", "exposed:", "they don't want you to know", "what they don't want you to know",
    "mainstream media won't", "media won't tell you", "share before", "before it's deleted",
    "before it gets deleted", "100% proven", "scientists baffled", "doctors hate", "miracle cure",
    "this changes everything", "shocking truth", "wake up", "you won't believe", "banned video",
    "the truth about", "cover-up", "cover up", "secret cure", "big pharma",
)

_SOURCE_PATTERNS = (
    re.compile(r"https?://\S+", re.IGNORECASE),
    re.compile(r"\baccording to\b", re.IGNORECASE),
    re.compile(r"\b(study|report|survey|paper)\b.{0,40}\b(published|released|found)\b", re.IGNORECASE),
    re.compile(r"\b(said|told|stated|announced)\b", re.IGNORECASE),
    re.compile(r"[\"“][^\"”]{12,}[\"”]"),
)

# Fact-checker verdict words, roughly from most to least false.
_FALSE_RATINGS = ("false", "fake", "pants on fire", "incorrect", "fabricated", "hoax", "baseless", "no evidence", "wrong", "debunked")
_MIXED_RATINGS = ("misleading", "mostly false", "half true", "mixed", "partly false", "missing context", "exaggerated", "unproven", "satire")
_TRUE_RATINGS = ("true", "correct", "accurate", "mostly true")


def load_spacy_model(model_name: str = "en_core_web_sm"):
    """Load spaCy model at startup. Falls back gracefully."""
    global _nlp
    try:
        import spacy

        _nlp = spacy.load(model_name)
        logger.info("spaCy model loaded: %s", model_name)
    except (ImportError, OSError) as e:
        logger.warning("spaCy model '%s' not available: %s. Using regex fallback.", model_name, e)
        _nlp = None


async def analyze_text(text: str) -> dict:
    """Score a passage for credibility.

    Returns:
        dict with keys: confidence (credibility score, 0–1), reasons
        (list[str]), entities (list), claims_checked (int), signals (dict).
    """
    loop = asyncio.get_running_loop()
    entities = await loop.run_in_executor(None, _run_ner, text)
    style = analyze_style(text, entities)
    claims = check_known_claims(text)
    factcheck = await lookup_fact_checks(text)

    score = style["score"]
    reasons = list(claims["reasons"]) + list(factcheck["reasons"]) + list(style["reasons"])

    if claims["matches"]:
        score = min(score, 0.25) - 0.08 * (len(claims["matches"]) - 1)
    if factcheck["verdict"] == "false":
        score = min(score, 0.15)
    elif factcheck["verdict"] == "mixed":
        score = min(score, 0.45)
    elif factcheck["verdict"] == "true" and not claims["matches"]:
        score = max(score, 0.8)

    score = round(max(0.02, min(0.98, score)), 4)
    return {
        "confidence": score,
        "reasons": reasons,
        "entities": entities,
        "claims_checked": len(claims["matches"]) + factcheck["reviews_found"],
        "signals": {
            "pipeline": PIPELINE_VERSION,
            "style": style["signals"],
            "known_claims": len(claims["matches"]),
            "factcheck": factcheck["verdict"],
            "factcheck_enabled": factcheck["enabled"],
        },
    }


# ── Known claims ──────────────────────────────────────────────────────

def check_known_claims(text: str) -> dict:
    matches = [correction for pattern, correction in _COMPILED_CLAIMS if pattern.search(text)]
    return {
        "matches": matches,
        "reasons": [f"Matches a widely debunked claim. {c}" for c in matches],
    }


# ── Style and sourcing ────────────────────────────────────────────────

def analyze_style(text: str, entities: Optional[list[dict]] = None) -> dict:
    """Deterministic writing-style and sourcing checks."""
    entities = entities or []
    lower = text.lower()
    reasons: list[str] = []
    score = 0.6

    sensational = [p for p in SENSATIONAL_PHRASES if p in lower]
    if sensational:
        score -= min(0.12 * len(sensational), 0.36)
        quoted = ", ".join(f'"{p.rstrip(":")}"' for p in sensational[:3])
        reasons.append(f"Sensational or urgent phrasing: {quoted}.")

    letters = [c for c in text if c.isalpha()]
    caps_ratio = (sum(c.isupper() for c in letters) / len(letters)) if letters else 0.0
    if len(letters) >= 40 and caps_ratio > 0.35:
        score -= 0.12
        reasons.append(f"{round(caps_ratio * 100)}% of letters are capitals, a shouting style common in viral hoaxes.")

    exclaims = text.count("!")
    if exclaims >= 3 or "!!" in text:
        score -= 0.08
        reasons.append(f"{exclaims} exclamation marks, which credible reporting rarely uses.")

    source_hits = sum(1 for p in _SOURCE_PATTERNS if p.search(text))
    orgs = [e for e in entities if e.get("label") in ("ORG", "GPE", "PERSON")]
    has_figures = bool(re.search(r"\b\d+(\.\d+)?\s?(%|percent|million|billion|crore|lakh)\b", lower))

    if source_hits >= 2 or (source_hits and orgs):
        score += 0.15
        reasons.append("Cites sources or attributes statements (links, quotes, \"according to\").")
    elif source_hits == 1:
        score += 0.07
        reasons.append("Contains some attribution, but little detail about where the claims come from.")
    elif len(text) > 120:
        score -= 0.1
        reasons.append("Makes claims without citing any source or attributing them to anyone.")

    if orgs:
        names = ", ".join(dict.fromkeys(e["text"] for e in orgs))
        reasons.append(f"Named people, organisations or places: {names[:120]}.")
    if has_figures and source_hits:
        score += 0.03

    if not reasons:
        reasons.append("No warning signs in the wording, but style alone cannot confirm the facts.")

    return {
        "score": score,
        "reasons": reasons,
        "signals": {
            "sensational_phrases": len(sensational),
            "caps_ratio": round(caps_ratio, 3),
            "exclamations": exclaims,
            "source_signals": source_hits,
            "named_entities": len(entities),
        },
    }


def _run_ner(text: str) -> list[dict]:
    """Synchronous spaCy NER extraction (empty list when spaCy is absent)."""
    if _nlp is None:
        return []
    doc = _nlp(text)
    return [
        {"text": ent.text, "label": ent.label_, "start": ent.start_char, "end": ent.end_char}
        for ent in doc.ents
    ]


# ── Google Fact Check Tools API (optional) ────────────────────────────

FACTCHECK_URL = "https://factchecktools.googleapis.com/v1alpha1/claims:search"


def classify_rating(rating: str) -> str:
    r = rating.lower()
    if any(w in r for w in _MIXED_RATINGS):
        return "mixed"
    if any(w in r for w in _FALSE_RATINGS):
        return "false"
    if any(w in r for w in _TRUE_RATINGS):
        return "true"
    return "unknown"


def _query_from_text(text: str) -> str:
    first = re.split(r"(?<=[.!?])\s+", text.strip(), maxsplit=1)[0]
    words = re.findall(r"[\w'-]+", first)
    return " ".join(words[:18])


async def lookup_fact_checks(text: str, client: Optional[httpx.AsyncClient] = None) -> dict:
    """Search published fact-checks for the passage's main claim."""
    settings = get_settings()
    empty = {"verdict": None, "reasons": [], "reviews_found": 0, "enabled": bool(settings.factcheck_api_key)}
    if not settings.factcheck_api_key:
        return empty

    query = _query_from_text(text)
    if len(query) < 8:
        return empty

    params = {"query": query, "key": settings.factcheck_api_key, "languageCode": "en", "pageSize": 5}
    try:
        if client is None:
            async with httpx.AsyncClient(timeout=4.0) as c:
                resp = await c.get(FACTCHECK_URL, params=params)
        else:
            resp = await client.get(FACTCHECK_URL, params=params)
        resp.raise_for_status()
        data = resp.json()
    except (httpx.HTTPError, ValueError) as e:
        logger.warning("Fact-check lookup failed (non-fatal): %s", e)
        return empty

    reviews = []
    for claim in data.get("claims", []):
        for review in claim.get("claimReview", []):
            rating = review.get("textualRating", "")
            publisher = (review.get("publisher") or {}).get("name") or "A fact-checker"
            reviews.append((classify_rating(rating), rating, publisher))

    if not reviews:
        return {**empty, "reasons": ["No published fact-checks found for this claim."]}

    counts = {k: sum(1 for r in reviews if r[0] == k) for k in ("false", "mixed", "true")}
    verdict = max(counts, key=counts.get) if any(counts.values()) else None
    top = next((r for r in reviews if r[0] == verdict), reviews[0])
    reason = f'{top[2]} rated a matching claim "{top[1]}".'
    if len(reviews) > 1:
        reason += f" {len(reviews)} related fact-checks found."
    return {"verdict": verdict, "reasons": [reason], "reviews_found": len(reviews), "enabled": True}
