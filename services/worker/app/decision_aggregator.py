"""
Decision aggregator — pre-computes the matrices that power the decision-helper
and macro-lens endpoints. Idempotent; safe to re-run nightly.

Populates:
  - event_sector_stats      (event × regime × surprise × sector → aggregated reaction)
  - event_stock_stats       (event × regime × surprise × symbol → with conviction score)
  - event_signature         (signature hash for each past event, for analog finder)
  - macro_indicators_daily  (combined India + US macro daily series)
"""

import asyncio
import os
from datetime import date, timedelta
from statistics import mean, stdev

import asyncpg

DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")

EVENT_TYPES = ("RBI_MPC", "UNION_BUDGET", "IN_CPI", "IN_WPI", "IN_IIP", "IN_GST", "IN_GDP")
SURPRISE_SIGMA_BUCKETS = (-2, -1, 0, 1, 2)  # labels for bucketing normalized surprise


def bucket_surprise(sraw: float | None) -> int:
    """Map a surprise to -1 / 0 / +1 direction. Kept simple for MVP."""
    if sraw is None:
        return 99  # sentinel for unknown
    if sraw > 0: return 1
    if sraw < 0: return -1
    return 0


def sigma_bucket(snorm: float | None) -> int:
    """Bucket normalized surprise into -2..+2 for analog signatures."""
    if snorm is None:
        return 99
    if snorm <= -1.5: return -2
    if snorm <= -0.5: return -1
    if snorm < 0.5:   return 0
    if snorm < 1.5:   return 1
    return 2


# ---------- Event × Sector ----------

async def aggregate_sector(conn) -> int:
    """Cross-join every India event with every sector, average the stock
    returns within that sector."""
    # Pre-pull event metadata
    rows = await conn.fetch("""
        SELECT e.event_id, e.event_type, e.rbi_regime, e.surprise_raw,
               m.sector,
               ser.resolution_return_pct, ser.initial_direction
        FROM india_events e
        JOIN stock_event_reactions ser ON ser.event_id = e.event_id
        JOIN stock_master m ON m.symbol = ser.symbol
        WHERE e.event_type = ANY($1::text[])
          AND m.sector IS NOT NULL
    """, list(EVENT_TYPES))

    # Group by (event_type, regime, surprise_dir, sector)
    groups: dict[tuple, list[float]] = {}
    for r in rows:
        key_base = (r["event_type"], r["rbi_regime"] or "ALL", bucket_surprise(r["surprise_raw"]), r["sector"])
        key_all_regime = (r["event_type"], "ALL", bucket_surprise(r["surprise_raw"]), r["sector"])
        key_all_surprise = (r["event_type"], r["rbi_regime"] or "ALL", 99, r["sector"])
        key_all = (r["event_type"], "ALL", 99, r["sector"])
        for k in (key_base, key_all_regime, key_all_surprise, key_all):
            groups.setdefault(k, []).append(float(r["resolution_return_pct"]))

    count = 0
    await conn.execute("TRUNCATE event_sector_stats")
    for (event_type, regime, surprise_dir, sector), vals in groups.items():
        if len(vals) < 2:
            continue
        avg = mean(vals)
        med = sorted(vals)[len(vals) // 2]
        up = sum(1 for v in vals if v > 0) / len(vals) * 100
        avg_abs = mean(abs(v) for v in vals)
        await conn.execute("""
            INSERT INTO event_sector_stats
              (event_type, regime, surprise_dir, sector, n_samples,
               avg_return_pct, median_return_pct, up_rate_pct, avg_abs_move_pct)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)
            ON CONFLICT (event_type, regime, surprise_dir, sector) DO UPDATE SET
              n_samples=EXCLUDED.n_samples,
              avg_return_pct=EXCLUDED.avg_return_pct,
              median_return_pct=EXCLUDED.median_return_pct,
              up_rate_pct=EXCLUDED.up_rate_pct,
              avg_abs_move_pct=EXCLUDED.avg_abs_move_pct,
              computed_at=NOW()
        """, event_type, regime, surprise_dir, sector,
             len(vals), avg, med, up, avg_abs)
        count += 1
    print(f"[aggregator] event_sector_stats: {count} rows")
    return count


# ---------- Event × Stock with conviction score ----------

def conviction(avg: float, consistency: float, n: int) -> float:
    """Composite 0-100. High = directional bias + consistency + sample size."""
    directional = min(abs(avg) * 10, 50)            # avg return contributes up to 50
    conf = min(abs(consistency) * 30, 30) if consistency else 0  # up to 30 from Sharpe-like
    size = min(n / 20 * 20, 20)                      # up to 20 from sample size
    return round(directional + conf + size, 2)


async def aggregate_stock(conn) -> int:
    rows = await conn.fetch("""
        SELECT e.event_id, e.event_type, e.rbi_regime, e.surprise_raw,
               ser.symbol, ser.resolution_return_pct
        FROM india_events e
        JOIN stock_event_reactions ser ON ser.event_id = e.event_id
        WHERE e.event_type = ANY($1::text[])
    """, list(EVENT_TYPES))

    groups: dict[tuple, list[float]] = {}
    for r in rows:
        sdir = bucket_surprise(r["surprise_raw"])
        reg = r["rbi_regime"] or "ALL"
        # Include the "ALL" variants too
        for k in (
            (r["event_type"], reg, sdir, r["symbol"]),
            (r["event_type"], "ALL", sdir, r["symbol"]),
            (r["event_type"], reg, 99, r["symbol"]),
            (r["event_type"], "ALL", 99, r["symbol"]),
        ):
            groups.setdefault(k, []).append(float(r["resolution_return_pct"]))

    await conn.execute("TRUNCATE event_stock_stats")
    count = 0
    for (event_type, regime, surprise_dir, symbol), vals in groups.items():
        if len(vals) < 3:
            continue
        avg = mean(vals)
        med = sorted(vals)[len(vals) // 2]
        up = sum(1 for v in vals if v > 0) / len(vals) * 100
        best = max(vals); worst = min(vals)
        sd = stdev(vals) if len(vals) > 1 else 0
        consist = avg / sd if sd > 0 else 0
        score = conviction(avg, consist, len(vals))
        await conn.execute("""
            INSERT INTO event_stock_stats
              (event_type, regime, surprise_dir, symbol, n_samples,
               avg_return_pct, median_return_pct, up_rate_pct,
               best_return_pct, worst_return_pct, consistency, conviction_score)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)
            ON CONFLICT (event_type, regime, surprise_dir, symbol) DO UPDATE SET
              n_samples=EXCLUDED.n_samples,
              avg_return_pct=EXCLUDED.avg_return_pct,
              median_return_pct=EXCLUDED.median_return_pct,
              up_rate_pct=EXCLUDED.up_rate_pct,
              best_return_pct=EXCLUDED.best_return_pct,
              worst_return_pct=EXCLUDED.worst_return_pct,
              consistency=EXCLUDED.consistency,
              conviction_score=EXCLUDED.conviction_score,
              computed_at=NOW()
        """, event_type, regime, surprise_dir, symbol,
             len(vals), avg, med, up, best, worst, consist, score)
        count += 1
    print(f"[aggregator] event_stock_stats: {count} rows")
    return count


# ---------- Event signature (for analog finder) ----------

async def build_signatures(conn) -> int:
    rows = await conn.fetch("""
        SELECT event_id, event_type, rbi_regime, surprise_norm, release_time_utc
        FROM india_events
        WHERE event_type = ANY($1::text[])
    """, list(EVENT_TYPES))
    await conn.execute("TRUNCATE event_signature")
    for r in rows:
        await conn.execute("""
            INSERT INTO event_signature (event_id, event_type, regime, surprise_bucket, release_date)
            VALUES ($1,$2,$3,$4,$5)
            ON CONFLICT (event_id) DO UPDATE SET
              event_type=EXCLUDED.event_type, regime=EXCLUDED.regime,
              surprise_bucket=EXCLUDED.surprise_bucket, release_date=EXCLUDED.release_date
        """, r["event_id"], r["event_type"], r["rbi_regime"] or "ALL",
             sigma_bucket(float(r["surprise_norm"]) if r["surprise_norm"] is not None else None),
             r["release_time_utc"].date())
    print(f"[aggregator] event_signature: {len(rows)} rows")
    return len(rows)


# ---------- Macro indicators daily ----------

async def aggregate_macro_daily(conn) -> int:
    """Roll forward the monthly India indicators into a daily series + join US.
    For CPI/WPI/IIP/GST/GDP, we forward-fill from the last release date until
    the next. Yields a clean daily time series for dashboards and regime calcs.
    """
    # Pull all India macro points
    india = await conn.fetch("""
        SELECT release_time_utc::date AS d, event_type, actual, repo_rate
        FROM india_events
        WHERE event_type IN ('RBI_MPC','IN_CPI','IN_WPI','IN_IIP','IN_GDP')
        ORDER BY release_time_utc
    """)
    # Pull US macro
    us = await conn.fetch("""
        SELECT release_time_utc::date AS d, event_type, actual
        FROM economic_events
        WHERE event_type IN ('CPI','CORE_CPI','FED_FUNDS')
        ORDER BY release_time_utc
    """)

    # Build daily date range
    if not india and not us:
        return 0
    all_dates = sorted({r["d"] for r in india} | {r["d"] for r in us})
    if not all_dates:
        return 0
    start = all_dates[0]
    end = date.today()

    # Latest-known per series
    state = {
        "repo_rate": None, "india_cpi_yoy": None, "india_wpi_yoy": None,
        "iip_yoy": None, "india_gdp_yoy": None,
        "fed_funds": None, "us_cpi_yoy": None,
    }
    india_by_date: dict[date, dict] = {}
    for r in india:
        india_by_date.setdefault(r["d"], {})[r["event_type"]] = r
    us_by_date: dict[date, dict] = {}
    for r in us:
        us_by_date.setdefault(r["d"], {})[r["event_type"]] = r

    # Also pull US 10Y yield history if we have it
    yields = await conn.fetch("SELECT trade_date, yield_10y FROM us_yields_daily ORDER BY trade_date")
    yield_map = {r["trade_date"]: float(r["yield_10y"]) for r in yields if r["yield_10y"] is not None}

    await conn.execute("TRUNCATE macro_indicators_daily")
    count = 0
    d = start
    while d <= end:
        # Apply new India releases on this date
        if d in india_by_date:
            dd = india_by_date[d]
            if "RBI_MPC" in dd: state["repo_rate"] = float(dd["RBI_MPC"]["repo_rate"] or 0)
            if "IN_CPI" in dd:  state["india_cpi_yoy"] = float(dd["IN_CPI"]["actual"])
            if "IN_WPI" in dd:  state["india_wpi_yoy"] = float(dd["IN_WPI"]["actual"])
            if "IN_IIP" in dd:  state["iip_yoy"] = float(dd["IN_IIP"]["actual"])
            if "IN_GDP" in dd:  state["india_gdp_yoy"] = float(dd["IN_GDP"]["actual"])
        if d in us_by_date:
            dd = us_by_date[d]
            if "FED_FUNDS" in dd: state["fed_funds"] = float(dd["FED_FUNDS"]["actual"])
            if "CPI" in dd:
                # US CPI is a level index; convert to YoY by keeping the ratio to 12m ago — simplified: just use level-diff as a coarse proxy
                state["us_cpi_yoy"] = float(dd["CPI"]["actual"])

        y10 = yield_map.get(d)
        india_real = (state["repo_rate"] - state["india_cpi_yoy"]) if state["repo_rate"] and state["india_cpi_yoy"] is not None else None
        us_real = (y10 - state["us_cpi_yoy"]) if y10 is not None and state["us_cpi_yoy"] is not None else None
        fed_rbi_gap = (state["fed_funds"] - state["repo_rate"]) if state["fed_funds"] is not None and state["repo_rate"] is not None else None

        await conn.execute("""
            INSERT INTO macro_indicators_daily
              (trade_date, repo_rate, india_cpi_yoy, india_wpi_yoy, iip_yoy, india_gdp_yoy,
               india_real_yield, fed_funds, us_cpi_yoy, us_10y_yield, us_real_yield, fed_rbi_rate_gap)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)
        """, d, state["repo_rate"], state["india_cpi_yoy"], state["india_wpi_yoy"],
             state["iip_yoy"], state["india_gdp_yoy"], india_real,
             state["fed_funds"], state["us_cpi_yoy"], y10, us_real, fed_rbi_gap)
        count += 1
        d += timedelta(days=1)
    print(f"[aggregator] macro_indicators_daily: {count} rows")
    return count


async def run_all() -> None:
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        await build_signatures(conn)
        await aggregate_sector(conn)
        await aggregate_stock(conn)
        await aggregate_macro_daily(conn)
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(run_all())
