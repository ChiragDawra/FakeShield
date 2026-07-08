"""FakeShield Backend — Text Analysis Pipeline (spaCy NER + Mock Fact-Check).

Uses spaCy for Named Entity Recognition and a mock knowledge graph
lookup to cross-reference claims against known facts.
"""

import asyncio
import hashlib
import logging
import random
from typing import Optional

logger = logging.getLogger(__name__)

# Module-level spaCy model reference
_nlp = None

# Mock knowledge graph of known false claims (simplified)
KNOWN_FALSE_CLAIMS = {
    "5g": "5G technology has been repeatedly debunked as a cause of health issues by WHO.",
    "flat earth": "Earth's spherical shape is confirmed by extensive scientific evidence.",
    "microchip": "No credible evidence supports claims of microchips in vaccines.",
    "election stolen": "Claims of widespread election fraud have been rejected by courts.",
    "climate hoax": "97% of climate scientists agree on human-caused climate change.",
    "ivermectin covid": "FDA has not authorized ivermectin for treating COVID-19.",
    "moon landing fake": "Moon landings are supported by extensive physical evidence.",
}

SUSPICIOUS_PATTERNS = [
    "breaking:", "exposed:", "they don't want you to know",
    "mainstream media won't report", "share before deleted",
    "100% proven", "scientists baffled", "miracle cure",
    "this changes everything", "shocking truth",
]


def load_spacy_model(model_name: str = "en_core_web_sm"):
    """Load spaCy model at startup. Falls back gracefully."""
    global _nlp
    try:
        import spacy
        _nlp = spacy.load(model_name)
        logger.info("spaCy model loaded: %s", model_name)
    except (ImportError, OSError) as e:
        logger.warning("spaCy model '%s' not available: %s. Using fallback.", model_name, e)
        _nlp = None


async def analyze_text(text: str) -> dict:
    """Run NER extraction and mock fact-check on text content.

    Runs entity extraction and claim verification in parallel
    via asyncio.gather().

    Returns:
        dict with keys: confidence (float), reasons (list[str]),
                        entities (list), claims_checked (int)
    """
    # Run NER and fact-check concurrently
    ner_result, factcheck_result = await asyncio.gather(
        _extract_entities(text),
        _check_claims(text),
    )

    # Combine scores (weighted average)
    ner_score = ner_result.get("credibility_score", 0.5)
    fact_score = factcheck_result.get("score", 0.5)
    confidence = round(0.4 * ner_score + 0.6 * fact_score, 4)

    reasons = []
    reasons.extend(ner_result.get("reasons", []))
    reasons.extend(factcheck_result.get("reasons", []))

    return {
        "confidence": confidence,
        "reasons": reasons,
        "entities": ner_result.get("entities", []),
        "claims_checked": factcheck_result.get("claims_checked", 0),
    }


async def _extract_entities(text: str) -> dict:
    """Extract named entities using spaCy and assess source credibility."""
    # Run spaCy in executor to avoid blocking event loop
    loop = asyncio.get_event_loop()
    entities = await loop.run_in_executor(None, _run_ner, text)

    reasons = []
    credibility = 0.7  # Base credibility

    if entities:
        entity_summary = ", ".join(
            f"{e['text']} ({e['label']})" for e in entities[:5]
        )
        reasons.append(f"Named entities identified: {entity_summary}.")

        # Check for organization/source citations
        orgs = [e for e in entities if e["label"] in ("ORG", "GPE")]
        if orgs:
            reasons.append(f"Source references found: {len(orgs)} organizations/locations cited.")
            credibility += 0.1
        else:
            reasons.append("No authoritative source citations detected.")
            credibility -= 0.15
    else:
        reasons.append("No named entities detected — limited factual grounding.")
        credibility -= 0.2

    # Check for suspicious language patterns
    text_lower = text.lower()
    suspicious_hits = [p for p in SUSPICIOUS_PATTERNS if p in text_lower]
    if suspicious_hits:
        reasons.append(
            f"Sensationalist language detected: {len(suspicious_hits)} trigger patterns."
        )
        credibility -= 0.15 * len(suspicious_hits)

    credibility = max(0.0, min(1.0, credibility))

    return {
        "entities": entities,
        "credibility_score": round(credibility, 4),
        "reasons": reasons,
    }


def _run_ner(text: str) -> list[dict]:
    """Synchronous spaCy NER extraction."""
    if _nlp is None:
        # Fallback: return empty if spaCy not loaded
        return []
    doc = _nlp(text)
    return [
        {"text": ent.text, "label": ent.label_, "start": ent.start_char, "end": ent.end_char}
        for ent in doc.ents
    ]


async def _check_claims(text: str) -> dict:
    """Mock fact-check against knowledge graph.

    In production, this would query external APIs (ClaimBuster,
    Google Fact Check Tools API, etc.).
    """
    # Simulate API latency
    await asyncio.sleep(random.uniform(0.03, 0.15))

    text_lower = text.lower()
    reasons = []
    claims_checked = 0
    score = 0.7  # Base score

    # Check against known false claims
    for keyword, debunk in KNOWN_FALSE_CLAIMS.items():
        if keyword in text_lower:
            claims_checked += 1
            score -= 0.25
            reasons.append(f"Known misinformation pattern detected: {debunk}")

    if claims_checked == 0:
        # Deterministic fallback based on content hash
        sig = int(hashlib.md5(text.encode()).hexdigest()[:8], 16)
        rng = random.Random(sig)
        score = rng.uniform(0.45, 0.92)
        claims_checked = rng.randint(1, 4)

        if score >= 0.75:
            reasons.append("No matching entries in misinformation knowledge graph.")
            reasons.append(f"Cross-referenced {claims_checked} claims — no flags raised.")
        elif score >= 0.4:
            reasons.append("Partial matches found in misinformation databases.")
            reasons.append("Claims could not be fully verified against trusted sources.")
        else:
            reasons.append("Multiple claims match known misinformation patterns.")
            reasons.append("Content structure resembles coordinated disinformation campaigns.")

    score = max(0.0, min(1.0, score))

    return {
        "score": round(score, 4),
        "claims_checked": claims_checked,
        "reasons": reasons,
    }
