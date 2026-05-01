"""
Position sizing + risk utilities — Kelly sizer, risk-parity portfolio,
event-day sizer, hedge-cost calculator, multi-timeframe momentum tier,
tail-risk scanner.
"""

from __future__ import annotations

import math
from typing import Literal

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import text

from .db import engine

router = APIRouter(prefix="/sizing", tags=["sizing"])


def _email(header: str | None) -> str:
    if not header:
        raise HTTPException(401, "missing X-User-Email header")
    return header.lower().strip()


# ---------- Kelly Criterion sizer ----------

class KellyIn(BaseModel):
    win_rate_pct: float            # historical win rate 0-100
    avg_win_pct: float             # average winning trade return
    avg_loss_pct: float            # average losing trade return (magnitude, positive)
    fractional: float = 0.5        # fraction of full Kelly to use (safer)


@router.post("/kelly")
def kelly(body: KellyIn):
    if body.avg_loss_pct <= 0:
        raise HTTPException(400, "avg_loss_pct must be > 0")
    p = body.win_rate_pct / 100.0
    q = 1 - p
    b = body.avg_win_pct / body.avg_loss_pct
    full = (p * b - q) / b
    fractional = full * body.fractional
    return {
        "full_kelly_pct": round(full * 100, 2),
        "fractional_kelly_pct": round(max(fractional * 100, 0), 2),
        "edge_exists": full > 0,
        "note": "Negative Kelly = don't take the trade. Cap at 25% per book-standard.",
    }


# ---------- Risk-parity portfolio weights ----------

class RiskParityIn(BaseModel):
    symbols: list[str]
    window_days: int = 90


@router.post("/risk-parity")
async def risk_parity(body: RiskParityIn):
    syms = [s.upper() for s in body.symbols]
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT symbol, time::date AS d, close FROM stock_candles
            WHERE symbol = ANY(:syms) AND time >= CURRENT_DATE - make_interval(days => :n)
            ORDER BY symbol, time
        """), {"syms": syms, "n": body.window_days})
        data = [dict(r._mapping) for r in rows]

    by_sym: dict[str, list[tuple]] = {}
    for r in data:
        by_sym.setdefault(r["symbol"], []).append((r["d"], float(r["close"])))

    vols = {}
    for s, series in by_sym.items():
        rets = [(series[i][1] / series[i-1][1] - 1) for i in range(1, len(series))]
        if len(rets) < 2:
            continue
        mean_r = sum(rets) / len(rets)
        var = sum((r - mean_r) ** 2 for r in rets) / len(rets)
        sd = math.sqrt(var) * math.sqrt(252) * 100  # annualized %
        vols[s] = sd if sd > 0 else None

    valid = {k: v for k, v in vols.items() if v and v > 0}
    if not valid:
        return {"weights": {}, "note": "insufficient data"}
    inv = {k: 1 / v for k, v in valid.items()}
    total = sum(inv.values())
    weights = {k: round(v / total * 100, 2) for k, v in inv.items()}
    return {
        "window_days": body.window_days,
        "ann_volatility_pct": valid,
        "weights_pct": weights,
        "note": "1/σ weighting — each name contributes equal risk to the portfolio",
    }


# ---------- Event-day position sizer ----------

class EventSizerIn(BaseModel):
    base_position_pct: float     # your normal position % of portfolio
    event_type: str              # 'RBI_MPC', 'IN_CPI', etc.
    instrument: str = "NIFTY"    # or BANKNIFTY / stock symbol


@router.post("/event-day")
async def event_day_sizer(body: EventSizerIn):
    """Reduces position size based on historical average range on this event day.
    If historical range > 2%, scale down to 60%; 1-2%, scale to 80%; <1%, no change.
    """
    async with engine.connect() as conn:
        if body.instrument in ("NIFTY", "BANKNIFTY", "SENSEX"):
            row = (await conn.execute(text("""
                SELECT AVG(r.spike_points) AS avg_range,
                       AVG(r.max_drawdown_points) AS avg_dd
                FROM india_event_reactions r
                JOIN india_events e ON e.event_id = r.event_id
                WHERE e.event_type = :et AND r.instrument = :inst
            """), {"et": body.event_type, "inst": body.instrument})).first()
            avg_range = float(row._mapping["avg_range"]) if row and row._mapping["avg_range"] else None
            spot = (await conn.execute(text("""
                SELECT close FROM price_candles WHERE instrument=:i ORDER BY time DESC LIMIT 1
            """), {"i": body.instrument})).scalar()
            avg_range_pct = (float(avg_range) / float(spot) * 100) if avg_range and spot else None
        else:
            row = (await conn.execute(text("""
                SELECT AVG(release_day_range_pct) AS avg_range_pct
                FROM stock_event_reactions ser
                JOIN india_events e ON e.event_id = ser.event_id
                WHERE e.event_type = :et AND ser.symbol = :s
            """), {"et": body.event_type, "s": body.instrument.upper()})).first()
            avg_range_pct = float(row._mapping["avg_range_pct"]) if row and row._mapping["avg_range_pct"] else None

    if avg_range_pct is None:
        return {"scale": 1.0, "note": "no history — use base size"}
    if avg_range_pct > 3:
        scale = 0.5
    elif avg_range_pct > 2:
        scale = 0.6
    elif avg_range_pct > 1:
        scale = 0.8
    else:
        scale = 1.0
    adjusted = body.base_position_pct * scale
    return {
        "event_type": body.event_type,
        "instrument": body.instrument,
        "historical_avg_range_pct": round(avg_range_pct, 2),
        "scale_factor": scale,
        "base_position_pct": body.base_position_pct,
        "suggested_position_pct": round(adjusted, 2),
    }


# ---------- Hedge cost calculator ----------

class HedgeIn(BaseModel):
    portfolio_value_inr: float
    underlying: str = "NIFTY"
    strike_distance_pct: float = 3.0       # 3% OTM put
    days_to_event: int = 7
    assumed_iv_pct: float = 14.0
    beta: float = 1.0                      # portfolio beta vs NIFTY


@router.post("/hedge-cost")
async def hedge_cost(body: HedgeIn):
    """Estimate cost of a 1-lot put hedge using Black-Scholes. Also compute
    how many lots needed to cover the portfolio's beta-adjusted exposure."""
    async with engine.connect() as conn:
        spot = (await conn.execute(text("""
            SELECT close FROM price_candles WHERE instrument=:i ORDER BY time DESC LIMIT 1
        """), {"i": body.underlying})).scalar()
    if not spot:
        return {"note": "no spot"}
    S = float(spot)
    K = S * (1 - body.strike_distance_pct / 100)
    T = body.days_to_event / 365
    sigma = body.assumed_iv_pct / 100
    r = 0.065
    if T <= 0 or sigma <= 0:
        return {"note": "bad parameters"}
    d1 = (math.log(S/K) + (r + 0.5*sigma*sigma)*T) / (sigma * math.sqrt(T))
    d2 = d1 - sigma * math.sqrt(T)
    def norm_cdf(x): return 0.5 * (1 + math.erf(x / math.sqrt(2)))
    put_price = K * math.exp(-r*T) * norm_cdf(-d2) - S * norm_cdf(-d1)

    LOT = {"NIFTY": 25, "BANKNIFTY": 15, "SENSEX": 10}.get(body.underlying, 25)
    notional_per_lot = S * LOT
    lots_needed = math.ceil(body.portfolio_value_inr * body.beta / notional_per_lot)
    total_cost = put_price * LOT * lots_needed
    cost_pct = total_cost / body.portfolio_value_inr * 100
    return {
        "spot": S,
        "strike": round(K, 2),
        "days_to_event": body.days_to_event,
        "put_premium_per_share_inr": round(put_price, 2),
        "lot_size": LOT,
        "cost_per_lot_inr": round(put_price * LOT, 2),
        "lots_needed_for_portfolio": lots_needed,
        "total_hedge_cost_inr": round(total_cost, 2),
        "cost_as_pct_of_portfolio": round(cost_pct, 3),
    }


# ---------- Multi-timeframe momentum tier ----------

@router.get("/momentum-tier")
async def momentum_tier(symbol: str):
    symbol = symbol.upper()
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT time::date AS d, close FROM stock_candles WHERE symbol=:s
            ORDER BY time DESC LIMIT 260
        """), {"s": symbol})
        closes = [float(r._mapping["close"]) for r in rows][::-1]
    if len(closes) < 252:
        return {"symbol": symbol, "note": "insufficient history"}
    def ret(days): return (closes[-1] / closes[-days] - 1) * 100 if len(closes) >= days else None
    mom = {
        "1w":   ret(5),   "1m":  ret(21),
        "3m":   ret(63),  "6m":  ret(126),
        "12m":  ret(252),
    }
    positives = sum(1 for v in mom.values() if v is not None and v > 0)
    tier = (
        "aligned_up" if positives == 5 else
        "mostly_up" if positives >= 4 else
        "mixed" if positives >= 2 else
        "aligned_down"
    )
    return {"symbol": symbol, "momentum": {k: round(v, 2) if v is not None else None for k, v in mom.items()},
            "tier": tier, "bullish_count": positives}


# ---------- Trailing-stop optimizer ----------

@router.get("/trailing-stop-optimizer")
async def trailing_stop_optimizer(symbol: str, lookback_days: int = 252):
    """For a given stock, simulate ATR-multiplied trailing stops at 1.5×, 2×, 2.5×, 3×
    and report what the buy-and-hold return would have been with each stop in place.
    Helps pick the right multiplier for that stock's volatility regime.
    """
    symbol = symbol.upper()
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT time::date AS d, open, high, low, close
            FROM stock_candles WHERE symbol = :s
            ORDER BY time DESC LIMIT :n
        """), {"s": symbol, "n": lookback_days})
        candles = [dict(r._mapping) for r in rows][::-1]

    if len(candles) < 30:
        return {"symbol": symbol, "note": "insufficient history"}

    # Compute ATR(14) at each bar
    highs  = [float(c["high"]) for c in candles]
    lows   = [float(c["low"])  for c in candles]
    closes = [float(c["close"]) for c in candles]
    trs = [highs[0] - lows[0]]
    for i in range(1, len(candles)):
        trs.append(max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i-1]),
            abs(lows[i]  - closes[i-1]),
        ))
    atrs: list[float] = []
    for i in range(len(candles)):
        if i < 14:
            atrs.append(sum(trs[:i+1]) / (i+1))
        else:
            atrs.append(sum(trs[i-13:i+1]) / 14)

    def simulate(mult: float):
        # Buy on day 0, walk forward; trail stop = max so-far close − mult × ATR
        entry = closes[0]
        stop = entry - mult * atrs[0]
        peak = closes[0]
        exit_price = None; days_held = 0
        for i in range(1, len(candles)):
            peak = max(peak, closes[i])
            stop = max(stop, peak - mult * atrs[i])
            if lows[i] <= stop:
                exit_price = stop; days_held = i; break
        if exit_price is None:
            exit_price = closes[-1]; days_held = len(candles) - 1
        pnl_pct = (exit_price - entry) / entry * 100
        bh_pnl_pct = (closes[-1] - entry) / entry * 100
        return {
            "atr_multiplier": mult,
            "exit_price": round(exit_price, 2),
            "days_held": days_held,
            "stop_pnl_pct": round(pnl_pct, 2),
            "buy_hold_pnl_pct": round(bh_pnl_pct, 2),
            "preserved_pct_of_bh": round(pnl_pct / bh_pnl_pct * 100, 1) if bh_pnl_pct != 0 else None,
            "stopped_out": exit_price < closes[-1] * 0.99,
        }

    results = [simulate(m) for m in (1.5, 2.0, 2.5, 3.0)]
    # Pick the one that preserves the most P&L without being stopped out too early
    best = max(results, key=lambda r: r["stop_pnl_pct"])
    return {
        "symbol": symbol, "lookback_days": lookback_days,
        "results": results,
        "recommended": best["atr_multiplier"],
        "current_atr": round(atrs[-1], 2),
        "current_close": round(closes[-1], 2),
        "current_suggested_stop": round(closes[-1] - best["atr_multiplier"] * atrs[-1], 2),
    }


# ---------- Best-exit-minute finder ----------

@router.get("/best-exit-day-finder")
async def best_exit_day_finder(symbol: str, event_type: str = "RBI_MPC", days: int = 10):
    """For a given (stock, event), trace the average return curve over D+1..D+N
    days after every historical event of this type. The peak of the curve is
    the empirical 'best exit day' for this setup.
    """
    symbol = symbol.upper()
    async with engine.connect() as conn:
        events = (await conn.execute(text("""
            SELECT release_time_utc::date AS d FROM india_events
            WHERE event_type = :et ORDER BY release_time_utc
        """), {"et": event_type})).fetchall()
        # For each, build a daily-return path
        paths: list[list[float]] = []
        for e in events:
            d = e._mapping["d"]
            base_row = (await conn.execute(text("""
                SELECT close FROM stock_candles
                WHERE symbol = :s AND time::date <= :d
                ORDER BY time DESC LIMIT 1
            """), {"s": symbol, "d": d})).first()
            if not base_row or not base_row._mapping["close"]:
                continue
            base = float(base_row._mapping["close"])
            future = (await conn.execute(text("""
                SELECT time::date AS dd, close FROM stock_candles
                WHERE symbol = :s AND time::date > :d
                ORDER BY time ASC LIMIT :n
            """), {"s": symbol, "d": d, "n": days})).fetchall()
            path = [(float(f._mapping["close"]) / base - 1) * 100 for f in future]
            if len(path) == days:
                paths.append(path)

    if not paths:
        return {"symbol": symbol, "event_type": event_type, "samples": 0}

    avg_curve = [sum(p[i] for p in paths) / len(paths) for i in range(days)]
    best_day = max(range(days), key=lambda i: avg_curve[i]) + 1
    best_avg = max(avg_curve)
    return {
        "symbol": symbol,
        "event_type": event_type,
        "samples": len(paths),
        "avg_curve_pct": [{"day": i+1, "avg_return_pct": round(v, 2)} for i, v in enumerate(avg_curve)],
        "best_exit_day": best_day,
        "best_exit_avg_pct": round(best_avg, 2),
    }


# ---------- Correlation-adjusted position sizing ----------

@router.post("/correlation-adjusted-sizing")
async def correlation_adjusted(body: RiskParityIn):
    """Risk-parity but penalized by pairwise correlation. High-corr clusters
    get less weight than the naive 1/σ rule (treats them as one bet)."""
    syms = [s.upper() for s in body.symbols]
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT symbol, time::date AS d, close FROM stock_candles
            WHERE symbol = ANY(:syms) AND time >= CURRENT_DATE - make_interval(days => :n)
            ORDER BY symbol, time
        """), {"syms": syms, "n": body.window_days})
        data = [dict(r._mapping) for r in rows]

    by_sym: dict[str, list[tuple]] = {}
    for r in data:
        by_sym.setdefault(r["symbol"], []).append((r["d"], float(r["close"])))

    rets: dict[str, dict] = {}
    vols: dict[str, float] = {}
    for s, series in by_sym.items():
        d_list = [(series[i][0], series[i][1] / series[i-1][1] - 1)
                  for i in range(1, len(series))]
        rets[s] = dict(d_list)
        if len(d_list) > 1:
            mean_r = sum(r for _, r in d_list) / len(d_list)
            var = sum((r - mean_r) ** 2 for _, r in d_list) / len(d_list)
            sd = math.sqrt(var) * math.sqrt(252) * 100
            vols[s] = sd if sd > 0 else None

    valid = [s for s in rets if vols.get(s)]
    if len(valid) < 2:
        return {"weights": {}, "note": "need ≥2 valid stocks"}

    # Build correlation matrix
    common_dates = set.intersection(*(set(rets[s].keys()) for s in valid))
    common = sorted(common_dates)
    if len(common) < 20:
        return {"weights": {}, "note": "insufficient overlap"}

    n = len(valid)
    corr = [[1.0] * n for _ in range(n)]
    for i in range(n):
        ri = [rets[valid[i]][d] for d in common]
        mi = sum(ri) / len(ri)
        for j in range(i+1, n):
            rj = [rets[valid[j]][d] for d in common]
            mj = sum(rj) / len(rj)
            cov = sum((ri[k]-mi)*(rj[k]-mj) for k in range(len(ri))) / len(ri)
            vi = sum((x-mi)**2 for x in ri) / len(ri)
            vj = sum((x-mj)**2 for x in rj) / len(rj)
            denom = (vi * vj) ** 0.5
            c = cov / denom if denom > 0 else 0
            corr[i][j] = corr[j][i] = c

    # Effective bets = n / (avg pairwise correlation contribution)
    # Penalty: each stock's weight = (1/σ) / (1 + sum(|corr_ij|) for j != i)
    inv_vol = {valid[i]: 1 / vols[valid[i]] for i in range(n)}
    penalty = {valid[i]: 1 + sum(abs(corr[i][j]) for j in range(n) if j != i) / max(1, n - 1)
               for i in range(n)}
    raw = {s: inv_vol[s] / penalty[s] for s in valid}
    total = sum(raw.values())
    weights = {s: round(v / total * 100, 2) for s, v in raw.items()}

    avg_pair = sum(corr[i][j] for i in range(n) for j in range(i+1, n)) / max(1, n * (n-1) // 2)
    eff_bets = n / (1 + avg_pair * (n - 1)) if avg_pair > 0 else n
    return {
        "weights_pct": weights,
        "ann_volatility_pct": vols,
        "avg_pairwise_correlation": round(avg_pair, 3),
        "effective_independent_bets": round(eff_bets, 2),
        "naive_n": n,
        "note": "Inversely scaled by both volatility and average pairwise correlation. High-corr clusters → smaller weights.",
    }


# ---------- Tail-risk scanner ----------

@router.get("/tail-risk")
async def tail_risk(universe: Literal["nifty50","nifty100","nifty500"]="nifty100", threshold_sigma: float = 3.0):
    """Stocks whose latest daily return is ≥ threshold_sigma from their 2yr mean."""
    col = {
        "nifty50":  "m.nifty_50",
        "nifty100": "m.nifty_100",
        "nifty500": "m.nifty_500",
    }[universe]
    async with engine.connect() as conn:
        rows = await conn.execute(text(f"""
            WITH returns AS (
              SELECT c.symbol, c.time::date AS d,
                     c.close / LAG(c.close) OVER (PARTITION BY c.symbol ORDER BY c.time) - 1 AS ret
              FROM stock_candles c JOIN stock_master m ON m.symbol = c.symbol
              WHERE {col} = TRUE
                AND c.time >= CURRENT_DATE - INTERVAL '2 years'
            ),
            stats AS (
              SELECT symbol, AVG(ret) AS mu, STDDEV(ret) AS sd FROM returns
              WHERE ret IS NOT NULL GROUP BY symbol
            ),
            latest AS (
              SELECT DISTINCT ON (symbol) symbol, d, ret FROM returns
              WHERE ret IS NOT NULL ORDER BY symbol, d DESC
            )
            SELECT l.symbol, m.name, m.sector, l.d, l.ret,
                   (l.ret - s.mu) / NULLIF(s.sd, 0) AS z
            FROM latest l
            JOIN stats s ON s.symbol = l.symbol
            LEFT JOIN stock_master m ON m.symbol = l.symbol
            WHERE ABS((l.ret - s.mu) / NULLIF(s.sd, 0)) >= :t
            ORDER BY ABS((l.ret - s.mu) / NULLIF(s.sd, 0)) DESC
            LIMIT 50
        """), {"t": threshold_sigma})
        return {
            "universe": universe, "threshold_sigma": threshold_sigma,
            "stocks": [
                {"symbol": r._mapping["symbol"], "name": r._mapping["name"], "sector": r._mapping["sector"],
                 "date": str(r._mapping["d"]),
                 "return_pct": round(float(r._mapping["ret"]) * 100, 2) if r._mapping["ret"] is not None else None,
                 "z_score": round(float(r._mapping["z"]), 2) if r._mapping["z"] is not None else None}
                for r in rows
            ],
        }
