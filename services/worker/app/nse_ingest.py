"""
NSE Bhav Copy ingestion.

Downloads daily NSE archives from nsearchives.nseindia.com and populates:
  - price_candles              (daily OHLC for index spot — NIFTY/BANKNIFTY/SENSEX)
  - index_futures_daily        (F&O index futures)
  - options_chain_daily        (full options chain snapshot)

NSE publishes EOD files after market close (~18:00 IST). We back-fill
historically (5yr) and then run daily at 19:00 IST.

Bhav Copy URL patterns (2020+ format):
  Cash:  https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{YYYYMMDD}_F_0000.csv.zip
  F&O:   https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_{YYYYMMDD}_F_0000.csv.zip

NSE requires a browser-like User-Agent and a prior cookie-issuing request,
otherwise returns 401/403. We hit https://www.nseindia.com/ first to seed
cookies, then download from the archive.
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

# Instruments we care about from the Bhav Copy
TRACKED_INDICES = {"NIFTY 50": "NIFTY", "NIFTY BANK": "BANKNIFTY", "SENSEX": "SENSEX"}
FO_UNDERLYINGS = {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY"}

NSE_HOME = "https://www.nseindia.com/"
CM_URL = "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{ymd}_F_0000.csv.zip"
FO_URL = "https://nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_{ymd}_F_0000.csv.zip"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

engine = create_async_engine(DATABASE_URL)


async def seed_cookies(client: httpx.AsyncClient) -> None:
    """NSE blocks archive downloads without a prior cookie-seeding request."""
    try:
        await client.get(NSE_HOME, timeout=15.0)
    except Exception as e:
        print(f"[nse] cookie seed warning: {e}")


async def download_zip(client: httpx.AsyncClient, url: str) -> bytes | None:
    try:
        r = await client.get(url, timeout=30.0)
        if r.status_code == 404:
            return None  # Holiday or not yet published
        r.raise_for_status()
        return r.content
    except httpx.HTTPError as e:
        print(f"[nse] download failed {url}: {e}")
        return None


def extract_csv(zip_bytes: bytes) -> list[dict]:
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        name = zf.namelist()[0]
        with zf.open(name) as f:
            text_data = io.TextIOWrapper(f, encoding="utf-8")
            reader = csv.DictReader(text_data)
            return [{(k or "").strip(): (v or "").strip() for k, v in row.items()} for row in reader]


def to_float(v: str) -> float | None:
    if v in ("", "-", "0.00"):
        try:
            return float(v) if v else None
        except ValueError:
            return None
    try:
        return float(v)
    except ValueError:
        return None


def to_int(v: str) -> int | None:
    try:
        return int(float(v)) if v not in ("", "-") else None
    except ValueError:
        return None


async def ingest_cm(conn, rows: list[dict], trade_date: date) -> int:
    """CM Bhav Copy contains stock + ETF EOD OHLCV. We ingest equities (FinInstrmTp='STK'
    or SctySrs in {EQ, BE, BZ, SM}) into stock_candles. Indices are handled via F&O
    UndrlygPric (see ingest_fo). At ~2000 rows per day, this is a substantial volume.
    """
    close_utc = datetime.combine(
        trade_date, datetime.min.time(), tzinfo=IST,
    ).replace(hour=15, minute=30).astimezone(UTC)

    inserted = 0
    for r in rows:
        # The new Bhav Copy uses Sgmt='CM' and FinInstrmTp='STK' for equities.
        # We skip ETFs (FinInstrmTp='EQF' etc.), rights, warrants.
        series = (r.get("SctySrs") or "").strip()
        instr_tp = (r.get("FinInstrmTp") or "").strip()
        if series not in ("EQ", "BE", "BZ", "SM", "BL"):
            continue
        if instr_tp not in ("STK", "EQT", ""):
            continue
        symbol = (r.get("TckrSymb") or "").strip()
        if not symbol:
            continue
        o = to_float(r.get("OpnPric", ""))
        h = to_float(r.get("HghPric", ""))
        l = to_float(r.get("LwPric", ""))
        c = to_float(r.get("ClsPric", ""))
        vol = to_int(r.get("TtlTradgVol", ""))
        val = to_float(r.get("TtlTrfVal", ""))
        if None in (o, h, l, c):
            continue
        await conn.execute(
            text(
                """
                INSERT INTO stock_candles (time, symbol, open, high, low, close, volume, value)
                VALUES (:t, :s, :o, :h, :l, :c, :v, :val)
                ON CONFLICT (symbol, time) DO UPDATE SET
                  open=EXCLUDED.open, high=EXCLUDED.high,
                  low=EXCLUDED.low, close=EXCLUDED.close,
                  volume=EXCLUDED.volume, value=EXCLUDED.value
                """
            ),
            {"t": close_utc, "s": symbol, "o": o, "h": h, "l": l, "c": c,
             "v": vol, "val": val},
        )
        inserted += 1
    return inserted


async def upsert_index_ohlc(
    conn, underlying: str, trade_date: date,
    o: float, h: float, l: float, c: float,
) -> None:
    """Store index OHLC at 15:30 IST using the near-month future's OHLC as a proxy.
    The near-month future tracks spot within ~0.1% basis and has real intraday
    range from the F&O session — enough for day-scale slicer."""
    close_utc = datetime.combine(trade_date, datetime.min.time(), tzinfo=IST).replace(hour=15, minute=30).astimezone(UTC)
    await conn.execute(
        text(
            """
            INSERT INTO price_candles (time, instrument, open, high, low, close, volume)
            VALUES (:t, :i, :o, :h, :l, :c, NULL)
            ON CONFLICT (instrument, time) DO UPDATE SET
              open=EXCLUDED.open, high=EXCLUDED.high,
              low=EXCLUDED.low, close=EXCLUDED.close
            """
        ),
        {"t": close_utc, "i": underlying, "o": o, "h": h, "l": l, "c": c},
    )


async def ingest_fo(conn, rows: list[dict], trade_date: date) -> tuple[int, int]:
    """F&O segment: futures → index_futures_daily, options → options_chain_daily.
    Also derives index OHLC from the near-month future and writes to price_candles.
    Near-month future tracks spot within basis and has real intraday range."""
    futures_inserted = 0
    options_inserted = 0
    # Per-underlying OHLC from the near-month (smallest-expiry) future row
    near_future: dict[str, tuple[date, float, float, float, float]] = {}

    for r in rows:
        instrument_type = r.get("FinInstrmTp", "")  # STF (stock fut), IDF (index fut), STO (stock opt), IDO (index opt)
        underlying = r.get("TckrSymb", "")
        if underlying not in FO_UNDERLYINGS:
            continue

        expiry_str = r.get("XpryDt", "")
        try:
            expiry = datetime.strptime(expiry_str, "%Y-%m-%d").date()
        except ValueError:
            continue

        o = to_float(r.get("OpnPric", ""))
        h = to_float(r.get("HghPric", ""))
        l = to_float(r.get("LwPric", ""))
        c = to_float(r.get("ClsPric", ""))
        settle = to_float(r.get("SttlmPric", ""))
        vol = to_int(r.get("TtlTradgVol", ""))
        oi = to_int(r.get("OpnIntrst", ""))
        d_oi = to_int(r.get("ChngInOpnIntrst", ""))

        if instrument_type == "IDF":  # Index future
            await conn.execute(
                text(
                    """
                    INSERT INTO index_futures_daily
                        (trade_date, underlying, expiry, open, high, low, close, settle, volume, open_interest, change_in_oi)
                    VALUES (:d, :u, :e, :o, :h, :l, :c, :s, :v, :oi, :doi)
                    ON CONFLICT (trade_date, underlying, expiry) DO UPDATE SET
                      open=EXCLUDED.open, high=EXCLUDED.high, low=EXCLUDED.low,
                      close=EXCLUDED.close, settle=EXCLUDED.settle,
                      volume=EXCLUDED.volume, open_interest=EXCLUDED.open_interest,
                      change_in_oi=EXCLUDED.change_in_oi
                    """
                ),
                {"d": trade_date, "u": underlying, "e": expiry, "o": o, "h": h, "l": l,
                 "c": c, "s": settle, "v": vol, "oi": oi, "doi": d_oi},
            )
            futures_inserted += 1
            # Track nearest-expiry future per underlying — its OHLC is our spot proxy
            if o and h and l and c:
                prev = near_future.get(underlying)
                if prev is None or expiry < prev[0]:
                    near_future[underlying] = (expiry, o, h, l, c)

        elif instrument_type == "IDO":  # Index option
            option_type = r.get("OptnTp", "")  # CE / PE
            strike = to_float(r.get("StrkPric", ""))
            if option_type not in ("CE", "PE") or strike is None:
                continue

            await conn.execute(
                text(
                    """
                    INSERT INTO options_chain_daily
                        (trade_date, underlying, expiry, strike, option_type,
                         open, high, low, close, settle, volume, open_interest, change_in_oi)
                    VALUES (:d, :u, :e, :k, :ot, :o, :h, :l, :c, :s, :v, :oi, :doi)
                    ON CONFLICT (trade_date, underlying, expiry, strike, option_type) DO UPDATE SET
                      open=EXCLUDED.open, high=EXCLUDED.high, low=EXCLUDED.low,
                      close=EXCLUDED.close, settle=EXCLUDED.settle,
                      volume=EXCLUDED.volume, open_interest=EXCLUDED.open_interest,
                      change_in_oi=EXCLUDED.change_in_oi
                    """
                ),
                {"d": trade_date, "u": underlying, "e": expiry, "k": strike, "ot": option_type,
                 "o": o, "h": h, "l": l, "c": c, "s": settle,
                 "v": vol, "oi": oi, "doi": d_oi},
            )
            options_inserted += 1

    for u, (_exp, o, h, l, c) in near_future.items():
        await upsert_index_ohlc(conn, u, trade_date, o, h, l, c)

    return futures_inserted, options_inserted


async def ingest_day(client: httpx.AsyncClient, trade_date: date) -> dict:
    ymd = trade_date.strftime("%Y%m%d")
    cm_bytes = await download_zip(client, CM_URL.format(ymd=ymd))
    fo_bytes = await download_zip(client, FO_URL.format(ymd=ymd))
    if cm_bytes is None and fo_bytes is None:
        return {"date": str(trade_date), "status": "holiday_or_missing"}

    result = {"date": str(trade_date), "cm": 0, "fut": 0, "opt": 0}
    async with engine.begin() as conn:
        if cm_bytes:
            rows = extract_csv(cm_bytes)
            result["cm"] = await ingest_cm(conn, rows, trade_date)
        if fo_bytes:
            rows = extract_csv(fo_bytes)
            fut, opt = await ingest_fo(conn, rows, trade_date)
            result["fut"] = fut
            result["opt"] = opt
    return result


def business_days(start: date, end: date):
    d = start
    while d <= end:
        if d.weekday() < 5:  # Mon-Fri; NSE holidays filtered by 404 response
            yield d
        d += timedelta(days=1)


async def backfill(years: int = 5) -> None:
    """Backfill N years of daily Bhav Copy. Safe to re-run — upserts on conflict."""
    today = datetime.now(IST).date()
    start = today - timedelta(days=years * 365)
    print(f"[nse] backfill {start} → {today}")

    async with httpx.AsyncClient(headers=HEADERS, follow_redirects=True) as client:
        await seed_cookies(client)
        total = {"cm": 0, "fut": 0, "opt": 0, "days": 0, "misses": 0}
        for d in business_days(start, today):
            res = await ingest_day(client, d)
            if res.get("status") == "holiday_or_missing":
                total["misses"] += 1
                continue
            total["days"] += 1
            total["cm"] += res.get("cm", 0)
            total["fut"] += res.get("fut", 0)
            total["opt"] += res.get("opt", 0)
            if total["days"] % 20 == 0:
                print(f"[nse] progress {d}: days={total['days']} opt_rows={total['opt']}")
            # Gentle rate limit — NSE tolerates steady cadence, not bursts
            await asyncio.sleep(0.4)
        print(f"[nse] backfill complete: {total}")


async def ingest_latest() -> None:
    """Daily refresh — try today, fall back to yesterday if today 404s (holiday)."""
    today = datetime.now(IST).date()
    async with httpx.AsyncClient(headers=HEADERS, follow_redirects=True) as client:
        await seed_cookies(client)
        for d in (today, today - timedelta(days=1)):
            res = await ingest_day(client, d)
            if res.get("status") != "holiday_or_missing":
                print(f"[nse] daily ingest {res}")
                return
        print(f"[nse] no data available for {today} or prior day")


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "backfill":
        years = int(sys.argv[2]) if len(sys.argv) > 2 else 5
        asyncio.run(backfill(years))
    else:
        asyncio.run(ingest_latest())
