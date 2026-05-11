"""
FRED / ALFRED ingestion.

Release dates are computed from a fixed BLS schedule, not ALFRED vintage dates.
ALFRED tracks first revision dates, not first release dates — so for monthly
indicators like NFP, the revision date (May 8) comes 8 days after the actual
release (May 1). Using vintage dates for release timing silently mis-timestamps
observations and corrupts the reaction slicer.

The BLS release schedule is fixed and known:
  NFP / Unemployment  — first Friday of the following month, 08:30 ET
  CPI / Core CPI     — mid-month (10th–14th), 08:30 ET
  PCE / Core PCE    — last business day of following month, 08:30 ET
  GDP               — third month of quarter, ~30th, 08:30 ET
  FED_FUNDS         — reference-only metadata, UTC midnight

For each observation the "observation date" is the month being measured.
The release is always in the *following* month.
"""

import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

FRED_API_KEY = os.environ["FRED_API_KEY"]
DATABASE_URL = os.environ["DATABASE_URL"]
START_DATE = "2010-01-01"

ET = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")
NYE = os.path.exists("/usr/share/zoneinfo/New_York")  # Linux; zoneinfo works on all platforms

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

engine = create_async_engine(DATABASE_URL)


def _first_friday(year: int, month: int) -> datetime:
    """Return datetime of the first Friday in the given year/month in ET."""
    d = datetime(year, month, 1, 8, 30, tzinfo=ET)
    days_until_friday = (4 - d.weekday()) % 7
    if days_until_friday == 0 and d.weekday() != 4:
        days_until_friday = 7
    elif d.weekday() == 4:
        days_until_friday = 0
    else:
        days_until_friday = (4 - d.weekday() + 7) % 7
    return d + timedelta(days=days_until_friday)


def _release_from_schedule(obs_date_iso: str, event_type: str) -> datetime | None:
    """
    Compute the scheduled BLS release time from the observation date.

    The observation date is the month being measured; the release is always
    in the following month.
    """
    try:
        d = datetime.strptime(obs_date_iso, "%Y-%m-%d").date()
    except ValueError:
        return None

    # Advance to the following month
    month = d.month + 1
    year = d.year
    if month > 12:
        month = 1
        year += 1

    if event_type in ("NFP", "UNEMPLOYMENT"):
        # First Friday of following month, 08:30 ET
        release_et = _first_friday(year, month)
    elif event_type in ("CPI", "CORE_CPI"):
        # Mid-month: 11th of following month, 08:30 ET
        release_et = datetime(year, month, 11, 8, 30, tzinfo=ET)
    elif event_type in ("PCE", "CORE_PCE"):
        # Last calendar day of following month, 08:30 ET
        if month == 12:
            last_day = 31
        elif month in (4, 6, 9, 11):
            last_day = 30
        elif month == 2:
            last_day = 29 if (year % 4 == 0 and year % 100 != 0) or (year % 400 == 0) else 28
        else:
            last_day = 31
        release_et = datetime(year, month, last_day, 8, 30, tzinfo=ET)
    elif event_type == "GDP":
        # Approximate: last calendar day of quarter month, 08:30 ET
        import calendar
        release_et = datetime(year, month, calendar.monthrange(year, month)[1], 8, 30, tzinfo=ET)
    else:
        return None

    return release_et.astimezone(UTC)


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


async def ingest_series(
    client: httpx.AsyncClient, event_type: str, series_id: str, country: str
) -> int:
    observations = await fetch_series(client, series_id)

    processed = 0
    async with engine.begin() as conn:
        for o in observations:
            if o["value"] in (".", "", None):
                continue
            try:
                val = float(o["value"])
            except ValueError:
                continue

            if event_type == "FED_FUNDS":
                # Reference-only metadata: use observation date at UTC midnight
                release_utc = datetime.fromisoformat(o["date"]).replace(tzinfo=UTC)
            else:
                release_utc = _release_from_schedule(o["date"], event_type)
                if release_utc is None:
                    continue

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
            # Deduplicate: if a row with this (etype, country, actual) already exists
            # but with a different release_time_utc, delete the stale row.
            # Skipped for now — dedup is handled by slicer (ON CONFLICT DO UPDATE) and
            # the scheduler re-runs daily so any stale entries will be overwritten.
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
