"""
Slicer engine — computes 3-phase reactions for every event × instrument.

Phases:
  Lead-Up (T-60 to T):  drift pips, drift direction
  Impact  (T to T+5):   spike pips, slippage range, initial direction
  Resolution (T+5 to T+4h): directional holds at 15/60/240 min, reversion minute,
                             max drawdown, resolution direction

Skips events without enough surrounding price data (e.g. weekends for some pairs,
or events that fall outside the price-data date range).
"""

import asyncio
import os
from datetime import timedelta

import asyncpg

DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")

PIP_SIZE = {
    "EURUSD": 0.0001,
    "GBPUSD": 0.0001,
    "USDJPY": 0.01,
}

LEAD_UP_MIN = 60
IMPACT_MIN = 5
RESOLUTION_HR = 4

SLICE_EVENT_TYPES = (
    "CPI", "CORE_CPI", "NFP", "UNEMPLOYMENT", "GDP", "PCE", "CORE_PCE",
    "ECB_RATE",
)


def pips(price_delta: float, instrument: str) -> float:
    return price_delta / PIP_SIZE[instrument]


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


def price_at_or_before(candles, target_time):
    last = None
    for c in candles:
        if c["time"] <= target_time:
            last = c
        else:
            break
    return float(last["close"]) if last else None


def slice_reaction(candles, T, instrument):
    """Return a dict of reaction metrics, or None if data is insufficient."""
    if len(candles) < 30:
        return None

    impact_end = T + timedelta(minutes=IMPACT_MIN)
    lead_up = [c for c in candles if c["time"] < T]
    impact  = [c for c in candles if T <= c["time"] < impact_end]
    resolution = [c for c in candles if c["time"] >= impact_end]

    if not lead_up or not impact or not resolution:
        return None

    # Lead-up
    lu_open  = float(lead_up[0]["open"])
    lu_close = float(lead_up[-1]["close"])
    drift_pips = pips(lu_close - lu_open, instrument)
    drift_dir = sign(lu_close - lu_open)

    # Impact
    imp_open  = float(impact[0]["open"])
    imp_close = float(impact[-1]["close"])
    imp_high  = max(float(c["high"]) for c in impact)
    imp_low   = min(float(c["low"])  for c in impact)
    spike_pips = pips(imp_high - imp_low, instrument)
    slippage_pips = pips(max(imp_high - imp_open, imp_open - imp_low), instrument)
    initial_dir = sign(imp_close - imp_open)

    # Resolution
    p_15  = price_at_or_before(candles, T + timedelta(minutes=15))
    p_60  = price_at_or_before(candles, T + timedelta(minutes=60))
    p_240 = price_at_or_before(candles, T + timedelta(minutes=240))

    def held(p_later, base, direction):
        if p_later is None or direction == 0:
            return None
        return (p_later - base) * direction > 0

    hold_15  = held(p_15,  imp_open, initial_dir)
    hold_60  = held(p_60,  imp_open, initial_dir)
    hold_240 = held(p_240, imp_open, initial_dir)

    # Reversion: first minute in resolution where price crosses back through impact open
    reversion_minute = None
    for c in resolution:
        mins = int((c["time"] - T).total_seconds() / 60)
        if initial_dir > 0 and float(c["low"]) <= imp_open:
            reversion_minute = mins
            break
        if initial_dir < 0 and float(c["high"]) >= imp_open:
            reversion_minute = mins
            break

    # Max adverse excursion from impact close in initial direction
    max_dd_pips = 0.0
    for c in resolution:
        if initial_dir > 0:
            dd = pips(imp_close - float(c["low"]), instrument)
        elif initial_dir < 0:
            dd = pips(float(c["high"]) - imp_close, instrument)
        else:
            dd = 0.0
        if dd > max_dd_pips:
            max_dd_pips = dd

    final_price = float(resolution[-1]["close"])
    res_dir = sign(final_price - imp_close)

    return {
        "lead_up_drift_pips": drift_pips,
        "drift_direction": drift_dir,
        "spike_pips": spike_pips,
        "slippage_range_pips": slippage_pips,
        "initial_direction": initial_dir,
        "directional_hold_15": hold_15,
        "directional_hold_60": hold_60,
        "directional_hold_240": hold_240,
        "reversion_minute": reversion_minute,
        "max_drawdown_pips": max_dd_pips,
        "resolution_direction": res_dir,
        "impact_open": imp_open,
        "impact_close": imp_close,
        "close_5m": imp_close,               # by definition — impact window ends at T+5
        "close_15m": p_15,
        "close_60m": p_60,
        "close_240m": p_240,
    }


async def ensure_unique_constraint(conn):
    await conn.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_event_instrument
          ON event_reactions(event_id, instrument)
        """
    )


async def slice_all():
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        await ensure_unique_constraint(conn)

        instruments = [
            r["instrument"]
            for r in await conn.fetch("SELECT DISTINCT instrument FROM price_candles")
        ]
        if not instruments:
            print("[slicer] no price_candles — nothing to slice")
            return

        # Price range from MV (instant) — avoids scanning all TimescaleDB chunks.
        range_rows = await conn.fetch(
            "SELECT instrument, earliest, latest FROM instrument_price_range"
        )
        price_ranges = {r["instrument"]: r for r in range_rows}

        events = await conn.fetch(
            """
            SELECT event_id, event_type, release_time_utc
            FROM economic_events
            WHERE event_type = ANY($1::text[])
            ORDER BY release_time_utc
            """,
            list(SLICE_EVENT_TYPES),
        )
        print(f"[slicer] {len(events)} events × {len(instruments)} instruments = {len(events)*len(instruments)} potential reactions")

        for inst in instruments:
            rng = price_ranges.get(inst)
            if rng is None:
                print(f"[slicer] {inst}: no price data — skipping")
                continue
            print(f"[slicer] {inst} price range {rng['earliest']} → {rng['latest']}")

            inserted = 0
            skipped = 0
            for evt in events:
                T = evt["release_time_utc"]
                if T < rng["earliest"] + timedelta(minutes=LEAD_UP_MIN):
                    skipped += 1; continue
                if T > rng["latest"] - timedelta(hours=RESOLUTION_HR):
                    skipped += 1; continue

                candles = await fetch_candles(
                    conn, inst, T - timedelta(minutes=LEAD_UP_MIN), T + timedelta(hours=RESOLUTION_HR)
                )
                result = slice_reaction(candles, T, inst)
                if result is None:
                    skipped += 1; continue

                await conn.execute(
                    """
                    INSERT INTO event_reactions
                        (event_id, instrument, lead_up_drift_pips, drift_direction,
                         spike_pips, slippage_range_pips, initial_direction,
                         directional_hold_15, directional_hold_60, directional_hold_240,
                         reversion_minute, max_drawdown_pips, resolution_direction,
                         impact_open, impact_close, close_5m, close_15m, close_60m, close_240m)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13,
                            $14, $15, $16, $17, $18, $19)
                    ON CONFLICT (event_id, instrument) DO UPDATE SET
                        lead_up_drift_pips   = EXCLUDED.lead_up_drift_pips,
                        drift_direction      = EXCLUDED.drift_direction,
                        spike_pips           = EXCLUDED.spike_pips,
                        slippage_range_pips  = EXCLUDED.slippage_range_pips,
                        initial_direction    = EXCLUDED.initial_direction,
                        directional_hold_15  = EXCLUDED.directional_hold_15,
                        directional_hold_60  = EXCLUDED.directional_hold_60,
                        directional_hold_240 = EXCLUDED.directional_hold_240,
                        reversion_minute     = EXCLUDED.reversion_minute,
                        max_drawdown_pips    = EXCLUDED.max_drawdown_pips,
                        resolution_direction = EXCLUDED.resolution_direction,
                        impact_open          = EXCLUDED.impact_open,
                        impact_close         = EXCLUDED.impact_close,
                        close_5m             = EXCLUDED.close_5m,
                        close_15m            = EXCLUDED.close_15m,
                        close_60m            = EXCLUDED.close_60m,
                        close_240m           = EXCLUDED.close_240m,
                        computed_at          = NOW()
                    """,
                    evt["event_id"], inst,
                    result["lead_up_drift_pips"], result["drift_direction"],
                    result["spike_pips"], result["slippage_range_pips"],
                    result["initial_direction"],
                    result["directional_hold_15"], result["directional_hold_60"], result["directional_hold_240"],
                    result["reversion_minute"], result["max_drawdown_pips"],
                    result["resolution_direction"],
                    result["impact_open"], result["impact_close"],
                    result["close_5m"], result["close_15m"], result["close_60m"], result["close_240m"],
                )
                inserted += 1
            print(f"[slicer] {inst}: inserted={inserted} skipped={skipped}")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(slice_all())
