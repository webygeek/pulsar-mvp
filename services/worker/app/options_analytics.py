"""
Options analytics — populates options_analytics_daily from the raw chain.

Computes for every (trade_date, underlying, expiry):
  max_pain_strike    — strike with minimum total seller pain
  pcr_oi             — put OI / call OI
  pcr_volume         — put volume / call volume
  atm_strike         — strike closest to spot close
  atm_straddle_price — ATM CE + ATM PE close
  atm_iv             — avg of ATM CE and PE implied vol (if present)
  iv_skew_25d        — 25-delta put IV minus 25-delta call IV (approx via OTM strikes)
  total_call_oi/put_oi
  days_to_expiry

Run nightly after nse_ingest. Idempotent on PK.
"""

import asyncio
import os
from datetime import date

import asyncpg

DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")

UNDERLYINGS = ("NIFTY", "BANKNIFTY", "SENSEX")


def max_pain(strikes: list[float], call_oi: dict[float, int], put_oi: dict[float, int]) -> float | None:
    """Strike where total seller pain is minimized.
    At expiry price S, call writers lose OI[K] * max(S-K, 0) per K; puts lose OI[K] * max(K-S, 0).
    We find the S (from the strike grid) that minimizes this sum.
    """
    if not strikes:
        return None
    best_strike = strikes[0]
    best_pain = float("inf")
    for candidate in strikes:
        pain = 0.0
        for k in strikes:
            call = call_oi.get(k, 0) or 0
            put = put_oi.get(k, 0) or 0
            pain += call * max(candidate - k, 0)
            pain += put  * max(k - candidate, 0)
        if pain < best_pain:
            best_pain = pain
            best_strike = candidate
    return best_strike


def nearest(strikes: list[float], target: float) -> float | None:
    if not strikes or target is None:
        return None
    return min(strikes, key=lambda s: abs(s - target))


async def compute_for_expiry(conn, trade_date: date, underlying: str, expiry: date) -> dict | None:
    rows = await conn.fetch(
        """
        SELECT strike, option_type, close, volume, open_interest, iv
        FROM options_chain_daily
        WHERE trade_date = $1 AND underlying = $2 AND expiry = $3
        """,
        trade_date, underlying, expiry,
    )
    if not rows:
        return None

    call_oi: dict[float, int] = {}
    put_oi: dict[float, int] = {}
    call_vol: dict[float, int] = {}
    put_vol: dict[float, int] = {}
    call_close: dict[float, float] = {}
    put_close: dict[float, float] = {}
    call_iv: dict[float, float] = {}
    put_iv: dict[float, float] = {}

    for r in rows:
        k = float(r["strike"])
        ot = r["option_type"]
        oi = r["open_interest"] or 0
        vol = r["volume"] or 0
        close = float(r["close"]) if r["close"] is not None else None
        iv = float(r["iv"]) if r["iv"] is not None else None
        if ot == "CE":
            call_oi[k] = oi; call_vol[k] = vol
            if close is not None: call_close[k] = close
            if iv is not None: call_iv[k] = iv
        elif ot == "PE":
            put_oi[k] = oi; put_vol[k] = vol
            if close is not None: put_close[k] = close
            if iv is not None: put_iv[k] = iv

    strikes = sorted(set(call_oi) | set(put_oi))
    total_call_oi = sum(call_oi.values())
    total_put_oi = sum(put_oi.values())
    total_call_vol = sum(call_vol.values())
    total_put_vol = sum(put_vol.values())

    pcr_oi = (total_put_oi / total_call_oi) if total_call_oi > 0 else None
    pcr_vol = (total_put_vol / total_call_vol) if total_call_vol > 0 else None
    mp = max_pain(strikes, call_oi, put_oi)

    # Spot close from price_candles (NSE stamps daily close at 15:30 IST → 10:00 UTC)
    spot_row = await conn.fetchrow(
        """
        SELECT close FROM price_candles
        WHERE instrument = $1 AND time::date = $2
        ORDER BY time DESC LIMIT 1
        """,
        underlying, trade_date,
    )
    spot = float(spot_row["close"]) if spot_row and spot_row["close"] is not None else None

    atm = nearest(strikes, spot) if spot is not None else None
    atm_straddle = None
    if atm is not None and atm in call_close and atm in put_close:
        atm_straddle = call_close[atm] + put_close[atm]
    atm_iv_val = None
    if atm is not None:
        ivs = [v for v in (call_iv.get(atm), put_iv.get(atm)) if v is not None]
        if ivs:
            atm_iv_val = sum(ivs) / len(ivs)

    # IV skew: approximate 25-delta via strikes ~5% OTM from spot on each side
    skew = None
    if spot is not None:
        otm_put_k = nearest([k for k in strikes if k < spot * 0.95], spot * 0.95)
        otm_call_k = nearest([k for k in strikes if k > spot * 1.05], spot * 1.05)
        put_iv_val = put_iv.get(otm_put_k) if otm_put_k else None
        call_iv_val = call_iv.get(otm_call_k) if otm_call_k else None
        if put_iv_val is not None and call_iv_val is not None:
            skew = put_iv_val - call_iv_val

    dte = (expiry - trade_date).days

    return {
        "spot_close": spot,
        "max_pain_strike": mp,
        "pcr_oi": pcr_oi,
        "pcr_volume": pcr_vol,
        "atm_strike": atm,
        "atm_straddle_price": atm_straddle,
        "atm_iv": atm_iv_val,
        "iv_skew_25d": skew,
        "total_call_oi": total_call_oi,
        "total_put_oi": total_put_oi,
        "days_to_expiry": dte,
    }


async def compute_all():
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        pairs = await conn.fetch(
            """
            SELECT DISTINCT trade_date, underlying, expiry
            FROM options_chain_daily
            WHERE underlying = ANY($1::text[])
            ORDER BY trade_date, underlying, expiry
            """,
            list(UNDERLYINGS),
        )
        print(f"[opt-analytics] {len(pairs)} (date, underlying, expiry) triples to compute")
        computed = 0
        for p in pairs:
            result = await compute_for_expiry(conn, p["trade_date"], p["underlying"], p["expiry"])
            if result is None:
                continue
            await conn.execute(
                """
                INSERT INTO options_analytics_daily
                    (trade_date, underlying, expiry, spot_close, max_pain_strike,
                     pcr_oi, pcr_volume, atm_strike, atm_straddle_price, atm_iv,
                     iv_skew_25d, total_call_oi, total_put_oi, days_to_expiry)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14)
                ON CONFLICT (trade_date, underlying, expiry) DO UPDATE SET
                  spot_close=EXCLUDED.spot_close,
                  max_pain_strike=EXCLUDED.max_pain_strike,
                  pcr_oi=EXCLUDED.pcr_oi, pcr_volume=EXCLUDED.pcr_volume,
                  atm_strike=EXCLUDED.atm_strike,
                  atm_straddle_price=EXCLUDED.atm_straddle_price,
                  atm_iv=EXCLUDED.atm_iv, iv_skew_25d=EXCLUDED.iv_skew_25d,
                  total_call_oi=EXCLUDED.total_call_oi,
                  total_put_oi=EXCLUDED.total_put_oi,
                  days_to_expiry=EXCLUDED.days_to_expiry,
                  computed_at=NOW()
                """,
                p["trade_date"], p["underlying"], p["expiry"],
                result["spot_close"], result["max_pain_strike"],
                result["pcr_oi"], result["pcr_volume"],
                result["atm_strike"], result["atm_straddle_price"], result["atm_iv"],
                result["iv_skew_25d"], result["total_call_oi"], result["total_put_oi"],
                result["days_to_expiry"],
            )
            computed += 1
        print(f"[opt-analytics] computed {computed} rows")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(compute_all())
