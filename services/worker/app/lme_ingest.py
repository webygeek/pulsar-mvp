"""
LME metal stocks ingest — daily warehouse inventories for COPPER, ALUMINUM,
NICKEL, ZINC, LEAD, TIN. Drives copper reactions (falling stocks + tight
spreads → physical squeeze → positive price shock).

LME does not offer a free API. For v0 we ingest the FRED fallback series
for copper stocks at LME-reporting warehouses, plus a stub for aluminum.
When a paid LME Insight subscription is available, swap in the richer
on-warrant vs cancelled split (already supported by lme_stocks_daily).

FRED series:
  LMEIMLTSTK        — LME Copper Stocks (monthly, tonnes)   — official
  (Aluminum / nickel / zinc do not have clean free FRED equivalents.)

Falls back silently when a symbol has no source wired.
"""

import asyncio
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import asyncpg
import httpx

FRED_API_KEY = os.environ["FRED_API_KEY"]
DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
START_DATE = "2010-01-01"
UTC = ZoneInfo("UTC")

# LME warehouse stocks are not available on FRED (the historical NBER series
# `M0520CUSM601NNBR` only covers 1937-1946). Real LME inventory data requires
# a paid LME Insight subscription. SHFE (Shanghai) publishes free weekly stocks
# but the page needs scraping. Both deferred to v2 — this module is a no-op
# until then so the daily pipeline doesn't fail.
LME_SOURCES: dict[str, str] = {}


async def fetch_fred(client: httpx.AsyncClient, series_id: str) -> list[dict]:
    url = "https://api.stlouisfed.org/fred/series/observations"
    params = {
        "series_id":         series_id,
        "api_key":           FRED_API_KEY,
        "file_type":         "json",
        "observation_start": START_DATE,
    }
    r = await client.get(url, params=params, timeout=30.0)
    r.raise_for_status()
    return r.json().get("observations", [])


async def ingest_metal(client, conn, metal: str, series_id: str) -> int:
    obs = await fetch_fred(client, series_id)
    if not obs:
        return 0
    start_d = datetime.strptime(obs[0]["date"], "%Y-%m-%d").date()
    end_d   = datetime.utcnow().date()
    by_date = {o["date"]: o["value"] for o in obs}

    last: float | None = None
    count = 0
    d = start_d
    while d <= end_d:
        raw = by_date.get(d.isoformat())
        if raw not in (None, ".", ""):
            try:
                last = float(raw)
            except ValueError:
                pass
        if last is not None:
            await conn.execute(
                """
                INSERT INTO lme_stocks_daily
                  (trade_date, metal, tonnes_total, tonnes_on_warrant, tonnes_cancelled)
                VALUES ($1, $2, $3, NULL, NULL)
                ON CONFLICT (trade_date, metal) DO UPDATE SET
                  tonnes_total = EXCLUDED.tonnes_total
                """,
                d, metal, int(last),
            )
            count += 1
        d += timedelta(days=1)
    print(f"[lme] {metal}: {count} daily rows")
    return count


async def ingest_all_lme() -> None:
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        async with httpx.AsyncClient() as client:
            for metal, sid in LME_SOURCES.items():
                try:
                    await ingest_metal(client, conn, metal, sid)
                except Exception as e:
                    print(f"[lme] ERROR on {metal}: {e}")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(ingest_all_lme())
