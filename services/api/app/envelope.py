"""
Historical Reaction Envelope — for a cohort of events (event_type × instrument
× regime), compute the per-minute distribution (median + p16/p84 + p5/p95) of
price offset from the impact-open price, in pips. Range: T-60 to T+240.

Used as ghost-bands overlay on the live chart — "is today's reaction inside
the normal envelope, or anomalous?".

Expensive to compute from scratch (candle scan × N events), so cache in Redis
keyed by (event_type, instrument, regime). Invalidated by new reactions landing.
"""

import asyncio
import json
import os
from datetime import timedelta
from statistics import fmean, pstdev

import asyncpg
import redis.asyncio as aioredis

DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")

PIP_SIZE = {"EURUSD": 0.0001, "GBPUSD": 0.0001, "USDJPY": 0.01}

LEAD_UP_MIN = 60
RESOLUTION_HR = 4
TOTAL_MIN = LEAD_UP_MIN + RESOLUTION_HR * 60    # 60 + 240 = 300 min

TTL_SEC = 60 * 60 * 6    # cache 6h


def cache_key(event_type: str, instrument: str, regime: str | None) -> str:
    return f"pulsar:envelope:{event_type}:{instrument}:{regime or 'all'}"


def _pips(delta: float, instrument: str) -> float:
    return delta / PIP_SIZE[instrument]


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    k = (len(sorted_vals) - 1) * p
    f = int(k)
    c = min(f + 1, len(sorted_vals) - 1)
    return sorted_vals[f] + (sorted_vals[c] - sorted_vals[f]) * (k - f)


async def compute_envelope(event_type: str, instrument: str, regime: str | None = None) -> list[dict]:
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        # fetch cohort
        sql = """
            SELECT e.release_time_utc, r.impact_open
            FROM event_reactions r
            JOIN economic_events e ON e.event_id = r.event_id
            WHERE e.event_type = $1 AND r.instrument = $2
              AND r.impact_open IS NOT NULL
        """
        params: list = [event_type, instrument]
        if regime:
            sql += f" AND e.fed_regime = ${len(params)+1}"
            params.append(regime)
        events = await conn.fetch(sql, *params)
        if not events:
            return []

        # collect candle paths per event, normalized to pips from impact_open
        paths: list[list[float | None]] = []
        for e in events:
            T = e["release_time_utc"]
            imp_open = float(e["impact_open"])
            start = T - timedelta(minutes=LEAD_UP_MIN)
            end   = T + timedelta(hours=RESOLUTION_HR)
            candles = await conn.fetch(
                """
                SELECT time, close FROM price_candles
                WHERE instrument = $1 AND time >= $2 AND time <= $3
                ORDER BY time
                """,
                instrument, start, end,
            )
            if len(candles) < 30:
                continue
            # bucket into minute-offset from T, -60..+240
            bucketed: list[float | None] = [None] * TOTAL_MIN
            for c in candles:
                offset = int((c["time"] - T).total_seconds() / 60) + LEAD_UP_MIN
                if 0 <= offset < TOTAL_MIN:
                    bucketed[offset] = _pips(float(c["close"]) - imp_open, instrument)
            paths.append(bucketed)

        if not paths:
            return []

        out = []
        for m in range(TOTAL_MIN):
            vals = [p[m] for p in paths if p[m] is not None]
            if len(vals) < 5:
                continue
            vals.sort()
            out.append({
                "minute_offset": m - LEAD_UP_MIN,
                "n": len(vals),
                "median": round(_percentile(vals, 0.50), 2),
                "p16":    round(_percentile(vals, 0.16), 2),
                "p84":    round(_percentile(vals, 0.84), 2),
                "p5":     round(_percentile(vals, 0.05), 2),
                "p95":    round(_percentile(vals, 0.95), 2),
                "mean":   round(fmean(vals), 2),
                "std":    round(pstdev(vals) if len(vals) > 1 else 0.0, 2),
            })
        return out
    finally:
        await conn.close()


async def get_cached_envelope(event_type: str, instrument: str, regime: str | None) -> list[dict]:
    redis = aioredis.from_url(REDIS_URL, decode_responses=True)
    try:
        key = cache_key(event_type, instrument, regime)
        cached = await redis.get(key)
        if cached:
            return json.loads(cached)
        env = await compute_envelope(event_type, instrument, regime)
        await redis.setex(key, TTL_SEC, json.dumps(env))
        return env
    finally:
        await redis.aclose()


async def precompute_all():
    """Pre-warm the cache for every (event_type, instrument, regime) cohort."""
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        combos = await conn.fetch(
            """
            SELECT DISTINCT e.event_type, r.instrument,
                            COALESCE(e.fed_regime, 'untagged') AS regime
            FROM event_reactions r
            JOIN economic_events e ON e.event_id = r.event_id
            WHERE e.event_type <> 'FED_FUNDS'
            """
        )
    finally:
        await conn.close()

    redis = aioredis.from_url(REDIS_URL, decode_responses=True)
    try:
        for c in combos:
            for regime in (None, c["regime"] if c["regime"] != "untagged" else None):
                env = await compute_envelope(c["event_type"], c["instrument"], regime)
                if env:
                    key = cache_key(c["event_type"], c["instrument"], regime)
                    await redis.setex(key, TTL_SEC, json.dumps(env))
                    print(f"[envelope] cached {key} ({len(env)} minutes)")
    finally:
        await redis.aclose()


if __name__ == "__main__":
    asyncio.run(precompute_all())
