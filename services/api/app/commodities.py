"""
Commodities API surface — daily-window reactions across 6 instruments
(WTI, BRENT, GOLD, SILVER, COPPER, NATGAS), regime-tagged and
surprise-bucketed.

Endpoints:
  GET /commodities/instruments           — list registry
  GET /commodities/events/by-type        — counts per event_type with commodity reactions
  GET /commodities/reactions/summary     — aggregate stats for one (event_type, instrument)
  GET /commodities/reactions/by-regime   — regime comparison
  GET /commodities/reactions/by-instrument — cross-instrument for one event type
  GET /commodities/events                — list events with instrument-hint filter
  GET /commodities/event-stats           — pre-aggregated commodity_event_stats read
  GET /commodities/cross-asset           — DXY / real-yield / spots at event time
  GET /commodities/china-macro           — latest China PMI/CPI/IP snapshot + series
  GET /commodities/lme-stocks            — metal warehouse stocks series
  GET /commodities/validation            — the two "must-pass" narrative tables
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy import text

from .db import engine

router = APIRouter(prefix="/commodities", tags=["commodities"])


@router.get("/instruments")
async def list_instruments():
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT symbol, display_name, asset_class, reaction_unit,
                   fred_series_id, data_source
            FROM commodity_instruments
            ORDER BY asset_class, symbol
        """))
        return {"instruments": [dict(r._mapping) for r in rows]}


@router.get("/events/by-type")
async def events_by_type():
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT e.event_type, COUNT(DISTINCT cer.event_id) AS n,
                   MIN(e.release_time_utc) AS earliest,
                   MAX(e.release_time_utc) AS latest
            FROM commodity_event_reactions cer
            JOIN economic_events e ON e.event_id = cer.event_id
            GROUP BY e.event_type
            ORDER BY n DESC
        """))
        return {"events": [dict(r._mapping) for r in rows]}


@router.get("/reactions/summary")
async def reactions_summary(
    event_type: str,
    instrument: str,
    regime: str | None = None,
    surprise: str | None = None,
):
    sql = """
        SELECT
          COUNT(*)                                                           AS sample_size,
          AVG(cer.d0_move_pct)                                               AS avg_d0_move_pct,
          AVG(cer.d1_move_pct)                                               AS avg_d1_move_pct,
          AVG(cer.d3_move_pct)                                               AS avg_d3_move_pct,
          AVG(cer.d5_move_pct)                                               AS avg_d5_move_pct,
          AVG(ABS(cer.d1_move_pct))                                          AS avg_abs_d1_pct,
          AVG(cer.lead_up_drift_5d_pct)                                      AS avg_drift_5d_pct,
          AVG(CASE WHEN cer.directional_hold_d1 THEN 1.0 ELSE 0.0 END) * 100 AS hold_d1_pct,
          AVG(CASE WHEN cer.directional_hold_d3 THEN 1.0 ELSE 0.0 END) * 100 AS hold_d3_pct,
          AVG(CASE WHEN cer.directional_hold_d5 THEN 1.0 ELSE 0.0 END) * 100 AS hold_d5_pct,
          AVG(cer.max_drawdown_pct)                                          AS avg_max_dd_pct,
          MIN(e.release_time_utc)                                            AS first_release,
          MAX(e.release_time_utc)                                            AS last_release
        FROM commodity_event_reactions cer
        JOIN economic_events e ON e.event_id = cer.event_id
        WHERE e.event_type = :et AND cer.instrument = :inst
    """
    params: dict = {"et": event_type, "inst": instrument}
    if regime:
        sql += " AND e.fed_regime = :regime"
        params["regime"] = regime
    if surprise == "positive":
        sql += " AND e.surprise_raw > 0"
    elif surprise == "negative":
        sql += " AND e.surprise_raw < 0"
    async with engine.connect() as conn:
        row = (await conn.execute(text(sql), params)).one()
    return {
        "event_type": event_type,
        "instrument": instrument,
        "regime":     regime or "all",
        "surprise":   surprise or "all",
        **{k: (float(v) if v is not None and hasattr(v, "__float__") else v)
           for k, v in dict(row._mapping).items()},
    }


@router.get("/reactions/by-regime")
async def reactions_by_regime(event_type: str, instrument: str):
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT
              COALESCE(e.fed_regime, 'untagged') AS regime,
              COUNT(*)                            AS n,
              AVG(cer.d1_move_pct)                AS avg_d1_move_pct,
              AVG(cer.d5_move_pct)                AS avg_d5_move_pct,
              AVG(CASE WHEN cer.directional_hold_d1 THEN 1.0 ELSE 0.0 END) * 100 AS hold_d1_pct,
              AVG(CASE WHEN cer.directional_hold_d5 THEN 1.0 ELSE 0.0 END) * 100 AS hold_d5_pct,
              AVG(cer.max_drawdown_pct)           AS avg_max_dd_pct
            FROM commodity_event_reactions cer
            JOIN economic_events e ON e.event_id = cer.event_id
            WHERE e.event_type = :et AND cer.instrument = :inst
            GROUP BY e.fed_regime
            ORDER BY n DESC
        """), {"et": event_type, "inst": instrument})
    return {
        "event_type": event_type, "instrument": instrument,
        "by_regime": [dict(r._mapping) for r in rows],
    }


@router.get("/reactions/by-instrument")
async def reactions_by_instrument(event_type: str, regime: str | None = None):
    """Cross-instrument view of one event — who reacts most?"""
    sql = """
        SELECT cer.instrument,
               COUNT(*)                 AS n,
               AVG(cer.d1_move_pct)     AS avg_d1_move_pct,
               AVG(cer.d5_move_pct)     AS avg_d5_move_pct,
               AVG(ABS(cer.d1_move_pct)) AS avg_abs_d1_pct,
               AVG(CASE WHEN cer.directional_hold_d5 THEN 1.0 ELSE 0.0 END) * 100 AS hold_d5_pct
        FROM commodity_event_reactions cer
        JOIN economic_events e ON e.event_id = cer.event_id
        WHERE e.event_type = :et
    """
    params: dict = {"et": event_type}
    if regime:
        sql += " AND e.fed_regime = :regime"
        params["regime"] = regime
    sql += " GROUP BY cer.instrument ORDER BY avg_abs_d1_pct DESC NULLS LAST"
    async with engine.connect() as conn:
        rows = await conn.execute(text(sql), params)
    return {
        "event_type": event_type,
        "regime":     regime or "all",
        "by_instrument": [dict(r._mapping) for r in rows],
    }


@router.get("/events")
async def list_events(event_type: str, limit: int = 50, offset: int = 0):
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT e.event_id::text AS event_id, e.event_type, e.country,
                   e.release_time_utc, e.actual, e.surprise_raw, e.fed_regime,
                   ced.instrument_hint, ced.opec_decision, ced.inventory_units,
                   ced.inventory_unit
            FROM economic_events e
            LEFT JOIN commodity_event_detail ced ON ced.event_id = e.event_id
            WHERE e.event_type = :et
            ORDER BY e.release_time_utc DESC
            LIMIT :lim OFFSET :off
        """), {"et": event_type, "lim": limit, "off": offset})
        return {"events": [dict(r._mapping) for r in rows]}


@router.get("/event-stats")
async def event_stats(
    event_type: str,
    instrument: str | None = None,
    regime: str = "ALL",
    surprise_dir: int = 99,
):
    sql = """
        SELECT event_type, regime, surprise_dir, instrument, n_samples,
               avg_d1_move_pct, avg_d5_move_pct, median_d1_pct, median_d5_pct,
               up_rate_d1_pct, up_rate_d5_pct, avg_abs_d1_pct
        FROM commodity_event_stats
        WHERE event_type = :et AND regime = :reg AND surprise_dir = :sd
    """
    params: dict = {"et": event_type, "reg": regime, "sd": surprise_dir}
    if instrument:
        sql += " AND instrument = :inst"
        params["inst"] = instrument
    sql += " ORDER BY avg_abs_d1_pct DESC"
    async with engine.connect() as conn:
        rows = await conn.execute(text(sql), params)
    return {
        "event_type": event_type, "regime": regime, "surprise_dir": surprise_dir,
        "stats": [dict(r._mapping) for r in rows],
    }


@router.get("/cross-asset")
async def cross_asset(event_id: str):
    """DXY / real-yield / spot snapshot for one event (if populated)."""
    async with engine.connect() as conn:
        row = (await conn.execute(text("""
            SELECT dxy_level, us_10y_nominal, us_10y_real, wti_spot, brent_spot,
                   gold_spot, copper_spot, natgas_spot
            FROM commodity_context
            WHERE event_id = :id
        """), {"id": event_id})).first()
    if not row:
        return {"event_id": event_id, "context": None}
    return {"event_id": event_id, "context": dict(row._mapping)}


@router.get("/china-macro")
async def china_macro(days: int = 365):
    async with engine.connect() as conn:
        latest = (await conn.execute(text("""
            SELECT trade_date, pmi_mfg, pmi_nonmfg, cpi_yoy, ind_prod_yoy
            FROM china_macro_daily
            WHERE pmi_mfg IS NOT NULL OR cpi_yoy IS NOT NULL OR ind_prod_yoy IS NOT NULL
            ORDER BY trade_date DESC
            LIMIT 1
        """))).first()
        series = await conn.execute(text("""
            SELECT trade_date, pmi_mfg, cpi_yoy, ind_prod_yoy
            FROM china_macro_daily
            WHERE trade_date >= CURRENT_DATE - make_interval(days => :n)
            ORDER BY trade_date
        """), {"n": days})
    latest_map = dict(latest._mapping) if latest else None
    return {
        "latest":  latest_map,
        "series":  [dict(r._mapping) for r in series],
        "verdict": _china_verdict(latest_map),
    }


def _china_verdict(latest: dict | None) -> str:
    if not latest:
        return "unknown"
    pmi = latest.get("pmi_mfg")
    if pmi is None:
        return "unknown"
    if pmi >= 52:
        return "expansion_strong"
    if pmi >= 50:
        return "expansion"
    if pmi >= 48:
        return "contraction_mild"
    return "contraction"


@router.get("/lme-stocks")
async def lme_stocks(metal: str = "COPPER", days: int = 365):
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT trade_date, metal, tonnes_total, tonnes_on_warrant, tonnes_cancelled
            FROM lme_stocks_daily
            WHERE metal = :m AND trade_date >= CURRENT_DATE - make_interval(days => :n)
            ORDER BY trade_date
        """), {"m": metal.upper(), "n": days})
        return {"metal": metal.upper(),
                "series": [dict(r._mapping) for r in rows]}


@router.get("/validation")
async def validation_tables():
    """
    The two must-pass narrative tables that anchor the commodities pitch:
    (1) GOLD × CORE_CPI split by Fed regime  — real-yield channel story
    (2) WTI  × EIA_CRUDE_STOCKS split by surprise direction — supply shock story
    Plus a summary of every instrument × primary-event pair so caller can
    render the rest of the grid without extra round-trips.
    """
    async with engine.connect() as conn:
        gold_cpi = await conn.execute(text("""
            SELECT COALESCE(e.fed_regime, 'untagged') AS regime,
                   COUNT(*)                            AS n,
                   AVG(cer.d1_move_pct)                AS avg_d1_move_pct,
                   AVG(cer.d5_move_pct)                AS avg_d5_move_pct,
                   AVG(CASE WHEN cer.directional_hold_d5 THEN 1.0 ELSE 0.0 END) * 100 AS hold_d5_pct
            FROM commodity_event_reactions cer
            JOIN economic_events e ON e.event_id = cer.event_id
            WHERE e.event_type = 'CORE_CPI' AND cer.instrument = 'GOLD'
            GROUP BY e.fed_regime
            ORDER BY n DESC
        """))
        wti_eia = await conn.execute(text("""
            SELECT CASE
                    WHEN e.surprise_raw > 0 THEN 'build_bigger_than_prior'
                    WHEN e.surprise_raw < 0 THEN 'draw_or_smaller_build'
                    ELSE 'flat'
                   END AS surprise_bucket,
                   COUNT(*)             AS n,
                   AVG(cer.d1_move_pct) AS avg_d1_move_pct,
                   AVG(cer.d5_move_pct) AS avg_d5_move_pct,
                   AVG(CASE WHEN cer.directional_hold_d5 THEN 1.0 ELSE 0.0 END) * 100 AS hold_d5_pct
            FROM commodity_event_reactions cer
            JOIN economic_events e ON e.event_id = cer.event_id
            WHERE e.event_type = 'EIA_CRUDE_STOCKS' AND cer.instrument = 'WTI'
            GROUP BY surprise_bucket
            ORDER BY n DESC
        """))
        wti_opec = await conn.execute(text("""
            SELECT COALESCE(ced.opec_decision, 'unknown') AS decision,
                   COUNT(*)             AS n,
                   AVG(cer.d1_move_pct) AS avg_d1_move_pct,
                   AVG(cer.d5_move_pct) AS avg_d5_move_pct,
                   AVG(ABS(cer.d1_move_pct)) AS avg_abs_d1_pct,
                   AVG(CASE WHEN cer.directional_hold_d5 THEN 1.0 ELSE 0.0 END) * 100 AS hold_d5_pct
            FROM commodity_event_reactions cer
            JOIN economic_events e ON e.event_id = cer.event_id
            LEFT JOIN commodity_event_detail ced ON ced.event_id = e.event_id
            WHERE e.event_type = 'OPEC_DECISION' AND cer.instrument = 'WTI'
            GROUP BY ced.opec_decision
            ORDER BY decision
        """))
        grid = await conn.execute(text("""
            SELECT e.event_type, cer.instrument,
                   COUNT(*)                    AS n,
                   AVG(cer.d1_move_pct)         AS avg_d1_move_pct,
                   AVG(ABS(cer.d1_move_pct))   AS avg_abs_d1_pct,
                   AVG(cer.d5_move_pct)         AS avg_d5_move_pct
            FROM commodity_event_reactions cer
            JOIN economic_events e ON e.event_id = cer.event_id
            GROUP BY e.event_type, cer.instrument
            HAVING COUNT(*) >= 5
            ORDER BY e.event_type, avg_abs_d1_pct DESC
        """))
    return {
        "gold_cpi_by_regime":     [dict(r._mapping) for r in gold_cpi],
        "wti_eia_by_surprise":    [dict(r._mapping) for r in wti_eia],
        "wti_opec_by_decision":   [dict(r._mapping) for r in wti_opec],
        "coverage_grid":          [dict(r._mapping) for r in grid],
    }


@router.get("/reaction")
async def get_reaction(event_id: str, instrument: str):
    async with engine.connect() as conn:
        row = (await conn.execute(text("""
            SELECT pre_close, d0_close, d1_close, d3_close, d5_close,
                   d0_move_pct, d1_move_pct, d3_move_pct, d5_move_pct,
                   lead_up_drift_5d_pct, initial_direction,
                   directional_hold_d1, directional_hold_d3, directional_hold_d5,
                   max_drawdown_pct, resolution_direction
            FROM commodity_event_reactions
            WHERE event_id = :id AND instrument = :inst
        """), {"id": event_id, "inst": instrument.upper()})).first()
    if not row:
        raise HTTPException(404, "commodity reaction not found")
    return dict(row._mapping)
