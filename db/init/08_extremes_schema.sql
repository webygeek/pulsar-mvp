-- Daily extremes engine: zone prior + price-action gating + fundamentals bias.
-- Idempotent — safe to re-run.

------------------------------------------------------------
-- 1. Tunable factor weights per pair
------------------------------------------------------------
CREATE TABLE IF NOT EXISTS extremes_factor_weights (
  pair         VARCHAR(20) NOT NULL,
  factor_name  VARCHAR(40) NOT NULL,
  weight       NUMERIC(6,4) NOT NULL,
  updated_at   TIMESTAMPTZ DEFAULT NOW(),
  PRIMARY KEY (pair, factor_name)
);

-- Default weights (sum is normalised at scoring time).
INSERT INTO extremes_factor_weights (pair, factor_name, weight) VALUES
  ('EURUSD', 'time_cluster',          0.18),
  ('EURUSD', 'adr_completion',        0.20),
  ('EURUSD', 'event_proximity',       0.14),
  ('EURUSD', 'liquidity_pool',        0.12),
  ('EURUSD', 'session_phase',         0.08),
  ('EURUSD', 'higher_tf_exhaustion',  0.10),
  ('EURUSD', 'pivot_proximity',       0.06),
  ('EURUSD', 'vwap_deviation',        0.04),
  ('EURUSD', 'correlated_pair',       0.04),
  ('EURUSD', 'fundamentals_bias',     0.04),
  ('GBPUSD', 'time_cluster',          0.18),
  ('GBPUSD', 'adr_completion',        0.20),
  ('GBPUSD', 'event_proximity',       0.14),
  ('GBPUSD', 'liquidity_pool',        0.12),
  ('GBPUSD', 'session_phase',         0.08),
  ('GBPUSD', 'higher_tf_exhaustion',  0.10),
  ('GBPUSD', 'pivot_proximity',       0.06),
  ('GBPUSD', 'vwap_deviation',        0.04),
  ('GBPUSD', 'correlated_pair',       0.04),
  ('GBPUSD', 'fundamentals_bias',     0.04),
  ('USDJPY', 'time_cluster',          0.18),
  ('USDJPY', 'adr_completion',        0.20),
  ('USDJPY', 'event_proximity',       0.14),
  ('USDJPY', 'liquidity_pool',        0.12),
  ('USDJPY', 'session_phase',         0.08),
  ('USDJPY', 'higher_tf_exhaustion',  0.10),
  ('USDJPY', 'pivot_proximity',       0.06),
  ('USDJPY', 'vwap_deviation',        0.04),
  ('USDJPY', 'correlated_pair',       0.04),
  ('USDJPY', 'fundamentals_bias',     0.04)
ON CONFLICT (pair, factor_name) DO NOTHING;

------------------------------------------------------------
-- 2. Live state — one row per pair, upserted each minute
------------------------------------------------------------
CREATE TABLE IF NOT EXISTS daily_extremes_state (
  pair              VARCHAR(20) PRIMARY KEY,
  asof              TIMESTAMPTZ NOT NULL,
  trading_day       DATE NOT NULL,
  status            VARCHAR(10) NOT NULL,           -- 'OFF' | 'ARMED' | 'FIRED'
  side              VARCHAR(4),                     -- 'high' | 'low' (which extreme is being predicted)
  zone_prob         NUMERIC(5,4) NOT NULL,
  zone_factors      JSONB NOT NULL,                 -- {factor_name: contribution_0_1}
  bias_dir          SMALLINT,                       -- +1 bullish bias, -1 bearish, 0 neutral (from fundamentals)
  bias_strength     NUMERIC(5,4),                   -- 0..1
  bias_drivers      JSONB,                          -- [{event_type, surprise_z, expected_dir, weight}]
  armed_patterns    JSONB,                          -- [{pattern, side, weight}]
  confidence        NUMERIC(5,4),                   -- 0 if not FIRED
  current_high      NUMERIC(12,5),
  current_high_at   TIMESTAMPTZ,
  current_low       NUMERIC(12,5),
  current_low_at    TIMESTAMPTZ,
  adr_pips          NUMERIC(8,2),                   -- ADR(14) in pips
  range_used_pct    NUMERIC(5,4),                   -- (current_high - current_low) / ADR
  updated_at        TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_extremes_state_day ON daily_extremes_state(trading_day);

------------------------------------------------------------
-- 3. Fired signals — append-only, one row per high-confidence reversal call
------------------------------------------------------------
CREATE TABLE IF NOT EXISTS daily_extremes_signals (
  signal_id         UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  pair              VARCHAR(20) NOT NULL,
  trading_day       DATE NOT NULL,
  fired_at          TIMESTAMPTZ NOT NULL,
  side              VARCHAR(4) NOT NULL,            -- 'high' | 'low'
  level_price       NUMERIC(12,5) NOT NULL,         -- the candidate H or L price at firing
  zone_prob         NUMERIC(5,4) NOT NULL,
  pattern_weight    NUMERIC(5,4) NOT NULL,
  confidence        NUMERIC(5,4) NOT NULL,
  zone_factors      JSONB NOT NULL,
  patterns_fired    JSONB NOT NULL,
  bias_dir          SMALLINT,
  bias_drivers      JSONB,
  -- realised outcome (filled at end of trading day)
  actual_extreme    NUMERIC(12,5),
  actual_extreme_at TIMESTAMPTZ,
  pips_distance     NUMERIC(8,2),                   -- |level_price - actual_extreme| in pips
  resolved          BOOLEAN DEFAULT FALSE,
  resolved_at       TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_extremes_sig_day ON daily_extremes_signals(pair, trading_day);
CREATE INDEX IF NOT EXISTS idx_extremes_sig_unresolved ON daily_extremes_signals(resolved) WHERE resolved = FALSE;

------------------------------------------------------------
-- 4. Time-of-day H/L cluster prior (precomputed, refreshed nightly)
------------------------------------------------------------
-- For each (pair, weekday, minute_of_day_bucket=15min), what fraction of historical
-- days had their HoD or LoD inside that bucket. Used as the time_cluster factor.
CREATE TABLE IF NOT EXISTS extremes_time_cluster (
  pair              VARCHAR(20) NOT NULL,
  weekday           SMALLINT NOT NULL,               -- 0=Mon .. 4=Fri
  minute_bucket     SMALLINT NOT NULL,               -- 0..95 (15-min buckets across day)
  p_high            NUMERIC(6,5) NOT NULL,
  p_low             NUMERIC(6,5) NOT NULL,
  sample_days       INTEGER NOT NULL,
  computed_at       TIMESTAMPTZ DEFAULT NOW(),
  PRIMARY KEY (pair, weekday, minute_bucket)
);

------------------------------------------------------------
-- 5. Daily session levels cache (prior-day H/L, weekly H/L, pivots)
------------------------------------------------------------
------------------------------------------------------------
-- 6. Backtest replays — separate table to keep live signals clean
------------------------------------------------------------
CREATE TABLE IF NOT EXISTS extremes_backtest_runs (
  run_id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  pair              VARCHAR(20) NOT NULL,
  start_date        DATE NOT NULL,
  end_date          DATE NOT NULL,
  arm_threshold     NUMERIC(5,4) NOT NULL,
  fire_threshold    NUMERIC(5,4) NOT NULL,
  weights_snapshot  JSONB NOT NULL,
  n_signals         INTEGER NOT NULL DEFAULT 0,
  n_resolved        INTEGER NOT NULL DEFAULT 0,
  n_hit_within_20p  INTEGER NOT NULL DEFAULT 0,
  avg_pips_distance NUMERIC(8,2),
  median_pips_dist  NUMERIC(8,2),
  hit_rate          NUMERIC(5,4),
  status            VARCHAR(12) NOT NULL DEFAULT 'running',  -- running|done|error
  error_msg         TEXT,
  started_at        TIMESTAMPTZ DEFAULT NOW(),
  finished_at       TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_bt_runs_pair_start ON extremes_backtest_runs(pair, start_date DESC);

CREATE TABLE IF NOT EXISTS extremes_backtest_signals (
  bt_signal_id      UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  run_id            UUID NOT NULL REFERENCES extremes_backtest_runs(run_id) ON DELETE CASCADE,
  pair              VARCHAR(20) NOT NULL,
  trading_day       DATE NOT NULL,
  fired_at          TIMESTAMPTZ NOT NULL,
  side              VARCHAR(4) NOT NULL,
  level_price       NUMERIC(12,5) NOT NULL,
  zone_prob         NUMERIC(5,4) NOT NULL,
  pattern_weight    NUMERIC(5,4) NOT NULL,
  confidence        NUMERIC(5,4) NOT NULL,
  zone_factors      JSONB NOT NULL,
  patterns_fired    JSONB NOT NULL,
  bias_dir          SMALLINT,
  actual_extreme    NUMERIC(12,5),
  pips_distance     NUMERIC(8,2)
);
CREATE INDEX IF NOT EXISTS idx_bt_sigs_run ON extremes_backtest_signals(run_id);

CREATE TABLE IF NOT EXISTS extremes_daily_levels (
  pair              VARCHAR(20) NOT NULL,
  trading_day       DATE NOT NULL,
  prev_day_high     NUMERIC(12,5),
  prev_day_low      NUMERIC(12,5),
  prev_day_close    NUMERIC(12,5),
  prev_week_high    NUMERIC(12,5),
  prev_week_low     NUMERIC(12,5),
  asia_high         NUMERIC(12,5),
  asia_low          NUMERIC(12,5),
  pivot_pp          NUMERIC(12,5),
  pivot_r1          NUMERIC(12,5),
  pivot_r2          NUMERIC(12,5),
  pivot_r3          NUMERIC(12,5),
  pivot_s1          NUMERIC(12,5),
  pivot_s2          NUMERIC(12,5),
  pivot_s3          NUMERIC(12,5),
  adr14_pips        NUMERIC(8,2),
  computed_at       TIMESTAMPTZ DEFAULT NOW(),
  PRIMARY KEY (pair, trading_day)
);
