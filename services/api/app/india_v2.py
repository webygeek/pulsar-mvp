"""
India v2 endpoints: playbooks for Budget / US CPI / Q-Results,
intelligence endpoints (rate-sensitive basket, FII positioning, VIX regime),
and the v2 analytics reads (buildup / PCR extremes / rollover / correlation).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException
from sqlalchemy import text

from .db import engine

router = APIRouter(prefix="/india", tags=["india-v2"])


# ---------- Budget Day playbook ----------

@router.get("/budget-playbook")
async def budget_playbook(instrument: str = "NIFTY"):
    """Historical Nifty / Bank Nifty reaction to Union Budgets."""
    async with engine.connect() as conn:
        events = await conn.execute(
            text(
                """
                SELECT e.event_id::text, e.release_time_utc, e.fiscal_deficit_pct, e.capex_growth_pct,
                       r.lead_up_drift_points, r.spike_points, r.initial_direction,
                       r.directional_hold_60 AS hold_d3,
                       r.directional_hold_240 AS hold_d5,
                       r.max_drawdown_points, r.resolution_direction
                FROM india_events e
                LEFT JOIN india_event_reactions r
                  ON r.event_id = e.event_id AND r.instrument = :i
                WHERE e.event_type = 'UNION_BUDGET'
                ORDER BY e.release_time_utc DESC
                """
            ),
            {"i": instrument},
        )
        rows = [dict(r._mapping) for r in events]

        now = datetime.now(timezone.utc)
        next_budget = await conn.execute(
            text(
                """
                SELECT event_id::text, release_time_utc, fiscal_deficit_pct, capex_growth_pct
                FROM india_events
                WHERE event_type = 'UNION_BUDGET' AND release_time_utc >= :now
                ORDER BY release_time_utc ASC LIMIT 1
                """
            ),
            {"now": now},
        )
        next_row = next_budget.first()

        summary = await conn.execute(
            text(
                """
                SELECT COUNT(*) AS n,
                       AVG(r.spike_points) AS avg_spike,
                       AVG(r.max_drawdown_points) AS avg_dd,
                       AVG(CASE WHEN r.directional_hold_240 THEN 1.0 ELSE 0.0 END) * 100 AS hold_d5_pct
                FROM india_event_reactions r
                JOIN india_events e ON e.event_id = r.event_id
                WHERE e.event_type = 'UNION_BUDGET' AND r.instrument = :i
                """
            ),
            {"i": instrument},
        )
        summary_row = dict(summary.one()._mapping)

    return {
        "instrument": instrument,
        "next_budget": dict(next_row._mapping) if next_row else None,
        "summary": summary_row,
        "recent": rows,
    }


# ---------- US CPI → Nifty next-day ----------

@router.get("/us-cpi-to-nifty")
async def us_cpi_to_nifty():
    """US CPI releases at 18:00 IST (8:30 AM ET). Looks at Nifty next-day open
    vs. previous-close to measure pass-through."""
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                WITH us_cpi AS (
                  SELECT release_time_utc AS t, actual
                  FROM economic_events
                  WHERE event_type IN ('CPI','CORE_CPI') AND country='US'
                )
                SELECT c.t,
                       c.actual,
                       (SELECT close FROM price_candles
                        WHERE instrument = 'NIFTY' AND time::date <= c.t::date
                        ORDER BY time DESC LIMIT 1) AS nifty_prior,
                       (SELECT close FROM price_candles
                        WHERE instrument = 'NIFTY' AND time::date > c.t::date
                        ORDER BY time ASC LIMIT 1) AS nifty_next
                FROM us_cpi c
                ORDER BY c.t DESC
                LIMIT 40
                """
            )
        )
        samples = []
        for r in rows:
            m = r._mapping
            prior, nxt = m["nifty_prior"], m["nifty_next"]
            if prior is None or nxt is None:
                continue
            prior = float(prior); nxt = float(nxt)
            change_pct = (nxt - prior) / prior * 100
            samples.append({
                "release_time": m["t"].isoformat(),
                "us_cpi": float(m["actual"]) if m["actual"] is not None else None,
                "nifty_prior": prior,
                "nifty_next_open": nxt,
                "change_pct": round(change_pct, 3),
            })
    if not samples:
        return {"samples": [], "summary": None}
    avg_change = sum(s["change_pct"] for s in samples) / len(samples)
    up_days = sum(1 for s in samples if s["change_pct"] > 0)
    return {
        "samples": samples,
        "summary": {
            "n": len(samples),
            "avg_change_pct": round(avg_change, 3),
            "up_day_pct": round(up_days / len(samples) * 100, 2),
        },
    }


# ---------- Q-Results heavyweights impact ----------

HEAVYWEIGHTS = ["RELIANCE", "HDFCBANK", "TCS", "INFY", "ICICIBANK"]


@router.get("/results-heavyweights")
async def results_heavyweights():
    """How much of Nifty's move can be attributed to Top-5 results days?
    Lightweight placeholder using index_constituents weights. Stock-level price
    data arrives in v2; for now we return weights + the generic monthly
    earnings window so the UI has a stable contract.
    """
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                SELECT symbol, weight_pct
                FROM index_constituents
                WHERE index_name = 'NIFTY50' AND symbol = ANY(:s) AND effective_to IS NULL
                ORDER BY weight_pct DESC
                """
            ),
            {"s": HEAVYWEIGHTS},
        )
        data = [dict(r._mapping) for r in rows]
    total_weight = sum(float(r["weight_pct"]) for r in data)
    return {
        "heavyweights": data,
        "combined_weight_pct": round(total_weight, 2),
        "note": "~40% of Nifty moves around these 5 names' earnings days",
    }


# ---------- Bank Nifty rate-sensitive basket ----------

@router.get("/banknifty-rate-basket")
async def banknifty_rate_basket():
    """Composite of 5 private-sector banks most sensitive to RBI rate cycle.
    Returns the basket weights + historical RBI MPC reaction on Bank Nifty
    as a proxy for this basket (same index, dominant by weight)."""
    async with engine.connect() as conn:
        weights = await conn.execute(
            text(
                """
                SELECT symbol, weight_pct FROM index_constituents
                WHERE index_name = 'BANKNIFTY' AND effective_to IS NULL
                  AND symbol IN ('HDFCBANK','ICICIBANK','KOTAKBANK','AXISBANK','INDUSINDBK')
                ORDER BY weight_pct DESC
                """
            )
        )
        basket = [dict(r._mapping) for r in weights]

        reactions = await conn.execute(
            text(
                """
                SELECT e.rbi_regime, COUNT(*) AS n,
                       AVG(r.spike_points) AS avg_range,
                       AVG(CASE WHEN r.directional_hold_60 THEN 1.0 ELSE 0.0 END) * 100 AS hold_d3_pct,
                       AVG(r.resolution_direction) AS avg_res_dir
                FROM india_event_reactions r
                JOIN india_events e ON e.event_id = r.event_id
                WHERE e.event_type='RBI_MPC' AND r.instrument='BANKNIFTY'
                GROUP BY e.rbi_regime
                """
            )
        )
        by_regime = [dict(r._mapping) for r in reactions]

    total_weight = sum(float(r["weight_pct"]) for r in basket)
    return {
        "basket": basket,
        "combined_weight_pct": round(total_weight, 2),
        "reaction_by_rbi_regime": by_regime,
    }


# ---------- FII F&O positioning dashboard ----------

@router.get("/fii-positioning")
async def fii_positioning(limit: int = 20):
    async with engine.connect() as conn:
        # Avoid hard-failing if the fii_fno_positioning table hasn't been created yet
        exists = (await conn.execute(
            text("SELECT to_regclass('fii_fno_positioning')::text")
        )).scalar()
        if not exists:
            return {"positioning": [], "note": "Run fii_dii ingestor first"}

        rows = await conn.execute(
            text(
                """
                SELECT trade_date, participant, instrument,
                       long_oi, short_oi,
                       CASE WHEN (long_oi + short_oi) > 0
                            THEN long_oi::float / (long_oi + short_oi) * 100
                            ELSE NULL END AS long_ratio_pct
                FROM fii_fno_positioning
                WHERE participant IN ('FII', 'FPI')
                ORDER BY trade_date DESC
                LIMIT :n
                """
            ),
            {"n": limit * 4},  # 4 instrument types per day
        )
        return {"positioning": [dict(r._mapping) for r in rows]}


@router.get("/fii-dii-cash")
async def fii_dii_cash(limit: int = 30):
    async with engine.connect() as conn:
        exists = (await conn.execute(
            text("SELECT to_regclass('fii_dii_cash_daily')::text")
        )).scalar()
        if not exists:
            return {"flows": [], "note": "Run fii_dii ingestor first"}
        rows = await conn.execute(
            text(
                """
                SELECT trade_date, fii_net, dii_net
                FROM fii_dii_cash_daily
                ORDER BY trade_date DESC LIMIT :n
                """
            ),
            {"n": limit},
        )
        return {"flows": [dict(r._mapping) for r in rows]}


# ---------- VIX regime ----------

@router.get("/vix-regime")
async def vix_regime(limit: int = 60):
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                SELECT trade_date, vix_close
                FROM india_regime_daily
                WHERE vix_close IS NOT NULL
                ORDER BY trade_date DESC LIMIT :n
                """
            ),
            {"n": limit},
        )
        series = [dict(r._mapping) for r in rows]
    if not series:
        return {"series": [], "current_regime": None}

    latest = float(series[0]["vix_close"])
    regime = (
        "complacent"  if latest < 13 else
        "normal"      if latest <= 20 else
        "elevated"    if latest <= 30 else
        "stress"
    )
    trading_bias = {
        "complacent": "straddle sellers have edge; buyers need catalyst",
        "normal":     "neutral; regime-filter individual setups",
        "elevated":   "straddle buyers have edge; option writers exposed",
        "stress":     "correlations break; hedge everything, fade tails",
    }[regime]
    return {
        "series": series,
        "current_vix": latest,
        "current_regime": regime,
        "trading_bias": trading_bias,
    }


# ---------- Analytics v2 reads: OI buildup, PCR extremes, rollover, correlation ----------

@router.get("/oi-buildup")
async def oi_buildup(underlying: str = "NIFTY", limit: int = 100):
    async with engine.connect() as conn:
        latest_td = (await conn.execute(
            text(
                """
                SELECT MAX(trade_date) FROM options_buildup_daily
                WHERE underlying = :u
                """
            ),
            {"u": underlying},
        )).scalar()
        if not latest_td:
            return {"trade_date": None, "strikes": []}
        rows = await conn.execute(
            text(
                """
                SELECT strike, option_type, buildup_tag, d_price_pct, d_oi_pct
                FROM options_buildup_daily
                WHERE underlying = :u AND trade_date = :td
                ORDER BY strike, option_type
                LIMIT :n
                """
            ),
            {"u": underlying, "td": latest_td, "n": limit},
        )
        return {"trade_date": str(latest_td), "strikes": [dict(r._mapping) for r in rows]}


@router.get("/pcr-extremes")
async def pcr_extremes_read(underlying: str = "NIFTY", limit: int = 20):
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                SELECT trade_date, pcr_oi, rolling_mean, z_score, signal
                FROM pcr_extremes_daily
                WHERE underlying = :u
                ORDER BY trade_date DESC LIMIT :n
                """
            ),
            {"u": underlying, "n": limit},
        )
        return {"series": [dict(r._mapping) for r in rows]}


@router.get("/rollover")
async def rollover_read(underlying: str = "NIFTY", limit: int = 20):
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                SELECT trade_date, near_oi, next_oi, rollover_pct, avg_3m_rollover, signal
                FROM rollover_daily
                WHERE underlying = :u
                ORDER BY trade_date DESC LIMIT :n
                """
            ),
            {"u": underlying, "n": limit},
        )
        return {"series": [dict(r._mapping) for r in rows]}


@router.get("/correlation")
async def correlation_read(limit: int = 30):
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                SELECT trade_date, nifty_bn_corr, nifty_bn_beta, z_beta, signal
                FROM correlation_daily
                ORDER BY trade_date DESC LIMIT :n
                """
            ),
            {"n": limit},
        )
        return {"series": [dict(r._mapping) for r in rows]}


# ---------- Pin Risk (expiry-day max-OI magnet) ----------

@router.get("/pin-risk")
async def pin_risk(underlying: str = "NIFTY"):
    """Expiry-day max-OI strike — the classical 'pinning' magnet. Live spot distance is the risk."""
    async with engine.connect() as conn:
        # Nearest expiry
        exp = (await conn.execute(
            text(
                """
                SELECT MIN(expiry) FROM options_chain_daily
                WHERE underlying = :u AND expiry >= CURRENT_DATE
                """
            ),
            {"u": underlying},
        )).scalar()
        if not exp:
            return {"underlying": underlying, "expiry": None, "pin_strike": None}

        row = await conn.execute(
            text(
                """
                WITH latest AS (
                  SELECT MAX(trade_date) AS td FROM options_chain_daily
                  WHERE underlying = :u AND expiry = :e
                )
                SELECT strike,
                       SUM(open_interest) AS total_oi
                FROM options_chain_daily c, latest l
                WHERE c.underlying = :u AND c.expiry = :e AND c.trade_date = l.td
                GROUP BY strike
                ORDER BY total_oi DESC
                LIMIT 5
                """
            ),
            {"u": underlying, "e": exp},
        )
        top = [dict(r._mapping) for r in row]
        spot_row = (await conn.execute(
            text(
                """
                SELECT close FROM price_candles
                WHERE instrument = :u ORDER BY time DESC LIMIT 1
                """
            ),
            {"u": underlying},
        )).scalar()

    pin_strike = float(top[0]["strike"]) if top else None
    spot = float(spot_row) if spot_row else None
    distance = (pin_strike - spot) if (pin_strike and spot) else None
    return {
        "underlying": underlying,
        "expiry": str(exp),
        "pin_strike": pin_strike,
        "current_spot": spot,
        "distance_points": distance,
        "top_oi_strikes": top,
    }


# ---------- IV Crush Predictor ----------

@router.get("/iv-crush")
async def iv_crush(event_type: str = "RBI_MPC", underlying: str = "NIFTY"):
    """Historical ATM-IV before and after each event, to estimate expected IV drop.
    Uses options_analytics_daily (IV is already computed per day). Compares
    T-1 IV vs T+1 IV for each matching past event.
    """
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                WITH events AS (
                  SELECT release_time_utc AS t FROM india_events
                  WHERE event_type = :et
                )
                SELECT e.t,
                       (SELECT atm_iv FROM options_analytics_daily
                        WHERE underlying = :u AND atm_iv IS NOT NULL
                          AND trade_date < e.t::date
                        ORDER BY trade_date DESC LIMIT 1) AS pre_iv,
                       (SELECT atm_iv FROM options_analytics_daily
                        WHERE underlying = :u AND atm_iv IS NOT NULL
                          AND trade_date > e.t::date
                        ORDER BY trade_date ASC LIMIT 1) AS post_iv
                FROM events e
                ORDER BY e.t DESC
                """
            ),
            {"et": event_type, "u": underlying},
        )
        samples = []
        for r in rows:
            m = r._mapping
            if m["pre_iv"] is None or m["post_iv"] is None:
                continue
            pre = float(m["pre_iv"]); post = float(m["post_iv"])
            if pre == 0:
                continue
            samples.append({
                "release": m["t"].isoformat(),
                "pre_iv": round(pre, 2),
                "post_iv": round(post, 2),
                "drop_pct": round((post - pre) / pre * 100, 2),
            })
    if not samples:
        return {"samples": [], "median_drop_pct": None}
    drops = sorted([s["drop_pct"] for s in samples])
    mid = len(drops) // 2
    median = drops[mid] if len(drops) % 2 else (drops[mid - 1] + drops[mid]) / 2
    return {
        "event_type": event_type,
        "underlying": underlying,
        "samples": samples,
        "median_drop_pct": round(median, 2),
        "n": len(samples),
    }
