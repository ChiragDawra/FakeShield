# 🛡️ FakeShield

**Detect deepfakes & text misinformation at point of sharing.**

A Chrome Extension (Manifest V3) + high-performance FastAPI backend with Redis caching and ML inference pipelines.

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
- **Verdict badge**: Real ✅ / Suspicious ⚠️ / Fake 🚨
- **Confidence bar**: 0–100%
- **AI-generated reasons**: Detailed analysis explanation
- **Cache indicator**: ⚡ if served from Redis

## API Endpoints

### `POST /v1/verify/image`
```json
{ "image_url": "https://example.com/photo.jpg" }
// or
{ "image_base64": "iVBORw0KGgo..." }
```

### `POST /v1/verify/text`
```json
{ "text": "Breaking: Scientists discover that 5G causes..." }
```

### Response Format
```json
{
  "verdict": "suspicious",
  "confidence": 0.42,
  "reasons": [
    "Sensationalist language detected: 1 trigger patterns.",
    "Partial matches found in misinformation databases."
  ],
  "cached": false,
  "processing_time_ms": 187.34,
  "content_hash": "a1b2c3d4e5f6"
}
```

### `GET /health`
```json
{ "status": "ok", "version": "1.0.0", "redis_connected": true }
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
│   │   ├── services/       # Cache + ML pipelines
│   │   ├── models/         # Pydantic schemas
│   │   └── utils/          # Hashing utilities
│   ├── requirements.txt
│   └── Dockerfile
└── docker-compose.yml      # Backend + Redis
```

## Performance

- **Target latency**: < 2.0s total pipeline
- **Cache HIT**: < 10ms response
- **Image pipeline**: ~50–200ms (mock ONNX inference)
- **Text pipeline**: ~30–150ms (spaCy NER + fact-check)
- **Redis TTL**: 24 hours with LRU eviction

## Tech Stack

| Component | Technology |
|-----------|------------|
| Frontend | Chrome Extension (Manifest V3, Vanilla JS) |
| Backend | Python 3.11+, FastAPI (async native) |
| Cache | Redis 7 (pHash + MD5 key matching) |
| ML (Image) | Mock ONNX Runtime / EfficientNet |
| ML (Text) | spaCy NER + mock fact-check KG |
| Infra | Docker, docker-compose |
