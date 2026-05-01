"""
Daily-extremes orchestrator.

Per minute, per pair:
  1. Load latest 1-min bars + 5-min resample for the trading day.
  2. Compute / refresh daily levels (prior-day H/L, pivots, ADR, Asia range).
  3. Score zone prior for both 'high' and 'low' candidates.
  4. If best zone_prob >= ARM_THRESHOLD, run pattern_detector on chosen side.
  5. If patterns confluence-weight * zone_prob >= FIRE_THRESHOLD, persist a fired signal.
  6. Upsert daily_extremes_state.

End-of-day:
  - resolve_signals(): mark each fired signal with realised H/L distance.
  - refresh_time_cluster(): rebuild 15-min H/L clusters from history.
"""

from __future__ import annotations

import asyncio
import json
import os
from datetime import date, datetime, timedelta, timezone

import asyncpg

from .bar_resampler import (
    asia_session_window,
    fetch_resampled,
    trading_day_window,
)
from .pattern_detector import aggregate_pattern_weight, detect_all
from .zone_scorer import PAIR_CCY, PIP_SIZE, COUNTRY_CCY, score_zone

DATABASE_URL = os.environ.get("DATABASE_URL", "").replace("postgresql+asyncpg://", "postgresql://")

PAIRS = ["EURUSD", "GBPUSD", "USDJPY"]

ARM_THRESHOLD  = float(os.environ.get("EXTREMES_ARM_THRESHOLD",  "0.55"))
FIRE_THRESHOLD = float(os.environ.get("EXTREMES_FIRE_THRESHOLD", "0.45"))


# ---------- helpers ----------

async def _load_weights(conn: asyncpg.Connection, pair: str) -> dict[str, float]:
    rows = await conn.fetch(
        "SELECT factor_name, weight FROM extremes_factor_weights WHERE pair = $1",
        pair,
    )
    return {r["factor_name"]: float(r["weight"]) for r in rows}


async def _load_today_levels(conn: asyncpg.Connection, pair: str, day: date) -> dict:
    row = await conn.fetchrow(
        "SELECT * FROM extremes_daily_levels WHERE pair = $1 AND trading_day = $2",
        pair, day,
    )
    return dict(row) if row else {}


async def _ensure_daily_levels(conn: asyncpg.Connection, pair: str, day: date) -> dict:
    existing = await _load_today_levels(conn, pair, day)
    if existing and existing.get("adr14_pips"):
        return existing

    today_start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    prev_day_end = today_start
    prev_day_start = today_start - timedelta(days=1)

    prev = await conn.fetchrow(
        """
        SELECT max(high) AS h, min(low) AS l,
               (SELECT close FROM price_candles WHERE instrument = $1 AND time < $2
                ORDER BY time DESC LIMIT 1) AS c
        FROM price_candles
        WHERE instrument = $1 AND time >= $3 AND time < $2
        """,
        pair, prev_day_end, prev_day_start,
    )
    pdh, pdl, pdc = (prev["h"], prev["l"], prev["c"]) if prev else (None, None, None)

    week_start = today_start - timedelta(days=7)
    pw = await conn.fetchrow(
        "SELECT max(high) AS h, min(low) AS l FROM price_candles WHERE instrument = $1 AND time >= $2 AND time < $3",
        pair, week_start, today_start,
    )
    pwh, pwl = (pw["h"], pw["l"]) if pw else (None, None)

    asia_start, asia_end = asia_session_window(today_start)
    az = await conn.fetchrow(
        "SELECT max(high) AS h, min(low) AS l FROM price_candles WHERE instrument = $1 AND time >= $2 AND time < $3",
        pair, asia_start, min(asia_end, datetime.now(timezone.utc)),
    )
    ah, al = (az["h"], az["l"]) if az else (None, None)

    pp = r1 = r2 = r3 = s1 = s2 = s3 = None
    if pdh and pdl and pdc:
        pdh_f, pdl_f, pdc_f = float(pdh), float(pdl), float(pdc)
        pp = (pdh_f + pdl_f + pdc_f) / 3.0
        r1 = 2 * pp - pdl_f
        s1 = 2 * pp - pdh_f
        r2 = pp + (pdh_f - pdl_f)
        s2 = pp - (pdh_f - pdl_f)
        r3 = pdh_f + 2 * (pp - pdl_f)
        s3 = pdl_f - 2 * (pdh_f - pp)

    pip = PIP_SIZE[pair]
    adr = await conn.fetch(
        """
        SELECT date_trunc('day', time) AS d, max(high) - min(low) AS rng
        FROM price_candles
        WHERE instrument = $1 AND time >= $2 AND time < $3
        GROUP BY d ORDER BY d DESC LIMIT 14
        """,
        pair, today_start - timedelta(days=21), today_start,
    )
    adr_pips = None
    if adr:
        rngs = [float(r["rng"]) / pip for r in adr if r["rng"] is not None]
        if rngs:
            adr_pips = sum(rngs) / len(rngs)

    await conn.execute(
        """
        INSERT INTO extremes_daily_levels (pair, trading_day, prev_day_high, prev_day_low, prev_day_close,
            prev_week_high, prev_week_low, asia_high, asia_low,
            pivot_pp, pivot_r1, pivot_r2, pivot_r3, pivot_s1, pivot_s2, pivot_s3, adr14_pips)
        VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17)
        ON CONFLICT (pair, trading_day) DO UPDATE SET
          prev_day_high=EXCLUDED.prev_day_high, prev_day_low=EXCLUDED.prev_day_low,
          prev_day_close=EXCLUDED.prev_day_close,
          prev_week_high=EXCLUDED.prev_week_high, prev_week_low=EXCLUDED.prev_week_low,
          asia_high=EXCLUDED.asia_high, asia_low=EXCLUDED.asia_low,
          pivot_pp=EXCLUDED.pivot_pp, pivot_r1=EXCLUDED.pivot_r1, pivot_r2=EXCLUDED.pivot_r2,
          pivot_r3=EXCLUDED.pivot_r3, pivot_s1=EXCLUDED.pivot_s1, pivot_s2=EXCLUDED.pivot_s2,
          pivot_s3=EXCLUDED.pivot_s3, adr14_pips=EXCLUDED.adr14_pips, computed_at=NOW()
        """,
        pair, day, pdh, pdl, pdc, pwh, pwl, ah, al,
        pp, r1, r2, r3, s1, s2, s3, adr_pips,
    )
    return await _load_today_levels(conn, pair, day)


async def _load_time_cluster(conn: asyncpg.Connection, pair: str, asof: datetime) -> dict | None:
    weekday = asof.weekday()
    bucket  = (asof.hour * 60 + asof.minute) // 15
    row = await conn.fetchrow(
        """SELECT p_high, p_low FROM extremes_time_cluster
           WHERE pair = $1 AND weekday = $2 AND minute_bucket = $3""",
        pair, weekday, bucket,
    )
    return dict(row) if row else None


async def _load_todays_events(conn: asyncpg.Connection, pair: str, asof: datetime) -> list[dict]:
    base, quote = PAIR_CCY[pair]
    countries = [c for c, ccy in COUNTRY_CCY.items() if ccy in (base, quote)]
    day_start, day_end = trading_day_window(asof)
    rows = await conn.fetch(
        """
        SELECT event_id, event_type, country, release_time_utc,
               surprise_z_consensus, surprise_norm
        FROM economic_events
        WHERE country = ANY($1::text[])
          AND release_time_utc >= $2 AND release_time_utc < $3
        ORDER BY release_time_utc
        """,
        countries, day_start, day_end,
    )
    return [dict(r) for r in rows]


async def _load_chains(conn: asyncpg.Connection, pair: str) -> list[dict]:
    rows = await conn.fetch(
        """SELECT event_type, downstream_instrument, expected_direction,
                  magnitude_avg, confidence
           FROM cross_asset_chains
           WHERE downstream_instrument = $1""",
        pair,
    )
    return [dict(r) for r in rows]


async def _synthetic_usd_extreme(conn: asyncpg.Connection, asof: datetime) -> int | None:
    """Synthetic USD-strength index from available majors (EUR/GBP/JPY only — true
    DXY also includes CAD/SEK/CHF). Returns +1 if USD index is at 5-day high,
    -1 if at 5-day low, 0 if mid-range, None if data missing.

    Index = geomean(1/EURUSD ^ 0.576, USDJPY/100 ^ 0.136, 1/GBPUSD ^ 0.119)
    Weights from official DXY basket; the missing ~22% is dropped.
    """
    look_back = asof - timedelta(days=5)
    rows = await conn.fetch(
        """
        SELECT time_bucket('5 minutes', time) AS b, instrument,
               last(close, time) AS px
        FROM price_candles
        WHERE instrument IN ('EURUSD','GBPUSD','USDJPY')
          AND time >= $1 AND time <= $2
        GROUP BY b, instrument ORDER BY b
        """,
        look_back, asof,
    )
    if not rows:
        return None
    by_bucket: dict[datetime, dict[str, float]] = {}
    for r in rows:
        by_bucket.setdefault(r["b"], {})[r["instrument"]] = float(r["px"])
    series: list[float] = []
    for b in sorted(by_bucket):
        d = by_bucket[b]
        if not all(k in d for k in ("EURUSD", "GBPUSD", "USDJPY")):
            continue
        idx = ((1.0 / d["EURUSD"]) ** 0.576) * ((d["USDJPY"] / 100.0) ** 0.136) * ((1.0 / d["GBPUSD"]) ** 0.119)
        series.append(idx)
    if len(series) < 20:
        return None
    cur = series[-1]
    hi5 = max(series)
    lo5 = min(series)
    rng = hi5 - lo5
    if rng <= 0:
        return 0
    pct = (cur - lo5) / rng
    if pct >= 0.92:
        return 1
    if pct <= 0.08:
        return -1
    return 0


def _dxy_aligned_for_pair(pair: str, side: str, usd_extreme: int | None) -> bool | None:
    """Translate USD extreme into per-pair alignment with the candidate side."""
    if usd_extreme is None or usd_extreme == 0:
        return None
    # USD strong (+1) drives EURUSD/GBPUSD lower, USDJPY higher.
    if pair == "USDJPY":
        return (usd_extreme == 1 and side == "high") or (usd_extreme == -1 and side == "low")
    return (usd_extreme == 1 and side == "low") or (usd_extreme == -1 and side == "high")


async def _session_vwap(conn: asyncpg.Connection, pair: str, asof: datetime) -> tuple[float | None, float | None]:
    """Anchored VWAP from session open (00:00 UTC) to asof, plus rolling stdev."""
    day_start, _ = trading_day_window(asof)
    row = await conn.fetchrow(
        """
        SELECT
          sum((high+low+close)/3 * volume) / NULLIF(sum(volume), 0) AS vwap,
          stddev_samp((high+low+close)/3) AS sd
        FROM price_candles
        WHERE instrument = $1 AND time >= $2 AND time <= $3
        """,
        pair, day_start, asof,
    )
    if not row or row["vwap"] is None:
        return None, None
    return float(row["vwap"]), float(row["sd"]) if row["sd"] is not None else None


# ---------- per-pair tick ----------

async def evaluate_pair(conn: asyncpg.Connection, pair: str, asof: datetime) -> dict:
    pip = PIP_SIZE[pair]
    day_start, day_end = trading_day_window(asof)
    levels  = await _ensure_daily_levels(conn, pair, day_start.date())
    weights = await _load_weights(conn, pair)
    tcluster = await _load_time_cluster(conn, pair, asof)
    events   = await _load_todays_events(conn, pair, asof)
    chains   = await _load_chains(conn, pair)
    vwap, vwap_sd = await _session_vwap(conn, pair, asof)
    usd_extreme = await _synthetic_usd_extreme(conn, asof)

    bars_1m = await fetch_resampled(conn, pair, "1m", day_start, asof + timedelta(minutes=1))
    bars_5m = await fetch_resampled(conn, pair, "5m", day_start, asof + timedelta(minutes=1))
    if not bars_1m:
        return {"pair": pair, "status": "OFF", "reason": "no_bars"}

    cur_high = max(b["high"] for b in bars_1m)
    cur_low  = min(b["low"]  for b in bars_1m)
    cur_high_at = next(b["bucket"] for b in bars_1m if b["high"] == cur_high)
    cur_low_at  = next(b["bucket"] for b in bars_1m if b["low"]  == cur_low)
    last_price  = float(bars_1m[-1]["close"])

    # daily bar so far + daily ATR(14) in PRICE units
    daily_bar = {"open": float(bars_1m[0]["open"]), "high": float(cur_high),
                 "low":  float(cur_low),            "close": last_price}
    daily_atr_pips = float(levels.get("adr14_pips") or 0)

    scored = {}
    for side in ("high", "low"):
        scored[side] = score_zone(
            pair=pair, asof=asof, side=side, weights=weights,
            current_high=float(cur_high), current_low=float(cur_low),
            last_price=last_price,
            adr_pips=daily_atr_pips,
            levels=levels,
            time_cluster_row=tcluster,
            todays_events=events,
            chains=chains,
            daily_bar=daily_bar,
            daily_atr_pips=daily_atr_pips,
            session_vwap=vwap,
            session_vwap_std=vwap_sd,
            dxy_at_extreme=_dxy_aligned_for_pair(pair, side, usd_extreme),
        )

    chosen = max(scored.values(), key=lambda s: s["zone_prob"])
    side = chosen["side"]
    zone_prob = chosen["zone_prob"]
    bias = chosen["bias"]

    armed_patterns: list[dict] = []
    confidence = 0.0
    status = "OFF"

    if zone_prob >= ARM_THRESHOLD:
        status = "ARMED"
        prior_extreme = float(levels.get("prev_day_high") or 0) if side == "high" \
                        else float(levels.get("prev_day_low") or 0) or None
        bars_1m_dicts = [{"open": float(b["open"]), "high": float(b["high"]),
                          "low": float(b["low"]), "close": float(b["close"]),
                          "volume": float(b["volume"] or 0)} for b in bars_1m[-30:]]
        bars_5m_dicts = [{"open": float(b["open"]), "high": float(b["high"]),
                          "low": float(b["low"]), "close": float(b["close"]),
                          "volume": float(b["volume"] or 0)} for b in bars_5m[-40:]]
        candidate_price = chosen["candidate_price"]
        armed_patterns = detect_all(bars_1m_dicts, bars_5m_dicts,
                                    candidate_price=float(candidate_price),
                                    side=side, pip_size=pip,
                                    prior_day_extreme=prior_extreme)
        pattern_w = aggregate_pattern_weight(armed_patterns)
        confidence = round(zone_prob * pattern_w, 4)
        if pattern_w > 0 and confidence >= FIRE_THRESHOLD:
            status = "FIRED"
            await _persist_fired_signal(
                conn, pair, day_start.date(), asof, side,
                float(candidate_price), zone_prob, pattern_w, confidence,
                chosen["contributions"], armed_patterns, bias,
            )

    range_used_pct = 0.0
    if daily_atr_pips > 0:
        range_used_pct = min(1.0, ((float(cur_high) - float(cur_low)) / pip) / daily_atr_pips)

    await conn.execute(
        """
        INSERT INTO daily_extremes_state
          (pair, asof, trading_day, status, side, zone_prob, zone_factors,
           bias_dir, bias_strength, bias_drivers, armed_patterns, confidence,
           current_high, current_high_at, current_low, current_low_at,
           adr_pips, range_used_pct, updated_at)
        VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16,$17,$18,NOW())
        ON CONFLICT (pair) DO UPDATE SET
          asof=EXCLUDED.asof, trading_day=EXCLUDED.trading_day, status=EXCLUDED.status,
          side=EXCLUDED.side, zone_prob=EXCLUDED.zone_prob, zone_factors=EXCLUDED.zone_factors,
          bias_dir=EXCLUDED.bias_dir, bias_strength=EXCLUDED.bias_strength,
          bias_drivers=EXCLUDED.bias_drivers, armed_patterns=EXCLUDED.armed_patterns,
          confidence=EXCLUDED.confidence,
          current_high=EXCLUDED.current_high, current_high_at=EXCLUDED.current_high_at,
          current_low=EXCLUDED.current_low,  current_low_at=EXCLUDED.current_low_at,
          adr_pips=EXCLUDED.adr_pips, range_used_pct=EXCLUDED.range_used_pct,
          updated_at=NOW()
        """,
        pair, asof, day_start.date(), status, side, zone_prob,
        json.dumps(chosen["contributions"]),
        bias["dir"], bias["strength"], json.dumps(bias["drivers"]),
        json.dumps(armed_patterns), confidence,
        float(cur_high), cur_high_at, float(cur_low), cur_low_at,
        daily_atr_pips, range_used_pct,
    )
    return {"pair": pair, "status": status, "zone_prob": zone_prob, "side": side,
            "confidence": confidence}


async def _persist_fired_signal(
    conn, pair, day, fired_at, side, level_price, zone_prob, pattern_w, confidence,
    contributions, patterns, bias,
):
    # de-dupe: don't fire twice within same hour for same side at same level
    dup = await conn.fetchrow(
        """SELECT 1 FROM daily_extremes_signals
           WHERE pair = $1 AND trading_day = $2 AND side = $3
             AND fired_at > $4 - INTERVAL '60 minutes'
             AND abs(level_price - $5) < 0.0005""",
        pair, day, side, fired_at, level_price,
    )
    if dup:
        return
    await conn.execute(
        """
        INSERT INTO daily_extremes_signals
          (pair, trading_day, fired_at, side, level_price, zone_prob, pattern_weight,
           confidence, zone_factors, patterns_fired, bias_dir, bias_drivers)
        VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)
        """,
        pair, day, fired_at, side, level_price, zone_prob, pattern_w, confidence,
        json.dumps(contributions), json.dumps(patterns),
        bias["dir"], json.dumps(bias["drivers"]),
    )


# ---------- top-level entrypoints ----------

async def tick() -> None:
    """Per-minute live tick. Uses now() as asof when fresh data exists; otherwise
    falls back to the latest available bar so the engine remains useful when
    price ingest is paused (e.g. demo/backfill mode)."""
    if not DATABASE_URL:
        return
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        for pair in PAIRS:
            asof = now
            latest = await conn.fetchval(
                "SELECT max(time) FROM price_candles WHERE instrument = $1", pair,
            )
            if latest is not None and (now - latest) > timedelta(minutes=10):
                asof = latest
            try:
                await evaluate_pair(conn, pair, asof)
            except Exception as e:
                print(f"[extremes] {pair} eval failed: {e}")
    finally:
        await conn.close()


async def resolve_signals() -> None:
    """End-of-day: fill actual_extreme + pips_distance for unresolved signals."""
    if not DATABASE_URL:
        return
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        rows = await conn.fetch(
            """SELECT signal_id, pair, trading_day, side, level_price
               FROM daily_extremes_signals
               WHERE resolved = FALSE AND trading_day < CURRENT_DATE"""
        )
        for r in rows:
            day_start = datetime(r["trading_day"].year, r["trading_day"].month,
                                 r["trading_day"].day, tzinfo=timezone.utc)
            day_end = day_start + timedelta(days=1)
            ext = await conn.fetchrow(
                f"""SELECT { 'max(high)' if r['side']=='high' else 'min(low)' } AS px,
                           { 'max(time)' if r['side']=='high' else 'min(time)' } AS at
                    FROM price_candles
                    WHERE instrument = $1 AND time >= $2 AND time < $3""",
                r["pair"], day_start, day_end,
            )
            if not ext or ext["px"] is None:
                continue
            pip = PIP_SIZE[r["pair"]]
            dist = abs(float(ext["px"]) - float(r["level_price"])) / pip
            await conn.execute(
                """UPDATE daily_extremes_signals
                   SET actual_extreme = $1, actual_extreme_at = $2,
                       pips_distance  = $3, resolved = TRUE, resolved_at = NOW()
                   WHERE signal_id = $4""",
                float(ext["px"]), ext["at"], dist, r["signal_id"],
            )
    finally:
        await conn.close()


async def refresh_time_cluster() -> None:
    """Recompute 15-min H/L cluster priors from the last 5 years of daily extremes."""
    if not DATABASE_URL:
        return
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        for pair in PAIRS:
            await conn.execute("DELETE FROM extremes_time_cluster WHERE pair = $1", pair)
            await conn.execute(
                """
                WITH days AS (
                  SELECT date_trunc('day', time) AS d,
                         max(high) AS h, min(low) AS l
                  FROM price_candles
                  WHERE instrument = $1
                    AND time >= NOW() - INTERVAL '5 years'
                  GROUP BY d
                ),
                hi AS (
                  SELECT extract(dow FROM pc.time)::int AS wd,
                         (extract(hour FROM pc.time)*60 + extract(minute FROM pc.time))::int / 15 AS bk,
                         pc.time::date AS d
                  FROM price_candles pc
                  JOIN days dd ON dd.d = date_trunc('day', pc.time) AND dd.h = pc.high
                  WHERE pc.instrument = $1
                ),
                lo AS (
                  SELECT extract(dow FROM pc.time)::int AS wd,
                         (extract(hour FROM pc.time)*60 + extract(minute FROM pc.time))::int / 15 AS bk,
                         pc.time::date AS d
                  FROM price_candles pc
                  JOIN days dd ON dd.d = date_trunc('day', pc.time) AND dd.l = pc.low
                  WHERE pc.instrument = $1
                ),
                tot AS (SELECT count(*) AS n FROM days),
                h_agg AS (SELECT wd, bk, count(DISTINCT d)::float AS c FROM hi GROUP BY wd, bk),
                l_agg AS (SELECT wd, bk, count(DISTINCT d)::float AS c FROM lo GROUP BY wd, bk)
                INSERT INTO extremes_time_cluster (pair, weekday, minute_bucket, p_high, p_low, sample_days)
                SELECT $1,
                       COALESCE(h.wd, l.wd),
                       COALESCE(h.bk, l.bk),
                       COALESCE(h.c, 0) / NULLIF((SELECT n FROM tot), 0),
                       COALESCE(l.c, 0) / NULLIF((SELECT n FROM tot), 0),
                       (SELECT n FROM tot)
                FROM h_agg h FULL OUTER JOIN l_agg l ON h.wd = l.wd AND h.bk = l.bk
                WHERE COALESCE(h.wd, l.wd) BETWEEN 1 AND 5
                """,
                pair,
            )
        print("[extremes] time-cluster refreshed for", PAIRS)
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(tick())
