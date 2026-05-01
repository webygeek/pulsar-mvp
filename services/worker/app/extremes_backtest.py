"""
Backtest replay for the daily-extremes engine.

Walks 1-min bars over a date range, replays scoring + pattern logic exactly
as `extremes_engine.evaluate_pair` would, but:
  - never touches `daily_extremes_state` (live table)
  - persists fired signals into `extremes_backtest_signals` tagged by run_id
  - resolves each signal immediately against the rest of that day's bars
  - aggregates run metrics into `extremes_backtest_runs`

Queue pattern: API enqueues a row with status='queued', worker poll picks up
queued rows and runs them.
"""

from __future__ import annotations

import asyncio
import json
import os
from datetime import date, datetime, timedelta, timezone
from uuid import UUID

import asyncpg

from .extremes_engine import (
    _dxy_aligned_for_pair, _ensure_daily_levels, _load_chains, _load_time_cluster,
    _load_todays_events, _load_weights, _session_vwap, _synthetic_usd_extreme,
)
from .pattern_detector import aggregate_pattern_weight, detect_all
from .zone_scorer import PIP_SIZE, score_zone

DATABASE_URL = os.environ.get("DATABASE_URL", "").replace("postgresql+asyncpg://", "postgresql://")


async def _bars_for_day(conn, pair: str, day: date) -> list[dict]:
    start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    end = start + timedelta(days=1)
    rows = await conn.fetch(
        """SELECT time, open, high, low, close, volume FROM price_candles
           WHERE instrument = $1 AND time >= $2 AND time < $3 ORDER BY time""",
        pair, start, end,
    )
    return [dict(r) for r in rows]


async def _replay_day(conn, run_id: UUID, pair: str, day: date,
                      arm_thr: float, fire_thr: float) -> int:
    bars = await _bars_for_day(conn, pair, day)
    if len(bars) < 60:
        return 0

    pip = PIP_SIZE[pair]
    levels  = await _ensure_daily_levels(conn, pair, day)
    weights = await _load_weights(conn, pair)
    chains  = await _load_chains(conn, pair)

    actual_high = max(float(b["high"]) for b in bars)
    actual_low  = min(float(b["low"])  for b in bars)

    fired_count = 0
    cohort_high = float(bars[0]["high"])
    cohort_low  = float(bars[0]["low"])
    last_fire_at_per_side: dict[str, datetime] = {}

    bars_5m: list[dict] = []
    last_5m_bucket: datetime | None = None
    cur_5m: dict | None = None

    for idx, b in enumerate(bars):
        ts: datetime = b["time"]
        h = float(b["high"]); l = float(b["low"])
        cohort_high = max(cohort_high, h)
        cohort_low  = min(cohort_low, l)

        bucket_ts = ts.replace(minute=(ts.minute // 5) * 5, second=0, microsecond=0)
        if cur_5m is None or bucket_ts != last_5m_bucket:
            if cur_5m:
                bars_5m.append(cur_5m)
            cur_5m = {"time": bucket_ts, "open": float(b["open"]),
                      "high": h, "low": l, "close": float(b["close"]),
                      "volume": float(b["volume"] or 0)}
            last_5m_bucket = bucket_ts
        else:
            cur_5m["high"]   = max(cur_5m["high"], h)
            cur_5m["low"]    = min(cur_5m["low"], l)
            cur_5m["close"]  = float(b["close"])
            cur_5m["volume"] += float(b["volume"] or 0)

        if idx < 30:
            continue

        tcluster = await _load_time_cluster(conn, pair, ts)
        events   = await _load_todays_events(conn, pair, ts)
        vwap, vwap_sd = await _session_vwap(conn, pair, ts)
        usd_extreme = await _synthetic_usd_extreme(conn, ts)

        last_price = float(b["close"])
        daily_bar = {"open": float(bars[0]["open"]), "high": cohort_high,
                     "low": cohort_low, "close": last_price}
        daily_atr_pips = float(levels.get("adr14_pips") or 0)

        scored = {}
        for side in ("high", "low"):
            scored[side] = score_zone(
                pair=pair, asof=ts, side=side, weights=weights,
                current_high=cohort_high, current_low=cohort_low,
                last_price=last_price, adr_pips=daily_atr_pips,
                levels=levels, time_cluster_row=tcluster,
                todays_events=events, chains=chains,
                daily_bar=daily_bar, daily_atr_pips=daily_atr_pips,
                session_vwap=vwap, session_vwap_std=vwap_sd,
                dxy_at_extreme=_dxy_aligned_for_pair(pair, side, usd_extreme),
            )
        chosen = max(scored.values(), key=lambda s: s["zone_prob"])
        if chosen["zone_prob"] < arm_thr:
            continue

        side = chosen["side"]
        last_fire = last_fire_at_per_side.get(side)
        if last_fire and (ts - last_fire) < timedelta(minutes=60):
            continue

        prior_extreme = float(levels.get("prev_day_high") or 0) if side == "high" \
                        else float(levels.get("prev_day_low") or 0) or None
        bars_1m_dicts = [{"open": float(x["open"]), "high": float(x["high"]),
                          "low": float(x["low"]), "close": float(x["close"]),
                          "volume": float(x["volume"] or 0)} for x in bars[max(0, idx - 30): idx + 1]]
        bars_5m_dicts = bars_5m[-40:] + ([cur_5m] if cur_5m else [])
        candidate_price = chosen["candidate_price"]

        patterns = detect_all(bars_1m_dicts, bars_5m_dicts,
                              candidate_price=float(candidate_price),
                              side=side, pip_size=pip,
                              prior_day_extreme=prior_extreme)
        pw = aggregate_pattern_weight(patterns)
        confidence = chosen["zone_prob"] * pw
        if pw == 0 or confidence < fire_thr:
            continue

        actual_ext = actual_high if side == "high" else actual_low
        pips_dist = abs(float(candidate_price) - actual_ext) / pip
        await conn.execute(
            """INSERT INTO extremes_backtest_signals
               (run_id, pair, trading_day, fired_at, side, level_price,
                zone_prob, pattern_weight, confidence,
                zone_factors, patterns_fired, bias_dir,
                actual_extreme, pips_distance)
               VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14)""",
            run_id, pair, day, ts, side, float(candidate_price),
            chosen["zone_prob"], pw, confidence,
            json.dumps(chosen["contributions"]),
            json.dumps(patterns), chosen["bias"]["dir"],
            actual_ext, pips_dist,
        )
        last_fire_at_per_side[side] = ts
        fired_count += 1

    return fired_count


async def _execute_run(conn, run_id: UUID, pair: str, start: date, end: date,
                       arm: float, fire: float) -> dict:
    try:
        await conn.execute(
            "UPDATE extremes_backtest_runs SET status='running', started_at=NOW() WHERE run_id=$1",
            run_id,
        )
        day = start
        while day <= end:
            if day.weekday() < 5:
                await _replay_day(conn, run_id, pair, day, arm, fire)
            day += timedelta(days=1)

        stats = await conn.fetchrow(
            """SELECT count(*) AS n,
                      count(*) FILTER (WHERE pips_distance <= 20) AS n_hit,
                      avg(pips_distance) AS avg_d,
                      percentile_cont(0.5) WITHIN GROUP (ORDER BY pips_distance) AS med_d
               FROM extremes_backtest_signals WHERE run_id = $1""",
            run_id,
        )
        n = int(stats["n"] or 0)
        n_hit = int(stats["n_hit"] or 0)
        hit_rate = (n_hit / n) if n else 0.0
        await conn.execute(
            """UPDATE extremes_backtest_runs SET
                 n_signals = $2, n_resolved = $2, n_hit_within_20p = $3,
                 avg_pips_distance = $4, median_pips_dist = $5, hit_rate = $6,
                 status = 'done', finished_at = NOW()
               WHERE run_id = $1""",
            run_id, n, n_hit,
            float(stats["avg_d"]) if stats["avg_d"] is not None else None,
            float(stats["med_d"]) if stats["med_d"] is not None else None,
            hit_rate,
        )
        return {"run_id": str(run_id), "n_signals": n, "n_hit_within_20p": n_hit,
                "hit_rate": round(hit_rate, 4)}
    except Exception as e:
        await conn.execute(
            "UPDATE extremes_backtest_runs SET status='error', error_msg=$2, finished_at=NOW() WHERE run_id=$1",
            run_id, str(e)[:500],
        )
        raise


async def poll_queue() -> None:
    """Worker scheduler hook — pick up queued runs and execute one at a time."""
    if not DATABASE_URL:
        return
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        # claim oldest queued run atomically
        row = await conn.fetchrow(
            """UPDATE extremes_backtest_runs SET status='claiming'
               WHERE run_id = (
                 SELECT run_id FROM extremes_backtest_runs
                 WHERE status='queued' ORDER BY started_at LIMIT 1
                 FOR UPDATE SKIP LOCKED)
               RETURNING run_id, pair, start_date, end_date, arm_threshold, fire_threshold"""
        )
        if not row:
            return
        print(f"[extremes_bt] running {row['run_id']} {row['pair']} "
              f"{row['start_date']}..{row['end_date']}")
        await _execute_run(
            conn, row["run_id"], row["pair"],
            row["start_date"], row["end_date"],
            float(row["arm_threshold"]), float(row["fire_threshold"]),
        )
        print(f"[extremes_bt] done {row['run_id']}")
    except Exception as e:
        print(f"[extremes_bt] poll failed: {e}")
    finally:
        await conn.close()


if __name__ == "__main__":
    import sys
    from uuid import uuid4
    p = sys.argv[1]
    s = date.fromisoformat(sys.argv[2])
    e = date.fromisoformat(sys.argv[3])

    async def _go():
        conn = await asyncpg.connect(DATABASE_URL)
        try:
            run_id = uuid4()
            weights = await _load_weights(conn, p)
            await conn.execute(
                """INSERT INTO extremes_backtest_runs
                   (run_id, pair, start_date, end_date, arm_threshold, fire_threshold,
                    weights_snapshot, status)
                   VALUES ($1,$2,$3,$4,$5,$6,$7,'queued')""",
                run_id, p, s, e, 0.55, 0.45, json.dumps(weights),
            )
            res = await _execute_run(conn, run_id, p, s, e, 0.55, 0.45)
            print(res)
        finally:
            await conn.close()
    asyncio.run(_go())
