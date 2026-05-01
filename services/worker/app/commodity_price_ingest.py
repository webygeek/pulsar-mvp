"""
Commodity price ingest — daily close series for the 6 instruments
in commodity_instruments. Writes to price_candles using the existing hypertable
with daily-bucketed timestamps (00:00 UTC).

Sources (FRED removed LBMA gold/silver in Jan 2022, so those load from local CSV):
  FRED (live API):
    DCOILWTICO        — WTI Crude Oil Spot (daily, USD/bbl)
    DCOILBRENTEU      — Brent Crude Oil Spot (daily, USD/bbl)
    PCOPPUSDM         — Copper (monthly; forward-filled to daily)
    DHHNGSP           — Henry Hub Natural Gas Spot (daily, USD/MMBtu)
  Local CSV (manual refresh; same pattern as the forex layer's HistData drops):
    /data/commodities/gold.csv     — Stooq xauusd, World Gold Council, or LBMA daily
    /data/commodities/silver.csv   — Stooq xagusd, LBMA daily, or yfinance SI=F

CSV schema expected (matches Stooq, LBMA, and most free sources):
    Date,Open,High,Low,Close[,Volume]
The Date column accepts YYYY-MM-DD or YYYYMMDD. Only Close is required.

All rows stored in price_candles with instrument=<symbol>, open=high=low=close=close,
volume=0. The commodity slicer reads these daily points directly.
"""

import asyncio
import csv
import os
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import asyncpg
import httpx

FRED_API_KEY = os.environ["FRED_API_KEY"]
DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
START_DATE = "2010-01-01"
UTC = ZoneInfo("UTC")

COMMODITIES_DATA_DIR = Path(os.environ.get("COMMODITIES_DATA_DIR", "/data/commodities"))

# Symbols loaded from local CSV instead of FRED. FRED's PCOPPUSDM is monthly,
# which makes daily-window slicing meaningless (every day in a month has the
# same close → 0% D1/D5 moves). Daily copper CSV (HG=F or generic copper) fixes that.
LOCAL_CSV_FILES: dict[str, str] = {
    "GOLD":   "gold.csv",
    "SILVER": "silver.csv",
    "COPPER": "copper.csv",
}


async def fetch_series(client: httpx.AsyncClient, series_id: str) -> list[dict]:
    url = "https://api.stlouisfed.org/fred/series/observations"
    params = {
        "series_id": series_id,
        "api_key":   FRED_API_KEY,
        "file_type": "json",
        "observation_start": START_DATE,
    }
    r = await client.get(url, params=params, timeout=30.0)
    r.raise_for_status()
    return r.json().get("observations", [])


def read_local_csv(filename: str) -> list[dict]:
    """Read a Stooq/LBMA-style CSV from /data/commodities/. Tolerant of:
      - Date format YYYY-MM-DD or YYYYMMDD
      - Optional Volume column
      - 'N/D' or empty Close cells (skipped)
    Filters to START_DATE forward — Stooq's gold CSV goes back to 1793,
    which blows Postgres's per-transaction lock table on insert.
    Returns FRED-shaped list of {date, value} dicts so the rest of the pipeline
    doesn't care which source the data came from."""
    path = COMMODITIES_DATA_DIR / filename
    if not path.exists():
        print(f"[commodity_price] no file at {path}; skipping")
        return []
    out: list[dict] = []
    with path.open("r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            d = row.get("Date") or row.get("date")
            c = row.get("Close") or row.get("close")
            if not d or c in (None, "", "N/D"):
                continue
            # Normalize YYYYMMDD → YYYY-MM-DD
            if len(d) == 8 and d.isdigit():
                d = f"{d[:4]}-{d[4:6]}-{d[6:]}"
            if d < START_DATE:
                continue
            out.append({"date": d, "value": c})
    return out


async def ingest_instrument(
    client: httpx.AsyncClient, conn, symbol: str, series_id: str
) -> int:
    if symbol in LOCAL_CSV_FILES:
        obs = read_local_csv(LOCAL_CSV_FILES[symbol])
        source_label = f"file:{LOCAL_CSV_FILES[symbol]}"
    else:
        obs = await fetch_series(client, series_id)
        source_label = f"FRED:{series_id}"
    inserted = 0
    last_val: float | None = None
    # Both sources return ascending date order. For monthly series (COPPER), we
    # forward-fill across days so the slicer can find a price for any date T.
    if not obs:
        print(f"[commodity_price] {symbol} ({source_label}): no observations")
        return 0
    start_d = datetime.strptime(obs[0]["date"], "%Y-%m-%d").date()
    end_d   = datetime.today().date()
    by_date = {o["date"]: o["value"] for o in obs}

    d = start_d
    while d <= end_d:
        iso = d.isoformat()
        raw = by_date.get(iso)
        if raw not in (None, ".", ""):
            try:
                last_val = float(raw)
            except ValueError:
                pass
        if last_val is not None:
            ts = datetime(d.year, d.month, d.day, tzinfo=UTC)
            await conn.execute(
                """
                INSERT INTO price_candles (time, instrument, open, high, low, close, volume)
                VALUES ($1, $2, $3, $3, $3, $3, 0)
                ON CONFLICT (instrument, time) DO UPDATE SET
                  open  = EXCLUDED.open,
                  high  = EXCLUDED.high,
                  low   = EXCLUDED.low,
                  close = EXCLUDED.close
                """,
                ts, symbol, last_val,
            )
            inserted += 1
        d += timedelta(days=1)
    print(f"[commodity_price] {symbol} ({source_label}): {inserted} daily rows")
    return inserted


async def ingest_all_commodities() -> None:
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        rows = await conn.fetch(
            "SELECT symbol, fred_series_id FROM commodity_instruments WHERE fred_series_id IS NOT NULL"
        )
        async with httpx.AsyncClient() as client:
            for r in rows:
                try:
                    await ingest_instrument(client, conn, r["symbol"], r["fred_series_id"])
                except Exception as e:
                    print(f"[commodity_price] ERROR {r['symbol']}: {e}")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(ingest_all_commodities())
