"""
Commodity aggregator — pre-computes regime × surprise × instrument stats from
commodity_event_reactions. Powers the /commodities/* decision endpoints.

Runs nightly after slicer_commodity. Truncates and rebuilds
commodity_event_stats on each run (idempotent).
"""

import asyncio
import os
from statistics import mean, median

import asyncpg

DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")

EVENT_TYPES = (
    "CORE_CPI", "CPI", "NFP", "FED_FUNDS", "PCE", "CORE_PCE",
    "UNEMPLOYMENT", "GDP",
    "EIA_CRUDE_STOCKS", "EIA_GASOLINE_STOCKS", "EIA_NATGAS_STORAGE",
    "OPEC_DECISION", "CN_PMI", "CN_CPI", "CN_IP",
)


def surprise_bucket(raw: float | None) -> int:
    if raw is None:
        return 99
    if raw > 0: return 1
    if raw < 0: return -1
    return 0


# OPEC decisions don't have a numeric "surprise"; we map the categorical
# decision onto the same -1/0/1 axis so it slots into commodity_event_stats
# without a schema change. -1 = cut (bullish for price), +1 = increase
# (bearish), 0 = hold.
OPEC_DECISION_TO_DIR: dict[str, int] = {
    "cut":      -1,
    "hold":      0,
    "increase":  1,
}


async def rebuild_stats(conn) -> int:
    rows = await conn.fetch("""
        SELECT e.event_id, e.event_type, e.fed_regime, e.surprise_raw,
               ced.opec_decision,
               cer.instrument, cer.d1_move_pct, cer.d5_move_pct
        FROM commodity_event_reactions cer
        JOIN economic_events e ON e.event_id = cer.event_id
        LEFT JOIN commodity_event_detail ced ON ced.event_id = e.event_id
        WHERE e.event_type = ANY($1::text[])
    """, list(EVENT_TYPES))

    groups: dict[tuple, list[tuple[float | None, float | None]]] = {}
    for r in rows:
        if r["event_type"] == "OPEC_DECISION":
            sdir = OPEC_DECISION_TO_DIR.get(r["opec_decision"], 99)
        else:
            sdir = surprise_bucket(float(r["surprise_raw"]) if r["surprise_raw"] is not None else None)
        reg = r["fed_regime"] or "ALL"
        d1 = float(r["d1_move_pct"]) if r["d1_move_pct"] is not None else None
        d5 = float(r["d5_move_pct"]) if r["d5_move_pct"] is not None else None
        # Always also record 'ALL' regime and 99 surprise for broad queries
        for key in (
            (r["event_type"], reg,   sdir, r["instrument"]),
            (r["event_type"], "ALL", sdir, r["instrument"]),
            (r["event_type"], reg,   99,   r["instrument"]),
            (r["event_type"], "ALL", 99,   r["instrument"]),
        ):
            groups.setdefault(key, []).append((d1, d5))

    await conn.execute("TRUNCATE commodity_event_stats")
    count = 0
    for (et, reg, sdir, inst), vals in groups.items():
        d1_vals = [v[0] for v in vals if v[0] is not None]
        d5_vals = [v[1] for v in vals if v[1] is not None]
        if len(d1_vals) < 3:
            continue
        up_d1 = sum(1 for v in d1_vals if v > 0) / len(d1_vals) * 100
        up_d5 = sum(1 for v in d5_vals if v > 0) / len(d5_vals) * 100 if d5_vals else None
        await conn.execute("""
            INSERT INTO commodity_event_stats
              (event_type, regime, surprise_dir, instrument, n_samples,
               avg_d1_move_pct, avg_d5_move_pct, median_d1_pct, median_d5_pct,
               up_rate_d1_pct, up_rate_d5_pct, avg_abs_d1_pct)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)
        """, et, reg, sdir, inst, len(d1_vals),
             round(mean(d1_vals), 3),
             round(mean(d5_vals), 3) if d5_vals else None,
             round(median(d1_vals), 3),
             round(median(d5_vals), 3) if d5_vals else None,
             round(up_d1, 2),
             round(up_d5, 2) if up_d5 is not None else None,
             round(mean(abs(v) for v in d1_vals), 3))
        count += 1
    print(f"[commodity_agg] commodity_event_stats: {count} rows")
    return count


async def run_all() -> None:
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        await rebuild_stats(conn)
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(run_all())
