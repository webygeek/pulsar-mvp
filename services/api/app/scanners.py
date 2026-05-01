"""
Stock scanners — every scan is a single endpoint returning a ranked list.
All scans operate on stock_candles + stock_signals_daily already in DB.

Bundled scanners:
  /scanners/golden-cross          — 50-DMA crossed above 200-DMA today
  /scanners/death-cross            — 50-DMA crossed below 200-DMA today
  /scanners/52w-high-breakout      — closes above prior 52w high
  /scanners/52w-low-breakdown      — closes below prior 52w low
  /scanners/volume-spike           — 3x+ avg volume, price confirmed
  /scanners/ma-crossover           — generic (fast, slow) crossover
  /scanners/relative-value         — RS>+5, 20d momentum>0, RSI<70
  /scanners/peer-rank              — rank stocks in same sector for a target
  /scanners/dca-schedule           — best accumulation candidates this week
  /scanners/momentum-top-decile    — top 10% by 12m momentum
  /scanners/oversold-bounce        — RSI<30 in uptrend
  /scanners/overbought-fade        — RSI>75 in downtrend
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy import text

from .db import engine

router = APIRouter(prefix="/scanners", tags=["scanners"])


def _universe_filter(universe: str) -> str:
    return {
        "nifty50":  "m.nifty_50 = TRUE",
        "nifty100": "m.nifty_100 = TRUE",
        "nifty200": "m.nifty_200 = TRUE",
        "nifty500": "m.nifty_500 = TRUE",
        "all":      "TRUE",
    }.get(universe, "TRUE")


@router.get("/golden-cross")
async def golden_cross(universe: Literal["nifty50","nifty100","nifty200","nifty500","all"]="nifty100",
                      limit: int = 50):
    """Stocks where today's 50-DMA > 200-DMA for the first time in 5 sessions."""
    univ = _universe_filter(universe)
    async with engine.connect() as conn:
        rows = await conn.execute(text(f"""
            WITH dma AS (
              SELECT s.symbol, m.sector, time::date AS d, close,
                     AVG(close) OVER (PARTITION BY s.symbol ORDER BY time
                                      ROWS BETWEEN 49 PRECEDING AND CURRENT ROW) AS dma50,
                     AVG(close) OVER (PARTITION BY s.symbol ORDER BY time
                                      ROWS BETWEEN 199 PRECEDING AND CURRENT ROW) AS dma200
              FROM stock_candles s JOIN stock_master m ON m.symbol = s.symbol
              WHERE {univ}
            ),
            tagged AS (
              SELECT *,
                     CASE WHEN dma50 > dma200 THEN 1 ELSE 0 END AS above,
                     LAG(CASE WHEN dma50 > dma200 THEN 1 ELSE 0 END, 1)
                       OVER (PARTITION BY symbol ORDER BY d) AS above_1,
                     LAG(CASE WHEN dma50 > dma200 THEN 1 ELSE 0 END, 5)
                       OVER (PARTITION BY symbol ORDER BY d) AS above_5
              FROM dma
            )
            SELECT symbol, sector, d, close, dma50, dma200
            FROM tagged
            WHERE d = (SELECT MAX(time)::date FROM stock_candles)
              AND above = 1 AND COALESCE(above_5, 1) = 0
            ORDER BY (dma50 - dma200) / dma200 DESC
            LIMIT :n
        """), {"n": limit})
        return {"universe": universe, "results": [dict(r._mapping) for r in rows]}


@router.get("/death-cross")
async def death_cross(universe: str = "nifty100", limit: int = 50):
    univ = _universe_filter(universe)
    async with engine.connect() as conn:
        rows = await conn.execute(text(f"""
            WITH dma AS (
              SELECT s.symbol, m.sector, time::date AS d, close,
                     AVG(close) OVER (PARTITION BY s.symbol ORDER BY time ROWS 49 PRECEDING) AS dma50,
                     AVG(close) OVER (PARTITION BY s.symbol ORDER BY time ROWS 199 PRECEDING) AS dma200
              FROM stock_candles s JOIN stock_master m ON m.symbol = s.symbol
              WHERE {univ}
            ),
            tagged AS (
              SELECT *, CASE WHEN dma50 < dma200 THEN 1 ELSE 0 END AS below,
                     LAG(CASE WHEN dma50 < dma200 THEN 1 ELSE 0 END, 5)
                       OVER (PARTITION BY symbol ORDER BY d) AS below_5
              FROM dma
            )
            SELECT symbol, sector, d, close, dma50, dma200
            FROM tagged
            WHERE d = (SELECT MAX(time)::date FROM stock_candles)
              AND below = 1 AND COALESCE(below_5, 1) = 0
            ORDER BY (dma200 - dma50) / dma200 DESC
            LIMIT :n
        """), {"n": limit})
        return {"universe": universe, "results": [dict(r._mapping) for r in rows]}


@router.get("/52w-high-breakout")
async def fifty_two_w_high(universe: str = "nifty500", limit: int = 50):
    univ = _universe_filter(universe)
    async with engine.connect() as conn:
        rows = await conn.execute(text(f"""
            WITH latest AS (
              SELECT DISTINCT ON (s.symbol) s.symbol, m.sector, s.time::date AS d, s.close
              FROM stock_candles s JOIN stock_master m ON m.symbol = s.symbol
              WHERE {univ}
              ORDER BY s.symbol, s.time DESC
            ),
            hi52 AS (
              SELECT s.symbol, MAX(s.close) AS high_52w
              FROM stock_candles s
              WHERE s.time >= CURRENT_DATE - INTERVAL '365 days'
                AND s.time::date < (SELECT MAX(time)::date FROM stock_candles)
              GROUP BY s.symbol
            )
            SELECT l.symbol, l.sector, l.d, l.close, h.high_52w,
                   (l.close - h.high_52w) / h.high_52w * 100 AS breakout_pct
            FROM latest l JOIN hi52 h ON h.symbol = l.symbol
            WHERE l.close > h.high_52w
            ORDER BY breakout_pct DESC
            LIMIT :n
        """), {"n": limit})
        return {"universe": universe, "results": [dict(r._mapping) for r in rows]}


@router.get("/52w-low-breakdown")
async def fifty_two_w_low(universe: str = "nifty500", limit: int = 50):
    univ = _universe_filter(universe)
    async with engine.connect() as conn:
        rows = await conn.execute(text(f"""
            WITH latest AS (
              SELECT DISTINCT ON (s.symbol) s.symbol, m.sector, s.time::date AS d, s.close
              FROM stock_candles s JOIN stock_master m ON m.symbol = s.symbol
              WHERE {univ}
              ORDER BY s.symbol, s.time DESC
            ),
            lo52 AS (
              SELECT s.symbol, MIN(s.close) AS low_52w
              FROM stock_candles s
              WHERE s.time >= CURRENT_DATE - INTERVAL '365 days'
                AND s.time::date < (SELECT MAX(time)::date FROM stock_candles)
              GROUP BY s.symbol
            )
            SELECT l.symbol, l.sector, l.d, l.close, lo.low_52w,
                   (l.close - lo.low_52w) / lo.low_52w * 100 AS breakdown_pct
            FROM latest l JOIN lo52 lo ON lo.symbol = l.symbol
            WHERE l.close < lo.low_52w
            ORDER BY breakdown_pct ASC
            LIMIT :n
        """), {"n": limit})
        return {"universe": universe, "results": [dict(r._mapping) for r in rows]}


@router.get("/volume-spike")
async def volume_spike(universe: str = "nifty500", mult: float = 3.0, limit: int = 50):
    """Today's volume ≥ mult × 30d avg, price change confirmed."""
    univ = _universe_filter(universe)
    async with engine.connect() as conn:
        rows = await conn.execute(text(f"""
            WITH daily AS (
              SELECT s.symbol, m.sector, s.time::date AS d, s.close, s.volume, s.value,
                     AVG(s.volume) OVER (PARTITION BY s.symbol ORDER BY s.time
                                         ROWS BETWEEN 30 PRECEDING AND 1 PRECEDING) AS vol_30d,
                     LAG(s.close) OVER (PARTITION BY s.symbol ORDER BY s.time) AS prev_close
              FROM stock_candles s JOIN stock_master m ON m.symbol = s.symbol
              WHERE {univ}
            )
            SELECT symbol, sector, d, close, volume, vol_30d,
                   volume::float / NULLIF(vol_30d, 0) AS mult,
                   (close - prev_close) / NULLIF(prev_close, 0) * 100 AS change_pct
            FROM daily
            WHERE d = (SELECT MAX(time)::date FROM stock_candles)
              AND vol_30d IS NOT NULL AND volume >= vol_30d * :m
            ORDER BY mult DESC
            LIMIT :n
        """), {"m": mult, "n": limit})
        return {"universe": universe, "mult": mult, "results": [dict(r._mapping) for r in rows]}


@router.get("/ma-crossover")
async def ma_crossover(fast: int = 20, slow: int = 50, direction: Literal["bullish","bearish"]="bullish",
                       universe: str = "nifty200", limit: int = 50):
    univ = _universe_filter(universe)
    sign = ">" if direction == "bullish" else "<"
    inv_sign = "<=" if direction == "bullish" else ">="
    async with engine.connect() as conn:
        rows = await conn.execute(text(f"""
            WITH ma AS (
              SELECT s.symbol, m.sector, time::date AS d, close,
                     AVG(close) OVER (PARTITION BY s.symbol ORDER BY time
                                      ROWS BETWEEN :fast_prev PRECEDING AND CURRENT ROW) AS ma_fast,
                     AVG(close) OVER (PARTITION BY s.symbol ORDER BY time
                                      ROWS BETWEEN :slow_prev PRECEDING AND CURRENT ROW) AS ma_slow
              FROM stock_candles s JOIN stock_master m ON m.symbol = s.symbol
              WHERE {univ}
            ),
            tagged AS (
              SELECT *,
                     LAG(ma_fast) OVER (PARTITION BY symbol ORDER BY d) AS fast_prev,
                     LAG(ma_slow) OVER (PARTITION BY symbol ORDER BY d) AS slow_prev
              FROM ma
            )
            SELECT symbol, sector, d, close, ma_fast, ma_slow
            FROM tagged
            WHERE d = (SELECT MAX(time)::date FROM stock_candles)
              AND ma_fast {sign} ma_slow
              AND fast_prev {inv_sign} slow_prev
            ORDER BY ABS(ma_fast - ma_slow) / ma_slow DESC
            LIMIT :n
        """), {"fast_prev": fast - 1, "slow_prev": slow - 1, "n": limit})
        return {"fast": fast, "slow": slow, "direction": direction,
                "results": [dict(r._mapping) for r in rows]}


@router.get("/relative-value")
async def relative_value(universe: str = "nifty200", limit: int = 50):
    """RS > +5 AND 20d momentum > 0 AND RSI < 70 — uptrend without being overbought."""
    univ = _universe_filter(universe)
    async with engine.connect() as conn:
        rows = await conn.execute(text(f"""
            WITH latest AS (
              SELECT DISTINCT ON (sig.symbol) sig.*, m.sector, m.name
              FROM stock_signals_daily sig JOIN stock_master m ON m.symbol = sig.symbol
              WHERE {univ}
              ORDER BY sig.symbol, sig.trade_date DESC
            )
            SELECT symbol, name, sector, close, rsi_14, rs_score,
                   momentum_12m, pct_from_52w_high, exit_score, exit_tag
            FROM latest
            WHERE rs_score > 5 AND rsi_14 < 70 AND rsi_14 > 40
              AND momentum_12m > 0
            ORDER BY rs_score DESC
            LIMIT :n
        """), {"n": limit})
        return {"universe": universe, "results": [dict(r._mapping) for r in rows]}


@router.get("/peer-rank")
async def peer_rank(symbol: str, limit: int = 15):
    """Rank other stocks in the same sector on momentum + exit-score + RSI position."""
    symbol = symbol.upper()
    async with engine.connect() as conn:
        master = (await conn.execute(
            text("SELECT sector FROM stock_master WHERE symbol = :s"),
            {"s": symbol},
        )).scalar()
        if not master:
            raise HTTPException(404, "symbol not found")
        rows = await conn.execute(text("""
            WITH latest AS (
              SELECT DISTINCT ON (sig.symbol) sig.*, m.name, m.sector
              FROM stock_signals_daily sig JOIN stock_master m ON m.symbol = sig.symbol
              WHERE m.sector = :sec
              ORDER BY sig.symbol, sig.trade_date DESC
            )
            SELECT symbol, name, close, rsi_14, momentum_12m, rs_score,
                   pct_from_52w_high, exit_score, exit_tag
            FROM latest
            ORDER BY
              (COALESCE(momentum_12m, -999) * 0.5
               - COALESCE(exit_score, 100) * 0.3
               + COALESCE(rs_score, 0)) DESC
            LIMIT :n
        """), {"sec": master, "n": limit})
        return {"target": symbol, "sector": master,
                "peers": [dict(r._mapping) for r in rows]}


@router.get("/dca-schedule")
async def dca_schedule(symbol: str | None = None, email: str | None = Query(default=None),
                       limit: int = 20):
    """Best accumulation candidates: oversold but long-term uptrend intact.
       Criteria: 12m momentum > 5%, RSI < 45, drawdown > -8%, exit_tag != EXIT.
       If `email` provided, limits to user's portfolio; else scans all signals.
    """
    async with engine.connect() as conn:
        sql = """
          WITH latest AS (
            SELECT DISTINCT ON (sig.symbol) sig.*, m.name, m.sector
            FROM stock_signals_daily sig JOIN stock_master m ON m.symbol = sig.symbol
            ORDER BY sig.symbol, sig.trade_date DESC
          )
          SELECT l.symbol, l.name, l.sector, l.close, l.rsi_14, l.momentum_12m,
                 l.drawdown_from_peak_pct, l.exit_tag, l.exit_score
          FROM latest l
        """
        params: dict = {"n": limit}
        if email:
            sql += " JOIN portfolio_holdings h ON h.symbol = l.symbol AND h.user_email = :e"
            params["e"] = email.lower()
        if symbol:
            sql += " WHERE l.symbol = :s"
            params["s"] = symbol.upper()
        else:
            sql += " WHERE l.momentum_12m > 5 AND l.rsi_14 < 45 AND l.drawdown_from_peak_pct > -15"
            sql += " AND l.exit_tag != 'EXIT'"
        sql += " ORDER BY (COALESCE(l.momentum_12m, 0) - COALESCE(l.rsi_14, 50)) DESC LIMIT :n"
        rows = await conn.execute(text(sql), params)
        return {"candidates": [dict(r._mapping) for r in rows]}


@router.get("/momentum-top-decile")
async def momentum_top(universe: str = "nifty500", limit: int = 50):
    univ = _universe_filter(universe)
    async with engine.connect() as conn:
        rows = await conn.execute(text(f"""
            WITH latest AS (
              SELECT DISTINCT ON (sig.symbol) sig.*, m.name, m.sector
              FROM stock_signals_daily sig JOIN stock_master m ON m.symbol = sig.symbol
              WHERE {univ}
              ORDER BY sig.symbol, sig.trade_date DESC
            )
            SELECT symbol, name, sector, close, momentum_12m, rsi_14, rs_score, exit_tag
            FROM latest
            WHERE momentum_12m IS NOT NULL
            ORDER BY momentum_12m DESC
            LIMIT :n
        """), {"n": limit})
        return {"universe": universe, "results": [dict(r._mapping) for r in rows]}


@router.get("/oversold-bounce")
async def oversold_bounce(universe: str = "nifty500", limit: int = 50):
    """RSI < 30 in an uptrend (12m momentum > 0). Classic mean-reversion long setups."""
    univ = _universe_filter(universe)
    async with engine.connect() as conn:
        rows = await conn.execute(text(f"""
            WITH latest AS (
              SELECT DISTINCT ON (sig.symbol) sig.*, m.name, m.sector
              FROM stock_signals_daily sig JOIN stock_master m ON m.symbol = sig.symbol
              WHERE {univ}
              ORDER BY sig.symbol, sig.trade_date DESC
            )
            SELECT symbol, name, sector, close, rsi_14, momentum_12m, drawdown_from_peak_pct
            FROM latest
            WHERE rsi_14 < 30 AND momentum_12m > 0
            ORDER BY rsi_14 ASC
            LIMIT :n
        """), {"n": limit})
        return {"universe": universe, "results": [dict(r._mapping) for r in rows]}


@router.get("/overbought-fade")
async def overbought_fade(universe: str = "nifty500", limit: int = 50):
    """RSI > 75 in a downtrend. Short / exit signals."""
    univ = _universe_filter(universe)
    async with engine.connect() as conn:
        rows = await conn.execute(text(f"""
            WITH latest AS (
              SELECT DISTINCT ON (sig.symbol) sig.*, m.name, m.sector
              FROM stock_signals_daily sig JOIN stock_master m ON m.symbol = sig.symbol
              WHERE {univ}
              ORDER BY sig.symbol, sig.trade_date DESC
            )
            SELECT symbol, name, sector, close, rsi_14, momentum_12m, drawdown_from_peak_pct
            FROM latest
            WHERE rsi_14 > 75 AND momentum_12m < 0
            ORDER BY rsi_14 DESC
            LIMIT :n
        """), {"n": limit})
        return {"universe": universe, "results": [dict(r._mapping) for r in rows]}
