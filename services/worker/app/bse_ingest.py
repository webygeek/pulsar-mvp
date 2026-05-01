"""
BSE Bhav Copy ingestor — needed for SENSEX since NSE doesn't publish BSE indices.

BSE publishes:
  EQ Bhav Copy:      https://www.bseindia.com/download/BhavCopy/Equity/EQ_ISINCODE_{DDMMYY}.ZIP
  F&O Bhav Copy:     https://www.bseindia.com/download/Bhavcopy/Derivative/bhav{DDMMYY}_f.zip
  Index Archives:    https://api.bseindia.com/BseIndiaAPI/api/IndexArchDaily/w?indexcode=16&fromdate=...

We focus on Sensex (index_code=16) spot + its F&O derivatives. BSE uses a
different CSV schema from NSE; parsing kept isolated here so NSE code stays
untouched.
"""

import asyncio
import csv
import io
import os
import zipfile
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

DATABASE_URL = os.environ["DATABASE_URL"]
IST = ZoneInfo("Asia/Kolkata")
UTC = ZoneInfo("UTC")

BSE_HOME = "https://www.bseindia.com/"
# BSE index history API — returns JSON of historical index OHLC
BSE_INDEX_URL = (
    "https://api.bseindia.com/BseIndiaAPI/api/IndexArchDaily/w"
    "?indexcode=16&fromdate={frm}&todate={to}"
)
# BSE F&O Bhav Copy
BSE_FO_URL = "https://www.bseindia.com/download/Bhavcopy/Derivative/bhav{ddmmyy}_f.zip"

SENSEX_INDEX_CODE = 16  # BSE's numeric id for SENSEX
BSE_FO_UNDERLYINGS = {"BSXOPT", "BSX"}  # SENSEX F&O instrument prefix patterns

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.bseindia.com/",
}

engine = create_async_engine(DATABASE_URL)


def to_float(v) -> float | None:
    if v in (None, "", "-"):
        return None
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        return None


async def seed_cookies(client: httpx.AsyncClient) -> None:
    try:
        await client.get(BSE_HOME, timeout=15.0)
    except Exception as e:
        print(f"[bse] cookie seed warn: {e}")


async def fetch_sensex_history(client: httpx.AsyncClient, frm: date, to: date) -> list[dict]:
    url = BSE_INDEX_URL.format(frm=frm.strftime("%d/%m/%Y"), to=to.strftime("%d/%m/%Y"))
    r = await client.get(url, timeout=30.0)
    r.raise_for_status()
    data = r.json()
    return data.get("Table", []) if isinstance(data, dict) else data or []


async def upsert_sensex(conn, d: date, o: float, h: float, l: float, c: float) -> None:
    close_utc = datetime.combine(d, datetime.min.time(), tzinfo=IST).replace(hour=15, minute=30).astimezone(UTC)
    await conn.execute(
        text(
            """
            INSERT INTO price_candles (time, instrument, open, high, low, close, volume)
            VALUES (:t, 'SENSEX', :o, :h, :l, :c, NULL)
            ON CONFLICT (instrument, time) DO UPDATE SET
              open=EXCLUDED.open, high=EXCLUDED.high,
              low=EXCLUDED.low, close=EXCLUDED.close
            """
        ),
        {"t": close_utc, "o": o, "h": h, "l": l, "c": c},
    )


async def backfill_sensex(years: int = 2) -> None:
    to_d = datetime.now(IST).date()
    frm_d = to_d - timedelta(days=years * 365)
    print(f"[bse] Sensex spot backfill {frm_d} → {to_d}")
    async with httpx.AsyncClient(headers=HEADERS, follow_redirects=True) as client:
        await seed_cookies(client)
        try:
            rows = await fetch_sensex_history(client, frm_d, to_d)
        except httpx.HTTPError as e:
            print(f"[bse] sensex fetch failed: {e}")
            return

    inserted = 0
    async with engine.begin() as conn:
        for r in rows:
            raw_date = r.get("DATE") or r.get("Date") or r.get("TradingDate")
            if not raw_date:
                continue
            try:
                d = datetime.strptime(raw_date[:10], "%Y-%m-%d").date()
            except ValueError:
                try:
                    d = datetime.strptime(raw_date[:10], "%d-%m-%Y").date()
                except ValueError:
                    continue
            o = to_float(r.get("OPEN") or r.get("Open"))
            h = to_float(r.get("HIGH") or r.get("High"))
            l = to_float(r.get("LOW") or r.get("Low"))
            c = to_float(r.get("CLOSE") or r.get("Close"))
            if None in (o, h, l, c):
                continue
            await upsert_sensex(conn, d, o, h, l, c)
            inserted += 1
    print(f"[bse] Sensex spot: {inserted} rows upserted")


async def ingest_sensex_fo_day(client: httpx.AsyncClient, d: date) -> tuple[int, int]:
    """Download one day's BSE F&O Bhav Copy and write Sensex derivatives."""
    ddmmyy = d.strftime("%d%m%y")
    url = BSE_FO_URL.format(ddmmyy=ddmmyy)
    try:
        r = await client.get(url, timeout=30.0)
        if r.status_code == 404:
            return 0, 0
        r.raise_for_status()
    except httpx.HTTPError:
        return 0, 0
    try:
        with zipfile.ZipFile(io.BytesIO(r.content)) as zf:
            name = zf.namelist()[0]
            with zf.open(name) as f:
                reader = csv.DictReader(io.TextIOWrapper(f, encoding="utf-8"))
                rows = [{(k or "").strip(): (v or "").strip() for k, v in row.items()} for row in reader]
    except (zipfile.BadZipFile, KeyError):
        return 0, 0

    futs = opts = 0
    async with engine.begin() as conn:
        for row in rows:
            scrip = row.get("SCRIP_CD") or row.get("Scrip Code") or ""
            ticker = (row.get("SYMBOL") or row.get("Symbol") or "").upper()
            if "SENSEX" not in ticker and "BSX" not in ticker:
                continue
            instr_type = (row.get("INSTRUMENT") or row.get("Instrument") or "").upper()
            expiry_str = row.get("EXPIRY_DT") or row.get("Expiry")
            if not expiry_str:
                continue
            try:
                expiry = datetime.strptime(expiry_str[:10], "%d-%b-%Y").date()
            except ValueError:
                try:
                    expiry = datetime.strptime(expiry_str[:10], "%Y-%m-%d").date()
                except ValueError:
                    continue
            o = to_float(row.get("OPEN"))
            h = to_float(row.get("HIGH"))
            l = to_float(row.get("LOW"))
            c = to_float(row.get("CLOSE"))
            vol = to_float(row.get("CONTRACTS"))
            oi = to_float(row.get("OPEN_INT"))
            d_oi = to_float(row.get("CHG_IN_OI"))

            if "FUT" in instr_type:
                await conn.execute(
                    text(
                        """
                        INSERT INTO index_futures_daily
                          (trade_date, underlying, expiry, open, high, low, close, settle, volume, open_interest, change_in_oi)
                        VALUES (:d, 'SENSEX', :e, :o, :h, :l, :c, :c, :v, :oi, :doi)
                        ON CONFLICT (trade_date, underlying, expiry) DO UPDATE SET
                          open=EXCLUDED.open, high=EXCLUDED.high, low=EXCLUDED.low,
                          close=EXCLUDED.close, volume=EXCLUDED.volume,
                          open_interest=EXCLUDED.open_interest, change_in_oi=EXCLUDED.change_in_oi
                        """
                    ),
                    {"d": d, "e": expiry, "o": o, "h": h, "l": l, "c": c,
                     "v": int(vol) if vol else None, "oi": int(oi) if oi else None,
                     "doi": int(d_oi) if d_oi else None},
                )
                futs += 1
            elif "OPT" in instr_type:
                opt_type = (row.get("OPTION_TYP") or row.get("OptionType") or "").upper()[:2]
                strike = to_float(row.get("STRIKE_PR") or row.get("StrikePrice"))
                if opt_type not in ("CE", "PE") or strike is None:
                    continue
                await conn.execute(
                    text(
                        """
                        INSERT INTO options_chain_daily
                          (trade_date, underlying, expiry, strike, option_type,
                           open, high, low, close, settle, volume, open_interest, change_in_oi)
                        VALUES (:d, 'SENSEX', :e, :k, :ot, :o, :h, :l, :c, :c, :v, :oi, :doi)
                        ON CONFLICT (trade_date, underlying, expiry, strike, option_type) DO UPDATE SET
                          open=EXCLUDED.open, high=EXCLUDED.high, low=EXCLUDED.low,
                          close=EXCLUDED.close, volume=EXCLUDED.volume,
                          open_interest=EXCLUDED.open_interest, change_in_oi=EXCLUDED.change_in_oi
                        """
                    ),
                    {"d": d, "e": expiry, "k": strike, "ot": opt_type,
                     "o": o, "h": h, "l": l, "c": c,
                     "v": int(vol) if vol else None, "oi": int(oi) if oi else None,
                     "doi": int(d_oi) if d_oi else None},
                )
                opts += 1
    return futs, opts


async def backfill_sensex_fo(years: int = 1) -> None:
    to_d = datetime.now(IST).date()
    frm_d = to_d - timedelta(days=years * 365)
    print(f"[bse] Sensex F&O backfill {frm_d} → {to_d}")
    async with httpx.AsyncClient(headers=HEADERS, follow_redirects=True) as client:
        await seed_cookies(client)
        total_f = total_o = days = 0
        cur = frm_d
        while cur <= to_d:
            if cur.weekday() < 5:
                f, o = await ingest_sensex_fo_day(client, cur)
                total_f += f
                total_o += o
                if f or o:
                    days += 1
                    if days % 20 == 0:
                        print(f"[bse] {cur}: futs={total_f} opts={total_o}")
                await asyncio.sleep(0.5)
            cur += timedelta(days=1)
        print(f"[bse] F&O backfill done: days={days} futs={total_f} opts={total_o}")


async def backfill_all(years: int = 2) -> None:
    await backfill_sensex(years)
    await backfill_sensex_fo(min(years, 1))  # BSE F&O archive gets flaky past 1yr


if __name__ == "__main__":
    import sys
    years = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    asyncio.run(backfill_all(years))
