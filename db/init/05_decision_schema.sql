-- PULSAR decision-support tables: pre-aggregated event/sector/stock matrices,
-- macro indicator derivatives, conviction scoring.

-- Sentinel values: regime='ALL', surprise_dir=99 mean "any/all"
-- Real regime values: 'hiking','cutting','hold'. Real surprise_dir: -1/0/+1.

-- 1. Event × Sector average reaction (for sector-winner heatmap)
CREATE TABLE IF NOT EXISTS event_sector_stats (
  event_type      VARCHAR(50) NOT NULL,
  regime          VARCHAR(30) NOT NULL DEFAULT 'ALL',
  surprise_dir    SMALLINT NOT NULL DEFAULT 99,
  sector          VARCHAR(60) NOT NULL,
  n_samples       INTEGER NOT NULL,
  avg_return_pct  NUMERIC(8,4),
  median_return_pct NUMERIC(8,4),
  up_rate_pct     NUMERIC(6,2),
  avg_abs_move_pct NUMERIC(8,4),
  computed_at     TIMESTAMPTZ DEFAULT NOW(),
  PRIMARY KEY (event_type, regime, surprise_dir, sector)
);

-- 2. Event × Stock (per-stock conviction / best-performers)
CREATE TABLE IF NOT EXISTS event_stock_stats (
  event_type      VARCHAR(50) NOT NULL,
  regime          VARCHAR(30) NOT NULL DEFAULT 'ALL',
  surprise_dir    SMALLINT NOT NULL DEFAULT 99,
  symbol          VARCHAR(20) NOT NULL,
  n_samples       INTEGER NOT NULL,
  avg_return_pct  NUMERIC(8,4),
  median_return_pct NUMERIC(8,4),
  up_rate_pct     NUMERIC(6,2),
  best_return_pct NUMERIC(8,4),
  worst_return_pct NUMERIC(8,4),
  consistency     NUMERIC(6,3),
  conviction_score NUMERIC(6,2),
  computed_at     TIMESTAMPTZ DEFAULT NOW(),
  PRIMARY KEY (event_type, regime, surprise_dir, symbol)
);
CREATE INDEX IF NOT EXISTS idx_event_stock_conviction
  ON event_stock_stats(event_type, conviction_score DESC);

-- 3. Derived macro indicators per day (for regime dashboards)
CREATE TABLE IF NOT EXISTS macro_indicators_daily (
  trade_date         DATE PRIMARY KEY,
  -- India
  repo_rate          NUMERIC(6,3),
  india_cpi_yoy      NUMERIC(6,3),
  india_wpi_yoy      NUMERIC(6,3),
  iip_yoy            NUMERIC(6,3),
  india_gdp_yoy      NUMERIC(6,3),
  india_real_yield   NUMERIC(6,3),             -- repo - CPI YoY (rough proxy; 10y G-Sec missing)
  -- US (from FRED)
  fed_funds          NUMERIC(6,3),
  us_cpi_yoy         NUMERIC(6,3),
  us_10y_yield       NUMERIC(6,3),             -- from FRED DGS10
  us_real_yield      NUMERIC(6,3),             -- 10Y - CPI
  -- Divergence
  fed_rbi_rate_gap   NUMERIC(6,3)              -- US Fed Funds - India repo
);

-- 4. Time series of FRED DGS10 (US 10Y Treasury) for ERP/real-yield
CREATE TABLE IF NOT EXISTS us_yields_daily (
  trade_date  DATE PRIMARY KEY,
  yield_10y   NUMERIC(6,3),
  yield_2y    NUMERIC(6,3)
);

-- 5. Similar-setup signature index (pre-hashed for fast lookup)
CREATE TABLE IF NOT EXISTS event_signature (
  event_id        UUID PRIMARY KEY,
  event_type      VARCHAR(50) NOT NULL,
  regime          VARCHAR(30),
  surprise_bucket SMALLINT,                    -- -3..+3 by sigma bucket
  release_date    DATE NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sig_lookup ON event_signature(event_type, regime, surprise_bucket);

-- 6. Portfolio event impact forecast (computed on demand per user — cached)
-- Kept lightweight; main computation lives in API.
CREATE TABLE IF NOT EXISTS user_event_forecast_cache (
  user_email    VARCHAR(200) NOT NULL,
  event_id      UUID NOT NULL,
  expected_move_pct NUMERIC(8,4),
  computed_at   TIMESTAMPTZ DEFAULT NOW(),
  PRIMARY KEY (user_email, event_id)
);
