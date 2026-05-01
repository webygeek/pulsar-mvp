"""
FII (Foreign Institutional Investors) + DII (Domestic Institutional Investors)
net flow ingestor.

NSE publishes cash-segment net buy/sell daily at ~19:00 IST via
https://www.nseindia.com/api/fiidiiTradeReact — a JSON endpoint that returns
the last available trading day's FII + DII gross and net figures.

For F&O flows, NSE publishes participant-wise OI in the daily FO report:
https://www.nseindia.com/api/fiidiiFNO — long/short OI for Client, DII, FII,
Pro categories × (Index Futures, Index Options, Stock Futures, Stock Options).

We populate:
  fii_dii_cash_daily  — cash segment net buy (₹ cr)
  fii_fno_positioning — FII F&O long/short gross OI per instrument category

This is the "smart money" overlay that powers the FII F&O Positioning dashboard.
"""

import asyncio
import os
from datetime import date, datetime
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

DATABASE_URL = os.environ["DATABASE_URL"]
IST = ZoneInfo("Asia/Kolkata")

NSE_HOME = "https://www.nseindia.com/"
NSE_FII_DII_CASH = "https://www.nseindia.com/api/fiidiiTradeReact"
NSE_FII_FNO = "https://www.nseindia.com/api/fiidiiFNO"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.nseindia.com/market-data/fii-dii-activity",
}

engine = create_async_engine(DATABASE_URL)


async def ensure_tables() -> None:
    """Lazy-create FII/DII tables — additive on top of base schema."""
    async with engine.begin() as conn:
        await conn.execute(text(
            """
            CREATE TABLE IF NOT EXISTS fii_dii_cash_daily (
              trade_date  DATE PRIMARY KEY,
              fii_buy     NUMERIC(14,2),
              fii_sell    NUMERIC(14,2),
              fii_net     NUMERIC(14,2),
              dii_buy     NUMERIC(14,2),
              dii_sell    NUMERIC(14,2),
              dii_net     NUMERIC(14,2)
            )
            """
        ))
        await conn.execute(text(
            """
            CREATE TABLE IF NOT EXISTS fii_fno_positioning (
              trade_date    DATE NOT NULL,
              participant   VARCHAR(20) NOT NULL,   -- Client / DII / FII / Pro
              instrument    VARCHAR(30) NOT NULL,   -- IndexFut / IndexOpt / StockFut / StockOpt
              long_oi       BIGINT,
              short_oi      BIGINT,
              long_value    NUMERIC(16,2),
              short_value   NUMERIC(16,2),
              PRIMARY KEY (trade_date, participant, instrument)
            )
            """
        ))


async def seed_cookies(client: httpx.AsyncClient) -> None:
    try:
        await client.get(NSE_HOME, timeout=15.0)
    except Exception as e:
        print(f"[fii-dii] cookie seed warn: {e}")


async def fetch_cash(client: httpx.AsyncClient) -> list[dict]:
    r = await client.get(NSE_FII_DII_CASH, timeout=20.0)
    r.raise_for_status()
    return r.json() if isinstance(r.json(), list) else []


async def fetch_fno(client: httpx.AsyncClient) -> list[dict]:
    r = await client.get(NSE_FII_FNO, timeout=20.0)
    r.raise_for_status()
    data = r.json()
    return data if isinstance(data, list) else data.get("data", [])


def to_float(v) -> float | None:
    if v is None:
        return None
    try:
        return float(str(v).replace(",", ""))
    except (ValueError, TypeError):
        return None


def to_int(v) -> int | None:
    if v is None:
        return None
    try:
        return int(float(str(v).replace(",", "")))
    except (ValueError, TypeError):
        return None


async def ingest_latest() -> None:
    """Pull today's FII/DII numbers. Idempotent on trade_date."""
    await ensure_tables()
    async with httpx.AsyncClient(headers=HEADERS, follow_redirects=True) as client:
        await seed_cookies(client)
        try:
            cash_rows = await fetch_cash(client)
        except httpx.HTTPError as e:
            print(f"[fii-dii] cash fetch failed: {e}")
            cash_rows = []
        try:
            fno_rows = await fetch_fno(client)
        except httpx.HTTPError as e:
            print(f"[fii-dii] fno fetch failed: {e}")
            fno_rows = []

    # NSE cash endpoint returns entries for both FII and DII keyed by "category"
    fii_cash = None
    dii_cash = None
    trade_date = datetime.now(IST).date()
    for row in cash_rows:
        cat = (row.get("category") or row.get("Category") or "").upper()
        date_str = row.get("date") or row.get("Date")
        if date_str:
            try:
                trade_date = datetime.strptime(date_str[:10], "%d-%b-%Y").date()
            except ValueError:
                try:
                    trade_date = datetime.strptime(date_str[:10], "%Y-%m-%d").date()
                except ValueError:
                    pass
        if "FII" in cat or "FPI" in cat:
            fii_cash = row
        elif "DII" in cat:
            dii_cash = row

    async with engine.begin() as conn:
        if fii_cash or dii_cash:
            await conn.execute(
                text(
                    """
                    INSERT INTO fii_dii_cash_daily
                      (trade_date, fii_buy, fii_sell, fii_net, dii_buy, dii_sell, dii_net)
                    VALUES (:d, :fb, :fs, :fn, :db, :ds, :dn)
                    ON CONFLICT (trade_date) DO UPDATE SET
                      fii_buy=EXCLUDED.fii_buy, fii_sell=EXCLUDED.fii_sell, fii_net=EXCLUDED.fii_net,
                      dii_buy=EXCLUDED.dii_buy, dii_sell=EXCLUDED.dii_sell, dii_net=EXCLUDED.dii_net
                    """
                ),
                {
                    "d": trade_date,
                    "fb": to_float(fii_cash.get("buyValue")) if fii_cash else None,
                    "fs": to_float(fii_cash.get("sellValue")) if fii_cash else None,
                    "fn": to_float(fii_cash.get("netValue")) if fii_cash else None,
                    "db": to_float(dii_cash.get("buyValue")) if dii_cash else None,
                    "ds": to_float(dii_cash.get("sellValue")) if dii_cash else None,
                    "dn": to_float(dii_cash.get("netValue")) if dii_cash else None,
                },
            )

        for r in fno_rows:
            participant = r.get("clientType") or r.get("Participant") or r.get("participant")
            instr = r.get("instrument") or r.get("Instrument")
            if not participant or not instr:
                continue
            await conn.execute(
                text(
                    """
                    INSERT INTO fii_fno_positioning
                      (trade_date, participant, instrument, long_oi, short_oi, long_value, short_value)
                    VALUES (:d, :p, :i, :lo, :so, :lv, :sv)
                    ON CONFLICT (trade_date, participant, instrument) DO UPDATE SET
                      long_oi=EXCLUDED.long_oi, short_oi=EXCLUDED.short_oi,
                      long_value=EXCLUDED.long_value, short_value=EXCLUDED.short_value
                    """
                ),
                {
                    "d": trade_date, "p": participant, "i": instr,
                    "lo": to_int(r.get("noOfContractsLong") or r.get("buyContracts")),
                    "so": to_int(r.get("noOfContractsShort") or r.get("sellContracts")),
                    "lv": to_float(r.get("longValue") or r.get("buyValue")),
                    "sv": to_float(r.get("shortValue") or r.get("sellValue")),
                },
            )
    print(f"[fii-dii] ingested for {trade_date}")


if __name__ == "__main__":
    asyncio.run(ingest_latest())
