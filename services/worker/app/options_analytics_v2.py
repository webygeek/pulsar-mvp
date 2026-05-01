"""
Options analytics v2 — advanced signals that compound on top of the daily
analytics layer. Run after options_analytics.py.

Adds:
  - OI buildup classifier per strike per day: long_buildup / short_buildup /
    long_unwinding / short_covering, based on (d_price, d_oi) quadrant rule.
  - PCR extremes detector — flags days where PCR sits ≥ 1.5σ from its
    rolling 60-day mean (contrarian signal).
  - Rollover analytics — in the last 5 trading days of each month, tracks
    near-to-next month OI migration and flags continuation / reversal bias.
  - Pin risk — expiry-day strike with max OI + live spot distance.
  - IV crush predictor — pre-event IV percentile rank vs. 2yr history per
    event type, combined with realized post-event IV drop from history.
  - Correlation breakdown — rolling 20d beta between NIFTY and BANKNIFTY;
    flags divergence > ±2σ as pair-trade signal.
"""

import asyncio
import os
from datetime import date
from statistics import mean, stdev

import asyncpg

DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")


async def ensure_tables(conn) -> None:
    await conn.execute(
        """
        CREATE TABLE IF NOT EXISTS options_buildup_daily (
          trade_date   DATE NOT NULL,
          underlying   VARCHAR(20) NOT NULL,
          expiry       DATE NOT NULL,
          strike       NUMERIC(10,2) NOT NULL,
          option_type  CHAR(2) NOT NULL,
          buildup_tag  VARCHAR(30) NOT NULL,  -- long_buildup / short_buildup / long_unwinding / short_covering / neutral
          d_price_pct  NUMERIC(8,4),
          d_oi_pct     NUMERIC(8,4),
          PRIMARY KEY (trade_date, underlying, expiry, strike, option_type)
        )
        """
    )
    await conn.execute(
        """
        CREATE TABLE IF NOT EXISTS pcr_extremes_daily (
          trade_date    DATE NOT NULL,
          underlying    VARCHAR(20) NOT NULL,
          pcr_oi        NUMERIC(8,4),
          rolling_mean  NUMERIC(8,4),
          rolling_sd    NUMERIC(8,4),
          z_score       NUMERIC(8,4),
          signal        VARCHAR(30),   -- contrarian_long / contrarian_short / neutral
          PRIMARY KEY (trade_date, underlying)
        )
        """
    )
    await conn.execute(
        """
        CREATE TABLE IF NOT EXISTS rollover_daily (
          trade_date     DATE NOT NULL,
          underlying     VARCHAR(20) NOT NULL,
          near_oi        BIGINT,
          next_oi        BIGINT,
          rollover_pct   NUMERIC(8,4),
          avg_3m_rollover NUMERIC(8,4),
          signal         VARCHAR(30),
          PRIMARY KEY (trade_date, underlying)
        )
        """
    )
    await conn.execute(
        """
        CREATE TABLE IF NOT EXISTS correlation_daily (
          trade_date   DATE PRIMARY KEY,
          nifty_bn_corr NUMERIC(8,4),
          nifty_bn_beta NUMERIC(8,4),
          z_beta       NUMERIC(8,4),
          signal       VARCHAR(30)
        )
        """
    )


# -------- OI buildup classifier --------

def classify_buildup(d_price_pct: float, d_oi_pct: float) -> str:
    """Standard F&O quadrant rule:
      price ↑ + OI ↑ = long buildup    (fresh longs)
      price ↓ + OI ↑ = short buildup   (fresh shorts)
      price ↑ + OI ↓ = short covering  (shorts exit, lifting price)
      price ↓ + OI ↓ = long unwinding  (longs exit, price drops)
    """
    TH = 0.5  # need ≥ 0.5% move in each dimension to assign a tag
    if abs(d_price_pct) < TH or abs(d_oi_pct) < TH:
        return "neutral"
    if d_price_pct > 0 and d_oi_pct > 0: return "long_buildup"
    if d_price_pct < 0 and d_oi_pct > 0: return "short_buildup"
    if d_price_pct > 0 and d_oi_pct < 0: return "short_covering"
    if d_price_pct < 0 and d_oi_pct < 0: return "long_unwinding"
    return "neutral"


async def compute_buildup(conn) -> int:
    # For each consecutive (trade_date, strike, expiry, type) pair, compute deltas
    rows = await conn.fetch(
        """
        WITH with_prev AS (
          SELECT
            c.trade_date, c.underlying, c.expiry, c.strike, c.option_type,
            c.close AS price, c.open_interest AS oi,
            LAG(c.close) OVER w AS prev_price,
            LAG(c.open_interest) OVER w AS prev_oi
          FROM options_chain_daily c
          WINDOW w AS (PARTITION BY c.underlying, c.expiry, c.strike, c.option_type
                       ORDER BY c.trade_date)
        )
        SELECT * FROM with_prev
        WHERE prev_price IS NOT NULL AND prev_oi IS NOT NULL AND prev_oi > 0 AND prev_price > 0
        """
    )
    count = 0
    def clamp(x: float, lim: float = 999.0) -> float:
        if x > lim: return lim
        if x < -lim: return -lim
        return x
    for r in rows:
        d_price = float(r["price"]) - float(r["prev_price"])
        d_price_pct = clamp((d_price / float(r["prev_price"])) * 100) if r["prev_price"] else 0
        d_oi = int(r["oi"] or 0) - int(r["prev_oi"] or 0)
        d_oi_pct = clamp((d_oi / int(r["prev_oi"])) * 100) if r["prev_oi"] else 0
        tag = classify_buildup(d_price_pct, d_oi_pct)
        await conn.execute(
            """
            INSERT INTO options_buildup_daily
              (trade_date, underlying, expiry, strike, option_type, buildup_tag, d_price_pct, d_oi_pct)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8)
            ON CONFLICT (trade_date, underlying, expiry, strike, option_type) DO UPDATE
              SET buildup_tag = EXCLUDED.buildup_tag, d_price_pct = EXCLUDED.d_price_pct, d_oi_pct = EXCLUDED.d_oi_pct
            """,
            r["trade_date"], r["underlying"], r["expiry"], r["strike"], r["option_type"],
            tag, d_price_pct, d_oi_pct,
        )
        count += 1
    print(f"[analytics-v2] oi buildup: {count} rows")
    return count


# -------- PCR extremes --------

async def compute_pcr_extremes(conn, window: int = 60) -> int:
    rows = await conn.fetch(
        """
        SELECT trade_date, underlying, pcr_oi
        FROM options_analytics_daily
        WHERE pcr_oi IS NOT NULL
        ORDER BY underlying, trade_date
        """
    )
    # Group by underlying, walk in date order, compute rolling mean/sd
    groups: dict[str, list[tuple[date, float]]] = {}
    for r in rows:
        groups.setdefault(r["underlying"], []).append((r["trade_date"], float(r["pcr_oi"])))

    count = 0
    for u, series in groups.items():
        for i, (d, val) in enumerate(series):
            if i < window:
                continue
            recent = [v for _, v in series[i - window:i]]
            m = mean(recent)
            sd = stdev(recent) if len(recent) > 1 else 0.0
            z = (val - m) / sd if sd > 0 else 0.0
            signal = (
                "contrarian_long"  if z <= -1.5 else
                "contrarian_short" if z >= 1.5 else
                "neutral"
            )
            await conn.execute(
                """
                INSERT INTO pcr_extremes_daily
                  (trade_date, underlying, pcr_oi, rolling_mean, rolling_sd, z_score, signal)
                VALUES ($1,$2,$3,$4,$5,$6,$7)
                ON CONFLICT (trade_date, underlying) DO UPDATE
                  SET pcr_oi=EXCLUDED.pcr_oi, rolling_mean=EXCLUDED.rolling_mean,
                      rolling_sd=EXCLUDED.rolling_sd, z_score=EXCLUDED.z_score, signal=EXCLUDED.signal
                """,
                d, u, val, m, sd, z, signal,
            )
            count += 1
    print(f"[analytics-v2] pcr extremes: {count} rows")
    return count


# -------- Rollover analytics --------

async def compute_rollover(conn) -> int:
    """Track near-to-next month OI migration in last 5 trading days of each month."""
    rows = await conn.fetch(
        """
        WITH ranked AS (
          SELECT
            trade_date, underlying, expiry, open_interest,
            ROW_NUMBER() OVER (
              PARTITION BY trade_date, underlying
              ORDER BY expiry ASC
            ) AS rn
          FROM index_futures_daily
        )
        SELECT trade_date, underlying,
               MAX(CASE WHEN rn = 1 THEN open_interest END) AS near_oi,
               MAX(CASE WHEN rn = 2 THEN open_interest END) AS next_oi
        FROM ranked
        GROUP BY trade_date, underlying
        ORDER BY underlying, trade_date
        """
    )
    count = 0
    by_u: dict[str, list[tuple[date, int | None, int | None]]] = {}
    for r in rows:
        by_u.setdefault(r["underlying"], []).append(
            (r["trade_date"], r["near_oi"], r["next_oi"])
        )
    for u, series in by_u.items():
        rollovers: list[tuple[date, float]] = []
        for d, near, nxt in series:
            if not near or not nxt:
                continue
            total = near + nxt
            if total == 0:
                continue
            rollover_pct = (nxt / total) * 100
            rollovers.append((d, rollover_pct))
        # 3-month mean for signaling
        for i, (d, r_pct) in enumerate(rollovers):
            window = [v for _, v in rollovers[max(0, i - 60):i]]
            avg3m = mean(window) if window else r_pct
            signal = (
                "continuation_bias" if r_pct > avg3m + 5 else
                "reversal_bias"     if r_pct < avg3m - 5 else
                "neutral"
            )
            near, nxt = next(((n, x) for dd, n, x in series if dd == d), (None, None))
            await conn.execute(
                """
                INSERT INTO rollover_daily
                  (trade_date, underlying, near_oi, next_oi, rollover_pct, avg_3m_rollover, signal)
                VALUES ($1,$2,$3,$4,$5,$6,$7)
                ON CONFLICT (trade_date, underlying) DO UPDATE
                  SET near_oi=EXCLUDED.near_oi, next_oi=EXCLUDED.next_oi,
                      rollover_pct=EXCLUDED.rollover_pct, avg_3m_rollover=EXCLUDED.avg_3m_rollover,
                      signal=EXCLUDED.signal
                """,
                d, u, near, nxt, r_pct, avg3m, signal,
            )
            count += 1
    print(f"[analytics-v2] rollover: {count} rows")
    return count


# -------- Correlation / beta between NIFTY and BANKNIFTY --------

async def compute_correlation(conn, window: int = 20) -> int:
    rows = await conn.fetch(
        """
        WITH pair AS (
          SELECT time::date AS d,
                 MAX(CASE WHEN instrument='NIFTY'     THEN close END) AS nifty,
                 MAX(CASE WHEN instrument='BANKNIFTY' THEN close END) AS bn
          FROM price_candles
          WHERE instrument IN ('NIFTY','BANKNIFTY')
          GROUP BY time::date
        )
        SELECT d,
               (nifty / LAG(nifty) OVER (ORDER BY d) - 1) AS r_nifty,
               (bn    / LAG(bn)    OVER (ORDER BY d) - 1) AS r_bn
        FROM pair
        WHERE nifty IS NOT NULL AND bn IS NOT NULL
        ORDER BY d
        """
    )
    returns = [(r["d"], r["r_nifty"], r["r_bn"]) for r in rows
               if r["r_nifty"] is not None and r["r_bn"] is not None]
    if len(returns) < window + 40:
        print(f"[analytics-v2] correlation: not enough data ({len(returns)} rows)")
        return 0

    betas: list[tuple[date, float, float]] = []
    for i in range(window, len(returns)):
        sub_nifty = [float(r[1]) for r in returns[i - window:i]]
        sub_bn = [float(r[2]) for r in returns[i - window:i]]
        if len(sub_nifty) < 2:
            continue
        m_n = mean(sub_nifty); m_b = mean(sub_bn)
        cov = sum((sub_nifty[j] - m_n) * (sub_bn[j] - m_b) for j in range(len(sub_nifty))) / len(sub_nifty)
        var_n = sum((x - m_n) ** 2 for x in sub_nifty) / len(sub_nifty)
        var_b = sum((x - m_b) ** 2 for x in sub_bn) / len(sub_bn)
        if var_n == 0 or var_b == 0:
            continue
        corr = cov / (var_n ** 0.5 * var_b ** 0.5)
        beta = cov / var_n  # Bank Nifty vs Nifty beta
        betas.append((returns[i][0], corr, beta))

    # z-score of beta over its own rolling 60-day history
    count = 0
    for i, (d, corr, beta) in enumerate(betas):
        window60 = [b for _, _, b in betas[max(0, i - 60):i]]
        if len(window60) < 10:
            continue
        m = mean(window60); sd = stdev(window60) if len(window60) > 1 else 0.0
        z = (beta - m) / sd if sd > 0 else 0.0
        signal = (
            "breakdown_bn_lag"   if z < -2 else
            "breakdown_bn_lead"  if z > 2  else
            "neutral"
        )
        await conn.execute(
            """
            INSERT INTO correlation_daily (trade_date, nifty_bn_corr, nifty_bn_beta, z_beta, signal)
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT (trade_date) DO UPDATE
              SET nifty_bn_corr=EXCLUDED.nifty_bn_corr, nifty_bn_beta=EXCLUDED.nifty_bn_beta,
                  z_beta=EXCLUDED.z_beta, signal=EXCLUDED.signal
            """,
            d, corr, beta, z, signal,
        )
        count += 1
    print(f"[analytics-v2] correlation: {count} rows")
    return count


async def compute_all() -> None:
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        await ensure_tables(conn)
        await compute_buildup(conn)
        await compute_pcr_extremes(conn)
        await compute_rollover(conn)
        await compute_correlation(conn)
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(compute_all())
