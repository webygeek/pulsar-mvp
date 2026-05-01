# PULSAR MVP

Fundamental-to-price reaction engine. Two market surfaces under one codebase:

- **PULSAR (Forex / US Macro)** — EUR/USD, GBP/USD, USD/JPY reacting to FRED
  releases (CPI, Core CPI, NFP, GDP, PCE, Unemployment).
- **PULSAR India** — NIFTY, BANKNIFTY, SENSEX reacting to RBI MPC, Union
  Budget, India CPI, plus full daily options chain (max pain, PCR, ATM
  straddle, IV skew) and F&O playbooks.

## Stack
- TimescaleDB 2 on Postgres 16 — time-series storage
- Redis 7 — live chain cache (Kite websocket target)
- FastAPI 3.12 — REST API at `/events/*`, `/reactions/*`, `/india/*`, `/billing/*`
- APScheduler worker — FRED / NSE Bhav Copy / RBI seed / options analytics / slicer / Telegram bot
- React 18 + Vite + Tailwind CDN + Lightweight Charts — frontend with Forex / India market switcher

## Prerequisites
- Docker Desktop (WSL2 on Windows)
- `.env` at repo root (see below)

## Environment (.env)
```
DB_USER=pulsar
DB_PASSWORD=pulsar
DB_NAME=pulsar

FRED_API_KEY=<your fred api key>

# India — all optional; features degrade gracefully without them
KITE_API_KEY=
KITE_ACCESS_TOKEN=
TELEGRAM_BOT_TOKEN=
TELEGRAM_FREE_CHANNEL_ID=
TELEGRAM_PRO_CHANNEL_ID=

RZP_KEY_ID=
RZP_KEY_SECRET=
RZP_WEBHOOK_SECRET=
RZP_PLAN_FREE=
RZP_PLAN_PRO=
RZP_PLAN_EXECUTION=
```

## Quickstart
```bash
docker compose up --build -d
```

Then:
- API health: http://localhost:8000/health
- API docs: http://localhost:8000/docs
- Frontend: `cd services/web && npm install && npm run dev` → http://localhost:5173

## Populating India data (first-time)
```bash
# 1. Seed RBI MPC / Budget / CPI events (fast, idempotent)
docker compose exec worker python -m app.rbi_ingest

# 2. Backfill 5 years of NSE Bhav Copy (spot + futures + full options chain)
#    Long-running (~40 min). Safe to re-run.
docker compose exec worker python -m app.nse_ingest backfill 5

# 3. Compute options analytics (max pain, PCR, ATM straddle, IV skew)
docker compose exec worker python -m app.options_analytics

# 4. Slice event reactions for Nifty / Bank Nifty / Sensex
docker compose exec worker python -m app.slicer_india
```

After that, the worker's APScheduler runs the India pipeline nightly at
14:00 UTC (19:30 IST, after NSE EOD file publishes).

## Project layout
```
services/
  api/app/
    main.py            — FastAPI app, forex endpoints
    india.py           — /india/* router (playbooks, chain, analytics)
    billing.py         — /billing/* router (Razorpay + plan gating)
  worker/app/
    fred_ingest.py     — US macro (FRED / ALFRED vintages)
    nse_ingest.py      — NSE Bhav Copy (CM + FO)
    rbi_ingest.py      — RBI/Budget/CPI from curated seed
    india_events_seed.py — hand-maintained event library
    slicer.py          — forex pip slicer
    slicer_india.py    — India index points slicer
    options_analytics.py — max pain, PCR, straddle, IV skew
    kite_live.py       — Kite Connect websocket → Redis (skeleton)
    telegram_bot.py    — pre-event alerts (free/pro channels)
    main.py            — scheduler wiring
  web/src/
    App.tsx            — market switcher shell
    ForexApp.tsx       — forex experience
    india/IndiaApp.tsx — India tab shell
    india/ExpiryPlaybook.tsx — Feature #1
    india/RBIPlaybook.tsx    — Feature #2
    india/IndiaEvents.tsx    — events explorer
db/init/
  01_schema.sql        — forex + generic events
  02_india_schema.sql  — India events, options chain, analytics, reactions
```

## Extending the event library
Add new RBI MPC / Budget / CPI points to
`services/worker/app/india_events_seed.py`, then:
```bash
docker compose exec worker python -m app.rbi_ingest
docker compose exec worker python -m app.slicer_india
```
Upserts are idempotent on `(event_type, release_time_utc)`.

## Known limitations (v0)
- India Bhav Copy only covers 2020+ in the new format. Pre-2020 options
  chain requires alternate feeds (Global Datafeeds, Dhan historical).
- Intraday price data for Indian indices is not yet wired — daily phases
  only. Intraday lands with Kite live layer.
- Auth is header-stubbed (`X-User-Email`); Supabase/Clerk JWT comes with
  billing rollout.
- ISM Manufacturing series was discontinued at FRED post-2016.
