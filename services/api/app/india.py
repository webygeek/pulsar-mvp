"""
PULSAR India API — F&O playbooks, options analytics, India event reactions.

Everything under /india/* — keeps the US/forex surface in main.py untouched.
"""

import json
import os
from datetime import date, datetime, timezone

import redis.asyncio as aioredis
from fastapi import APIRouter, HTTPException
from sqlalchemy import text

from .db import engine

_redis: aioredis.Redis | None = None

def redis_client() -> aioredis.Redis:
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(os.environ.get("REDIS_URL", "redis://redis:6379/0"))
    return _redis

router = APIRouter(prefix="/india", tags=["india"])

INDIA_INSTRUMENTS = {"NIFTY", "BANKNIFTY", "SENSEX"}


# ---------- Event catalog ----------

@router.get("/events/by-type")
async def india_events_by_type():
    async with engine.connect() as conn:
        result = await conn.execute(
            text(
                """
                SELECT event_type,
                       COUNT(*) AS n,
                       MIN(release_time_utc) AS earliest,
                       MAX(release_time_utc) AS latest
                FROM india_events
                GROUP BY event_type
                ORDER BY event_type
                """
            )
        )
        return {"events": [dict(r._mapping) for r in result]}


@router.get("/events")
async def list_india_events(
    event_type: str, limit: int = 50, offset: int = 0, regime: str | None = None
):
    sql = """
        SELECT event_id::text, event_type, release_time_utc, actual, prior,
               surprise_raw, surprise_norm, repo_rate, stance, vote_split,
               rbi_regime, fiscal_deficit_pct, capex_growth_pct
        FROM india_events
        WHERE event_type = :et
    """
    params = {"et": event_type, "limit": limit, "offset": offset}
    if regime:
        sql += " AND rbi_regime = :regime"
        params["regime"] = regime
    sql += " ORDER BY release_time_utc DESC LIMIT :limit OFFSET :offset"
    async with engine.connect() as conn:
        rows = await conn.execute(text(sql), params)
        return {"events": [dict(r._mapping) for r in rows]}


@router.get("/events/{event_id}")
async def get_india_event(event_id: str):
    async with engine.connect() as conn:
        row = (await conn.execute(
            text("SELECT * FROM india_events WHERE event_id = :id"),
            {"id": event_id},
        )).first()
    if not row:
        raise HTTPException(404, "india event not found")
    return dict(row._mapping)


# ---------- Reactions aggregation ----------

@router.get("/reactions/summary")
async def india_reactions_summary(
    event_type: str, instrument: str, regime: str | None = None
):
    if instrument not in INDIA_INSTRUMENTS:
        raise HTTPException(400, f"instrument must be one of {sorted(INDIA_INSTRUMENTS)}")
    sql = """
        SELECT
          COUNT(*)                                        AS sample_size,
          AVG(r.spike_points)                              AS avg_spike_points,
          AVG(ABS(r.lead_up_drift_points))                 AS avg_abs_drift_points,
          AVG(r.slippage_range_points)                     AS avg_slippage_points,
          AVG(CASE WHEN r.directional_hold_60  THEN 1.0 ELSE 0.0 END) * 100 AS hold_d3_pct,
          AVG(CASE WHEN r.directional_hold_240 THEN 1.0 ELSE 0.0 END) * 100 AS hold_d5_pct,
          AVG(CASE WHEN r.reversion_minute IS NOT NULL THEN 1.0 ELSE 0.0 END) * 100 AS reversion_rate_pct,
          AVG(r.reversion_minute)                          AS avg_reversion_day,
          AVG(r.max_drawdown_points)                       AS avg_max_dd_points,
          MIN(e.release_time_utc)                          AS first_release,
          MAX(e.release_time_utc)                          AS last_release
        FROM india_event_reactions r
        JOIN india_events e ON e.event_id = r.event_id
        WHERE e.event_type = :et AND r.instrument = :inst
    """
    params = {"et": event_type, "inst": instrument}
    if regime:
        sql += " AND e.rbi_regime = :regime"
        params["regime"] = regime
    async with engine.connect() as conn:
        row = (await conn.execute(text(sql), params)).one()
    return {
        "event_type": event_type,
        "instrument": instrument,
        "regime": regime or "all",
        **dict(row._mapping),
    }


@router.get("/reactions/by-regime")
async def india_reactions_by_regime(event_type: str, instrument: str):
    if instrument not in INDIA_INSTRUMENTS:
        raise HTTPException(400, f"instrument must be one of {sorted(INDIA_INSTRUMENTS)}")
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                SELECT
                  COALESCE(e.rbi_regime, 'untagged')             AS regime,
                  COUNT(*)                                        AS n,
                  AVG(r.spike_points)                             AS avg_spike_points,
                  AVG(CASE WHEN r.directional_hold_60  THEN 1.0 ELSE 0.0 END) * 100 AS hold_d3_pct,
                  AVG(CASE WHEN r.directional_hold_240 THEN 1.0 ELSE 0.0 END) * 100 AS hold_d5_pct,
                  AVG(r.max_drawdown_points)                      AS avg_max_dd_points
                FROM india_event_reactions r
                JOIN india_events e ON e.event_id = r.event_id
                WHERE e.event_type = :et AND r.instrument = :inst
                GROUP BY e.rbi_regime
                ORDER BY n DESC
                """
            ),
            {"et": event_type, "inst": instrument},
        )
        return {"event_type": event_type, "instrument": instrument,
                "by_regime": [dict(r._mapping) for r in rows]}


# ---------- Options chain + analytics ----------

@router.get("/options/analytics")
async def options_analytics(underlying: str, trade_date: date | None = None, expiry: date | None = None):
    """Get analytics for a given (underlying, trade_date, expiry). Defaults to latest available."""
    if underlying not in INDIA_INSTRUMENTS:
        raise HTTPException(400, f"underlying must be one of {sorted(INDIA_INSTRUMENTS)}")

    sql = "SELECT * FROM options_analytics_daily WHERE underlying = :u"
    params = {"u": underlying}
    if trade_date:
        sql += " AND trade_date = :td"
        params["td"] = trade_date
    if expiry:
        sql += " AND expiry = :e"
        params["e"] = expiry
    sql += " ORDER BY trade_date DESC, expiry ASC LIMIT 20"

    async with engine.connect() as conn:
        rows = await conn.execute(text(sql), params)
        return {"underlying": underlying, "analytics": [dict(r._mapping) for r in rows]}


@router.get("/options/chain")
async def options_chain(underlying: str, trade_date: date, expiry: date):
    """Full chain snapshot for one (underlying, trade_date, expiry)."""
    if underlying not in INDIA_INSTRUMENTS:
        raise HTTPException(400, f"underlying must be one of {sorted(INDIA_INSTRUMENTS)}")
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                SELECT strike, option_type, close, settle, volume, open_interest,
                       change_in_oi, iv
                FROM options_chain_daily
                WHERE underlying = :u AND trade_date = :td AND expiry = :e
                ORDER BY strike, option_type
                """
            ),
            {"u": underlying, "td": trade_date, "e": expiry},
        )
        return {
            "underlying": underlying,
            "trade_date": str(trade_date),
            "expiry": str(expiry),
            "chain": [dict(r._mapping) for r in rows],
        }


@router.get("/options/expiries")
async def options_expiries(underlying: str, trade_date: date | None = None):
    """List available expiries for an underlying on a given date (or latest)."""
    if underlying not in INDIA_INSTRUMENTS:
        raise HTTPException(400, f"underlying must be one of {sorted(INDIA_INSTRUMENTS)}")
    sql = """
        SELECT DISTINCT expiry, trade_date,
               COUNT(*) AS strikes_count
        FROM options_chain_daily
        WHERE underlying = :u
    """
    params = {"u": underlying}
    if trade_date:
        sql += " AND trade_date = :td"
        params["td"] = trade_date
    else:
        sql += """ AND trade_date = (SELECT MAX(trade_date) FROM options_chain_daily WHERE underlying = :u)"""
    sql += " GROUP BY expiry, trade_date ORDER BY expiry ASC"
    async with engine.connect() as conn:
        rows = await conn.execute(text(sql), params)
        return {"underlying": underlying, "expiries": [dict(r._mapping) for r in rows]}


# ---------- Expiry Day Playbook (Feature #1) ----------

@router.get("/expiry-playbook")
async def expiry_playbook(underlying: str = "NIFTY", lookback_expiries: int = 20):
    """Historical expiry-day behavior: straddle edge, max pain gravity, day range.

    For the last N expiries of this underlying, compute:
      - ATM straddle price on T-1 vs. realized range on T (straddle edge)
      - Distance between spot close on T-1 and max pain strike, vs actual T close
        (does price 'gravitate' to max pain on expiry?)
      - Expiry-day range (high-low)
    """
    if underlying not in INDIA_INSTRUMENTS:
        raise HTTPException(400, f"underlying must be one of {sorted(INDIA_INSTRUMENTS)}")

    async with engine.connect() as conn:
        # Last N *past* expiries (future ones have no realized price_candle yet).
        expiries = await conn.execute(
            text(
                """
                SELECT DISTINCT expiry
                FROM options_analytics_daily
                WHERE underlying = :u AND expiry <= CURRENT_DATE
                ORDER BY expiry DESC
                LIMIT :n
                """
            ),
            {"u": underlying, "n": lookback_expiries},
        )
        expiry_list = [r._mapping["expiry"] for r in expiries]
        if not expiry_list:
            return {"underlying": underlying, "samples": [], "summary": None}

        samples = []
        for exp in expiry_list:
            # analytics snapshot on the trading day BEFORE expiry (the setup day)
            setup = await conn.execute(
                text(
                    """
                    SELECT trade_date, spot_close, atm_strike, atm_straddle_price,
                           atm_iv, max_pain_strike, pcr_oi
                    FROM options_analytics_daily
                    WHERE underlying = :u AND expiry = :e AND trade_date < :e
                    ORDER BY trade_date DESC LIMIT 1
                    """
                ),
                {"u": underlying, "e": exp},
            )
            setup_row = setup.first()
            if not setup_row:
                continue

            # Realized expiry-day OHLC from index_futures_daily (the expiring contract
            # converges to spot and has real intraday range, unlike our spot-only close).
            expiry_day = await conn.execute(
                text(
                    """
                    SELECT open, high, low, close
                    FROM index_futures_daily
                    WHERE underlying = :u AND expiry = :e AND trade_date = :e
                    LIMIT 1
                    """
                ),
                {"u": underlying, "e": exp},
            )
            exp_row = expiry_day.first()
            if not exp_row:
                continue

            setup_spot = float(setup_row._mapping["spot_close"] or 0)
            straddle = setup_row._mapping["atm_straddle_price"]
            max_pain = setup_row._mapping["max_pain_strike"]
            expiry_close = float(exp_row._mapping["close"])
            expiry_high = float(exp_row._mapping["high"])
            expiry_low = float(exp_row._mapping["low"])
            realized_range = expiry_high - expiry_low

            straddle_edge = None  # positive = straddle overpriced (seller wins)
            if straddle is not None and setup_spot:
                straddle_edge = float(straddle) - realized_range

            max_pain_drift = None
            max_pain_hit = None
            if max_pain is not None and setup_spot:
                # How much closer did the close get to max pain vs. T-1 spot?
                start_dist = abs(setup_spot - float(max_pain))
                end_dist = abs(expiry_close - float(max_pain))
                max_pain_drift = start_dist - end_dist  # positive = gravitated toward
                # Did price touch max pain during expiry day?
                max_pain_hit = expiry_low <= float(max_pain) <= expiry_high

            samples.append({
                "expiry": str(exp),
                "setup_date": str(setup_row._mapping["trade_date"]),
                "setup_spot": setup_spot,
                "atm_strike": float(setup_row._mapping["atm_strike"] or 0),
                "atm_straddle_price": float(straddle) if straddle is not None else None,
                "atm_iv": float(setup_row._mapping["atm_iv"]) if setup_row._mapping["atm_iv"] is not None else None,
                "pcr_oi": float(setup_row._mapping["pcr_oi"]) if setup_row._mapping["pcr_oi"] is not None else None,
                "max_pain_strike": float(max_pain) if max_pain is not None else None,
                "expiry_close": expiry_close,
                "expiry_range": realized_range,
                "straddle_edge_points": straddle_edge,
                "max_pain_drift_points": max_pain_drift,
                "max_pain_hit": max_pain_hit,
            })

        if not samples:
            return {"underlying": underlying, "samples": [], "summary": None}

        def avg(key):
            vals = [s[key] for s in samples if s.get(key) is not None]
            return sum(vals) / len(vals) if vals else None

        short_straddle_wins = sum(
            1 for s in samples if s.get("straddle_edge_points") is not None and s["straddle_edge_points"] > 0
        )
        total_with_edge = sum(1 for s in samples if s.get("straddle_edge_points") is not None)
        max_pain_touched = sum(1 for s in samples if s.get("max_pain_hit"))
        total_with_mp = sum(1 for s in samples if s.get("max_pain_hit") is not None)

        summary = {
            "sample_size": len(samples),
            "avg_expiry_range_points": avg("expiry_range"),
            "avg_atm_straddle_price": avg("atm_straddle_price"),
            "avg_straddle_edge_points": avg("straddle_edge_points"),
            "short_straddle_win_rate_pct":
                (short_straddle_wins / total_with_edge * 100) if total_with_edge else None,
            "avg_max_pain_drift_points": avg("max_pain_drift_points"),
            "max_pain_touch_rate_pct":
                (max_pain_touched / total_with_mp * 100) if total_with_mp else None,
            "avg_atm_iv": avg("atm_iv"),
            "avg_pcr_oi": avg("pcr_oi"),
        }

        return {"underlying": underlying, "samples": samples, "summary": summary}


# ---------- RBI MPC Playbook (Feature #2) ----------

@router.get("/rbi-playbook")
async def rbi_playbook(instrument: str = "BANKNIFTY", regime: str | None = None):
    """Pre-event playbook for next RBI MPC decision.

    Returns:
      - next_meeting: nearest upcoming RBI_MPC event (or most recent if no future)
      - historical: aggregated reactions for RBI_MPC on this instrument
      - by_regime: split by current RBI cycle regime
      - recent: last 6 MPC reactions for context
    """
    if instrument not in INDIA_INSTRUMENTS:
        raise HTTPException(400, f"instrument must be one of {sorted(INDIA_INSTRUMENTS)}")

    now = datetime.now(timezone.utc)
    async with engine.connect() as conn:
        # Next meeting (or most recent past if none upcoming)
        next_row = (await conn.execute(
            text(
                """
                SELECT event_id::text, release_time_utc, repo_rate, stance, rbi_regime
                FROM india_events
                WHERE event_type = 'RBI_MPC' AND release_time_utc >= :now
                ORDER BY release_time_utc ASC LIMIT 1
                """
            ),
            {"now": now},
        )).first()
        if not next_row:
            next_row = (await conn.execute(
                text(
                    """
                    SELECT event_id::text, release_time_utc, repo_rate, stance, rbi_regime
                    FROM india_events
                    WHERE event_type = 'RBI_MPC'
                    ORDER BY release_time_utc DESC LIMIT 1
                    """
                ),
            )).first()

        # Aggregate stats
        sql = """
            SELECT
              COUNT(*)                                         AS n,
              AVG(r.spike_points)                              AS avg_spike_points,
              AVG(ABS(r.lead_up_drift_points))                 AS avg_abs_drift_points,
              AVG(CASE WHEN r.directional_hold_60  THEN 1.0 ELSE 0.0 END) * 100 AS hold_d3_pct,
              AVG(CASE WHEN r.directional_hold_240 THEN 1.0 ELSE 0.0 END) * 100 AS hold_d5_pct,
              AVG(CASE WHEN r.reversion_minute IS NOT NULL THEN 1.0 ELSE 0.0 END) * 100 AS reversion_rate_pct,
              AVG(r.max_drawdown_points)                       AS avg_max_dd_points
            FROM india_event_reactions r
            JOIN india_events e ON e.event_id = r.event_id
            WHERE e.event_type = 'RBI_MPC' AND r.instrument = :inst
        """
        params = {"inst": instrument}
        if regime:
            sql += " AND e.rbi_regime = :regime"
            params["regime"] = regime
        summary = dict((await conn.execute(text(sql), params)).one()._mapping)

        by_regime = await conn.execute(
            text(
                """
                SELECT e.rbi_regime AS regime,
                       COUNT(*) AS n,
                       AVG(r.spike_points) AS avg_spike_points,
                       AVG(CASE WHEN r.directional_hold_60 THEN 1.0 ELSE 0.0 END) * 100 AS hold_d3_pct,
                       AVG(r.max_drawdown_points) AS avg_max_dd_points
                FROM india_event_reactions r
                JOIN india_events e ON e.event_id = r.event_id
                WHERE e.event_type = 'RBI_MPC' AND r.instrument = :inst
                GROUP BY e.rbi_regime
                ORDER BY n DESC
                """
            ),
            {"inst": instrument},
        )
        by_regime_rows = [dict(r._mapping) for r in by_regime]

        recent = await conn.execute(
            text(
                """
                SELECT e.release_time_utc, e.repo_rate, e.stance, e.rbi_regime,
                       r.lead_up_drift_points, r.spike_points, r.initial_direction,
                       r.max_drawdown_points, r.resolution_direction
                FROM india_event_reactions r
                JOIN india_events e ON e.event_id = r.event_id
                WHERE e.event_type = 'RBI_MPC' AND r.instrument = :inst
                ORDER BY e.release_time_utc DESC
                LIMIT 6
                """
            ),
            {"inst": instrument},
        )
        recent_rows = [dict(r._mapping) for r in recent]

    time_to = None
    if next_row and next_row._mapping["release_time_utc"] > now:
        time_to = str(next_row._mapping["release_time_utc"] - now)

    return {
        "instrument": instrument,
        "regime_filter": regime,
        "next_meeting": dict(next_row._mapping) if next_row else None,
        "time_to_meeting": time_to,
        "summary": summary,
        "by_regime": by_regime_rows,
        "recent": recent_rows,
    }


# ---------- Live layer ----------
# Reads Redis first (populated by Kite live worker in prod, faux-live ticker in paper-test mode).
# Falls back to the latest EOD snapshot so the UI always has data.

async def _redis_spot(underlying: str) -> dict | None:
    r = redis_client()
    raw = await r.get(f"pulsar:live:spot:{underlying}")
    return json.loads(raw) if raw else None


async def _redis_chain(underlying: str, expiry: str) -> list[dict] | None:
    r = redis_client()
    data = await r.hgetall(f"pulsar:live:chain:{underlying}:{expiry}")
    if not data:
        return None
    rows = []
    for _, v in data.items():
        try:
            rows.append(json.loads(v))
        except Exception:
            continue
    return sorted(rows, key=lambda x: (x.get("strike", 0), x.get("option_type", "")))


async def _redis_analytics(underlying: str, expiry: str) -> dict | None:
    r = redis_client()
    raw = await r.get(f"pulsar:live:analytics:{underlying}:{expiry}")
    return json.loads(raw) if raw else None


@router.get("/live/spot")
async def live_spot(underlying: str):
    if underlying not in INDIA_INSTRUMENTS:
        raise HTTPException(400, f"underlying must be one of {sorted(INDIA_INSTRUMENTS)}")
    live = await _redis_spot(underlying)
    if live:
        return {"underlying": underlying, "source": "live", **live}
    # EOD fallback
    async with engine.connect() as conn:
        row = (await conn.execute(
            text(
                """
                SELECT time, close FROM price_candles
                WHERE instrument = :u ORDER BY time DESC LIMIT 1
                """
            ),
            {"u": underlying},
        )).first()
    if not row:
        return {"underlying": underlying, "source": "none"}
    return {
        "underlying": underlying, "source": "eod",
        "last": float(row._mapping["close"]),
        "ts": int(row._mapping["time"].timestamp() * 1000),
    }


@router.get("/live/chain")
async def live_chain(underlying: str, expiry: str | None = None):
    if underlying not in INDIA_INSTRUMENTS:
        raise HTTPException(400, f"underlying must be one of {sorted(INDIA_INSTRUMENTS)}")

    # Resolve expiry: user-supplied, else nearest non-past from Redis or DB
    async with engine.connect() as conn:
        if expiry is None:
            exp_row = (await conn.execute(
                text(
                    """
                    SELECT MIN(expiry) AS e FROM options_chain_daily
                    WHERE underlying = :u AND expiry >= CURRENT_DATE
                    """
                ),
                {"u": underlying},
            )).first()
            expiry_str = str(exp_row._mapping["e"]) if exp_row and exp_row._mapping["e"] else None
        else:
            expiry_str = str(expiry)

        if not expiry_str:
            # All expiries are in the past — use the most recent one
            last_row = (await conn.execute(
                text("SELECT MAX(expiry) AS e FROM options_chain_daily WHERE underlying = :u"),
                {"u": underlying},
            )).first()
            if not last_row or not last_row._mapping["e"]:
                return {"underlying": underlying, "source": "none", "chain": []}
            expiry_str = str(last_row._mapping["e"])

        # Redis live first
        live_rows = await _redis_chain(underlying, expiry_str)
        if live_rows:
            live_analytics = await _redis_analytics(underlying, expiry_str)
            return {
                "underlying": underlying, "source": "live",
                "expiry": expiry_str,
                "chain": live_rows,
                "analytics": live_analytics,
            }

        # EOD fallback
        latest_td = (await conn.execute(
            text(
                """
                SELECT MAX(trade_date) FROM options_chain_daily
                WHERE underlying = :u AND expiry = :e
                """
            ),
            {"u": underlying, "e": expiry_str},
        )).scalar()
        if not latest_td:
            return {"underlying": underlying, "source": "none", "chain": []}

        rows = await conn.execute(
            text(
                """
                SELECT strike, option_type, close, open_interest, change_in_oi, iv
                FROM options_chain_daily
                WHERE underlying = :u AND trade_date = :td AND expiry = :e
                ORDER BY strike, option_type
                """
            ),
            {"u": underlying, "td": latest_td, "e": expiry_str},
        )
        return {
            "underlying": underlying, "source": "eod",
            "trade_date": str(latest_td),
            "expiry": expiry_str,
            "chain": [dict(r._mapping) for r in rows],
        }


@router.get("/live/deviation")
async def live_deviation(underlying: str):
    """Compares the current setup (live or latest EOD) against the historical
    median of similar setups. Answers 'are we tracking hotter or colder than
    analog expiries at this DTE?'
    """
    if underlying not in INDIA_INSTRUMENTS:
        raise HTTPException(400, f"underlying must be one of {sorted(INDIA_INSTRUMENTS)}")

    async with engine.connect() as conn:
        # Current row — the most recent analytics snapshot (nearest upcoming expiry)
        current = (await conn.execute(
            text(
                """
                SELECT a.*, (a.expiry - a.trade_date) AS dte
                FROM options_analytics_daily a
                WHERE a.underlying = :u
                  AND a.expiry >= CURRENT_DATE
                ORDER BY a.expiry ASC, a.trade_date DESC
                LIMIT 1
                """
            ),
            {"u": underlying},
        )).first()
        if not current:
            return {"underlying": underlying, "current": None, "analog": None}

        current_dte = current._mapping["days_to_expiry"]
        current_row = dict(current._mapping)

        # Analog cohort — same DTE, past expiries, same underlying
        analog = (await conn.execute(
            text(
                """
                SELECT
                  COUNT(*) AS n,
                  PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY atm_straddle_price) AS median_straddle,
                  PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY atm_iv) AS median_iv,
                  PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY pcr_oi) AS median_pcr,
                  PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY
                    ABS(spot_close - max_pain_strike)) AS median_mp_distance,
                  STDDEV(atm_straddle_price) AS sd_straddle,
                  STDDEV(atm_iv) AS sd_iv
                FROM options_analytics_daily
                WHERE underlying = :u
                  AND days_to_expiry = :dte
                  AND expiry < CURRENT_DATE
                """
            ),
            {"u": underlying, "dte": current_dte},
        )).first()

        analog_row = dict(analog._mapping) if analog else None

        # Z-scores — how far current sits from analog median in σ units
        z_scores = {}
        if analog_row and analog_row.get("n") and analog_row["n"] > 2:
            def z(current_val, median_val, sd):
                if current_val is None or median_val is None or not sd:
                    return None
                c, m, s = float(current_val), float(median_val), float(sd)
                if s == 0:
                    return None
                return (c - m) / s
            z_scores = {
                "straddle": z(current_row.get("atm_straddle_price"),
                              analog_row.get("median_straddle"), analog_row.get("sd_straddle")),
                "iv":       z(current_row.get("atm_iv"),
                              analog_row.get("median_iv"), analog_row.get("sd_iv")),
            }

        return {
            "underlying": underlying,
            "current": current_row,
            "analog": analog_row,
            "z_scores": z_scores,
        }
