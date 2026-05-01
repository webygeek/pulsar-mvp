"""
Commodity slicer — daily-window reaction builder.

Unlike the forex slicer (minute windows around a precise release time),
commodities use daily close series from FRED. For each event × instrument
pair, we compute:

  lead_up_drift_5d_pct — 5 trading days BEFORE release
  d0_close / d1_close / d3_close / d5_close — closes at / after release
  d1_move_pct, d3_move_pct, d5_move_pct
  directional_hold_d1/d3/d5 — did initial direction persist?
  max_drawdown_pct
  resolution_direction — sign of d5 - d0

Routes every event to every relevant instrument by default; for EIA weekly
reports we prefer instrument_hint to avoid noise (e.g., EIA crude → WTI
+ BRENT; EIA natgas → NATGAS only).
"""

import asyncio
import os
from datetime import date, timedelta

import asyncpg

DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")

# For each event type, the list of instruments worth slicing against.
# Macro (US / China) events fan out to every commodity; inventory events
# target their primary instrument plus a close echo.
EVENT_TO_INSTRUMENTS: dict[str, tuple[str, ...]] = {
    # US macro — cross-asset reactions
    "CORE_CPI":     ("GOLD", "SILVER", "WTI", "BRENT", "COPPER", "NATGAS"),
    "CPI":          ("GOLD", "SILVER", "WTI", "BRENT", "COPPER", "NATGAS"),
    "NFP":          ("GOLD", "SILVER", "WTI", "BRENT", "COPPER"),
    "FED_FUNDS":    ("GOLD", "SILVER", "WTI", "BRENT", "COPPER"),
    "PCE":          ("GOLD", "WTI", "BRENT", "COPPER"),
    "CORE_PCE":     ("GOLD", "WTI", "BRENT", "COPPER"),
    "UNEMPLOYMENT": ("GOLD", "WTI", "BRENT", "COPPER"),
    "GDP":          ("GOLD", "WTI", "BRENT", "COPPER"),
    # Supply / physical
    "EIA_CRUDE_STOCKS":    ("WTI", "BRENT"),
    "EIA_GASOLINE_STOCKS": ("WTI",),
    "EIA_NATGAS_STORAGE":  ("NATGAS",),
    "OPEC_DECISION":       ("WTI", "BRENT"),
    # China demand
    "CN_PMI":   ("COPPER", "BRENT", "WTI"),
    "CN_CPI":   ("COPPER",),
    "CN_IP":    ("COPPER", "BRENT"),
}


def sign(x: float) -> int:
    return 1 if x > 0 else -1 if x < 0 else 0


async def fetch_daily_closes(conn, instrument: str,
                              start: date, end: date) -> list[tuple[date, float]]:
    rows = await conn.fetch(
        """
        SELECT time::date AS d, close
        FROM price_candles
        WHERE instrument = $1 AND time::date BETWEEN $2 AND $3
        ORDER BY time
        """,
        instrument, start, end,
    )
    return [(r["d"], float(r["close"])) for r in rows]


def pick_close_on_or_after(series: list[tuple[date, float]], target: date) -> float | None:
    for d, c in series:
        if d >= target:
            return c
    return None


def pick_close_on_or_before(series: list[tuple[date, float]], target: date) -> float | None:
    prev = None
    for d, c in series:
        if d > target:
            break
        prev = c
    return prev


def slice_daily(series: list[tuple[date, float]], release_date: date) -> dict | None:
    if len(series) < 10:
        return None

    # Pre_close = last close on or before release_date - 1
    pre = pick_close_on_or_before(series, release_date - timedelta(days=1))
    d0  = pick_close_on_or_after(series, release_date)
    d1  = pick_close_on_or_after(series, release_date + timedelta(days=1))
    d3  = pick_close_on_or_after(series, release_date + timedelta(days=3))
    d5  = pick_close_on_or_after(series, release_date + timedelta(days=5))
    # Lead-up drift: 5d before release
    lu_start = pick_close_on_or_before(series, release_date - timedelta(days=6))

    if pre is None or d0 is None:
        return None

    def pct(a: float, b: float) -> float:
        return (a - b) / b * 100 if b else 0.0

    d0_move = pct(d0, pre)
    d1_move = pct(d1, pre) if d1 is not None else None
    d3_move = pct(d3, pre) if d3 is not None else None
    d5_move = pct(d5, pre) if d5 is not None else None
    lu_drift = pct(pre, lu_start) if lu_start else None
    init_dir = sign(d0 - pre)

    # Directional hold flags
    def held(later_move):
        if later_move is None or init_dir == 0:
            return None
        return later_move * init_dir > 0
    hold_d1 = held(d1_move)
    hold_d3 = held(d3_move)
    hold_d5 = held(d5_move)

    # Max drawdown in the opposite direction over d0..d5
    window = [(d, c) for d, c in series if release_date <= d <= release_date + timedelta(days=5)]
    if window:
        if init_dir > 0:
            worst = min(c for _, c in window)
            max_dd = pct(d0 - (d0 - worst), d0) * -1 if worst < d0 else 0.0
            max_dd = pct(worst, d0) * -1
        elif init_dir < 0:
            worst = max(c for _, c in window)
            max_dd = pct(worst, d0)
        else:
            max_dd = 0.0
    else:
        max_dd = 0.0

    res_dir = sign((d5 if d5 is not None else d0) - d0)

    return {
        "pre_close":              round(pre, 4),
        "d0_close":               round(d0, 4),
        "d1_close":               round(d1, 4) if d1 is not None else None,
        "d3_close":               round(d3, 4) if d3 is not None else None,
        "d5_close":               round(d5, 4) if d5 is not None else None,
        "d0_move_pct":            round(d0_move, 3),
        "d1_move_pct":            round(d1_move, 3) if d1_move is not None else None,
        "d3_move_pct":            round(d3_move, 3) if d3_move is not None else None,
        "d5_move_pct":            round(d5_move, 3) if d5_move is not None else None,
        "lead_up_drift_5d_pct":   round(lu_drift, 3) if lu_drift is not None else None,
        "initial_direction":      init_dir,
        "directional_hold_d1":    hold_d1,
        "directional_hold_d3":    hold_d3,
        "directional_hold_d5":    hold_d5,
        "max_drawdown_pct":       round(abs(max_dd), 3),
        "resolution_direction":   res_dir,
    }


async def slice_all_commodities() -> None:
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        instruments = [r["symbol"] for r in
                       await conn.fetch("SELECT symbol FROM commodity_instruments ORDER BY symbol")]
        if not instruments:
            print("[commodity_slicer] no instruments seeded")
            return

        # Fetch full daily series per instrument upfront (cheap — daily over 15y)
        series_by_inst: dict[str, list[tuple[date, float]]] = {}
        for inst in instruments:
            series_by_inst[inst] = await fetch_daily_closes(
                conn, inst, date(2009, 12, 1), date.today(),
            )
            print(f"[commodity_slicer] {inst}: {len(series_by_inst[inst])} daily closes")

        events = await conn.fetch(
            """
            SELECT event_id, event_type, release_time_utc
            FROM economic_events
            WHERE event_type = ANY($1::text[])
            ORDER BY release_time_utc
            """,
            list(EVENT_TO_INSTRUMENTS.keys()),
        )
        print(f"[commodity_slicer] {len(events)} events to consider")

        total_inserted = 0
        total_skipped  = 0
        for evt in events:
            et = evt["event_type"]
            insts = EVENT_TO_INSTRUMENTS.get(et, ())
            rel_date = evt["release_time_utc"].date()
            for inst in insts:
                series = series_by_inst.get(inst)
                if not series:
                    total_skipped += 1
                    continue
                result = slice_daily(series, rel_date)
                if result is None:
                    total_skipped += 1
                    continue
                await conn.execute(
                    """
                    INSERT INTO commodity_event_reactions
                      (event_id, instrument,
                       pre_close, d0_close, d1_close, d3_close, d5_close,
                       d0_move_pct, d1_move_pct, d3_move_pct, d5_move_pct,
                       lead_up_drift_5d_pct, initial_direction,
                       directional_hold_d1, directional_hold_d3, directional_hold_d5,
                       max_drawdown_pct, resolution_direction)
                    VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18)
                    ON CONFLICT (event_id, instrument) DO UPDATE SET
                      pre_close=EXCLUDED.pre_close, d0_close=EXCLUDED.d0_close,
                      d1_close=EXCLUDED.d1_close, d3_close=EXCLUDED.d3_close,
                      d5_close=EXCLUDED.d5_close,
                      d0_move_pct=EXCLUDED.d0_move_pct,
                      d1_move_pct=EXCLUDED.d1_move_pct,
                      d3_move_pct=EXCLUDED.d3_move_pct,
                      d5_move_pct=EXCLUDED.d5_move_pct,
                      lead_up_drift_5d_pct=EXCLUDED.lead_up_drift_5d_pct,
                      initial_direction=EXCLUDED.initial_direction,
                      directional_hold_d1=EXCLUDED.directional_hold_d1,
                      directional_hold_d3=EXCLUDED.directional_hold_d3,
                      directional_hold_d5=EXCLUDED.directional_hold_d5,
                      max_drawdown_pct=EXCLUDED.max_drawdown_pct,
                      resolution_direction=EXCLUDED.resolution_direction,
                      computed_at=NOW()
                    """,
                    evt["event_id"], inst,
                    result["pre_close"], result["d0_close"], result["d1_close"],
                    result["d3_close"], result["d5_close"],
                    result["d0_move_pct"], result["d1_move_pct"],
                    result["d3_move_pct"], result["d5_move_pct"],
                    result["lead_up_drift_5d_pct"], result["initial_direction"],
                    result["directional_hold_d1"], result["directional_hold_d3"],
                    result["directional_hold_d5"],
                    result["max_drawdown_pct"], result["resolution_direction"],
                )
                total_inserted += 1
        print(f"[commodity_slicer] inserted={total_inserted} skipped={total_skipped}")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(slice_all_commodities())
