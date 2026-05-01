"""
Equity v2 — watchlists, portfolio risk, pairs trading, rotation, universal backtester,
corporate-action performance study, stock-level event slicer reads.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from statistics import mean, pstdev
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import text

from .db import engine

router = APIRouter(prefix="", tags=["equity-v2"])


def _email(header: str | None) -> str:
    if not header:
        raise HTTPException(401, "missing X-User-Email header")
    return header.lower().strip()


# ================================================================
# Watchlists
# ================================================================

class WatchlistCreate(BaseModel):
    name: str

class WatchlistAdd(BaseModel):
    symbol: str


@router.post("/watchlists")
async def create_watchlist(body: WatchlistCreate, x_user_email: str | None = Header(default=None)):
    email = _email(x_user_email)
    async with engine.begin() as conn:
        result = (await conn.execute(
            text("""
                INSERT INTO watchlists (user_email, name) VALUES (:e, :n)
                ON CONFLICT (user_email, name) DO UPDATE SET name = EXCLUDED.name
                RETURNING watchlist_id::text
            """),
            {"e": email, "n": body.name},
        )).scalar()
    return {"watchlist_id": result, "name": body.name}


@router.get("/watchlists")
async def list_watchlists(x_user_email: str | None = Header(default=None)):
    email = _email(x_user_email)
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT w.watchlist_id::text, w.name,
              (SELECT COUNT(*) FROM watchlist_symbols WHERE watchlist_id = w.watchlist_id) AS n_symbols,
              w.created_at
            FROM watchlists w WHERE user_email = :e ORDER BY created_at DESC
        """), {"e": email})
        return {"watchlists": [dict(r._mapping) for r in rows]}


@router.post("/watchlists/{wl_id}/symbols")
async def add_to_watchlist(wl_id: str, body: WatchlistAdd,
                            x_user_email: str | None = Header(default=None)):
    email = _email(x_user_email)
    async with engine.begin() as conn:
        owner = (await conn.execute(
            text("SELECT user_email FROM watchlists WHERE watchlist_id::text = :w"),
            {"w": wl_id},
        )).scalar()
        if owner != email:
            raise HTTPException(403, "not your watchlist")
        await conn.execute(
            text("""
                INSERT INTO watchlist_symbols (watchlist_id, symbol) VALUES (:w, :s)
                ON CONFLICT DO NOTHING
            """),
            {"w": wl_id, "s": body.symbol.upper()},
        )
    return {"ok": True}


@router.get("/watchlists/{wl_id}")
async def get_watchlist(wl_id: str, x_user_email: str | None = Header(default=None)):
    email = _email(x_user_email)
    async with engine.connect() as conn:
        name = (await conn.execute(
            text("SELECT name FROM watchlists WHERE watchlist_id::text = :w AND user_email = :e"),
            {"w": wl_id, "e": email},
        )).scalar()
        if not name:
            raise HTTPException(404, "not found")
        rows = await conn.execute(text("""
            WITH latest AS (
              SELECT DISTINCT ON (symbol) * FROM stock_signals_daily ORDER BY symbol, trade_date DESC
            )
            SELECT ws.symbol, m.name, m.sector,
                   l.close, l.rsi_14, l.exit_tag, l.exit_score, l.pct_from_52w_high
            FROM watchlist_symbols ws
            LEFT JOIN stock_master m ON m.symbol = ws.symbol
            LEFT JOIN latest l ON l.symbol = ws.symbol
            WHERE ws.watchlist_id::text = :w
            ORDER BY ws.symbol
        """), {"w": wl_id})
        return {"watchlist_id": wl_id, "name": name,
                "symbols": [dict(r._mapping) for r in rows]}


@router.delete("/watchlists/{wl_id}")
async def delete_watchlist(wl_id: str, x_user_email: str | None = Header(default=None)):
    email = _email(x_user_email)
    async with engine.begin() as conn:
        await conn.execute(
            text("DELETE FROM watchlists WHERE watchlist_id::text = :w AND user_email = :e"),
            {"w": wl_id, "e": email},
        )
    return {"ok": True}


# ================================================================
# Concentration decay simulator
# ================================================================

@router.get("/portfolio/concentration-decay")
async def concentration_decay(x_user_email: str | None = Header(default=None),
                               shock_pct: float = 10.0):
    """Simulate moving each top-3 holding ±shock_pct% and report new top-1/3/5
    concentration weights. Reveals the portfolio's exposure to single-name runs."""
    email = _email(x_user_email)
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            WITH latest AS (
              SELECT DISTINCT ON (symbol) symbol, close FROM stock_signals_daily
              ORDER BY symbol, trade_date DESC
            )
            SELECT h.symbol, h.quantity * l.close AS mv
            FROM portfolio_holdings h
            LEFT JOIN latest l ON l.symbol = h.symbol
            WHERE h.user_email = :e AND l.close IS NOT NULL
        """), {"e": email})
        holdings = [{"symbol": r._mapping["symbol"], "mv": float(r._mapping["mv"])}
                    for r in rows if r._mapping["mv"]]

    if not holdings:
        return {"note": "no holdings"}

    holdings.sort(key=lambda h: h["mv"], reverse=True)
    base_total = sum(h["mv"] for h in holdings)

    def top_n_weights(rows, total):
        rs = sorted(rows, key=lambda h: h["mv"], reverse=True)
        return [r["mv"] / total * 100 for r in rs]

    base_w = top_n_weights(holdings, base_total)
    base_top1 = base_w[0]
    base_top3 = sum(base_w[:3])

    scenarios = []
    for h in holdings[:5]:
        # Shock up
        new = [{**x} for x in holdings]
        for r in new:
            if r["symbol"] == h["symbol"]:
                r["mv"] *= (1 + shock_pct / 100)
        new_total = sum(r["mv"] for r in new)
        new_w = top_n_weights(new, new_total)
        scenarios.append({
            "symbol": h["symbol"],
            "shock_pct": shock_pct,
            "new_top_1_pct": round(new_w[0], 2),
            "new_top_3_pct": round(sum(new_w[:3]), 2),
            "delta_top_1_pct": round(new_w[0] - base_top1, 2),
            "delta_top_3_pct": round(sum(new_w[:3]) - base_top3, 2),
        })
        # Shock down
        new = [{**x} for x in holdings]
        for r in new:
            if r["symbol"] == h["symbol"]:
                r["mv"] *= (1 - shock_pct / 100)
        new_total = sum(r["mv"] for r in new)
        new_w = top_n_weights(new, new_total)
        scenarios.append({
            "symbol": h["symbol"],
            "shock_pct": -shock_pct,
            "new_top_1_pct": round(new_w[0], 2),
            "new_top_3_pct": round(sum(new_w[:3]), 2),
            "delta_top_1_pct": round(new_w[0] - base_top1, 2),
            "delta_top_3_pct": round(sum(new_w[:3]) - base_top3, 2),
        })

    return {
        "base_top_1_pct": round(base_top1, 2),
        "base_top_3_pct": round(base_top3, 2),
        "scenarios": scenarios,
        "warning_threshold": 30.0,
        "note": "Top-1 above 30% historically associated with sharper portfolio drawdowns.",
    }


# ================================================================
# Portfolio risk: Sharpe, Sortino, beta, drawdown simulator, risk score
# ================================================================

INDIA_RF = 0.065  # risk-free proxy


@router.get("/portfolio/risk")
async def portfolio_risk(x_user_email: str | None = Header(default=None),
                         window_days: int = 252):
    email = _email(x_user_email)
    async with engine.connect() as conn:
        holdings = (await conn.execute(
            text("SELECT symbol, quantity, avg_cost FROM portfolio_holdings WHERE user_email = :e"),
            {"e": email},
        )).fetchall()
        if not holdings:
            return {"note": "empty portfolio"}

        symbols = [h._mapping["symbol"] for h in holdings]
        candles = (await conn.execute(
            text("""
                SELECT symbol, time::date AS d, close
                FROM stock_candles
                WHERE symbol = ANY(:syms)
                  AND time >= CURRENT_DATE - make_interval(days => :n)
                ORDER BY symbol, time
            """),
            {"syms": symbols, "n": window_days},
        )).fetchall()

        nifty = (await conn.execute(
            text("""
                SELECT time::date AS d, close FROM price_candles
                WHERE instrument = 'NIFTY'
                  AND time >= CURRENT_DATE - make_interval(days => :n)
                ORDER BY time
            """),
            {"n": window_days},
        )).fetchall()

        latest = (await conn.execute(text("""
            WITH l AS (SELECT DISTINCT ON (symbol) symbol, close FROM stock_signals_daily
                       ORDER BY symbol, trade_date DESC)
            SELECT symbol, close FROM l WHERE symbol = ANY(:syms)
        """), {"syms": symbols})).fetchall()

    # Build returns series per symbol
    by_sym: dict[str, list[tuple[date, float]]] = {}
    for c in candles:
        by_sym.setdefault(c._mapping["symbol"], []).append(
            (c._mapping["d"], float(c._mapping["close"]))
        )

    ltp = {r._mapping["symbol"]: float(r._mapping["close"]) for r in latest}
    weights = {}
    total_mv = 0.0
    for h in holdings:
        m = h._mapping
        mv = float(m["quantity"]) * ltp.get(m["symbol"], float(m["avg_cost"]))
        weights[m["symbol"]] = mv
        total_mv += mv
    if total_mv <= 0:
        return {"note": "market value zero"}
    weights = {s: v / total_mv for s, v in weights.items()}

    # Aligned date universe
    common_dates = None
    for series in by_sym.values():
        dset = {d for d, _ in series}
        common_dates = dset if common_dates is None else common_dates & dset
    if common_dates is None or len(common_dates) < 20:
        return {"note": "insufficient history"}
    common_dates = sorted(common_dates)

    # Weighted portfolio return per day
    by_sym_map = {s: dict(series) for s, series in by_sym.items()}
    port_rets = []
    nifty_map = {n._mapping["d"]: float(n._mapping["close"]) for n in nifty}
    nifty_rets = []
    for i in range(1, len(common_dates)):
        d_prev, d = common_dates[i - 1], common_dates[i]
        pret = 0.0
        for sym, w in weights.items():
            if sym not in by_sym_map: continue
            prev = by_sym_map[sym].get(d_prev); cur = by_sym_map[sym].get(d)
            if not prev or not cur: continue
            pret += w * (cur / prev - 1)
        port_rets.append(pret)
        if nifty_map.get(d_prev) and nifty_map.get(d):
            nifty_rets.append(nifty_map[d] / nifty_map[d_prev] - 1)

    if len(port_rets) < 20:
        return {"note": "insufficient overlapping history"}

    avg = mean(port_rets)
    sd = pstdev(port_rets) if len(port_rets) > 1 else 0
    downside = [r for r in port_rets if r < 0]
    down_sd = pstdev(downside) if len(downside) > 1 else 0
    ann_ret = avg * 252 * 100
    ann_vol = sd * (252 ** 0.5) * 100

    sharpe = (avg * 252 - INDIA_RF) / (sd * (252 ** 0.5)) if sd else None
    sortino = (avg * 252 - INDIA_RF) / (down_sd * (252 ** 0.5)) if down_sd else None

    # Beta vs Nifty
    n_pairs = min(len(port_rets), len(nifty_rets))
    beta = None
    if n_pairs > 20:
        pr = port_rets[-n_pairs:]
        nr = nifty_rets[-n_pairs:]
        mp = mean(pr); mn = mean(nr)
        cov = sum((pr[i] - mp) * (nr[i] - mn) for i in range(n_pairs)) / n_pairs
        var_n = sum((x - mn) ** 2 for x in nr) / n_pairs
        beta = cov / var_n if var_n else None

    # Max drawdown simulation
    equity = [1.0]
    for r in port_rets:
        equity.append(equity[-1] * (1 + r))
    peak = equity[0]; max_dd = 0.0
    for v in equity:
        peak = max(peak, v)
        dd = (v - peak) / peak
        max_dd = min(max_dd, dd)

    # Simulator: if Nifty drops X%, expected portfolio drop = beta * X%
    simulations = {
        f"nifty_minus_{x}": round(beta * -x, 2) if beta else None
        for x in (5, 10, 15, 20)
    }

    # Composite risk score 0-100 — higher = riskier
    # Concentration from top-1, vol regime, beta > 1, drawdown severity, sharpe quality
    score = 0.0
    top1 = max(weights.values()) * 100
    if top1 > 40: score += 25
    elif top1 > 25: score += 15
    if ann_vol > 25: score += 20
    elif ann_vol > 15: score += 10
    if beta and beta > 1.2: score += 15
    elif beta and beta > 1.0: score += 8
    if max_dd < -0.20: score += 20
    elif max_dd < -0.10: score += 10
    if sharpe is not None and sharpe < 0.5: score += 20
    elif sharpe is not None and sharpe < 1.0: score += 10
    score = min(score, 100)

    return {
        "window_days": window_days,
        "annualized_return_pct": round(ann_ret, 2),
        "annualized_volatility_pct": round(ann_vol, 2),
        "sharpe": round(sharpe, 2) if sharpe is not None else None,
        "sortino": round(sortino, 2) if sortino is not None else None,
        "beta_vs_nifty": round(beta, 2) if beta else None,
        "max_drawdown_pct": round(max_dd * 100, 2),
        "nifty_shock_simulations_pct": simulations,
        "risk_score": round(score, 0),
        "verdict": "high" if score >= 60 else "medium" if score >= 30 else "low",
    }


# ================================================================
# Pairs trading engine — mean-reverting correlated pair finder
# ================================================================

@router.get("/pairs/candidates")
async def pair_candidates(sector: str | None = None, min_corr: float = 0.70,
                           window_days: int = 180, limit: int = 30):
    """Find same-sector pairs with high return-correlation + current z-score deviation ≥ 1.5.
       z-score: (current price ratio − mean ratio) / std of ratio over window.
    """
    async with engine.connect() as conn:
        sql = """
            SELECT s.symbol, m.sector, s.time::date AS d, s.close
            FROM stock_candles s JOIN stock_master m ON m.symbol = s.symbol
            WHERE m.nifty_200 = TRUE
              AND s.time >= CURRENT_DATE - make_interval(days => :n)
        """
        params: dict = {"n": window_days}
        if sector:
            sql += " AND m.sector = :sec"; params["sec"] = sector
        sql += " ORDER BY s.symbol, s.time"
        rows = await conn.execute(text(sql), params)
        data = [dict(r._mapping) for r in rows]

    # Group
    by_sym: dict[str, dict[date, float]] = {}
    sector_of: dict[str, str] = {}
    for r in data:
        by_sym.setdefault(r["symbol"], {})[r["d"]] = float(r["close"])
        sector_of[r["symbol"]] = r["sector"]

    # Aligned returns
    common = None
    for series in by_sym.values():
        dset = set(series.keys())
        common = dset if common is None else common & dset
    if not common or len(common) < 40:
        return {"pairs": []}
    common = sorted(common)
    rets = {s: [(by_sym[s][common[i]] / by_sym[s][common[i-1]] - 1)
               for i in range(1, len(common))]
            for s in by_sym}

    # Generate same-sector pairs
    symbols = list(by_sym.keys())
    pairs = []
    for i in range(len(symbols)):
        for j in range(i + 1, len(symbols)):
            a, b = symbols[i], symbols[j]
            if sector_of[a] != sector_of[b]:
                continue
            ra, rb = rets[a], rets[b]
            ma = mean(ra); mb = mean(rb)
            cov = sum((ra[k]-ma)*(rb[k]-mb) for k in range(len(ra))) / len(ra)
            va = sum((x-ma)**2 for x in ra) / len(ra)
            vb = sum((x-mb)**2 for x in rb) / len(rb)
            denom = (va*vb) ** 0.5
            if denom == 0: continue
            corr = cov / denom
            if corr < min_corr: continue

            # Price ratio z-score — last point vs window mean
            ratios = [by_sym[a][d] / by_sym[b][d] for d in common]
            rm = mean(ratios); rsd = pstdev(ratios) if len(ratios) > 1 else 0
            if rsd == 0: continue
            z = (ratios[-1] - rm) / rsd
            if abs(z) < 1.5: continue
            pairs.append({
                "long":  b if z > 0 else a,
                "short": a if z > 0 else b,
                "sector": sector_of[a],
                "corr": round(corr, 3),
                "ratio_z": round(z, 2),
                "current_ratio": round(ratios[-1], 4),
                "mean_ratio": round(rm, 4),
            })

    pairs.sort(key=lambda p: abs(p["ratio_z"]), reverse=True)
    return {"pairs": pairs[:limit]}


# ================================================================
# Universal rule backtester — stock-level
# ================================================================

class UniversalRule(BaseModel):
    symbol: str
    entry_rule: Literal["rsi_below", "rsi_above", "dma_cross_up", "dma_cross_down", "52w_high_break", "52w_low_break"]
    entry_param: float = 30   # RSI value, or MA fast period
    slow_param: int = 50      # slow MA for cross rules
    exit_days: int = 10
    stop_loss_pct: float = 5
    take_profit_pct: float | None = None


@router.post("/backtest/stock")
async def stock_backtest(body: UniversalRule):
    async with engine.connect() as conn:
        candles = (await conn.execute(
            text("""
                SELECT time::date AS d, open, high, low, close
                FROM stock_candles WHERE symbol = :s
                ORDER BY time
            """),
            {"s": body.symbol.upper()},
        )).fetchall()
        signals = (await conn.execute(
            text("""
                SELECT trade_date AS d, rsi_14 FROM stock_signals_daily WHERE symbol = :s
                ORDER BY trade_date
            """),
            {"s": body.symbol.upper()},
        )).fetchall()

    if len(candles) < 50:
        return {"trades": [], "summary": {"n": 0}}

    rsi_map = {r._mapping["d"]: float(r._mapping["rsi_14"])
               for r in signals if r._mapping["rsi_14"] is not None}
    closes = [float(c._mapping["close"]) for c in candles]
    dates = [c._mapping["d"] for c in candles]
    highs = [float(c._mapping["high"]) for c in candles]
    lows = [float(c._mapping["low"]) for c in candles]

    def fast_ma(i):
        w = closes[max(0, i - int(body.entry_param) + 1):i+1]
        return sum(w) / len(w) if w else None
    def slow_ma(i):
        w = closes[max(0, i - body.slow_param + 1):i+1]
        return sum(w) / len(w) if w else None

    def rolling_hi(i, w):
        return max(closes[max(0, i - w + 1):i])
    def rolling_lo(i, w):
        return min(closes[max(0, i - w + 1):i])

    trades = []
    i = body.slow_param
    while i < len(candles) - body.exit_days:
        triggered = False
        if body.entry_rule == "rsi_below":
            r = rsi_map.get(dates[i])
            triggered = r is not None and r < body.entry_param
        elif body.entry_rule == "rsi_above":
            r = rsi_map.get(dates[i])
            triggered = r is not None and r > body.entry_param
        elif body.entry_rule == "dma_cross_up":
            f_now = fast_ma(i); s_now = slow_ma(i)
            f_prev = fast_ma(i - 1); s_prev = slow_ma(i - 1)
            triggered = (f_now and s_now and f_prev and s_prev and
                         f_now > s_now and f_prev <= s_prev)
        elif body.entry_rule == "dma_cross_down":
            f_now = fast_ma(i); s_now = slow_ma(i)
            f_prev = fast_ma(i - 1); s_prev = slow_ma(i - 1)
            triggered = (f_now and s_now and f_prev and s_prev and
                         f_now < s_now and f_prev >= s_prev)
        elif body.entry_rule == "52w_high_break":
            triggered = i > 252 and closes[i] > max(closes[i - 252:i])
        elif body.entry_rule == "52w_low_break":
            triggered = i > 252 and closes[i] < min(closes[i - 252:i])

        if not triggered:
            i += 1; continue

        entry = closes[i]
        long_side = body.entry_rule in ("rsi_below", "dma_cross_up", "52w_high_break")
        stop = entry * (1 - body.stop_loss_pct / 100) if long_side else entry * (1 + body.stop_loss_pct / 100)
        target = None
        if body.take_profit_pct:
            target = entry * (1 + body.take_profit_pct / 100) if long_side else entry * (1 - body.take_profit_pct / 100)

        exit_price = None
        exit_day = None
        reason = "time"
        for k in range(1, body.exit_days + 1):
            j = i + k
            if j >= len(candles): break
            if long_side:
                if lows[j] <= stop: exit_price = stop; exit_day = k; reason = "stop"; break
                if target and highs[j] >= target: exit_price = target; exit_day = k; reason = "target"; break
            else:
                if highs[j] >= stop: exit_price = stop; exit_day = k; reason = "stop"; break
                if target and lows[j] <= target: exit_price = target; exit_day = k; reason = "target"; break
        if exit_price is None:
            exit_price = closes[min(i + body.exit_days, len(candles) - 1)]
            exit_day = body.exit_days
        pnl_pct = (exit_price - entry) / entry * 100 if long_side else (entry - exit_price) / entry * 100
        trades.append({
            "entry_date": str(dates[i]),
            "entry": round(entry, 2),
            "exit": round(exit_price, 2),
            "days_held": exit_day,
            "pnl_pct": round(pnl_pct, 2),
            "exit_reason": reason,
        })
        i += max(1, body.exit_days // 2)  # avoid overlapping trades

    n = len(trades)
    wins = sum(1 for t in trades if t["pnl_pct"] > 0)
    total_pnl = sum(t["pnl_pct"] for t in trades)
    return {
        "symbol": body.symbol.upper(),
        "rule": body.entry_rule,
        "summary": {
            "n_trades": n,
            "win_rate_pct": round(wins / n * 100, 2) if n else None,
            "total_pnl_pct": round(total_pnl, 2),
            "avg_pnl_pct": round(total_pnl / n, 2) if n else None,
        },
        "trades": trades[:100],
    }


# ================================================================
# Corporate-action performance study
# ================================================================

@router.get("/stocks/corporate-action-study")
async def ca_study(action_type: Literal["dividend","split","bonus","buyback","rights"] = "buyback",
                   days: int = 30):
    """For every historical action of this type, measure the stock's return
    N days after the ex-date. Aggregate across all symbols."""
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT ca.symbol, ca.ex_date, ca.action_type
            FROM corporate_actions ca
            WHERE ca.action_type = :t
              AND ca.ex_date < CURRENT_DATE - make_interval(days => :n)
        """), {"t": action_type, "n": days})
        events = [dict(r._mapping) for r in rows]

        returns = []
        for e in events:
            cand = (await conn.execute(
                text("""
                    WITH base AS (
                      SELECT close FROM stock_candles
                      WHERE symbol = :s AND time::date <= :d
                      ORDER BY time DESC LIMIT 1
                    ),
                    after AS (
                      SELECT close FROM stock_candles
                      WHERE symbol = :s AND time::date >= :d + make_interval(days => :n)
                      ORDER BY time ASC LIMIT 1
                    )
                    SELECT (SELECT close FROM base) AS pre, (SELECT close FROM after) AS post
                """),
                {"s": e["symbol"], "d": e["ex_date"], "n": days},
            )).first()
            if cand and cand._mapping["pre"] and cand._mapping["post"]:
                pre = float(cand._mapping["pre"]); post = float(cand._mapping["post"])
                if pre > 0:
                    returns.append((post - pre) / pre * 100)

    if not returns:
        return {"action_type": action_type, "n": 0, "note": "no events or data"}
    avg = mean(returns); med = sorted(returns)[len(returns) // 2]
    up = sum(1 for r in returns if r > 0)
    return {
        "action_type": action_type,
        "days_after": days,
        "n": len(returns),
        "avg_return_pct": round(avg, 2),
        "median_return_pct": round(med, 2),
        "up_rate_pct": round(up / len(returns) * 100, 2),
    }


# ================================================================
# Stock-level event reactions (RBI / Budget / CPI impact on single stocks)
# ================================================================

@router.get("/stocks/{symbol}/event-reactions")
async def stock_event_reactions(symbol: str,
                                 event_type: Literal["RBI_MPC","UNION_BUDGET","IN_CPI","IN_WPI","IN_IIP","IN_GST","IN_GDP"] = "RBI_MPC",
                                 window_days: int = 5):
    """How has this stock historically reacted to each past event of this type?
       Compares close on (event_date + window_days) vs close on event_date - 1.
    """
    symbol = symbol.upper()
    async with engine.connect() as conn:
        events = (await conn.execute(text("""
            SELECT release_time_utc::date AS d, rbi_regime
            FROM india_events WHERE event_type = :t
            ORDER BY release_time_utc
        """), {"t": event_type})).fetchall()

        samples = []
        for e in events:
            d = e._mapping["d"]
            pre = (await conn.execute(text("""
                SELECT close FROM stock_candles
                WHERE symbol = :s AND time::date < :d
                ORDER BY time DESC LIMIT 1
            """), {"s": symbol, "d": d})).scalar()
            post = (await conn.execute(text("""
                SELECT close FROM stock_candles
                WHERE symbol = :s AND time::date >= :d + make_interval(days => :n)
                ORDER BY time ASC LIMIT 1
            """), {"s": symbol, "d": d, "n": window_days})).scalar()
            if pre and post:
                ret = (float(post) - float(pre)) / float(pre) * 100
                samples.append({
                    "event_date": str(d),
                    "regime": e._mapping["rbi_regime"],
                    "return_pct": round(ret, 2),
                })

    if not samples:
        return {"symbol": symbol, "event_type": event_type, "samples": [], "summary": None}
    rets = [s["return_pct"] for s in samples]
    return {
        "symbol": symbol,
        "event_type": event_type,
        "window_days": window_days,
        "samples": samples,
        "summary": {
            "n": len(rets),
            "avg_return_pct": round(mean(rets), 2),
            "up_rate_pct": round(sum(1 for r in rets if r > 0) / len(rets) * 100, 2),
            "best": round(max(rets), 2),
            "worst": round(min(rets), 2),
        },
    }


# ================================================================
# Earnings surprise aggregate
# ================================================================

@router.get("/earnings-aggregate")
async def earnings_aggregate(sector: str | None = None):
    async with engine.connect() as conn:
        sql = """
          SELECT
            COALESCE(m.sector, 'Unknown') AS sector,
            COUNT(*) AS n_reports,
            AVG(CASE WHEN rc.eps_actual >= rc.eps_estimate THEN 1.0 ELSE 0.0 END) * 100 AS beat_rate_pct,
            AVG((rc.eps_actual - rc.eps_estimate) / NULLIF(ABS(rc.eps_estimate), 0) * 100) AS avg_surprise_pct
          FROM results_calendar rc
          LEFT JOIN stock_master m ON m.symbol = rc.symbol
          WHERE rc.eps_actual IS NOT NULL AND rc.eps_estimate IS NOT NULL
        """
        params = {}
        if sector:
            sql += " AND m.sector = :sec"; params["sec"] = sector
        sql += " GROUP BY m.sector ORDER BY beat_rate_pct DESC"
        rows = await conn.execute(text(sql), params)
        return {"by_sector": [dict(r._mapping) for r in rows]}


# ================================================================
# Breadth regime (current + history)
# ================================================================

@router.get("/breadth/regime")
async def breadth_regime():
    async with engine.connect() as conn:
        # % of Nifty 500 above 50-DMA and 200-DMA on latest date
        row = (await conn.execute(text("""
            WITH latest AS (
              SELECT DISTINCT ON (s.symbol) s.symbol, s.time::date AS d, s.close,
                     AVG(s.close) OVER (PARTITION BY s.symbol ORDER BY s.time
                                        ROWS 49 PRECEDING) AS dma50,
                     AVG(s.close) OVER (PARTITION BY s.symbol ORDER BY s.time
                                        ROWS 199 PRECEDING) AS dma200
              FROM stock_candles s JOIN stock_master m ON m.symbol = s.symbol
              WHERE m.nifty_500 = TRUE
              ORDER BY s.symbol, s.time DESC
            )
            SELECT
              COUNT(*) FILTER (WHERE close > dma50)::float / NULLIF(COUNT(*), 0) * 100 AS above_50,
              COUNT(*) FILTER (WHERE close > dma200)::float / NULLIF(COUNT(*), 0) * 100 AS above_200,
              COUNT(*) AS n
            FROM latest
        """))).first()
    m = row._mapping
    above_50 = float(m["above_50"] or 0)
    regime = (
        "risk_on"      if above_50 >= 70 else
        "risk_off"     if above_50 <= 30 else
        "mixed"        if above_50 <= 50 else
        "neutral_up"
    )
    return {
        "n_universe": m["n"],
        "pct_above_50dma": round(above_50, 2),
        "pct_above_200dma": round(float(m["above_200"] or 0), 2),
        "regime": regime,
    }
