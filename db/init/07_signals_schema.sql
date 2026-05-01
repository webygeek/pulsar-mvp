-- Signals layer: real-consensus surprise, cross-asset chains, calibrated probabilities.
-- Idempotent — safe to re-run.

------------------------------------------------------------
-- 1. Real consensus on economic_events
------------------------------------------------------------

ALTER TABLE economic_events
  ADD COLUMN IF NOT EXISTS consensus_value      NUMERIC(12,4),
  ADD COLUMN IF NOT EXISTS consensus_source     VARCHAR(40),
  ADD COLUMN IF NOT EXISTS surprise_z_consensus NUMERIC(12,4),
  ADD COLUMN IF NOT EXISTS surprise_source      VARCHAR(20);
-- surprise_source: 'consensus' (true street estimate) | 'proxy' (trailing-12 fallback)

CREATE INDEX IF NOT EXISTS idx_events_surprise_z_consensus
  ON economic_events(event_type, surprise_z_consensus)
  WHERE surprise_z_consensus IS NOT NULL;

------------------------------------------------------------
-- 2. Cross-asset chain edges
------------------------------------------------------------
-- One row per (event_type, downstream_instrument) edge.
-- Direction is the *expected* sign of the downstream move when the upstream
-- print is a positive surprise; multiply by -1 for negative surprise.
-- Magnitude is the empirical avg |move| (pips for FX, % for equities/commodities).
-- Confidence is direction-agreement (0.5 = noise, 1.0 = perfect).

CREATE TABLE IF NOT EXISTS cross_asset_chains (
  chain_id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  event_type          VARCHAR(50)  NOT NULL,
  upstream_instrument VARCHAR(20),                 -- nullable: chain anchored on event itself
  downstream_instrument VARCHAR(20) NOT NULL,
  expected_direction  SMALLINT NOT NULL,           -- +1 or -1 (sign on positive surprise)
  magnitude_avg       NUMERIC(10,3),               -- avg |move| (pips or %)
  magnitude_unit      VARCHAR(10) NOT NULL,        -- 'pips' | 'pct'
  confidence          NUMERIC(5,3),                -- direction-agreement [0.5, 1.0]
  sample_size         INTEGER,
  source              VARCHAR(20) NOT NULL,        -- 'macro_logic' | 'empirical'
  notes               TEXT,
  computed_at         TIMESTAMPTZ DEFAULT NOW(),
  UNIQUE (event_type, downstream_instrument, source)
);
CREATE INDEX IF NOT EXISTS idx_chain_event ON cross_asset_chains(event_type);

------------------------------------------------------------
-- 3. Probability forecasts + Brier calibration
------------------------------------------------------------
-- Each row is one P(outcome) forecast for one (event, instrument, metric).
-- Worker fills predicted_prob at event-time, fills actual_outcome + brier later.

CREATE TABLE IF NOT EXISTS probability_forecasts (
  forecast_id      UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  event_id         UUID REFERENCES economic_events(event_id) ON DELETE CASCADE,
  instrument       VARCHAR(20) NOT NULL,
  metric           VARCHAR(40) NOT NULL,           -- 'spike_gt_30', 'hold_60', 'reverts_60', 'dir_up'
  threshold_value  NUMERIC(10,3),                  -- null for boolean metrics
  predicted_prob   NUMERIC(6,4) NOT NULL,          -- [0, 1]
  cohort_size      INTEGER NOT NULL,
  cohort_filter    JSONB,                          -- {regime, surprise_bucket, ...} for traceability
  actual_outcome   SMALLINT,                       -- 0 or 1, null until reaction known
  brier_score      NUMERIC(8,5),                   -- (predicted - actual)^2
  computed_at      TIMESTAMPTZ DEFAULT NOW(),
  scored_at        TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_pf_event ON probability_forecasts(event_id);
CREATE INDEX IF NOT EXISTS idx_pf_metric ON probability_forecasts(metric, instrument);
CREATE INDEX IF NOT EXISTS idx_pf_scored ON probability_forecasts(scored_at) WHERE scored_at IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_pf_event_inst_metric
  ON probability_forecasts(event_id, instrument, metric);
