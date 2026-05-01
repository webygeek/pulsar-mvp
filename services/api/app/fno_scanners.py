"""
F&O scanner v3 — straddle/strangle edge scan, butterfly/condor backtest,
pin heatmap, OI velocity, max-OI wall visualization.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException
from sqlalchemy import text

from .db import engine

router = APIRouter(prefix="/fno", tags=["fno-scanners"])

UND = {"NIFTY", "BANKNIFTY", "SENSEX"}


@router.get("/straddle-edge-scan")
async def straddle_edge_scan(underlying: Literal["NIFTY","BANKNIFTY","SENSEX"]="NIFTY",
                              dte_min: int = 1, dte_max: int = 30):
    """For each past expiry in range, report priced straddle vs realized range.
       Positive edge = straddle overpriced (sellers win)."""
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            WITH setups AS (
              SELECT a.trade_date, a.expiry, a.atm_straddle_price, a.days_to_expiry, a.spot_close
              FROM options_analytics_daily a
              WHERE a.underlying = :u
                AND a.days_to_expiry BETWEEN :d_min AND :d_max
                AND a.expiry < CURRENT_DATE
            )
            SELECT s.trade_date, s.expiry, s.days_to_expiry, s.atm_straddle_price,
                   f.high - f.low AS realized_range_on_expiry,
                   (s.atm_straddle_price - (f.high - f.low)) AS edge_points
            FROM setups s
            JOIN index_futures_daily f
              ON f.underlying = :u AND f.expiry = s.expiry AND f.trade_date = s.expiry
            WHERE s.atm_straddle_price IS NOT NULL
            ORDER BY s.trade_date DESC
        """), {"u": underlying, "d_min": dte_min, "d_max": dte_max})
        data = [dict(r._mapping) for r in rows]

    if not data:
        return {"samples": [], "summary": None}
    edges = [float(r["edge_points"]) for r in data if r["edge_points"] is not None]
    wins = sum(1 for e in edges if e > 0)
    return {
        "underlying": underlying,
        "dte_window": [dte_min, dte_max],
        "samples": data[:80],
        "summary": {
            "n": len(edges),
            "avg_edge": round(sum(edges)/len(edges), 1) if edges else None,
            "short_straddle_win_rate_pct": round(wins/len(edges)*100, 2) if edges else None,
        },
    }


@router.get("/strangle-edge-scan")
async def strangle_edge_scan(underlying: str = "NIFTY",
                              otm_pct: float = 2.0,
                              dte_min: int = 1, dte_max: int = 30):
    """Short-strangle with strikes `otm_pct` from spot: how often did price stay
    within that range at expiry?"""
    if underlying not in UND:
        raise HTTPException(400, "bad underlying")
    async with engine.connect() as conn:
        setup_rows = await conn.execute(text("""
            SELECT a.trade_date, a.expiry, a.spot_close, a.days_to_expiry
            FROM options_analytics_daily a
            WHERE a.underlying = :u
              AND a.days_to_expiry BETWEEN :d_min AND :d_max
              AND a.expiry < CURRENT_DATE
        """), {"u": underlying, "d_min": dte_min, "d_max": dte_max})
        setups = [dict(r._mapping) for r in setup_rows]

        wins = 0; samples = []
        for s in setups:
            if s["spot_close"] is None: continue
            setup_spot = float(s["spot_close"])
            upper = setup_spot * (1 + otm_pct/100)
            lower = setup_spot * (1 - otm_pct/100)
            row = (await conn.execute(text("""
                SELECT close FROM index_futures_daily
                WHERE underlying = :u AND expiry = :e AND trade_date = :e LIMIT 1
            """), {"u": underlying, "e": s["expiry"]})).first()
            if not row: continue
            expiry_close = float(row._mapping["close"])
            won = lower <= expiry_close <= upper
            if won: wins += 1
            samples.append({
                "expiry": str(s["expiry"]),
                "setup_spot": setup_spot,
                "upper": round(upper, 0),
                "lower": round(lower, 0),
                "expiry_close": round(expiry_close, 0),
                "won": won,
            })
    if not samples:
        return {"samples": [], "win_rate_pct": None}
    return {
        "underlying": underlying,
        "otm_pct": otm_pct,
        "dte_window": [dte_min, dte_max],
        "n": len(samples),
        "win_rate_pct": round(wins/len(samples)*100, 2),
        "samples": samples[:50],
    }


@router.get("/pin-heatmap")
async def pin_heatmap(underlying: str = "NIFTY"):
    """OI concentration per strike for the nearest expiry — the 'pin' visualization."""
    if underlying not in UND:
        raise HTTPException(400, "bad underlying")
    async with engine.connect() as conn:
        exp = (await conn.execute(text("""
            SELECT MIN(expiry) FROM options_chain_daily
            WHERE underlying = :u AND expiry >= CURRENT_DATE
        """), {"u": underlying})).scalar()
        if not exp:
            return {"underlying": underlying, "expiry": None, "strikes": []}
        rows = await conn.execute(text("""
            WITH latest AS (
              SELECT MAX(trade_date) AS td FROM options_chain_daily
              WHERE underlying = :u AND expiry = :e
            )
            SELECT strike,
                   SUM(CASE WHEN option_type='CE' THEN open_interest ELSE 0 END) AS ce_oi,
                   SUM(CASE WHEN option_type='PE' THEN open_interest ELSE 0 END) AS pe_oi
            FROM options_chain_daily, latest
            WHERE underlying = :u AND expiry = :e AND trade_date = latest.td
            GROUP BY strike ORDER BY strike
        """), {"u": underlying, "e": exp})
        data = [dict(r._mapping) for r in rows]
    # Peak strike
    peak = max(data, key=lambda r: (r["ce_oi"] or 0) + (r["pe_oi"] or 0), default=None)
    return {
        "underlying": underlying,
        "expiry": str(exp),
        "strikes": data,
        "peak_strike": peak["strike"] if peak else None,
    }


@router.get("/oi-velocity")
async def oi_velocity(underlying: str = "NIFTY", limit: int = 20):
    """Strikes with biggest 3-day rate-of-change in open interest for the current expiry."""
    if underlying not in UND:
        raise HTTPException(400, "bad underlying")
    async with engine.connect() as conn:
        exp = (await conn.execute(text("""
            SELECT MIN(expiry) FROM options_chain_daily
            WHERE underlying = :u AND expiry >= CURRENT_DATE
        """), {"u": underlying})).scalar()
        if not exp:
            return {"underlying": underlying, "expiry": None, "strikes": []}
        rows = await conn.execute(text("""
            WITH ordered AS (
              SELECT strike, option_type, trade_date, open_interest,
                     ROW_NUMBER() OVER (PARTITION BY strike, option_type ORDER BY trade_date DESC) AS rn
              FROM options_chain_daily
              WHERE underlying = :u AND expiry = :e
            ),
            now3 AS (
              SELECT strike, option_type,
                     MAX(CASE WHEN rn = 1 THEN open_interest END) AS now_oi,
                     MAX(CASE WHEN rn = 3 THEN open_interest END) AS prev_oi
              FROM ordered WHERE rn <= 3
              GROUP BY strike, option_type
            )
            SELECT strike, option_type, now_oi, prev_oi,
                   (now_oi - prev_oi) AS delta,
                   CASE WHEN prev_oi > 0 THEN (now_oi - prev_oi)::float / prev_oi * 100 ELSE NULL END AS pct
            FROM now3
            WHERE prev_oi IS NOT NULL AND now_oi IS NOT NULL
            ORDER BY ABS(now_oi - prev_oi) DESC
            LIMIT :n
        """), {"u": underlying, "e": exp, "n": limit})
        return {"underlying": underlying, "expiry": str(exp),
                "strikes": [dict(r._mapping) for r in rows]}


@router.get("/max-oi-walls")
async def max_oi_walls(underlying: str = "NIFTY", top: int = 5):
    """Max-OI CE strikes (resistance) and max-OI PE strikes (support)."""
    if underlying not in UND:
        raise HTTPException(400, "bad underlying")
    async with engine.connect() as conn:
        exp = (await conn.execute(text("""
            SELECT MIN(expiry) FROM options_chain_daily
            WHERE underlying = :u AND expiry >= CURRENT_DATE
        """), {"u": underlying})).scalar()
        if not exp:
            return {"walls_up": [], "walls_down": []}

        rows = await conn.execute(text("""
            WITH latest AS (
              SELECT MAX(trade_date) AS td FROM options_chain_daily
              WHERE underlying = :u AND expiry = :e
            )
            SELECT strike, option_type, open_interest
            FROM options_chain_daily, latest
            WHERE underlying = :u AND expiry = :e AND trade_date = latest.td
              AND open_interest IS NOT NULL
        """), {"u": underlying, "e": exp})
        data = [dict(r._mapping) for r in rows]

    call_walls = sorted(
        [d for d in data if d["option_type"] == "CE"],
        key=lambda d: d["open_interest"], reverse=True,
    )[:top]
    put_walls = sorted(
        [d for d in data if d["option_type"] == "PE"],
        key=lambda d: d["open_interest"], reverse=True,
    )[:top]
    return {
        "underlying": underlying, "expiry": str(exp),
        "resistance_call_walls": call_walls,
        "support_put_walls": put_walls,
    }


@router.post("/butterfly-edge")
async def butterfly_edge(payload: dict):
    """Butterfly = long 1 ITM, short 2 ATM, long 1 OTM (net debit).
       Historical win rate: expiry close within ±wing of ATM.
    """
    underlying = payload.get("underlying", "NIFTY")
    wing_pct   = float(payload.get("wing_pct", 1.0))
    dte_min    = int(payload.get("dte_min", 1))
    dte_max    = int(payload.get("dte_max", 14))
    if underlying not in UND:
        raise HTTPException(400, "bad underlying")
    async with engine.connect() as conn:
        setup_rows = await conn.execute(text("""
            SELECT a.expiry, a.spot_close
            FROM options_analytics_daily a
            WHERE a.underlying = :u
              AND a.days_to_expiry BETWEEN :dmin AND :dmax
              AND a.expiry < CURRENT_DATE
        """), {"u": underlying, "dmin": dte_min, "dmax": dte_max})
        setups = [dict(r._mapping) for r in setup_rows]

        wins = 0; samples = []
        for s in setups:
            if s["spot_close"] is None: continue
            spot = float(s["spot_close"])
            upper = spot * (1 + wing_pct/100)
            lower = spot * (1 - wing_pct/100)
            close_row = (await conn.execute(text("""
                SELECT close FROM index_futures_daily
                WHERE underlying = :u AND expiry = :e AND trade_date = :e LIMIT 1
            """), {"u": underlying, "e": s["expiry"]})).first()
            if not close_row: continue
            ec = float(close_row._mapping["close"])
            won = lower <= ec <= upper
            if won: wins += 1
            samples.append({
                "expiry": str(s["expiry"]),
                "setup_spot": spot, "expiry_close": ec, "won": won,
            })
    if not samples:
        return {"n": 0, "win_rate_pct": None}
    return {
        "underlying": underlying,
        "wing_pct": wing_pct,
        "dte_window": [dte_min, dte_max],
        "n": len(samples),
        "win_rate_pct": round(wins / len(samples) * 100, 2),
        "samples": samples[:40],
    }
