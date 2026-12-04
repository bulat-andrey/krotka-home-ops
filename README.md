# Krotka Home Ops

Small FastAPI application for tracking home operations: watering, mowing, contractor requests, email records, events, weather, and garden recommendations.

## Run locally

```sh
cp .env.example .env
docker compose up -d --build
```

By default the app listens on `http://localhost:8010`, leaving `8000` free for other local services. It binds to `127.0.0.1`; set `HOST_BIND=0.0.0.0` only if you intentionally want direct network access.

Set `AUTH_PASSWORD` in `.env` before exposing the app beyond local development.
The first admin account is seeded as `admin` using `AUTH_PASSWORD`.

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `HOST_PORT` | `8010` | Host port published by Docker Compose |
| `HOST_BIND` | `127.0.0.1` | Host interface published by Docker Compose |
| `ADMIN_USERNAME` | `admin` | Username for the first seeded admin account |
| `AUTH_PASSWORD` | required | Password used by the web app |
| `DB_PATH` | `/data/krotka.db` | SQLite database path inside the container |
| `LATITUDE` | set per deployment | Weather lookup latitude |
| `LONGITUDE` | set per deployment | Weather lookup longitude |
| `WEATHER_PAST_DAYS` | `30` | Number of past weather days to keep refreshing |
| `WEATHER_FORECAST_DAYS` | `5` | Number of forecast days to fetch |
| `WIND_THRESHOLD_KT` | `14` | Wind threshold for kite-day dashboard summaries |
| `CASE_CODE_PREFIX` | `KRT` | Prefix for request codes such as `KRT-2026-0001` |
| `GESTIA_EMAIL` | empty | Optional recipient prefilled by the “Outlook” button |
| `OUTLOOK_CLIENT_ID` | empty | Microsoft Entra application client ID |
| `OUTLOOK_CLIENT_SECRET` | empty | Microsoft Entra application secret (server-side only) |
| `OUTLOOK_TENANT` | `consumers` | `consumers` for Outlook.com personal accounts |
| `OUTLOOK_REDIRECT_URI` | empty | Public HTTPS callback, for example `https://home.example/api/outlook/callback` |
| `OUTLOOK_FOLDER` | `_WM_Krotka12` | Outlook folder monitored for Krotka messages |
| `OUTLOOK_INCLUDE_SENT` | `1` | Also inspect Sent Items for outgoing coded messages |
| `OUTLOOK_SYNC_INTERVAL_MINUTES` | `5` | Background sync interval |
| `OUTLOOK_TOKEN_KEY` | derived from session secret | Optional Fernet key used to encrypt per-user refresh tokens |

## Outlook and request codes

Each new request receives a stable code such as `KRT-2026-0001`. The request page
can open an Outlook draft with a subject like `[#KRT-2026-0001] Parking – ...`.
Incoming and outgoing messages are linked by this code; messages without a code
are deliberately ignored by the synchronizer. Outlook authorization is stored
per application user, so each person can connect a different mailbox while the
Microsoft OAuth application settings remain shared.
