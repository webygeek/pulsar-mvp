"""
EIA (US Energy Information Administration) weekly series ingest.

Three event types are introduced into economic_events:
  EIA_CRUDE_STOCKS      — weekly crude oil inventory change (mn bbl), Wed 10:30 ET
  EIA_GASOLINE_STOCKS   — weekly motor gasoline stocks (mn bbl), Wed 10:30 ET
  EIA_NATGAS_STORAGE    — weekly natural gas in storage (bcf),     Thu 10:30 ET

EIA's open API returns weekly series keyed by the "period" end date. We use the
period date + the canonical release time of day to form release_time_utc, and
tag instrument_hint for downstream slicer routing. Surprise is left NULL until
a forecast source is wired in (deferred — the raw inventory delta carries most
of the signal for v0).

Requires EIA_API_KEY in env (free registration at https://www.eia.gov/opendata/).
"""

import asyncio
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import asyncpg
import httpx

EIA_API_KEY = os.environ.get("EIA_API_KEY", "")
DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
START_DATE = "2010-01-01"

ET  = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")

# EIA v2 API paths + facet filters
EIA_SERIES: list[dict] = [
    {
        "event_type":       "EIA_CRUDE_STOCKS",
        "instrument_hint":  "WTI",
        "path":             "petroleum/stoc/wstk/data",
        "facets":            {"series": ["WCESTUS1"]},   # weekly US crude stocks ex-SPR, mn bbl
        "release_weekday":   2,    # Wednesday
        "release_hour_et":   10,
        "release_minute_et": 30,
        "inventory_unit":    "mn_bbl",
    },
    {
        "event_type":       "EIA_GASOLINE_STOCKS",
        "instrument_hint":  "WTI",
        "path":             "petroleum/stoc/wstk/data",
        "facets":            {"series": ["WGTSTUS1"]},   # weekly gasoline stocks, mn bbl
        "release_weekday":   2,
        "release_hour_et":   10,
        "release_minute_et": 30,
        "inventory_unit":    "mn_bbl",
    },
    {
        "event_type":       "EIA_NATGAS_STORAGE",
        "instrument_hint":  "NATGAS",
        "path":             "natural-gas/stor/wkly/data",
        "facets":            {"series": ["NW2_EPG0_SWO_R48_BCF"]},  # Lower 48 storage, bcf
        "release_weekday":   3,    # Thursday
        "release_hour_et":   10,
        "release_minute_et": 30,
        "inventory_unit":    "bcf",
    },
]


async def fetch_eia(client: httpx.AsyncClient, spec: dict) -> list[dict]:
    url = f"https://api.eia.gov/v2/{spec['path']}"
    params: list[tuple[str, str]] = [
        ("api_key", EIA_API_KEY),
        ("frequency", "weekly"),
        ("data[0]", "value"),
        ("sort[0][column]", "period"),
        ("sort[0][direction]", "asc"),
        ("offset", "0"),
        ("length", "5000"),
        ("start", START_DATE),
    ]
    for fk, fvs in spec["facets"].items():
        for v in fvs:
            params.append((f"facets[{fk}][]", v))
    r = await client.get(url, params=params, timeout=60.0)
    r.raise_for_status()
    body = r.json()
    return body.get("response", {}).get("data", [])


def release_utc_for(period_iso: str, spec: dict) -> datetime:
    """EIA 'period' is the week-ending date. The release happens on the
    next <release_weekday> @ <hour:minute> ET. Convert to UTC."""
    d = datetime.strptime(period_iso, "%Y-%m-%d").date()
    # Walk forward to the release weekday (Mon=0 … Sun=6)
    days_ahead = (spec["release_weekday"] - d.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7  # the release is *after* the week-ending date
    rel_d = d.fromordinal(d.toordinal() + days_ahead)
    rel_et = datetime(
        rel_d.year, rel_d.month, rel_d.day,
        spec["release_hour_et"], spec["release_minute_et"],
        tzinfo=ET,
    )
    return rel_et.astimezone(UTC)


async def ingest_eia_series(client: httpx.AsyncClient, conn, spec: dict) -> int:
    if not EIA_API_KEY:
        print(f"[eia] skipping {spec['event_type']}: EIA_API_KEY not set")
        return 0
    rows = await fetch_eia(client, spec)
    inserted = 0
    prev_val: float | None = None
    for r in rows:
        period = r.get("period")
        val_raw = r.get("value")
        if val_raw is None or period is None:
            continue
        try:
            val = float(val_raw)
        except (TypeError, ValueError):
            continue
        release_utc = release_utc_for(period, spec)
        # Raw surprise = change vs prior week (proxy for "bigger-than-expected build/draw")
        surprise = (val - prev_val) if prev_val is not None else None
        prev_val = val
        event_id_row = await conn.fetchrow(
            """
            INSERT INTO economic_events
              (event_type, country, release_time_utc, actual, surprise_raw, data_source)
            VALUES ($1, 'US', $2, $3, $4, 'EIA')
            ON CONFLICT (event_type, country, release_time_utc) DO UPDATE SET
              actual = EXCLUDED.actual,
              surprise_raw = EXCLUDED.surprise_raw
            RETURNING event_id
            """,
            spec["event_type"], release_utc, val, surprise,
        )
        event_id = event_id_row["event_id"]
        await conn.execute(
            """
            INSERT INTO commodity_event_detail
              (event_id, instrument_hint, inventory_units, inventory_unit)
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (event_id) DO UPDATE SET
              instrument_hint = EXCLUDED.instrument_hint,
              inventory_units = EXCLUDED.inventory_units,
              inventory_unit  = EXCLUDED.inventory_unit
            """,
            event_id, spec["instrument_hint"], val, spec["inventory_unit"],
        )
        inserted += 1
    print(f"[eia] {spec['event_type']}: {inserted} rows")
    return inserted


async def ingest_all_eia() -> None:
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        async with httpx.AsyncClient() as client:
            for spec in EIA_SERIES:
                try:
                    await ingest_eia_series(client, conn, spec)
                except Exception as e:
                    print(f"[eia] ERROR on {spec['event_type']}: {e}")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(ingest_all_eia())
