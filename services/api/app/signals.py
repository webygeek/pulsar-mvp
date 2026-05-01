"""
Signals API — surprise-vs-consensus reactions, cross-asset chains,
calibrated probability forecasts, and Brier calibration tracking.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy import text

from .db import engine

router = APIRouter(prefix="/signals", tags=["signals"])


# ---------- Surprise buckets (reactions sliced by consensus z) ----------

_BUCKET_BOUNDS = {
    "very_neg": (None, -1.0),
    "neg":      (-1.0, -0.3),
    "neutral":  (-0.3,  0.3),
    "pos":      ( 0.3,  1.0),
    "very_pos": ( 1.0, None),
}


@router.get("/surprise-buckets")
async def surprise_buckets(event_type: str, instrument: str):
    """Slice reaction stats by surprise z bucket. Uses consensus z when available,
    falls back to trailing-12 proxy norm. Helps see how reactions scale with surprise."""
    sql = """
      WITH cohort AS (
        SELECT
          CASE
            WHEN COALESCE(e.surprise_z_consensus, e.surprise_norm) <  -1.0 THEN 'very_neg'
            WHEN COALESCE(e.surprise_z_consensus, e.surprise_norm) <  -0.3 THEN 'neg'
            WHEN COALESCE(e.surprise_z_consensus, e.surprise_norm) <   0.3 THEN 'neutral'
            WHEN COALESCE(e.surprise_z_consensus, e.surprise_norm) <   1.0 THEN 'pos'
            WHEN COALESCE(e.surprise_z_consensus, e.surprise_norm) IS NOT NULL THEN 'very_pos'
            ELSE 'unknown'
          END AS bucket,
          CASE WHEN e.surprise_z_consensus IS NOT NULL THEN 'consensus' ELSE 'proxy' END AS src,
          r.spike_pips, r.initial_direction, r.directional_hold_60,
          r.directional_hold_240, r.reversion_minute, r.max_drawdown_pips
        FROM event_reactions r
        JOIN economic_events e ON e.event_id = r.event_id
        WHERE e.event_type = :et AND r.instrument = :inst
      )
      SELECT bucket,
             COUNT(*)                                                          AS n,
             AVG(CASE WHEN src = 'consensus' THEN 1.0 ELSE 0.0 END) * 100      AS pct_consensus_backed,
             AVG(spike_pips)                                                   AS avg_spike_pips,
             AVG(max_drawdown_pips)                                            AS avg_max_dd_pips,
             AVG(CASE WHEN initial_direction =  1 THEN 1.0 ELSE 0.0 END) * 100 AS pct_up,
             AVG(CASE WHEN directional_hold_60  THEN 1.0 ELSE 0.0 END) * 100   AS hold_60_pct,
             AVG(CASE WHEN directional_hold_240 THEN 1.0 ELSE 0.0 END) * 100   AS hold_240_pct,
             AVG(CASE WHEN reversion_minute IS NOT NULL THEN 1.0 ELSE 0.0 END) * 100 AS reversion_rate_pct
      FROM cohort
      GROUP BY bucket
      ORDER BY CASE bucket
                 WHEN 'very_neg' THEN 1 WHEN 'neg' THEN 2 WHEN 'neutral' THEN 3
                 WHEN 'pos' THEN 4 WHEN 'very_pos' THEN 5 ELSE 6 END
    """
    async with engine.connect() as conn:
        rows = (await conn.execute(text(sql), {"et": event_type, "inst": instrument})).all()
    return {
        "event_type": event_type,
        "instrument": instrument,
        "buckets": [dict(r._mapping) for r in rows],
        "bucket_bounds": _BUCKET_BOUNDS,
    }


# ---------- Cross-asset chain ----------

@router.get("/cross-asset/chain")
async def cross_asset_chain(event_type: str, surprise_dir: int = 1):
    """Return the downstream cross-asset chain for an event_type. surprise_dir =
    +1 for positive surprise, -1 for negative. The expected_direction in each
    edge is multiplied by surprise_dir so it reflects the actual expected move."""
    if surprise_dir not in (-1, 1):
        raise HTTPException(400, "surprise_dir must be -1 or 1")
    async with engine.connect() as conn:
        rows = (await conn.execute(text("""
          SELECT downstream_instrument, expected_direction, magnitude_avg,
                 magnitude_unit, confidence, sample_size, source, notes,
                 computed_at
          FROM cross_asset_chains
          WHERE event_type = :et
          ORDER BY confidence DESC NULLS LAST
        """), {"et": event_type})).all()

    edges = []
    for r in rows:
        m = dict(r._mapping)
        m["expected_direction"] = int(m["expected_direction"]) * surprise_dir
        edges.append(m)

    # Prefer empirical when sample_size >= 8 + confidence >= 0.65
    chosen: dict[str, dict] = {}
    for e in edges:
        key = e["downstream_instrument"]
        prev = chosen.get(key)
        emp_strong = (e["source"] == "empirical"
                      and (e["sample_size"] or 0) >= 8
                      and float(e["confidence"] or 0) >= 0.65)
        if prev is None:
            chosen[key] = e
            continue
        prev_emp_strong = (prev["source"] == "empirical"
                           and (prev["sample_size"] or 0) >= 8
                           and float(prev["confidence"] or 0) >= 0.65)
        if emp_strong and not prev_emp_strong:
            chosen[key] = e

    return {
        "event_type": event_type,
        "surprise_dir": surprise_dir,
        "chain": list(chosen.values()),
        "all_edges": edges,
    }


# ---------- Probability forecast (cohort-derived, live) ----------

@router.get("/probability")
async def probability(
    event_type: str,
    instrument: str,
    surprise_z: float | None = None,
    regime: str | None = None,
):
    """Live cohort-derived probabilities for the next print of (event_type)
    on (instrument), conditional on the trader's pre-release surprise estimate
    and (optionally) the prevailing regime.

    Returns P(spike>30), P(spike>50), P(hold_60), P(reverts_60), P(dir_up).
    Cohort uses the same bucket logic as the calibrator so live and
    backtested forecasts are comparable.
    """
    bucket = None
    if surprise_z is not None:
        if surprise_z < -1.0:   bucket = "very_neg"
        elif surprise_z < -0.3: bucket = "neg"
        elif surprise_z <  0.3: bucket = "neutral"
        elif surprise_z <  1.0: bucket = "pos"
        else:                   bucket = "very_pos"

    bounds_clause = ""
    params = {"et": event_type, "inst": instrument}
    if bucket:
        lo, hi = _BUCKET_BOUNDS[bucket]
        z_expr = "COALESCE(e.surprise_z_consensus, e.surprise_norm)"
        parts = []
        if lo is not None:
            parts.append(f"{z_expr} >= :lo")
            params["lo"] = lo
        if hi is not None:
            parts.append(f"{z_expr} <  :hi")
            params["hi"] = hi
        if parts:
            bounds_clause = " AND " + " AND ".join(parts)
    regime_clause = ""
    if regime:
        regime_clause = " AND e.fed_regime = :regime"
        params["regime"] = regime

    sql = f"""
      SELECT
        COUNT(*) AS n,
        AVG(CASE WHEN ABS(r.spike_pips) > 30 THEN 1.0 ELSE 0.0 END)        AS p_spike_gt_30,
        AVG(CASE WHEN ABS(r.spike_pips) > 50 THEN 1.0 ELSE 0.0 END)        AS p_spike_gt_50,
        AVG(CASE WHEN r.directional_hold_60  THEN 1.0 ELSE 0.0 END)        AS p_hold_60,
        AVG(CASE WHEN r.reversion_minute IS NOT NULL AND r.reversion_minute < 60
                 THEN 1.0 ELSE 0.0 END)                                    AS p_reverts_60,
        AVG(CASE WHEN r.initial_direction = 1 THEN 1.0 ELSE 0.0 END)       AS p_dir_up
      FROM event_reactions r
      JOIN economic_events e ON e.event_id = r.event_id
      WHERE e.event_type = :et AND r.instrument = :inst
        {regime_clause} {bounds_clause}
    """
    async with engine.connect() as conn:
        row = (await conn.execute(text(sql), params)).one()
    m = dict(row._mapping)
    n = int(m["n"] or 0)
    out = {
        "event_type": event_type,
        "instrument": instrument,
        "surprise_z": surprise_z,
        "surprise_bucket": bucket,
        "regime": regime,
        "cohort_size": n,
        "well_powered": n >= 8,
        "probabilities": {
            k.replace("p_", ""): (round(float(v), 4) if v is not None else None)
            for k, v in m.items() if k.startswith("p_")
        },
    }
    return out


# ---------- Calibration tracking (Brier over time) ----------

@router.get("/calibration")
async def calibration(metric: str | None = None, instrument: str | None = None):
    """Aggregate Brier scores from probability_forecasts. Lower = better
    calibration. A degenerate model that always predicts 0.5 has Brier 0.25;
    a perfect oracle has 0. Filter by metric and/or instrument."""
    sql = """
      SELECT pf.metric,
             pf.instrument,
             COUNT(*)                AS n,
             AVG(pf.brier_score)     AS avg_brier,
             AVG(pf.predicted_prob)  AS avg_predicted,
             AVG(pf.actual_outcome)  AS avg_actual,
             MIN(pf.scored_at)       AS first_scored,
             MAX(pf.scored_at)       AS last_scored
      FROM probability_forecasts pf
      WHERE pf.brier_score IS NOT NULL
    """
    params: dict = {}
    if metric:
        sql += " AND pf.metric = :metric"
        params["metric"] = metric
    if instrument:
        sql += " AND pf.instrument = :inst"
        params["inst"] = instrument
    sql += " GROUP BY pf.metric, pf.instrument ORDER BY pf.metric, pf.instrument"

    async with engine.connect() as conn:
        rows = (await conn.execute(text(sql), params)).all()
    return {
        "metric": metric,
        "instrument": instrument,
        "rows": [dict(r._mapping) for r in rows],
        "interpretation": {
            "perfect_oracle": 0.0,
            "always_50_50": 0.25,
            "lower_is_better": True,
        },
    }


@router.get("/calibration/reliability")
async def reliability_diagram(metric: str, instrument: str, bins: int = 10):
    """Reliability diagram: bucket forecasts by predicted probability and
    return the empirical frequency in each bucket. A well-calibrated model
    sits on the y=x diagonal."""
    if bins < 2 or bins > 50:
        raise HTTPException(400, "bins must be 2..50")
    width = 1.0 / bins
    sql = """
      SELECT FLOOR(pf.predicted_prob / :w)::int AS bin,
             COUNT(*)                AS n,
             AVG(pf.predicted_prob)  AS pred_mid,
             AVG(pf.actual_outcome)  AS empirical_freq,
             AVG(pf.brier_score)     AS avg_brier
      FROM probability_forecasts pf
      WHERE pf.metric = :metric AND pf.instrument = :inst
        AND pf.brier_score IS NOT NULL
      GROUP BY bin
      ORDER BY bin
    """
    async with engine.connect() as conn:
        rows = (await conn.execute(
            text(sql), {"w": width, "metric": metric, "inst": instrument}
        )).all()
    return {
        "metric": metric,
        "instrument": instrument,
        "bin_width": width,
        "bins": [dict(r._mapping) for r in rows],
    }
