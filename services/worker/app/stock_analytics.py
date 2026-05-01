"""
Per-stock daily analytics + results playbook aggregator.

Reads stock_candles + stock_master + results_calendar. Writes:
  - stock_signals_daily  (52w %, RSI, ATR, vol percentile, ADTV, RS, drawdown,
                           exit_score, exit_tag, suggested_stop)
  - results_playbook     (beat rate, avg post-earnings move, gap-fill rate)
  - sector_daily         (sector avg return, breadth, flow proxy)

Run once via backfill(), then nightly.
"""

import asyncio
import os
from datetime import date, timedelta
from statistics import mean, stdev

import asyncpg

DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")


def rsi(closes: list[float], period: int = 14) -> float | None:
    if len(closes) < period + 1:
        return None
    gains = []
    losses = []
    for i in range(1, period + 1):
        diff = closes[i] - closes[i - 1]
        if diff >= 0: gains.append(diff)
        else: losses.append(-diff)
    avg_gain = sum(gains) / period if gains else 0
    avg_loss = sum(losses) / period if losses else 0
    for i in range(period + 1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gain = max(diff, 0)
        loss = -min(diff, 0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def atr(highs: list[float], lows: list[float], closes: list[float], period: int = 14) -> float | None:
    if len(closes) < period + 1:
        return None
    trs = []
    for i in range(1, len(closes)):
        tr = max(
            highs[i] - lows[i],
            abs(highs[i] - closes[i - 1]),
            abs(lows[i] - closes[i - 1]),
        )
        trs.append(tr)
    if len(trs) < period:
        return None
    return sum(trs[-period:]) / period


def realized_vol_30d(closes: list[float]) -> float | None:
    if len(closes) < 31:
        return None
    rets = [(closes[i] / closes[i - 1]) - 1 for i in range(-30, 0)]
    if len(rets) < 2:
        return None
    return stdev(rets) * (252 ** 0.5) * 100  # annualized %


def percentile_rank(series: list[float], current: float) -> float | None:
    if not series:
        return None
    below = sum(1 for x in series if x < current)
    return below / len(series) * 100


def exit_tag_from_score(score: float) -> str:
    if score >= 70: return "EXIT"
    if score >= 45: return "TRIM"
    return "HOLD"


# --------- Stock signals ---------

async def compute_signals_for_symbol(conn, symbol: str) -> int:
    candles = await conn.fetch(
        """
        SELECT time::date AS d, open, high, low, close, value
        FROM stock_candles
        WHERE symbol = $1
        ORDER BY time
        """,
        symbol,
    )
    if len(candles) < 30:
        return 0

    dates = [c["d"] for c in candles]
    opens  = [float(c["open"])  for c in candles]
    highs  = [float(c["high"])  for c in candles]
    lows   = [float(c["low"])   for c in candles]
    closes = [float(c["close"]) for c in candles]
    values = [float(c["value"] or 0) for c in candles]

    # Pre-load results calendar to mark earnings-proximity
    results = await conn.fetch(
        """
        SELECT announce_date FROM results_calendar WHERE symbol = $1
        ORDER BY announce_date
        """,
        symbol,
    )
    result_dates = [r["announce_date"] for r in results]

    # 2-year window for percentile ranks (~500 trading days)
    written = 0
    for i in range(30, len(candles)):
        d = dates[i]
        close = closes[i]
        window_start = max(0, i - 500)
        hist_closes = closes[window_start:i + 1]
        hist_highs  = highs[window_start:i + 1]

        high_52w = max(hist_highs[-252:]) if len(hist_highs) >= 252 else max(hist_highs)
        low_52w  = min(closes[window_start:i + 1][-252:]) if len(closes[window_start:i + 1]) >= 252 else min(closes[window_start:i + 1])
        pct_from_high = (close - high_52w) / high_52w * 100 if high_52w else None
        pct_from_low  = (close - low_52w)  / low_52w  * 100 if low_52w  else None

        r = rsi(hist_closes, 14)
        a = atr(hist_highs, lows[window_start:i + 1], hist_closes, 14)

        vol = realized_vol_30d(hist_closes)
        vol_hist = []
        for j in range(max(30, window_start), i + 1):
            win = closes[max(0, j - 30):j]
            if len(win) >= 2:
                rets = [(win[k] / win[k - 1]) - 1 for k in range(1, len(win))]
                if len(rets) > 1:
                    v = stdev(rets) * (252 ** 0.5) * 100
                    vol_hist.append(v)
        vol_pct = percentile_rank(vol_hist, vol) if vol is not None and vol_hist else None

        adtv_90d = mean(values[max(0, i - 89):i + 1]) if i >= 30 else None

        # Drawdown from peak close in the window
        peak = max(hist_closes)
        dd_from_peak = (close - peak) / peak * 100 if peak else None

        # Momentum 12m (return over last 252 sessions)
        if i >= 252:
            momentum_12m = (close / closes[i - 252] - 1) * 100
        else:
            momentum_12m = None

        # Earnings proximity in next 10 trading days
        earnings_near = any(0 <= (rd - d).days <= 14 for rd in result_dates)

        # Exit-score composite (0-100). Higher = stronger exit signal.
        #  - RSI > 75 contributes +25
        #  - RSI > 70 contributes +15
        #  - Close within 2% of 52w high and RSI > 65 contributes +15
        #  - Dropped from 52w high by > 5% AND RSI < 50 contributes +20 (momentum failure)
        #  - Earnings within 2 weeks contributes +10 (uncertainty premium)
        #  - vol_pct > 80 contributes +10 (stock is running hot)
        #  - momentum_12m negative AND drawdown > -10% contributes +20 (structural weakness)
        score = 0.0
        if r is not None:
            if r > 75: score += 25
            elif r > 70: score += 15
            if pct_from_high is not None and pct_from_high > -2 and r > 65: score += 15
            if pct_from_high is not None and pct_from_high < -5 and r < 50: score += 20
        if earnings_near: score += 10
        if vol_pct is not None and vol_pct > 80: score += 10
        if momentum_12m is not None and momentum_12m < 0 and dd_from_peak is not None and dd_from_peak < -10:
            score += 20
        score = min(score, 100)

        suggested_stop = close - 2 * a if a is not None else None
        tag = exit_tag_from_score(score)

        await conn.execute(
            """
            INSERT INTO stock_signals_daily
              (symbol, trade_date, close, pct_from_52w_high, pct_from_52w_low,
               rsi_14, atr_14, vol_percentile, adtv_90d, pe_percentile,
               rs_score, momentum_12m, drawdown_from_peak_pct,
               exit_score, exit_tag, suggested_stop)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,NULL,NULL,$10,$11,$12,$13,$14)
            ON CONFLICT (symbol, trade_date) DO UPDATE SET
              close=EXCLUDED.close,
              pct_from_52w_high=EXCLUDED.pct_from_52w_high,
              pct_from_52w_low=EXCLUDED.pct_from_52w_low,
              rsi_14=EXCLUDED.rsi_14, atr_14=EXCLUDED.atr_14,
              vol_percentile=EXCLUDED.vol_percentile, adtv_90d=EXCLUDED.adtv_90d,
              momentum_12m=EXCLUDED.momentum_12m,
              drawdown_from_peak_pct=EXCLUDED.drawdown_from_peak_pct,
              exit_score=EXCLUDED.exit_score, exit_tag=EXCLUDED.exit_tag,
              suggested_stop=EXCLUDED.suggested_stop, computed_at=NOW()
            """,
            symbol, d, close, pct_from_high, pct_from_low,
            r, a, vol_pct, adtv_90d,
            momentum_12m, dd_from_peak,
            score, tag, suggested_stop,
        )
        written += 1
    return written


# --------- Relative strength (stock vs sector avg) ---------

async def compute_relative_strength(conn) -> int:
    """RS = (stock 63d return) - (sector avg 63d return). Positive = outperforming sector."""
    rows = await conn.fetch(
        """
        WITH returns_63d AS (
          SELECT
            s.symbol, m.sector, t.time::date AS d, t.close,
            LAG(t.close, 63) OVER (PARTITION BY s.symbol ORDER BY t.time) AS close_63d_ago
          FROM stock_candles t
          JOIN stock_master m ON m.symbol = t.symbol
          CROSS JOIN LATERAL (SELECT t.symbol AS symbol) s
        )
        SELECT symbol, sector, d, close, close_63d_ago
        FROM returns_63d
        WHERE close_63d_ago IS NOT NULL AND close_63d_ago > 0
        """
    )
    # Aggregate per (date, sector): sector avg return
    sector_by_day: dict[tuple[date, str], list[float]] = {}
    per_stock_returns: list[tuple[str, date, float, str]] = []
    for r in rows:
        ret = (float(r["close"]) / float(r["close_63d_ago"]) - 1) * 100
        if r["sector"]:
            sector_by_day.setdefault((r["d"], r["sector"]), []).append(ret)
        per_stock_returns.append((r["symbol"], r["d"], ret, r["sector"]))

    sector_avg = {k: mean(v) for k, v in sector_by_day.items()}

    updated = 0
    for symbol, d, ret, sector in per_stock_returns:
        if not sector:
            continue
        avg = sector_avg.get((d, sector))
        if avg is None:
            continue
        rs = ret - avg
        await conn.execute(
            """
            UPDATE stock_signals_daily SET rs_score = $3
            WHERE symbol = $1 AND trade_date = $2
            """,
            symbol, d, rs,
        )
        updated += 1
    print(f"[stock-analytics] RS updated: {updated}")
    return updated


# --------- Results playbook ---------

async def compute_results_playbook(conn) -> int:
    """For each symbol with historical results, compute beat rate + avg post-move + gap-fill."""
    rows = await conn.fetch(
        """
        SELECT symbol, quarter, announce_date, eps_actual, eps_estimate
        FROM results_calendar
        WHERE eps_actual IS NOT NULL AND eps_estimate IS NOT NULL
        ORDER BY symbol, announce_date
        """
    )
    by_symbol: dict[str, list[dict]] = {}
    for r in rows:
        by_symbol.setdefault(r["symbol"], []).append(dict(r))

    count = 0
    for symbol, results in by_symbol.items():
        if len(results) < 3:
            continue

        beats = 0
        surprises = []
        post_moves = []
        gap_fills = []
        for r in results:
            # Beat if actual >= estimate
            if r["eps_estimate"] and float(r["eps_actual"]) >= float(r["eps_estimate"]):
                beats += 1
            if r["eps_estimate"]:
                surprise_pct = (float(r["eps_actual"]) - float(r["eps_estimate"])) / abs(float(r["eps_estimate"])) * 100
                surprises.append(abs(surprise_pct))

            # Post-earnings price move: close on announce_date vs close 1 day before
            prior = await conn.fetchrow(
                """
                SELECT close FROM stock_candles
                WHERE symbol = $1 AND time::date < $2
                ORDER BY time DESC LIMIT 1
                """,
                symbol, r["announce_date"],
            )
            after = await conn.fetchrow(
                """
                SELECT close FROM stock_candles
                WHERE symbol = $1 AND time::date >= $2
                ORDER BY time ASC LIMIT 1
                """,
                symbol, r["announce_date"],
            )
            if prior and after and prior["close"] and after["close"]:
                move = (float(after["close"]) - float(prior["close"])) / float(prior["close"]) * 100
                post_moves.append(move)

                # Gap fill: did price revert to prior close within 5 sessions?
                next_5 = await conn.fetch(
                    """
                    SELECT low, high FROM stock_candles
                    WHERE symbol = $1 AND time::date > $2
                    ORDER BY time ASC LIMIT 5
                    """,
                    symbol, r["announce_date"],
                )
                prior_close = float(prior["close"])
                filled = False
                for c in next_5:
                    if move > 0 and float(c["low"]) <= prior_close:
                        filled = True; break
                    if move < 0 and float(c["high"]) >= prior_close:
                        filled = True; break
                gap_fills.append(filled)

        n = len(results)
        beat_rate = beats / n * 100
        avg_post = mean(post_moves) if post_moves else None
        median_post = sorted(post_moves)[len(post_moves) // 2] if post_moves else None
        gap_fill_rate = sum(1 for g in gap_fills if g) / len(gap_fills) * 100 if gap_fills else None
        avg_surprise = mean(surprises) if surprises else None

        await conn.execute(
            """
            INSERT INTO results_playbook
              (symbol, quarters_observed, beat_rate_pct, avg_post_move_pct,
               median_post_move_pct, gap_fill_rate_pct, avg_abs_surprise_pct)
            VALUES ($1,$2,$3,$4,$5,$6,$7)
            ON CONFLICT (symbol) DO UPDATE SET
              quarters_observed=EXCLUDED.quarters_observed,
              beat_rate_pct=EXCLUDED.beat_rate_pct,
              avg_post_move_pct=EXCLUDED.avg_post_move_pct,
              median_post_move_pct=EXCLUDED.median_post_move_pct,
              gap_fill_rate_pct=EXCLUDED.gap_fill_rate_pct,
              avg_abs_surprise_pct=EXCLUDED.avg_abs_surprise_pct,
              computed_at=NOW()
            """,
            symbol, n, beat_rate, avg_post, median_post, gap_fill_rate, avg_surprise,
        )
        count += 1
    print(f"[stock-analytics] results playbook: {count} symbols")
    return count


# --------- Sector daily ---------

async def compute_sector_daily(conn) -> int:
    rows = await conn.fetch(
        """
        WITH daily_ret AS (
          SELECT
            t.symbol,
            m.sector,
            t.time::date AS d,
            t.close,
            t.value,
            LAG(t.close) OVER (PARTITION BY t.symbol ORDER BY t.time) AS prev_close
          FROM stock_candles t
          JOIN stock_master m ON m.symbol = t.symbol
          WHERE m.sector IS NOT NULL
        ),
        by_day AS (
          SELECT d, sector,
                 AVG((close / prev_close - 1) * 100)                    AS avg_return,
                 SUM(value)                                              AS flow_proxy,
                 100.0 * SUM(CASE WHEN close > prev_close THEN 1 ELSE 0 END)::float
                       / NULLIF(COUNT(*), 0)                            AS breadth_pct
          FROM daily_ret
          WHERE prev_close IS NOT NULL AND prev_close > 0
          GROUP BY d, sector
        )
        SELECT * FROM by_day ORDER BY d, sector
        """
    )
    count = 0
    for r in rows:
        await conn.execute(
            """
            INSERT INTO sector_daily (trade_date, sector, avg_return_pct, breadth_pct, flow_proxy)
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT (trade_date, sector) DO UPDATE SET
              avg_return_pct = EXCLUDED.avg_return_pct,
              breadth_pct    = EXCLUDED.breadth_pct,
              flow_proxy     = EXCLUDED.flow_proxy
            """,
            r["d"], r["sector"], r["avg_return"], r["breadth_pct"], r["flow_proxy"],
        )
        count += 1
    print(f"[stock-analytics] sector_daily: {count} rows")
    return count


async def compute_all() -> None:
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        # Only process symbols present in both stock_candles and stock_master
        symbols = await conn.fetch(
            """
            SELECT DISTINCT s.symbol
            FROM stock_candles s
            JOIN stock_master m ON m.symbol = s.symbol
            """
        )
        total = 0
        for r in symbols:
            total += await compute_signals_for_symbol(conn, r["symbol"])
        print(f"[stock-analytics] signals: {total} rows")
        await compute_relative_strength(conn)
        await compute_sector_daily(conn)
        await compute_results_playbook(conn)
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(compute_all())
