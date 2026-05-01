"""
Sector-rotation backtester — monthly top-N rebalance strategy.

Picks the top N sectors by trailing momentum each month; equal-weight across
picks for the next month; repeats. Returns full equity curve vs. Nifty
benchmark with drawdown, Sharpe, win rate.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from statistics import mean, pstdev
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import text

from .db import engine

router = APIRouter(prefix="/rotation", tags=["rotation"])

INDIA_RF = 0.065


class RotationConfig(BaseModel):
    lookback_days: int = 63          # trailing momentum window
    top_n: int = 3                   # pick top-N sectors
    rebalance_freq_days: int = 21    # rebalance every ~1 month
    start_days_ago: int = 500        # how far back to start the backtest


@router.post("/backtest")
async def sector_rotation_backtest(cfg: RotationConfig):
    """Strategy:
      1. Every `rebalance_freq_days`, rank sectors by trailing `lookback_days` avg return.
      2. Go equal-weight long top `top_n` sectors for the next `rebalance_freq_days`.
      3. Compare to NIFTY buy-and-hold.
    """
    async with engine.connect() as conn:
        sector_rows = (await conn.execute(text("""
            SELECT trade_date, sector, avg_return_pct
            FROM sector_daily
            WHERE trade_date >= CURRENT_DATE - make_interval(days => :n)
            ORDER BY trade_date, sector
        """), {"n": cfg.start_days_ago + cfg.lookback_days + 30})).fetchall()
        nifty_rows = (await conn.execute(text("""
            SELECT time::date AS d, close FROM price_candles
            WHERE instrument = 'NIFTY'
              AND time >= CURRENT_DATE - make_interval(days => :n)
            ORDER BY time
        """), {"n": cfg.start_days_ago + cfg.lookback_days + 30})).fetchall()

    if not sector_rows or not nifty_rows:
        return {"note": "insufficient data", "equity_curve": []}

    # Group sector returns by date
    by_date: dict[date, dict[str, float]] = {}
    for r in sector_rows:
        by_date.setdefault(r._mapping["trade_date"], {})[r._mapping["sector"]] = float(r._mapping["avg_return_pct"] or 0)
    dates = sorted(by_date.keys())

    # Build Nifty daily returns
    nifty_closes: dict[date, float] = {r._mapping["d"]: float(r._mapping["close"]) for r in nifty_rows}
    nifty_dates = sorted(nifty_closes.keys())

    # Backtest loop — walk forward, rebalance every freq days
    strategy_curve = [(dates[cfg.lookback_days] if len(dates) > cfg.lookback_days else dates[0], 1.0)]
    benchmark_curve = []
    current_holdings: list[str] = []
    last_rebalance_idx = -cfg.rebalance_freq_days
    trades = []
    daily_strategy_rets: list[float] = []
    daily_bench_rets: list[float] = []

    start_i = cfg.lookback_days
    if start_i >= len(dates):
        return {"note": "insufficient history", "equity_curve": []}

    equity = 1.0
    bench_equity = 1.0
    first_nifty = None

    for i in range(start_i, len(dates)):
        d = dates[i]

        # Rebalance if due
        if i - last_rebalance_idx >= cfg.rebalance_freq_days:
            # Rank sectors by trailing lookback_days return
            window_start = dates[i - cfg.lookback_days]
            window = [by_date[dates[j]] for j in range(i - cfg.lookback_days, i)]
            sector_cum: dict[str, float] = {}
            for day_ret in window:
                for sec, v in day_ret.items():
                    sector_cum[sec] = sector_cum.get(sec, 0) + v
            ranked = sorted(sector_cum.items(), key=lambda kv: kv[1], reverse=True)
            top_sectors = [s for s, _ in ranked[:cfg.top_n]]
            current_holdings = top_sectors
            last_rebalance_idx = i
            trades.append({"date": str(d), "sectors": top_sectors,
                           "trailing_cum_return_pct": [round(v, 2) for _, v in ranked[:cfg.top_n]]})

        # Today's strategy return = average of current_holdings' daily returns
        today_returns = [by_date[d].get(s, 0) for s in current_holdings if s in by_date[d]]
        strat_ret = mean(today_returns) / 100 if today_returns else 0
        equity *= (1 + strat_ret)
        daily_strategy_rets.append(strat_ret)
        strategy_curve.append((d, round(equity, 4)))

        # Benchmark: Nifty buy-and-hold
        if d in nifty_closes:
            if first_nifty is None:
                first_nifty = nifty_closes[d]
                bench_equity = 1.0
            else:
                bench_equity = nifty_closes[d] / first_nifty
        benchmark_curve.append((d, round(bench_equity, 4)))
        if len(daily_strategy_rets) >= 2 and d in nifty_closes and dates[max(0, i-1)] in nifty_closes:
            prev_n = nifty_closes[dates[i-1]]
            daily_bench_rets.append(nifty_closes[d] / prev_n - 1 if prev_n else 0)

    # Stats
    n = len(daily_strategy_rets)
    if n == 0:
        return {"note": "no returns", "equity_curve": []}
    strat_mean = mean(daily_strategy_rets)
    strat_sd = pstdev(daily_strategy_rets) if n > 1 else 0
    ann_ret = strat_mean * 252 * 100
    ann_vol = strat_sd * math.sqrt(252) * 100
    sharpe = ((strat_mean * 252) - INDIA_RF) / (strat_sd * math.sqrt(252)) if strat_sd else None

    # Max drawdown
    peak = 1.0; max_dd = 0.0
    for _, v in strategy_curve:
        peak = max(peak, v)
        dd = (v - peak) / peak
        max_dd = min(max_dd, dd)

    final_strategy = strategy_curve[-1][1]
    final_bench = benchmark_curve[-1][1] if benchmark_curve else None

    return {
        "config": cfg.model_dump(),
        "summary": {
            "n_days": n,
            "n_rebalances": len(trades),
            "total_return_pct": round((final_strategy - 1) * 100, 2),
            "benchmark_return_pct": round((final_bench - 1) * 100, 2) if final_bench else None,
            "ann_return_pct": round(ann_ret, 2),
            "ann_volatility_pct": round(ann_vol, 2),
            "sharpe": round(sharpe, 2) if sharpe else None,
            "max_drawdown_pct": round(max_dd * 100, 2),
            "outperformance_pct": round((final_strategy - (final_bench or 1)) * 100, 2),
        },
        "equity_curve": [{"d": str(d), "strategy": v,
                          "benchmark": bench_map(d, benchmark_curve)}
                         for d, v in strategy_curve[::max(1, len(strategy_curve)//400)]],
        "rebalances": trades[:40],
    }


def bench_map(d, bench_curve):
    for bd, bv in bench_curve:
        if bd == d:
            return bv
    return None
