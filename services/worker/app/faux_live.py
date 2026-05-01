"""
Faux-live ticker for paper testing.

Simulates what the Kite Connect websocket would publish to Redis. Reads the
most recent EOD snapshot from Postgres and republishes every 30s so the
/india/live/* endpoints can be exercised end-to-end without paying the
₹2000/month Kite subscription yet.

Redis key contract (matches the real Kite publisher):
  pulsar:live:spot:{underlying}              → {"last": float, "ts": ms}
  pulsar:live:chain:{underlying}:{expiry}    → hash of field={strike}:{CE|PE} → JSON
  pulsar:live:analytics:{underlying}:{expiry} → {"max_pain":..., "pcr_oi":..., "ts":...}

Replace with `kite_live.run()` once credentials are in; the endpoints and
frontend stay unchanged.
"""

import asyncio
import json
import os
import random
from datetime import date, datetime
from zoneinfo import ZoneInfo

import asyncpg
import redis.asyncio as aioredis

DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")

IST = ZoneInfo("Asia/Kolkata")
UNDERLYINGS = ("NIFTY", "BANKNIFTY")
TICK_INTERVAL_SEC = int(os.environ.get("FAUX_LIVE_INTERVAL", "30"))
# Jitter simulates intraday noise on top of EOD anchor — small % drift
JITTER_PCT = 0.0015  # ~15bps per tick


async def latest_spot(conn, underlying: str) -> float | None:
    row = await conn.fetchrow(
        """
        SELECT close FROM price_candles
        WHERE instrument = $1
        ORDER BY time DESC LIMIT 1
        """,
        underlying,
    )
    return float(row["close"]) if row else None


async def latest_chain(conn, underlying: str) -> tuple[date | None, list[dict]]:
    """Returns (expiry date, chain rows) for the nearest non-expired expiry."""
    today = datetime.now(IST).date()
    exp = await conn.fetchval(
        """
        SELECT MIN(expiry) FROM options_chain_daily
        WHERE underlying = $1 AND expiry >= $2
        """,
        underlying, today,
    )
    if exp is None:
        exp = await conn.fetchval(
            "SELECT MAX(expiry) FROM options_chain_daily WHERE underlying = $1",
            underlying,
        )
    if exp is None:
        return None, []
    rows = await conn.fetch(
        """
        SELECT strike, option_type, close, open_interest, change_in_oi, iv, volume
        FROM options_chain_daily
        WHERE underlying = $1 AND expiry = $2
          AND trade_date = (
            SELECT MAX(trade_date) FROM options_chain_daily
            WHERE underlying = $1 AND expiry = $2
          )
        ORDER BY strike, option_type
        """,
        underlying, exp,
    )
    return exp, [dict(r) for r in rows]


async def latest_analytics(conn, underlying: str, expiry: date) -> dict | None:
    row = await conn.fetchrow(
        """
        SELECT max_pain_strike, pcr_oi, pcr_volume, atm_strike,
               atm_straddle_price, atm_iv, iv_skew_25d, spot_close, days_to_expiry
        FROM options_analytics_daily
        WHERE underlying = $1 AND expiry = $2
        ORDER BY trade_date DESC LIMIT 1
        """,
        underlying, expiry,
    )
    if not row:
        return None
    return {k: (float(v) if isinstance(v, (int, float)) else v) for k, v in dict(row).items()}


def jitter(value: float) -> float:
    return value * (1.0 + random.uniform(-JITTER_PCT, JITTER_PCT))


async def publish_tick(r: aioredis.Redis, conn) -> None:
    now_ms = int(datetime.now(tz=IST).timestamp() * 1000)
    for u in UNDERLYINGS:
        spot = await latest_spot(conn, u)
        if spot is None:
            continue
        jittered = round(jitter(spot), 2)
        await r.set(
            f"pulsar:live:spot:{u}",
            json.dumps({"last": jittered, "ts": now_ms}),
            ex=120,
        )

        exp, chain = await latest_chain(conn, u)
        if not exp or not chain:
            continue
        exp_str = exp.isoformat()
        key = f"pulsar:live:chain:{u}:{exp_str}"
        pipe = r.pipeline()
        await pipe.delete(key)
        for row in chain:
            field = f"{row['strike']}:{row['option_type']}"
            payload = {
                "strike": float(row["strike"]),
                "option_type": row["option_type"],
                "ltp": round(jitter(float(row["close"] or 0)), 2),
                "oi": int(row["open_interest"] or 0),
                "change_in_oi": int(row["change_in_oi"] or 0),
                "iv": float(row["iv"]) if row["iv"] is not None else None,
                "volume": int(row["volume"] or 0),
            }
            await pipe.hset(key, field, json.dumps(payload))
        await pipe.expire(key, 120)
        await pipe.execute()

        analytics = await latest_analytics(conn, u, exp)
        if analytics:
            analytics["ts"] = now_ms
            await r.set(
                f"pulsar:live:analytics:{u}:{exp_str}",
                json.dumps(analytics, default=str),
                ex=120,
            )


async def run() -> None:
    print(f"[faux-live] starting, interval={TICK_INTERVAL_SEC}s")
    r = aioredis.from_url(REDIS_URL)
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        while True:
            try:
                await publish_tick(r, conn)
                print(f"[faux-live] tick at {datetime.now(IST):%H:%M:%S IST}")
            except Exception as e:
                print(f"[faux-live] tick error: {e}")
            await asyncio.sleep(TICK_INTERVAL_SEC)
    finally:
        await conn.close()
        await r.close()


if __name__ == "__main__":
    asyncio.run(run())
