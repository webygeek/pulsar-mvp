"""
India VIX ingestor — pulls daily VIX close and writes to india_regime_daily.

India VIX reflects 30-day forward implied vol of Nifty options. It's the
canonical fear gauge and a critical regime filter:
  VIX < 13  → complacency (straddle sellers eat)
  VIX 15-20 → normal
  VIX > 22  → stress (straddle buyers eat)

NSE publishes daily VIX close via the indices archive CSV the same way
indices are handled. We piggy-back on the F&O Bhav Copy since India VIX is
quoted as a derivative instrument on NSE with ticker 'INDIAVIX'.

For historical backfill, NSE's VIX history is at
https://www1.nseindia.com/products/content/equities/indices/historical_vix.htm
(CSV download). We add a simple scraper here with graceful fallback.
"""

import asyncio
import csv
import io
import os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

DATABASE_URL = os.environ["DATABASE_URL"]
IST = ZoneInfo("Asia/Kolkata")

NSE_HOME = "https://www.nseindia.com/"
VIX_HIST_URL = (
    "https://www.nseindia.com/api/historical/vixhistory"
    "?from={frm}&to={to}"
)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.nseindia.com/reports-indices-historical-index-data",
}

engine = create_async_engine(DATABASE_URL)


def to_float(v) -> float | None:
    if v in (None, ""):
        return None
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        return None


async def seed_cookies(client: httpx.AsyncClient) -> None:
    try:
        await client.get(NSE_HOME, timeout=15.0)
    except Exception as e:
        print(f"[vix] cookie seed warn: {e}")


async def fetch_vix_history(client: httpx.AsyncClient, frm: date, to: date) -> list[dict]:
    """NSE VIX history API caps at 90 days per request; chunk as needed."""
    url = VIX_HIST_URL.format(frm=frm.strftime("%d-%m-%Y"), to=to.strftime("%d-%m-%Y"))
    r = await client.get(url, timeout=30.0)
    r.raise_for_status()
    data = r.json()
    return data.get("data", []) if isinstance(data, dict) else []


def parse_vix_row(row: dict) -> tuple[date, float] | None:
    raw_date = row.get("EOD_TIMESTAMP") or row.get("TIMESTAMP") or row.get("Date")
    vix_close = to_float(row.get("EOD_CLOSE_INDEX_VAL") or row.get("Close"))
    if not raw_date or vix_close is None:
        return None
    try:
        d = datetime.strptime(raw_date[:10], "%d-%b-%Y").date()
    except ValueError:
        try:
            d = datetime.strptime(raw_date[:10], "%Y-%m-%d").date()
        except ValueError:
            return None
    return d, vix_close


async def upsert_vix(conn, d: date, vix: float) -> None:
    await conn.execute(
        text(
            """
            INSERT INTO india_regime_daily (trade_date, vix_close)
            VALUES (:d, :v)
            ON CONFLICT (trade_date) DO UPDATE SET vix_close = EXCLUDED.vix_close
            """
        ),
        {"d": d, "v": vix},
    )


async def backfill(years: int = 2) -> None:
    to_d = datetime.now(IST).date()
    frm_d = to_d - timedelta(days=years * 365)
    print(f"[vix] backfill {frm_d} → {to_d}")

    async with httpx.AsyncClient(headers=HEADERS, follow_redirects=True) as client:
        await seed_cookies(client)
        total = 0
        cur = frm_d
        async with engine.begin() as conn:
            while cur <= to_d:
                chunk_end = min(cur + timedelta(days=89), to_d)
                try:
                    rows = await fetch_vix_history(client, cur, chunk_end)
                except httpx.HTTPError as e:
                    print(f"[vix] chunk {cur}→{chunk_end} failed: {e}")
                    rows = []
                for row in rows:
                    parsed = parse_vix_row(row)
                    if parsed:
                        await upsert_vix(conn, parsed[0], parsed[1])
                        total += 1
                cur = chunk_end + timedelta(days=1)
                await asyncio.sleep(0.6)
        print(f"[vix] backfilled {total} days")


async def ingest_latest() -> None:
    today = datetime.now(IST).date()
    await backfill(0)  # triggers fetch for just today's window
    # Fallback path: if today backfill empty (market closed), pull last 5 days
    async with httpx.AsyncClient(headers=HEADERS, follow_redirects=True) as client:
        await seed_cookies(client)
        frm_d = today - timedelta(days=5)
        try:
            rows = await fetch_vix_history(client, frm_d, today)
        except httpx.HTTPError:
            rows = []
        async with engine.begin() as conn:
            for row in rows:
                parsed = parse_vix_row(row)
                if parsed:
                    await upsert_vix(conn, parsed[0], parsed[1])


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "backfill":
        years = int(sys.argv[2]) if len(sys.argv) > 2 else 2
        asyncio.run(backfill(years))
    else:
        asyncio.run(ingest_latest())
