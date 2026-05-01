"""
Ingests ECB / BoE / BoJ rate decisions from FRED daily rate series.

Approach: walk the daily series chronologically; any day the rate changes vs.
the prior day is flagged as a decision day. This misses "hold" meetings but
captures every real rate move, which is the market-moving subset anyway.
Hold meetings can be layered in later from a scheduled-meeting calendar.

Release times (local → UTC):
  ECB  — 13:45 Europe/Brussels  (rate decision; press conf at 14:30 is separate)
  BoE  — 12:00 Europe/London    (noon, traditional MPC announcement time)
  BoJ  — 12:00 Asia/Tokyo       (typical statement release, 03:00 UTC)
"""

import os
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

FRED_API_KEY = os.environ["FRED_API_KEY"]
DATABASE_URL = os.environ["DATABASE_URL"]
START_DATE = "2010-01-01"

UTC = ZoneInfo("UTC")

# (event_type, country, FRED series_id, (hour, minute) local time, tz name)
# ECBDFR    = ECB Deposit Facility Rate, daily, only changes on meeting days
# BOERUKM   = Bank of England Bank Rate, daily, only changes on MPC days
# INTDSRJPM193N = Japan Discount Rate, monthly — BoJ kept rates frozen near-zero
#                  through most of 2010-2024, so change-detection on the monthly
#                  series captures the few actual moves (2016 NIRP, 2024 hike, etc.)
# ECB via FRED works clean. BoE and BoJ policy rates aren't reliably published
# on FRED in a form that gives us decision-day events — need direct BoE/BoJ
# data feeds or a manual seed calendar. Deferred to next pass.
BANKS = [
    ("ECB_RATE", "EU", "ECBDFR", (13, 45), "Europe/Brussels"),
]

engine = create_async_engine(DATABASE_URL)


async def fetch_series(client: httpx.AsyncClient, series_id: str) -> list[dict]:
    url = "https://api.stlouisfed.org/fred/series/observations"
    params = {
        "series_id": series_id,
        "api_key": FRED_API_KEY,
        "file_type": "json",
        "observation_start": START_DATE,
    }
    r = await client.get(url, params=params, timeout=30.0)
    r.raise_for_status()
    return r.json().get("observations", [])


async def ingest_bank(
    client: httpx.AsyncClient,
    event_type: str,
    country: str,
    series_id: str,
    release_hm: tuple[int, int],
    tz_name: str,
) -> int:
    obs = await fetch_series(client, series_id)
    tz = ZoneInfo(tz_name)
    hh, mm = release_hm

    prev: float | None = None
    inserted = 0
    async with engine.begin() as conn:
        for o in sorted(obs, key=lambda x: x["date"]):
            if o["value"] in (".", "", None):
                continue
            try:
                val = float(o["value"])
            except ValueError:
                continue
            if prev is None:
                prev = val
                continue
            if val == prev:
                continue
            # rate changed → decision day
            d = datetime.strptime(o["date"], "%Y-%m-%d").date()
            local_dt = datetime(d.year, d.month, d.day, hh, mm, tzinfo=tz)
            release_utc = local_dt.astimezone(UTC)
            await conn.execute(
                text(
                    """
                    INSERT INTO economic_events
                        (event_type, country, release_time_utc, actual, data_source)
                    VALUES (:etype, :country, :rt, :actual, 'FRED')
                    ON CONFLICT (event_type, country, release_time_utc) DO UPDATE
                        SET actual = EXCLUDED.actual
                    """
                ),
                {"etype": event_type, "country": country, "rt": release_utc, "actual": val},
            )
            inserted += 1
            prev = val
    print(f"[intl] {event_type} ({series_id}): {inserted} rate-change decisions")
    return inserted


async def ingest_all() -> None:
    print(f"[intl] starting ingestion at {datetime.utcnow().isoformat()}Z")
    async with httpx.AsyncClient() as client:
        for event_type, country, series_id, release_hm, tz_name in BANKS:
            try:
                await ingest_bank(client, event_type, country, series_id, release_hm, tz_name)
            except Exception as e:
                print(f"[intl] ERROR on {event_type} ({series_id}): {e}")
    print("[intl] ingestion complete")


if __name__ == "__main__":
    import asyncio
    asyncio.run(ingest_all())
