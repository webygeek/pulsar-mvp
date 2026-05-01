"""
FRED / ALFRED ingestion.

Writes real release timestamps into economic_events using ALFRED vintage_dates:
for each observation, find the first vintage date >= observation reference date
(that's when FRED first published the value — i.e. the actual release day).
Pair it with 08:30 America/New_York (the standard US economic release time),
converted to UTC with DST respected via zoneinfo.

FED_FUNDS is treated as reference-only regime metadata (monthly average, not a
tradeable release), so it keeps the reference date at UTC midnight.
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

ET = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")

FRED_SERIES: dict[str, tuple[str, str]] = {
    "CPI":          ("CPIAUCSL", "US"),
    "CORE_CPI":     ("CPILFESL", "US"),
    "NFP":          ("PAYEMS",   "US"),
    "UNEMPLOYMENT": ("UNRATE",   "US"),
    "GDP":          ("GDPC1",    "US"),
    "PCE":          ("PCE",      "US"),
    "CORE_PCE":     ("PCEPILFE", "US"),
    "FED_FUNDS":    ("FEDFUNDS", "US"),
}

# Event types where we use ALFRED vintage dates + 08:30 ET convention
USE_VINTAGE_RELEASE = {"CPI", "CORE_CPI", "NFP", "UNEMPLOYMENT", "GDP", "PCE", "CORE_PCE"}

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


async def fetch_vintage_dates(client: httpx.AsyncClient, series_id: str) -> list[str]:
    url = "https://api.stlouisfed.org/fred/series/vintagedates"
    params = {
        "series_id": series_id,
        "api_key": FRED_API_KEY,
        "file_type": "json",
        "realtime_start": START_DATE,
    }
    r = await client.get(url, params=params, timeout=30.0)
    r.raise_for_status()
    vintages = r.json().get("vintage_dates", [])
    return sorted(vintages)


def release_utc_from_vintage(obs_date_iso: str, vintages: list[str]) -> datetime | None:
    """First vintage date >= observation date, at 08:30 ET, converted to UTC."""
    release_str = next((v for v in vintages if v >= obs_date_iso), None)
    if release_str is None:
        return None
    d = datetime.strptime(release_str, "%Y-%m-%d").date()
    release_et = datetime(d.year, d.month, d.day, 8, 30, tzinfo=ET)
    return release_et.astimezone(UTC)


async def ingest_series(
    client: httpx.AsyncClient, event_type: str, series_id: str, country: str
) -> int:
    observations = await fetch_series(client, series_id)
    vintages: list[str] = []
    if event_type in USE_VINTAGE_RELEASE:
        try:
            vintages = await fetch_vintage_dates(client, series_id)
            print(f"[fred] {event_type}: {len(vintages)} vintage dates loaded")
        except Exception as e:
            print(f"[fred] vintage lookup failed for {series_id}: {e}")

    processed = 0
    async with engine.begin() as conn:
        for o in observations:
            if o["value"] in (".", "", None):
                continue
            try:
                val = float(o["value"])
            except ValueError:
                continue

            if event_type in USE_VINTAGE_RELEASE:
                release_utc = release_utc_from_vintage(o["date"], vintages)
                if release_utc is None:
                    continue
            else:
                # FED_FUNDS and any other metadata-only series: reference date at UTC midnight
                release_utc = datetime.fromisoformat(o["date"]).replace(tzinfo=UTC)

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
                {
                    "etype": event_type,
                    "country": country,
                    "rt": release_utc,
                    "actual": val,
                },
            )
            processed += 1
    print(f"[fred] {event_type} ({series_id}): {processed} rows upserted")
    return processed


async def ingest_all_events() -> None:
    print(f"[fred] starting ingestion at {datetime.utcnow().isoformat()}Z")
    async with httpx.AsyncClient() as client:
        for event_type, (series_id, country) in FRED_SERIES.items():
            try:
                await ingest_series(client, event_type, series_id, country)
            except Exception as e:
                print(f"[fred] ERROR on {event_type} ({series_id}): {e}")
    print("[fred] ingestion complete")
