# 🛡️ FakeShield

**Detect deepfakes & text misinformation at point of sharing.**

A Chrome Extension (Manifest V3) + async FastAPI backend with Redis caching. Every verdict comes with the plain-language reasons behind it, and the same input always gets the same answer.

---

## Architecture

```
┌─────────────────────┐     HTTPS POST      ┌──────────────────────┐
│   Chrome Extension   │ ──────────────────▶ │   FastAPI Backend    │
│   (Manifest V3)      │ ◀────────────────── │   (Async, Python)    │
│                       │     JSON Response   │                      │
│  • Context Menus      │                     │  • /v1/verify/image  │
│  • Overlay Injector   │                     │  • /v1/verify/text   │
│  • Local Storage      │                     │  • /health           │
└─────────────────────┘                     └──────────┬───────────┘
                                                        │
                                              ┌─────────▼─────────┐
                                              │      Redis 7      │
                                              │   (pHash Cache)   │
                                              │   24h TTL, LRU    │
                                              └───────────────────┘
```

## How it decides

### Images (`/v1/verify/image`)
FakeShield returns an **authenticity score** (1.0 = looks genuine, 0.0 = looks synthetic or manipulated) built from forensic checks:

| Check | What it looks for | Effect |
|-------|-------------------|--------|
| AI-generator metadata | Automatic1111/Forge `parameters`, ComfyUI `prompt`/`workflow`, InvokeAI metadata, IPTC `trainedAlgorithmicMedia`, generator names (Stable Diffusion, Midjourney, DALL-E, Firefly, NovelAI) | Verdict **fake** |
| Camera EXIF | Make/model plus exposure settings | Raises the score |
| Editing software | Photoshop, GIMP, Lightroom, Snapseed, Facetune… in the Software tag | Lowers the score |
| Fine detail | Pixel-level detail and sensor noise relative to edge strength (upscaled/smoothed images have less) | Lowers the score |
| Generator sizes | 512², 1024², 1024×1792… with no camera data | Small penalty |
| C2PA | Content-credentials manifest present | Reported, with a link to verify it |
| Error Level Analysis | JPEG re-compression error per block | Returned in `signals` for manual review only (it was not reliable enough to score in testing) |

These are heuristics, not a trained classifier. Missing metadata is normal for images re-uploaded to social media, so most such images come back **inconclusive** rather than real or fake.

### Text (`/v1/verify/text`)
A **credibility score** from:
- **Known debunked claims** (5G/COVID, vaccine microchips, vaccines–autism, chemtrails, bleach cures…), with the correction quoted.
- **Published fact-checks** (optional): set `FACTCHECK_API_KEY` to a free [Google Fact Check Tools API](https://developers.google.com/fact-check/tools/api) key and matching ratings from PolitiFact, AFP, etc. are cited by name.
- **Wording**: sensational or urgent phrases, ALL-CAPS shouting, stacked exclamation marks.
- **Sourcing**: links, quotes, "according to", named organisations (spaCy NER when the model is installed).

### Verdicts
| Score | Verdict |
|-------|---------|
| ≥ 0.70 | `real` |
| 0.50–0.69 | `inconclusive` |
| 0.30–0.49 | `suspicious` |
| < 0.30 | `fake` |

## Quick Start

### Backend (Docker)

```bash
# From project root
docker-compose up --build
```

The API will be available at `http://localhost:8000`.
API docs at `http://localhost:8000/docs`.

### Backend (Local Development)

```bash
cd backend
pip install -r requirements.txt
python -m spacy download en_core_web_sm

# Start Redis separately, then:
uvicorn app.main:app --reload --port 8000
```

### Chrome Extension

1. Open `chrome://extensions/`
2. Enable **Developer Mode** (top-right toggle)
3. Click **Load unpacked**
4. Select the `extension/` directory
5. The FakeShield icon appears in your toolbar

## Usage

| Action | How |
|--------|-----|
| **Verify Image** | Right-click any image → *"🛡️ Verify Image with FakeShield"* |
| **Verify Text** | Select text, right-click → *"🛡️ Verify Text with FakeShield"* |

Results appear as a glassmorphism overlay in the top-right corner with:
- **Verdict badge**: Likely Genuine ✅ / No Clear Signs 🔍 / Suspicious ⚠️ / Likely Fake 🚨
- **Score bar**: 0–100% authenticity
- **Reasons**: every check that moved the score, in plain language
- **Cache indicator**: ⚡ if served from Redis

## API Endpoints

### `POST /v1/verify/image`
```json
{ "image_url": "https://example.com/photo.jpg" }
// or
{ "image_base64": "iVBORw0KGgo..." }   // a data:image/...;base64, prefix is fine too
```
Image URLs must be public `http(s)` addresses: private, loopback and cloud-metadata addresses are refused (also after redirects), and downloads are capped at 10 MB.

### `POST /v1/verify/text`
```json
{ "text": "Breaking: Scientists discover that 5G causes..." }
```

### Response Format
```json
{
  "verdict": "fake",
  "confidence": 0.25,
  "reasons": [
    "Matches a widely debunked claim. Health agencies warn that drinking bleach is dangerous and cures nothing.",
    "Sensational or urgent phrasing: \"doctors hate\", \"shocking truth\".",
    "3 exclamation marks, which credible reporting rarely uses."
  ],
  "signals": { "pipeline": "text-2", "known_claims": 1, "factcheck": null },
  "cached": false,
  "processing_time_ms": 1.5,
  "content_hash": "87ce6c1ec7eaa628ac30788db7c4efaa"
}
```

### `GET /health`
```json
{ "status": "ok", "version": "2.0.0", "redis_connected": true, "factcheck_enabled": false, "spacy_loaded": true }
```

## Project Structure

```
FakeShield/
├── extension/              # Chrome Extension (MV3)
│   ├── manifest.json
│   ├── background.js       # Service worker
│   ├── content.js          # DOM overlay injector
│   ├── popup/              # Extension popup UI
│   └── styles/             # Injected CSS
├── backend/                # FastAPI Backend
│   ├── app/
│   │   ├── main.py         # App entry + lifespan
│   │   ├── config.py       # Settings
│   │   ├── routers/        # API endpoints
│   │   ├── services/       # Cache + image forensics + text credibility
│   │   ├── models/         # Pydantic schemas
│   │   └── utils/          # Hashing + safe image download
│   ├── tests/              # pytest suite (no Redis needed)
│   ├── requirements.txt
│   └── Dockerfile
└── docker-compose.yml      # Backend + Redis
```

## Tests

```bash
cd backend
pip install -r requirements-dev.txt
python -m pytest -q
```
The suite covers the image checks, text scoring, fact-check parsing, the download guard (SSRF, redirects, size cap), CORS and the API end to end. Redis is optional: without it the API runs uncached and `/health` reports `degraded`. CI runs the suite on every push and pull request.

## Performance

- **Cache HIT**: < 10 ms
- **Image checks**: tens of milliseconds on CPU for a typical photo (analysed at most 1024 px on the long side)
- **Text checks**: a few milliseconds, plus the fact-check API round trip when enabled
- **Redis TTL**: 24 hours with LRU eviction; cache keys include the pipeline version, so changing the checks never serves stale verdicts

## Tech Stack

| Component | Technology |
|-----------|------------|
| Frontend | Chrome Extension (Manifest V3, Vanilla JS) |
| Backend | Python 3.11+, FastAPI (async native) |
| Cache | Redis 7 (pHash + MD5 key matching) |
| Image forensics | Pillow + NumPy (metadata, detail ratio, ELA) |
| Text | spaCy NER, curated claim list, Google Fact Check Tools API |
| Infra | Docker, docker-compose |
