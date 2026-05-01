"""
Kite Connect live layer — streams live index spot + options chain ticks
into Redis for sub-second consumption by the API/UI.

Requires:
  pip install kiteconnect
  env: KITE_API_KEY, KITE_API_SECRET, KITE_ACCESS_TOKEN

Access tokens expire daily at ~08:00 IST; user must refresh via the Kite
login flow. See https://kite.trade/docs/connect/v3/user/#login-flow.

Tick contract in Redis (key → JSON):
  pulsar:live:spot:NIFTY       → {"last": 22536.15, "ts": 1713...}
  pulsar:live:chain:NIFTY:{exp}  → {"strikes": {"22500": {"ce": {...}, "pe": {...}}, ...}, "ts": ...}
  pulsar:live:analytics:NIFTY:{exp} → {"max_pain": ..., "pcr_oi": ..., "atm_straddle": ..., "ts": ...}

Run as its own process during IST market hours (09:15–15:30):
  python -m app.kite_live

This file is the structural scaffold — actual kiteconnect import is lazy so
the worker image doesn't require it until the user provides credentials.
"""

import asyncio
import json
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import redis.asyncio as aioredis

IST = ZoneInfo("Asia/Kolkata")
REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")

KITE_API_KEY = os.environ.get("KITE_API_KEY")
KITE_ACCESS_TOKEN = os.environ.get("KITE_ACCESS_TOKEN")

# Kite instrument tokens — populated from kite.instruments("NFO") once per day
# and cached in Redis. See fetch_instrument_tokens().
UNDERLYINGS = ["NIFTY", "BANKNIFTY", "SENSEX"]

# --- Structural scaffold ---
# The actual KiteTicker subscription + on_ticks callback runs in a thread,
# and we bridge ticks into an asyncio queue → Redis. We keep the wiring
# declarative here so a Kite-credentialed deployment can flip this on.


async def publish_spot(r: aioredis.Redis, underlying: str, last: float) -> None:
    payload = {"last": last, "ts": int(datetime.now(tz=IST).timestamp() * 1000)}
    await r.set(f"pulsar:live:spot:{underlying}", json.dumps(payload), ex=120)


async def publish_chain_strike(
    r: aioredis.Redis, underlying: str, expiry: str,
    strike: float, option_type: str, payload: dict,
) -> None:
    """Update a single strike inside the chain hash. Full replace every tick
    is cheap at our scale since chain size is ~80 strikes × 2 types.
    """
    key = f"pulsar:live:chain:{underlying}:{expiry}"
    field = f"{strike}:{option_type}"
    await r.hset(key, field, json.dumps(payload))
    await r.expire(key, 120)


async def run() -> None:
    if not KITE_API_KEY or not KITE_ACCESS_TOKEN:
        print("[kite] KITE_API_KEY / KITE_ACCESS_TOKEN not set — live layer disabled")
        return

    # Lazy import — kiteconnect is an optional dep
    try:
        from kiteconnect import KiteConnect, KiteTicker  # type: ignore
    except ImportError:
        print("[kite] kiteconnect not installed; pip install kiteconnect")
        return

    kite = KiteConnect(api_key=KITE_API_KEY)
    kite.set_access_token(KITE_ACCESS_TOKEN)
    r = aioredis.from_url(REDIS_URL)

    # TODO: fetch NFO instruments, filter to NIFTY/BANKNIFTY/SENSEX + nearest 2 expiries,
    # build the token list, subscribe with KiteTicker. on_ticks writes to Redis via
    # asyncio.run_coroutine_threadsafe because KiteTicker runs on its own thread.

    tokens: list[int] = []  # populated from kite.instruments("NFO")
    if not tokens:
        print("[kite] no tokens resolved — implement instrument filter then rerun")
        return

    ticker = KiteTicker(KITE_API_KEY, KITE_ACCESS_TOKEN)
    loop = asyncio.get_event_loop()

    def on_ticks(ws, ticks):  # runs on KiteTicker thread
        for tick in ticks:
            # Dispatch to async Redis publisher — placeholder logic, real mapping
            # uses instrument_token → (underlying, expiry, strike, option_type) table.
            last = tick.get("last_price")
            symbol = tick.get("tradingsymbol", "")
            if last is None:
                continue
            asyncio.run_coroutine_threadsafe(publish_spot(r, symbol, float(last)), loop)

    def on_connect(ws, _):
        ws.subscribe(tokens)
        ws.set_mode(ws.MODE_FULL, tokens)

    ticker.on_ticks = on_ticks
    ticker.on_connect = on_connect
    ticker.connect(threaded=True)

    print(f"[kite] connected, streaming {len(tokens)} instruments")
    try:
        while True:
            await asyncio.sleep(60)
    finally:
        ticker.close()
        await r.close()


if __name__ == "__main__":
    asyncio.run(run())
