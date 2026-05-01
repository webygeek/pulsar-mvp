"""
China macro ingest — PMI (manufacturing + non-mfg), CPI YoY, and Industrial
Production YoY. These are primary drivers for copper and base metals, plus
indirect signal for oil demand.

Sources:
  - FRED has many China-derived series under the `CHN*` prefix (OECD-compiled).
    We use:
      CHNCPIALLMINMEI    — China CPI all-items index (monthly, level)
      CHNPRINTO01GPSAM   — China industrial production (monthly, index)
      PMINOUNSA          — Caixin China Mfg PMI (monthly) — fallback if NBS not present
  - NBS (National Bureau of Statistics) PMI is the "official" PMI; for v0 we
    accept the OECD/Caixin proxy that's on FRED and tag data_source='FRED_OECD'.

Writes into:
  - economic_events (one row per release), event_types: CN_CPI, CN_PMI, CN_IP
  - china_macro_daily (forward-filled daily snapshot for dashboard reads)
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
ET = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")
CST = ZoneInfo("Asia/Shanghai")

# FRED series IDs chosen for availability (not always the canonical NBS one).
# CN_PMI is not on FRED at all (NBS / Caixin paywalled). Deferred to v2.
# CN_IP last working OECD-fed series on FRED is CHNPRINTO01IXPYM (last obs Nov 2023);
# data older than that is fine for the slicer's 15-yr backtest.
FRED_SERIES: dict[str, tuple[str, int, int]] = {
    # event_type: (fred_id, release_hour_cst, release_minute_cst)
    "CN_CPI":   ("CHNCPIALLMINMEI",    9, 30),   # ~9:30 CST monthly, live
    "CN_IP":    ("CHNPRINTO01IXPYM",   9, 30),   # IP YoY %, stale Nov 2023 — fine for backtest
}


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


def release_utc(obs_date_iso: str, hh: int, mm: int) -> datetime:
    # China releases in CST on the first business day of the month (approx).
    # For MVP we use obs_date + 1 month at hh:mm CST as the release time.
    d = datetime.strptime(obs_date_iso, "%Y-%m-%d")
    if d.month == 12:
        rel_d = datetime(d.year + 1, 1, 10, hh, mm, tzinfo=CST)
    else:
        rel_d = datetime(d.year, d.month + 1, 10, hh, mm, tzinfo=CST)
    return rel_d.astimezone(UTC)


async def ingest_series(client, conn, event_type: str, series_id: str,
                         hh: int, mm: int) -> int:
    obs = await fetch_fred(client, series_id)
    inserted = 0
    for o in obs:
        raw = o.get("value")
        if raw in (".", "", None):
            continue
        try:
            val = float(raw)
        except ValueError:
            continue
        rt = release_utc(o["date"], hh, mm)
        await conn.execute(
            """
            INSERT INTO economic_events
              (event_type, country, release_time_utc, actual, data_source)
            VALUES ($1, 'CN', $2, $3, 'FRED_OECD')
            ON CONFLICT (event_type, country, release_time_utc) DO UPDATE SET
              actual = EXCLUDED.actual
            """,
            event_type, rt, val,
        )
        inserted += 1
    print(f"[china] {event_type} ({series_id}): {inserted} rows")
    return inserted


async def build_china_macro_daily(conn) -> int:
    """Roll monthly China series forward into daily snapshots."""
    rows = await conn.fetch("""
        SELECT release_time_utc::date AS d, event_type, actual
        FROM economic_events
        WHERE country = 'CN'
        ORDER BY release_time_utc
    """)
    if not rows:
        return 0
    by_date: dict = {}
    for r in rows:
        by_date.setdefault(r["d"], {})[r["event_type"]] = float(r["actual"])
    start = rows[0]["d"]
    end = datetime.utcnow().date()

    state = {"CN_CPI": None, "CN_IP": None}
    await conn.execute("TRUNCATE china_macro_daily")
    count = 0
    d = start
    while d <= end:
        if d in by_date:
            for k, v in by_date[d].items():
                if k in state:
                    state[k] = v
        await conn.execute(
            """
            INSERT INTO china_macro_daily
              (trade_date, pmi_mfg, pmi_nonmfg, cpi_yoy, ind_prod_yoy, data_source)
            VALUES ($1, NULL, NULL, $2, $3, 'FRED_OECD')
            ON CONFLICT (trade_date) DO UPDATE SET
              cpi_yoy      = EXCLUDED.cpi_yoy,
              ind_prod_yoy = EXCLUDED.ind_prod_yoy
            """,
            d, state["CN_CPI"], state["CN_IP"],
        )
        count += 1
        d += timedelta(days=1)
    print(f"[china] china_macro_daily: {count} daily rows")
    return count


async def ingest_all_china() -> None:
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        async with httpx.AsyncClient() as client:
            for et, (sid, hh, mm) in FRED_SERIES.items():
                try:
                    await ingest_series(client, conn, et, sid, hh, mm)
                except Exception as e:
                    print(f"[china] ERROR on {et}: {e}")
        await build_china_macro_daily(conn)
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(ingest_all_china())
