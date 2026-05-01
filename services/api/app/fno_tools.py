"""
F&O Pro Tools — stateless calculators exposed over HTTP.

Endpoints:
  POST /fno/greeks           — Black-Scholes greeks for a single option
  POST /fno/payoff           — multi-leg payoff diagram (iron condor, straddle, etc.)
  POST /fno/condor-edge      — historical win-rate of this exact condor setup
  POST /fno/strategy-backtest — run a rule on every matching historical event

All inputs via JSON body; all outputs JSON-serializable.
"""

from __future__ import annotations

import math
from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text

from .db import engine

router = APIRouter(prefix="/fno", tags=["fno-tools"])


# ---------- Black-Scholes ----------

def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def bs_greeks(
    S: float, K: float, T: float, r: float, sigma: float, opt_type: str,
) -> dict[str, float]:
    """S=spot, K=strike, T=years to expiry, r=risk-free, sigma=IV (e.g. 0.15)."""
    if T <= 0 or sigma <= 0:
        intrinsic = max(S - K, 0.0) if opt_type == "CE" else max(K - S, 0.0)
        return {"price": intrinsic, "delta": 0, "gamma": 0, "theta": 0, "vega": 0, "rho": 0}

    d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / (sigma * math.sqrt(T))
    d2 = d1 - sigma * math.sqrt(T)

    if opt_type == "CE":
        price = S * norm_cdf(d1) - K * math.exp(-r * T) * norm_cdf(d2)
        delta = norm_cdf(d1)
        rho = K * T * math.exp(-r * T) * norm_cdf(d2) / 100
    else:  # PE
        price = K * math.exp(-r * T) * norm_cdf(-d2) - S * norm_cdf(-d1)
        delta = -norm_cdf(-d1)
        rho = -K * T * math.exp(-r * T) * norm_cdf(-d2) / 100

    gamma = norm_pdf(d1) / (S * sigma * math.sqrt(T))
    theta = (-S * norm_pdf(d1) * sigma / (2 * math.sqrt(T))
             - r * K * math.exp(-r * T) * (norm_cdf(d2) if opt_type == "CE" else -norm_cdf(-d2))) / 365
    vega = S * norm_pdf(d1) * math.sqrt(T) / 100

    return {"price": price, "delta": delta, "gamma": gamma, "theta": theta, "vega": vega, "rho": rho}


class GreeksIn(BaseModel):
    spot: float
    strike: float
    days_to_expiry: int
    iv_pct: float = Field(..., description="Implied vol in percent, e.g. 14.5")
    rate_pct: float = 6.5
    option_type: Literal["CE", "PE"] = "CE"


@router.post("/greeks")
def greeks(body: GreeksIn):
    T = body.days_to_expiry / 365.0
    sigma = body.iv_pct / 100.0
    r = body.rate_pct / 100.0
    return bs_greeks(body.spot, body.strike, T, r, sigma, body.option_type)


# ---------- Multi-leg payoff ----------

class Leg(BaseModel):
    strike: float
    option_type: Literal["CE", "PE"]
    qty: int  # positive = long, negative = short
    entry_price: float  # premium paid (long) or received (short, still positive)


class PayoffIn(BaseModel):
    spot: float
    legs: list[Leg]
    lot_size: int = 25  # Nifty lot; Bank Nifty=15, Sensex=10
    price_band_pct: float = 10.0  # plot from spot-band% to spot+band%
    steps: int = 101


@router.post("/payoff")
def payoff(body: PayoffIn):
    if not body.legs:
        raise HTTPException(400, "legs required")
    low = body.spot * (1 - body.price_band_pct / 100)
    high = body.spot * (1 + body.price_band_pct / 100)
    step = (high - low) / max(1, body.steps - 1)

    points = []
    for i in range(body.steps):
        expiry_spot = low + step * i
        pnl = 0.0
        for leg in body.legs:
            intrinsic = max(expiry_spot - leg.strike, 0) if leg.option_type == "CE" else max(leg.strike - expiry_spot, 0)
            # qty > 0 long: pnl = (intrinsic - entry) * qty
            # qty < 0 short: pnl = (entry - intrinsic) * |qty|   ↔   (intrinsic - entry) * qty   (both forms agree)
            pnl += (intrinsic - leg.entry_price) * leg.qty * body.lot_size
        points.append({"spot": round(expiry_spot, 2), "pnl": round(pnl, 2)})

    # Break-evens: find sign changes
    break_evens = []
    for i in range(1, len(points)):
        prev, cur = points[i - 1], points[i]
        if prev["pnl"] == 0 or (prev["pnl"] < 0) != (cur["pnl"] < 0):
            # linear interp
            if cur["pnl"] == prev["pnl"]:
                break_evens.append(cur["spot"])
            else:
                be = prev["spot"] - prev["pnl"] * (cur["spot"] - prev["spot"]) / (cur["pnl"] - prev["pnl"])
                break_evens.append(round(be, 2))

    max_profit = max(p["pnl"] for p in points)
    max_loss = min(p["pnl"] for p in points)

    return {
        "points": points,
        "break_evens": break_evens,
        "max_profit": max_profit,
        "max_loss": max_loss,
    }


# ---------- Iron condor historical edge ----------

class CondorEdgeIn(BaseModel):
    underlying: Literal["NIFTY", "BANKNIFTY", "SENSEX"]
    days_to_expiry: int
    short_strike_distance_pct: float = Field(..., description="How far OTM the short strikes are, as % of spot")
    wing_distance_pct: float = Field(1.5, description="Wing (long) distance beyond short strike, as % of spot")


@router.post("/condor-edge")
async def condor_edge(body: CondorEdgeIn):
    """Looks at every historical (underlying, days_to_expiry) analog and reports
    how often a short iron condor with these strike distances would have expired
    in profit (spot stayed within the short strikes at expiry).
    """
    short_call_factor = 1.0 + body.short_strike_distance_pct / 100
    short_put_factor  = 1.0 - body.short_strike_distance_pct / 100

    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                WITH setup AS (
                  SELECT a.expiry, a.spot_close AS setup_spot
                  FROM options_analytics_daily a
                  WHERE a.underlying = :u
                    AND a.days_to_expiry = :dte
                    AND a.expiry < CURRENT_DATE
                )
                SELECT s.expiry, s.setup_spot, f.close AS expiry_close
                FROM setup s
                JOIN index_futures_daily f
                  ON f.underlying = :u AND f.expiry = s.expiry AND f.trade_date = s.expiry
                """
            ),
            {"u": body.underlying, "dte": body.days_to_expiry},
        )
        samples = [dict(r._mapping) for r in rows]

    if not samples:
        return {"n": 0, "win_rate_pct": None, "samples": []}

    wins = 0
    detail = []
    for s in samples:
        setup_spot = float(s["setup_spot"])
        expiry_close = float(s["expiry_close"])
        upper = setup_spot * short_call_factor
        lower = setup_spot * short_put_factor
        won = lower <= expiry_close <= upper
        if won:
            wins += 1
        detail.append({
            "expiry": str(s["expiry"]),
            "setup_spot": setup_spot,
            "expiry_close": expiry_close,
            "upper_break": round(upper, 2),
            "lower_break": round(lower, 2),
            "won": won,
        })
    return {
        "underlying": body.underlying,
        "days_to_expiry": body.days_to_expiry,
        "short_strike_distance_pct": body.short_strike_distance_pct,
        "n": len(samples),
        "win_rate_pct": round(wins / len(samples) * 100, 2),
        "samples": detail[:30],  # cap response
    }


# ---------- Strategy backtester on historical events ----------

class StrategyIn(BaseModel):
    event_type: Literal["RBI_MPC", "UNION_BUDGET", "IN_CPI", "IN_WPI", "IN_IIP", "IN_GST", "IN_GDP"]
    instrument: Literal["NIFTY", "BANKNIFTY", "SENSEX"]
    action: Literal["buy", "sell"] = "buy"
    entry: Literal["release_open", "release_close"] = "release_close"
    exit_day_offset: int = Field(3, ge=1, le=10, description="Close trade this many days after release")
    stop_loss_points: float | None = None
    regime: str | None = None


@router.post("/strategy-backtest")
async def strategy_backtest(body: StrategyIn):
    """Rule: on every matching event day, open a position per `entry`,
    close after `exit_day_offset` trading days or stop, record P&L in points."""
    async with engine.connect() as conn:
        # Pull events
        sql_events = """
            SELECT event_id, release_time_utc, rbi_regime
            FROM india_events
            WHERE event_type = :et
        """
        params = {"et": body.event_type}
        if body.regime:
            sql_events += " AND rbi_regime = :reg"
            params["reg"] = body.regime
        sql_events += " ORDER BY release_time_utc"
        events = (await conn.execute(text(sql_events), params)).fetchall()

    trades = []
    wins = 0
    total_pnl = 0.0
    from datetime import timedelta as _td

    for evt in events:
        T = evt._mapping["release_time_utc"]
        async with engine.connect() as conn:
            candles = (await conn.execute(
                text(
                    """
                    SELECT time, open, high, low, close
                    FROM price_candles
                    WHERE instrument = :i
                      AND time BETWEEN :frm AND :to
                    ORDER BY time
                    """
                ),
                {"i": body.instrument, "frm": T - _td(days=1), "to": T + _td(days=body.exit_day_offset + 2)},
            )).fetchall()

        if len(candles) < 2:
            continue
        # Find the release-day candle (same UTC date as T)
        release_day = T.date()
        release_row = next((c for c in candles if c._mapping["time"].date() == release_day), None)
        if not release_row:
            continue
        entry_price = float(release_row._mapping["open" if body.entry == "release_open" else "close"])

        # Exit: candle at D+N
        future = [c for c in candles if c._mapping["time"].date() > release_day]
        if len(future) < body.exit_day_offset:
            continue
        exit_candle = future[body.exit_day_offset - 1]
        exit_price = float(exit_candle._mapping["close"])

        # Stop-loss check: scan intermediate candles for stop hit
        stopped = False
        if body.stop_loss_points:
            for c in future[:body.exit_day_offset]:
                lo = float(c._mapping["low"]); hi = float(c._mapping["high"])
                if body.action == "buy" and lo <= entry_price - body.stop_loss_points:
                    exit_price = entry_price - body.stop_loss_points
                    stopped = True
                    break
                if body.action == "sell" and hi >= entry_price + body.stop_loss_points:
                    exit_price = entry_price + body.stop_loss_points
                    stopped = True
                    break

        pnl = (exit_price - entry_price) if body.action == "buy" else (entry_price - exit_price)
        total_pnl += pnl
        if pnl > 0:
            wins += 1
        trades.append({
            "release_time": T.isoformat(),
            "regime": evt._mapping["rbi_regime"],
            "entry": round(entry_price, 2),
            "exit": round(exit_price, 2),
            "pnl_points": round(pnl, 2),
            "stopped_out": stopped,
        })

    n = len(trades)
    return {
        "event_type": body.event_type,
        "instrument": body.instrument,
        "action": body.action,
        "n_trades": n,
        "win_rate_pct": round(wins / n * 100, 2) if n else None,
        "total_pnl_points": round(total_pnl, 2),
        "avg_pnl_points": round(total_pnl / n, 2) if n else None,
        "trades": trades[:50],
    }
