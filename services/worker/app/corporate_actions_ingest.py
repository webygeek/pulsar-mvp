"""
Corporate actions ingestor — dividends, splits, bonuses, buybacks, rights.

NSE publishes corporate actions at:
  https://www.nseindia.com/api/corporates-corporateActions?index=equities

And a specific-symbol view at:
  https://www.nseindia.com/api/corporates-corporateActions?index=equities&symbol=RELIANCE

Like the other NSE JSON APIs, this can 404 or require cookie priming. We
degrade gracefully — if the API returns nothing, corporate_actions stays
empty and holder UI shows "no upcoming actions" instead of crashing.
"""

import asyncio
import json
import os
from datetime import datetime

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

DATABASE_URL = os.environ["DATABASE_URL"]

NSE_HOME = "https://www.nseindia.com/"
NSE_CA_URL = "https://www.nseindia.com/api/corporates-corporateActions?index=equities"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.nseindia.com/companies-listing/corporate-filings-actions",
}

engine = create_async_engine(DATABASE_URL)


ACTION_TYPE_MAP = {
    "DIV":    "dividend",
    "INT":    "dividend",  # interim dividend
    "FIN":    "dividend",  # final dividend
    "SPL":    "dividend",  # special dividend
    "BON":    "bonus",
    "SPLT":   "split",
    "SUB":    "split",     # sub-division
    "RIT":    "rights",
    "BB":     "buyback",
    "MRG":    "merger",
    "DEM":    "demerger",
}


def normalize_action_type(raw: str | None) -> str:
    if not raw:
        return "other"
    up = raw.upper()
    # Fallback — check keyword, since NSE returns free text mixed with codes
    if "DIV" in up: return "dividend"
    if "BONUS" in up: return "bonus"
    if "SPLIT" in up or "SUB" in up: return "split"
    if "BUY" in up or "BUYBACK" in up: return "buyback"
    if "RIGHTS" in up: return "rights"
    if "MERGER" in up: return "merger"
    if "DEMERG" in up: return "demerger"
    return ACTION_TYPE_MAP.get(up, up.lower())


def parse_date(s: str | None):
    if not s:
        return None
    for fmt in ("%d-%b-%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(s[:11 if fmt == "%d-%b-%Y" else 10], fmt).date()
        except ValueError:
            continue
    return None


async def seed_cookies(client: httpx.AsyncClient) -> None:
    try:
        await client.get(NSE_HOME, timeout=15.0)
    except Exception as e:
        print(f"[ca] cookie warn: {e}")


async def fetch(client: httpx.AsyncClient) -> list[dict]:
    try:
        r = await client.get(NSE_CA_URL, timeout=30.0)
        r.raise_for_status()
        data = r.json()
        return data if isinstance(data, list) else data.get("data", [])
    except httpx.HTTPError as e:
        print(f"[ca] fetch failed (likely 404 — NSE rotates this path): {e}")
        return []


async def ingest_latest() -> int:
    async with httpx.AsyncClient(headers=HEADERS, follow_redirects=True) as client:
        await seed_cookies(client)
        rows = await fetch(client)
    if not rows:
        return 0
    inserted = 0
    async with engine.begin() as conn:
        for r in rows:
            symbol = (r.get("symbol") or r.get("Symbol") or "").strip().upper()
            raw_type = r.get("subject") or r.get("series") or r.get("purpose")
            action_type = normalize_action_type(raw_type)
            ex_date = parse_date(r.get("exDate") or r.get("ex_date"))
            rec_date = parse_date(r.get("recDate") or r.get("record_date"))
            announced = parse_date(r.get("bcStartDate") or r.get("bc_from"))
            if not symbol or not ex_date:
                continue
            await conn.execute(
                text(
                    """
                    INSERT INTO corporate_actions
                      (symbol, action_type, ex_date, record_date, details, announced_at, source)
                    VALUES (:s, :a, :ex, :rec, :d, :ann, 'NSE')
                    ON CONFLICT (symbol, ex_date, action_type) DO UPDATE SET
                      record_date = EXCLUDED.record_date,
                      details     = EXCLUDED.details,
                      announced_at = EXCLUDED.announced_at
                    """
                ),
                {
                    "s": symbol, "a": action_type, "ex": ex_date, "rec": rec_date,
                    "d": json.dumps({"subject": raw_type, "raw": r}),
                    "ann": announced,
                },
            )
            inserted += 1
    print(f"[ca] upserted {inserted} corporate actions")
    return inserted


if __name__ == "__main__":
    asyncio.run(ingest_latest())
