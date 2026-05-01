"""
Apply the event slicer to individual stocks.

For every (india_event, symbol) pair where both datasets overlap, compute the
stock's lead-up drift, release-day range, D+3 / D+5 hold flags, and D+5
resolution return. Writes to stock_event_reactions.

This makes endpoints like /stocks/{symbol}/event-reactions instant (pre-aggregated)
instead of live-querying per request.
"""

import asyncio
import os
from datetime import timedelta

import asyncpg

DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")

EVENT_TYPES = ("RBI_MPC", "UNION_BUDGET", "IN_CPI", "IN_WPI", "IN_IIP", "IN_GST", "IN_GDP")
LEAD_DAYS = 5
RES_DAYS = 5


async def ensure_table(conn) -> None:
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS stock_event_reactions (
          event_id              UUID NOT NULL,
          symbol                VARCHAR(20) NOT NULL,
          lead_up_drift_pct     NUMERIC(10,4),
          release_day_range_pct NUMERIC(10,4),
          initial_direction     SMALLINT,
          hold_d3               BOOLEAN,
          hold_d5               BOOLEAN,
          resolution_return_pct NUMERIC(10,4),
          computed_at           TIMESTAMPTZ DEFAULT NOW(),
          PRIMARY KEY (event_id, symbol)
        )
    """)
    await conn.execute("CREATE INDEX IF NOT EXISTS idx_ser_symbol ON stock_event_reactions(symbol)")


def sign(x: float) -> int:
    return 1 if x > 0 else -1 if x < 0 else 0


async def slice_one(conn, event_id, T, symbol: str) -> bool:
    T_date = T.date() if hasattr(T, "date") else T
    cs = await conn.fetch(
        """
        SELECT time::date AS d, open, high, low, close
        FROM stock_candles
        WHERE symbol = $1
          AND time::date BETWEEN $2 AND $3
        ORDER BY time
        """,
        symbol, T_date - timedelta(days=LEAD_DAYS + 3), T_date + timedelta(days=RES_DAYS + 3),
    )
    if len(cs) < 4:
        return False
    lead  = [c for c in cs if c["d"] < T_date]
    imp   = [c for c in cs if c["d"] == T_date]
    res   = [c for c in cs if c["d"] > T_date]
    if not lead or not imp or not res:
        return False

    lu_open = float(lead[0]["open"]); lu_close = float(lead[-1]["close"])
    drift_pct = (lu_close - lu_open) / lu_open * 100 if lu_open else 0

    imp_open = float(imp[0]["open"]); imp_close = float(imp[0]["close"])
    imp_high = float(imp[0]["high"]); imp_low = float(imp[0]["low"])
    range_pct = (imp_high - imp_low) / imp_open * 100 if imp_open else 0
    init_dir = sign(imp_close - imp_open)

    def close_at(days_min, days_max):
        sub = [c for c in res if days_min <= (c["d"] - T_date).days <= days_max]
        return float(sub[-1]["close"]) if sub else None

    p_d3 = close_at(2, 3)
    p_d5 = close_at(4, 5)
    hold_d3 = (p_d3 is not None and init_dir != 0 and (p_d3 - imp_close) * init_dir > 0) or None
    hold_d5 = (p_d5 is not None and init_dir != 0 and (p_d5 - imp_close) * init_dir > 0) or None

    res_return = (float(res[-1]["close"]) - imp_close) / imp_close * 100 if imp_close else 0

    await conn.execute(
        """
        INSERT INTO stock_event_reactions
          (event_id, symbol, lead_up_drift_pct, release_day_range_pct,
           initial_direction, hold_d3, hold_d5, resolution_return_pct)
        VALUES ($1,$2,$3,$4,$5,$6,$7,$8)
        ON CONFLICT (event_id, symbol) DO UPDATE SET
          lead_up_drift_pct=EXCLUDED.lead_up_drift_pct,
          release_day_range_pct=EXCLUDED.release_day_range_pct,
          initial_direction=EXCLUDED.initial_direction,
          hold_d3=EXCLUDED.hold_d3, hold_d5=EXCLUDED.hold_d5,
          resolution_return_pct=EXCLUDED.resolution_return_pct,
          computed_at=NOW()
        """,
        event_id, symbol, drift_pct, range_pct, init_dir, hold_d3, hold_d5, res_return,
    )
    return True


async def slice_all() -> None:
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        await ensure_table(conn)
        events = await conn.fetch(
            """
            SELECT event_id, release_time_utc, event_type FROM india_events
            WHERE event_type = ANY($1::text[])
            """,
            list(EVENT_TYPES),
        )
        symbols = await conn.fetch(
            "SELECT symbol FROM stock_master WHERE nifty_500 = TRUE OR nifty_100 = TRUE"
        )
        symbols = [r["symbol"] for r in symbols]
        print(f"[stock-event-slicer] {len(events)} events × {len(symbols)} symbols")

        done = 0
        for e in events:
            for s in symbols:
                if await slice_one(conn, e["event_id"], e["release_time_utc"], s):
                    done += 1
        print(f"[stock-event-slicer] {done} reactions written")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(slice_all())
