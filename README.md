# PinFetch — Pinterest Video, Image & Audio Downloader

Fast, mobile-first Pinterest downloader built with **Flask**, **ffmpeg**, and **yt-dlp**, structured with a modular backend (`pinfetch/`), versioned API (`/api/v1/*` and `/api/*`), reactive frontend state management (`static/js/state.js`), and OWASP-aligned security hardening.

## Project Structure

```
pinterest-downloader/
├── app.py                        # Thin entrypoint (`python app.py` / `gunicorn app:app`)
├── .env.example                  # Environment configuration template
├── Dockerfile                    # Non-root Python 3.12 + ffmpeg + gunicorn
├── render.yaml                   # Render Docker Blueprint
├── Procfile                      # Production Gunicorn process file
├── requirements.txt              # Python dependencies
├── pinfetch/
│   ├── __init__.py               # Flask app factory (`create_app`), CSP/headers, error handlers
│   ├── config.py                 # Centralized `Config` class reading environment variables
│   ├── routes/
│   │   ├── web.py                # UI & legal routes (`/`, `/privacy`, `/terms`, `/takedown`)
│   │   └── api.py                # Versioned API Blueprint (`/api/v1/*` & `/api/*`)
│   ├── services/
│   │   ├── extractor.py          # Single-request HTML/HLS/yt-dlp extraction + 15m TTL cache
│   │   ├── media_proxy.py        # Shared `ffmpeg` HLS/MP3 streaming + CDN proxy
│   │   ├── takedown.py           # Thread-safe DMCA takedown logger
│   │   └── updater.py            # Automatic `yt-dlp` PyPI update checker
│   └── utils/
│       ├── http_client.py        # Connection-pooled `requests.Session` factory
│       ├── rate_limiter.py       # Bounded per-IP sliding-window rate limiter
│       └── security.py           # SSRF URL validator, CSRF tokens, ASCII filename sanitizer
├── static/
│   ├── css/style.css
│   └── js/
│       ├── state.js              # Centralized reactive frontend store
│       ├── api.js                # `/api/v1` client & URL builders
│       ├── ui.js                 # Reusable DOM-safe UI renderers
│       ├── app.js                # Main UI controller
│       └── pwa.js                # PWA install & service worker registration
└── templates/
    ├── index.html
    ├── privacy.html
    ├── terms.html
    └── takedown.html
```

## Quick Start (Local)

```bash
pip install -r requirements.txt
cp .env.example .env   # optional: customize PORT, CONTACT_EMAIL, SECRET_KEY
python app.py
```

Open `http://localhost:5000`.

## API Endpoints (`/api/v1` & `/api`)

| Endpoint | Method | Rate Limit | Description |
|---|---|---|---|
| `/api/v1/extract` | `POST` | 15 / 60s | Extract video (up to 3 qualities), image, or carousel metadata |
| `/api/v1/download` | `GET` | 30 / 60s | Stream MP4/image or remux HLS `.m3u8` (+ audio) to MP4 (`?inline=1` for preview) |
| `/api/v1/audio` | `GET` | 10 / 60s | Extract audio track as MP3 |
| `/api/v1/sample` | `GET` | — | Sample Pinterest URLs for testing |
| `/api/v1/health` | `GET` | — | Health check with app and `yt-dlp` version |

## Deployment (Render / Docker)

The included `Dockerfile` and `render.yaml` run `gunicorn app:app` as a non-root user with `ffmpeg` installed and `$PORT` bound automatically.
