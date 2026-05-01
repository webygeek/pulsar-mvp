"""
Calibrated probability layer + Brier score tracking.

For every (event, instrument) with a known reaction, we record cohort-derived
probability forecasts and the actual binary outcome — strictly out-of-sample
(cohort = prior events only, no lookahead). The Brier score = (p - actual)^2
lets us monitor whether our probabilities are well-calibrated over time.

Metrics scored per (event, instrument):
  spike_gt_30   P(|spike| > 30 pips)              threshold = 30
  spike_gt_50   P(|spike| > 50 pips)              threshold = 50
  hold_60       P(directional_hold_60 = TRUE)
  reverts_60    P(reversion_minute < 60)
  dir_up        P(initial_direction = +1)

Cohort filter (matched on the target event):
  - same event_type
  - same fed_regime (when target has one)
  - same surprise bucket (using consensus z when present, else proxy norm)
  - release_time strictly before the target event
  - cohort size >= MIN_COHORT (else the forecast is skipped)
"""

import asyncio
import os
from typing import Optional

import asyncpg

DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
MIN_COHORT = 8


def _bucket(z: Optional[float]) -> Optional[str]:
    if z is None:
        return None
    if z < -1.0:   return "very_neg"
    if z < -0.3:   return "neg"
    if z <  0.3:   return "neutral"
    if z <  1.0:   return "pos"
    return "very_pos"


_BUCKET_BOUNDS = {
    "very_neg": (None, -1.0),
    "neg":      (-1.0, -0.3),
    "neutral":  (-0.3,  0.3),
    "pos":      ( 0.3,  1.0),
    "very_pos": ( 1.0, None),
}

# Cohort SQL templates per metric. Each returns one row with (n, p_hat).
# {bucket_clause} substituted at query time. Time filter "< $ts" applied as $3.
_METRIC_SQL = {
    "spike_gt_30": """
        SELECT COUNT(*) AS n,
               AVG(CASE WHEN ABS(r.spike_pips) > 30 THEN 1.0 ELSE 0.0 END) AS p_hat
        FROM event_reactions r
        JOIN economic_events e ON e.event_id = r.event_id
        WHERE e.event_type = $1 AND r.instrument = $2
          AND e.release_time_utc < $3
          {regime_clause} {bucket_clause}
    """,
    "spike_gt_50": """
        SELECT COUNT(*) AS n,
               AVG(CASE WHEN ABS(r.spike_pips) > 50 THEN 1.0 ELSE 0.0 END) AS p_hat
        FROM event_reactions r
        JOIN economic_events e ON e.event_id = r.event_id
        WHERE e.event_type = $1 AND r.instrument = $2
          AND e.release_time_utc < $3
          {regime_clause} {bucket_clause}
    """,
    "hold_60": """
        SELECT COUNT(*) AS n,
               AVG(CASE WHEN r.directional_hold_60 THEN 1.0 ELSE 0.0 END) AS p_hat
        FROM event_reactions r
        JOIN economic_events e ON e.event_id = r.event_id
        WHERE e.event_type = $1 AND r.instrument = $2
          AND e.release_time_utc < $3
          {regime_clause} {bucket_clause}
    """,
    "reverts_60": """
        SELECT COUNT(*) AS n,
               AVG(CASE WHEN r.reversion_minute IS NOT NULL AND r.reversion_minute < 60
                        THEN 1.0 ELSE 0.0 END) AS p_hat
        FROM event_reactions r
        JOIN economic_events e ON e.event_id = r.event_id
        WHERE e.event_type = $1 AND r.instrument = $2
          AND e.release_time_utc < $3
          {regime_clause} {bucket_clause}
    """,
    "dir_up": """
        SELECT COUNT(*) AS n,
               AVG(CASE WHEN r.initial_direction = 1 THEN 1.0 ELSE 0.0 END) AS p_hat
        FROM event_reactions r
        JOIN economic_events e ON e.event_id = r.event_id
        WHERE e.event_type = $1 AND r.instrument = $2
          AND e.release_time_utc < $3
          {regime_clause} {bucket_clause}
    """,
}

_METRIC_THRESHOLDS = {
    "spike_gt_30": 30.0,
    "spike_gt_50": 50.0,
    "hold_60":     None,
    "reverts_60":  None,
    "dir_up":      None,
}


def _outcome(metric: str, r: asyncpg.Record) -> Optional[int]:
    s = r["spike_pips"]
    if metric == "spike_gt_30":
        return None if s is None else int(abs(float(s)) > 30)
    if metric == "spike_gt_50":
        return None if s is None else int(abs(float(s)) > 50)
    if metric == "hold_60":
        return None if r["directional_hold_60"] is None else int(r["directional_hold_60"])
    if metric == "reverts_60":
        rm = r["reversion_minute"]
        return int(rm is not None and rm < 60)
    if metric == "dir_up":
        return None if r["initial_direction"] is None else int(r["initial_direction"] == 1)
    return None


def _build_filters(regime: Optional[str], bucket: Optional[str]) -> tuple[str, str, list]:
    """Return (regime_clause, bucket_clause, extra_params)."""
    extras: list = []
    regime_clause = ""
    if regime:
        regime_clause = f"AND e.fed_regime = ${4 + len(extras)}"
        extras.append(regime)
    bucket_clause = ""
    if bucket:
        lo, hi = _BUCKET_BOUNDS[bucket]
        # Match either consensus z (preferred) or proxy norm
        z_expr = "COALESCE(e.surprise_z_consensus, e.surprise_norm)"
        parts = []
        if lo is not None:
            parts.append(f"{z_expr} >= ${4 + len(extras)}")
            extras.append(lo)
        if hi is not None:
            parts.append(f"{z_expr} <  ${4 + len(extras)}")
            extras.append(hi)
        if parts:
            bucket_clause = "AND " + " AND ".join(parts)
    return regime_clause, bucket_clause, extras


async def _score_one(conn: asyncpg.Connection, target: asyncpg.Record) -> int:
    """Score every metric for one target (event_id, instrument). Returns rows written."""
    event_type = target["event_type"]
    instrument = target["instrument"]
    ts = target["release_time_utc"]
    regime = target["fed_regime"]
    z = target["surprise_z_consensus"] or target["surprise_norm"]
    bucket = _bucket(float(z)) if z is not None else None

    cohort_filter_jsonb = {"regime": regime, "surprise_bucket": bucket}

    written = 0
    for metric, sql_tpl in _METRIC_SQL.items():
        actual = _outcome(metric, target)
        if actual is None:
            continue

        regime_clause, bucket_clause, extras = _build_filters(regime, bucket)
        sql = sql_tpl.format(regime_clause=regime_clause, bucket_clause=bucket_clause)
        row = await conn.fetchrow(sql, event_type, instrument, ts, *extras)
        n = int(row["n"] or 0)
        if n < MIN_COHORT or row["p_hat"] is None:
            continue
        p_hat = float(row["p_hat"])
        brier = (p_hat - actual) ** 2

        await conn.execute(
            """
            INSERT INTO probability_forecasts
                (event_id, instrument, metric, threshold_value,
                 predicted_prob, cohort_size, cohort_filter,
                 actual_outcome, brier_score, scored_at)
            VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb, $8, $9, NOW())
            ON CONFLICT (event_id, instrument, metric) DO UPDATE
            SET predicted_prob = EXCLUDED.predicted_prob,
                cohort_size    = EXCLUDED.cohort_size,
                cohort_filter  = EXCLUDED.cohort_filter,
                actual_outcome = EXCLUDED.actual_outcome,
                brier_score    = EXCLUDED.brier_score,
                scored_at      = NOW()
            """,
            target["event_id"], instrument, metric,
            _METRIC_THRESHOLDS[metric], p_hat, n,
            __import__("json").dumps(cohort_filter_jsonb),
            actual, brier,
        )
        written += 1
    return written


async def score_all() -> None:
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        targets = await conn.fetch("""
            SELECT r.event_id, r.instrument, r.spike_pips,
                   r.directional_hold_60, r.reversion_minute, r.initial_direction,
                   e.event_type, e.release_time_utc, e.fed_regime,
                   e.surprise_norm, e.surprise_z_consensus
            FROM event_reactions r
            JOIN economic_events e ON e.event_id = r.event_id
            ORDER BY e.release_time_utc
        """)
        total_written = 0
        for t in targets:
            total_written += await _score_one(conn, t)
        print(f"[calibrator] wrote/updated {total_written} forecasts across {len(targets)} reactions")

        agg = await conn.fetch("""
            SELECT metric,
                   COUNT(*)             AS n,
                   AVG(brier_score)     AS avg_brier,
                   AVG(predicted_prob)  AS avg_pred,
                   AVG(actual_outcome)  AS avg_actual
            FROM probability_forecasts
            WHERE brier_score IS NOT NULL
            GROUP BY metric
            ORDER BY metric
        """)
        for row in agg:
            print(f"[calibrator] {row['metric']:12s}  n={row['n']:5d}  "
                  f"Brier={float(row['avg_brier']):.4f}  "
                  f"pred_avg={float(row['avg_pred']):.3f}  "
                  f"actual_avg={float(row['avg_actual']):.3f}")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(score_all())
