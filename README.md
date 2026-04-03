# factapis_test

A small fact-checking demo: **text** (typed or OCR from an image) hits Google Fact Check, SerpApi (Google web + Google News), and NewsAPI. **Images** are hosted on a public URL so SerpApi can run **Google Lens** and **reverse image** search.

## Prerequisites

- **Python 3.10+**
- **Tesseract** (for OCR): `brew install tesseract` (macOS)
- API keys: [NewsAPI](https://newsapi.org/), [SerpApi](https://serpapi.com/), [Google Fact Check Tools](https://console.cloud.google.com/)

## Setup

1. Clone the repo.
2. Create `.env` in the project root (never commit this file):

```env
NEWSAPI_KEY=your_key
SERP_API_KEY=your_key
GOOGLE_FACT_CHECK_API_KEY=your_key
```

`serve_factcheck.py` also accepts `SERPAPI_KEY` as an alias for `SERP_API_KEY`.

Optional: `FACTCHECK_IMAGE_HOST_URL` — your own multipart upload endpoint that returns a public `https` image URL (field name `file`).

3. Run the server:

```bash
python3 serve_factcheck.py
```

4. Open **http://127.0.0.1:8765/** and press **Enter** after typing a query and/or choosing an image.

## What runs where

| Path | Purpose |
|------|---------|
| `GET /api/health` | Keys + tesseract status |
| `GET /api/google?q=` | Google Fact Check `claims:search` |
| `GET /api/serp?q=` | SerpApi Google web + “fact check” |
| `GET /api/serp-google-news?q=` | SerpApi Google News |
| `GET /api/news?q=` | NewsAPI `/v2/everything` |
| `GET /api/serp-lens?url=` | SerpApi Google Lens |
| `GET /api/serp-reverse-image?url=` | SerpApi reverse image |
| `POST /api/ocr` | Tesseract OCR → `{ text, query }` |
| `POST /api/host-image` | Upload to litterbox → transfer.sh → 0x0 (or custom host) |

## Files

- `serve_factcheck.py` — HTTP server + API proxy + OCR + image hosting
- `fact-check-demo.html` — UI (served at `/`)
- `newsapi_claims.py` — standalone NewsAPI CLI (optional)

## License

Use and modify as you like for your own projects.
