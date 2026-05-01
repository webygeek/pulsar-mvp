"""
FRED US Treasury yield series — DGS10 (10-year) and DGS2 (2-year).
Powers real-yield, Equity Risk Premium, and yield-curve regime metrics.
"""

import asyncio
import os
from datetime import date, datetime

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

FRED_API_KEY = os.environ["FRED_API_KEY"]
DATABASE_URL = os.environ["DATABASE_URL"]
engine = create_async_engine(DATABASE_URL)

SERIES = {"DGS10": "yield_10y", "DGS2": "yield_2y"}


async def fetch(client: httpx.AsyncClient, series_id: str) -> list[dict]:
    url = "https://api.stlouisfed.org/fred/series/observations"
    params = {
        "series_id": series_id, "api_key": FRED_API_KEY,
        "file_type": "json", "observation_start": "2010-01-01",
    }
    r = await client.get(url, params=params, timeout=30.0)
    r.raise_for_status()
    return r.json().get("observations", [])


async def ingest() -> None:
    print("[fred-yields] fetching DGS10 + DGS2")
    async with httpx.AsyncClient() as client:
        data = {}
        for sid in SERIES:
            try:
                data[sid] = await fetch(client, sid)
            except httpx.HTTPError as e:
                print(f"[fred-yields] {sid} failed: {e}")
                data[sid] = []

    # Build date → {y10, y2}
    by_date: dict[str, dict] = {}
    for sid, obs in data.items():
        col = SERIES[sid]
        for o in obs:
            if o["value"] in (".", "", None):
                continue
            try:
                v = float(o["value"])
            except ValueError:
                continue
            by_date.setdefault(o["date"], {})[col] = v

    async with engine.begin() as conn:
        count = 0
        for d_str, cols in by_date.items():
            try:
                d_obj = datetime.strptime(d_str, "%Y-%m-%d").date()
            except ValueError:
                continue
            await conn.execute(text("""
                INSERT INTO us_yields_daily (trade_date, yield_10y, yield_2y)
                VALUES (:d, :y10, :y2)
                ON CONFLICT (trade_date) DO UPDATE SET
                  yield_10y = COALESCE(EXCLUDED.yield_10y, us_yields_daily.yield_10y),
                  yield_2y  = COALESCE(EXCLUDED.yield_2y,  us_yields_daily.yield_2y)
            """), {"d": d_obj, "y10": cols.get("yield_10y"), "y2": cols.get("yield_2y")})
            count += 1
    print(f"[fred-yields] upserted {count} rows")


if __name__ == "__main__":
    asyncio.run(ingest())
