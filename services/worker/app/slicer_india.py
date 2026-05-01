"""
India index slicer — points-based, day-granular (Bhav Copy is EOD only).

Phases (day-scale; intraday minute-scale arrives with Kite live layer):
  Lead-Up:    T-5d → T-1d      (pre-event drift)
  Impact:     T (release day)  (release-day open → close range)
  Resolution: T+1d → T+5d      (trend vs. fade over week)

Nifty/BankNifty/Sensex move in points, not pips. Output columns are
named *_points in india_event_reactions.

When intraday candles become available for a given day, this module can
be called with a finer granularity — phases auto-scale off candle spacing.
"""

import asyncio
import os
from datetime import timedelta

import asyncpg

DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")

INDIA_INSTRUMENTS = ("NIFTY", "BANKNIFTY", "SENSEX")

# Day-scale phases (Bhav Copy is EOD)
LEAD_UP_DAYS = 5
RESOLUTION_DAYS = 5

SLICE_EVENT_TYPES = (
    "RBI_MPC", "UNION_BUDGET",
    "IN_CPI", "IN_WPI", "IN_IIP", "IN_GST", "IN_GDP",
)


def sign(x: float) -> int:
    return 1 if x > 0 else -1 if x < 0 else 0


async def fetch_candles(conn, instrument: str, start, end):
    return await conn.fetch(
        """
        SELECT time, open, high, low, close
        FROM price_candles
        WHERE instrument = $1 AND time >= $2 AND time <= $3
        ORDER BY time
        """,
        instrument, start, end,
    )


def slice_day_reaction(candles, T):
    """Day-granular slicer. candles span T-LEAD_UP_DAYS to T+RESOLUTION_DAYS."""
    # Split on release day. We treat T as a date boundary — all candles
    # with time < T are lead-up, == T is impact, > T is resolution.
    T_date = T.date()
    lead_up = [c for c in candles if c["time"].date() < T_date]
    impact  = [c for c in candles if c["time"].date() == T_date]
    resolution = [c for c in candles if c["time"].date() > T_date]

    if not lead_up or not impact or not resolution:
        return None

    # Lead-up: drift over prior window
    lu_open  = float(lead_up[0]["open"])
    lu_close = float(lead_up[-1]["close"])
    drift_pts = lu_close - lu_open
    drift_dir = sign(drift_pts)

    # Impact: release day
    imp = impact[0]
    imp_open = float(imp["open"])
    imp_close = float(imp["close"])
    imp_high = float(imp["high"])
    imp_low = float(imp["low"])
    spike_pts = imp_high - imp_low
    slippage_pts = max(imp_high - imp_open, imp_open - imp_low)
    initial_dir = sign(imp_close - imp_open)

    # Resolution: day-end closes at D+1, D+3, D+5 (nearest trading days)
    def close_at_offset(days_min: int, days_max: int) -> float | None:
        subset = [c for c in resolution if days_min <= (c["time"].date() - T_date).days <= days_max]
        return float(subset[-1]["close"]) if subset else None

    p_d1  = close_at_offset(1, 1)
    p_d3  = close_at_offset(2, 3)
    p_d5  = close_at_offset(4, 5)

    def held(p_later, direction):
        if p_later is None or direction == 0:
            return None
        return (p_later - imp_close) * direction > 0

    # Reuse the 15/60/240 column names but semantically they're D+1/D+3/D+5
    hold_d1 = held(p_d1, initial_dir)
    hold_d3 = held(p_d3, initial_dir)
    hold_d5 = held(p_d5, initial_dir)

    # Reversion: first resolution day where price crosses back through impact close
    reversion_day = None
    for c in resolution:
        day_offset = (c["time"].date() - T_date).days
        if initial_dir > 0 and float(c["low"]) <= imp_close:
            reversion_day = day_offset; break
        if initial_dir < 0 and float(c["high"]) >= imp_close:
            reversion_day = day_offset; break

    # Max adverse excursion from impact close
    max_dd = 0.0
    for c in resolution:
        if initial_dir > 0:
            dd = imp_close - float(c["low"])
        elif initial_dir < 0:
            dd = float(c["high"]) - imp_close
        else:
            dd = 0.0
        if dd > max_dd:
            max_dd = dd

    final = float(resolution[-1]["close"])
    res_dir = sign(final - imp_close)

    return {
        "lead_up_drift_points": drift_pts,
        "drift_direction": drift_dir,
        "spike_points": spike_pts,
        "slippage_range_points": slippage_pts,
        "initial_direction": initial_dir,
        "directional_hold_15": hold_d1,   # D+1
        "directional_hold_60": hold_d3,   # D+3
        "directional_hold_240": hold_d5,  # D+5
        "reversion_minute": reversion_day,  # stored as day offset for daily mode
        "max_drawdown_points": max_dd,
        "resolution_direction": res_dir,
    }


async def slice_all_india():
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        events = await conn.fetch(
            """
            SELECT event_id, event_type, release_time_utc
            FROM india_events
            WHERE event_type = ANY($1::text[])
            ORDER BY release_time_utc
            """,
            list(SLICE_EVENT_TYPES),
        )
        print(f"[slicer-india] {len(events)} events × {len(INDIA_INSTRUMENTS)} instruments")

        for inst in INDIA_INSTRUMENTS:
            rng = await conn.fetchrow(
                "SELECT MIN(time) AS earliest, MAX(time) AS latest FROM price_candles WHERE instrument = $1",
                inst,
            )
            if rng["earliest"] is None:
                print(f"[slicer-india] {inst}: no price data yet, skipping")
                continue
            print(f"[slicer-india] {inst} price range {rng['earliest']} → {rng['latest']}")

            inserted = 0
            skipped = 0
            for evt in events:
                T = evt["release_time_utc"]
                win_start = T - timedelta(days=LEAD_UP_DAYS + 2)  # buffer for weekends
                win_end   = T + timedelta(days=RESOLUTION_DAYS + 2)
                if T < rng["earliest"] + timedelta(days=LEAD_UP_DAYS):
                    skipped += 1; continue
                if T > rng["latest"] - timedelta(days=RESOLUTION_DAYS):
                    skipped += 1; continue

                candles = await fetch_candles(conn, inst, win_start, win_end)
                result = slice_day_reaction(candles, T)
                if result is None:
                    skipped += 1; continue

                await conn.execute(
                    """
                    INSERT INTO india_event_reactions
                        (event_id, instrument, lead_up_drift_points, drift_direction,
                         spike_points, slippage_range_points, initial_direction,
                         directional_hold_15, directional_hold_60, directional_hold_240,
                         reversion_minute, max_drawdown_points, resolution_direction)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13)
                    ON CONFLICT (event_id, instrument) DO UPDATE SET
                      lead_up_drift_points  = EXCLUDED.lead_up_drift_points,
                      drift_direction       = EXCLUDED.drift_direction,
                      spike_points          = EXCLUDED.spike_points,
                      slippage_range_points = EXCLUDED.slippage_range_points,
                      initial_direction     = EXCLUDED.initial_direction,
                      directional_hold_15   = EXCLUDED.directional_hold_15,
                      directional_hold_60   = EXCLUDED.directional_hold_60,
                      directional_hold_240  = EXCLUDED.directional_hold_240,
                      reversion_minute      = EXCLUDED.reversion_minute,
                      max_drawdown_points   = EXCLUDED.max_drawdown_points,
                      resolution_direction  = EXCLUDED.resolution_direction,
                      computed_at           = NOW()
                    """,
                    evt["event_id"], inst,
                    result["lead_up_drift_points"], result["drift_direction"],
                    result["spike_points"], result["slippage_range_points"],
                    result["initial_direction"],
                    result["directional_hold_15"], result["directional_hold_60"], result["directional_hold_240"],
                    result["reversion_minute"], result["max_drawdown_points"],
                    result["resolution_direction"],
                )
                inserted += 1
            print(f"[slicer-india] {inst}: inserted={inserted} skipped={skipped}")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(slice_all_india())
