-- PULSAR India schema (additive to 01_schema.sql).
-- All India macro events, index constituents, and daily options chain snapshots.

-- 1. India macro events: RBI MPC, Union Budget, India CPI/WPI/IIP, GST, GDP.
--    Shares event_id with economic_events conceptually but stored separately
--    because India releases carry fields the US FRED path doesn't (stance,
--    repo rate, governor_statement_tone, etc.) and we don't want to bloat
--    economic_events with India-only nullable columns.
CREATE TABLE IF NOT EXISTS india_events (
  event_id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  event_type          VARCHAR(50) NOT NULL,      -- RBI_MPC, UNION_BUDGET, IN_CPI, IN_WPI, IN_IIP, GST, IN_GDP
  release_time_utc    TIMESTAMPTZ NOT NULL,      -- store UTC; convert to IST in UI
  actual              NUMERIC(12,4),
  forecast            NUMERIC(12,4),
  prior               NUMERIC(12,4),
  surprise_raw        NUMERIC(12,4),
  surprise_norm       NUMERIC(12,4),
  -- RBI-specific
  repo_rate           NUMERIC(6,3),              -- post-decision repo rate
  stance              VARCHAR(30),               -- 'accommodative', 'neutral', 'withdrawal_of_accommodation', 'calibrated_tightening'
  vote_split          VARCHAR(20),               -- e.g. '4-2', '6-0'
  rbi_regime          VARCHAR(30),               -- 'hiking', 'cutting', 'hold', 'pause'
  -- Budget-specific
  fiscal_deficit_pct  NUMERIC(5,2),
  capex_growth_pct    NUMERIC(6,2),
  -- Shared
  macro_tags          TEXT[],
  data_source         VARCHAR(50),               -- 'RBI', 'MOSPI', 'PIB', 'NSE', 'MANUAL'
  notes               TEXT,
  created_at          TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_india_events_type_time
  ON india_events(event_type, release_time_utc DESC);
CREATE UNIQUE INDEX IF NOT EXISTS uq_india_events_type_time
  ON india_events(event_type, release_time_utc);


-- 2. Options chain daily snapshot. One row per (underlying, expiry, strike, option_type, trade_date).
--    Sourced from NSE Bhav Copy (fo_bhav) — EOD data, not tick.
--    Live intraday chain will stream through Redis, not this table.
CREATE TABLE IF NOT EXISTS options_chain_daily (
  trade_date    DATE          NOT NULL,
  underlying    VARCHAR(20)   NOT NULL,          -- NIFTY, BANKNIFTY, SENSEX
  expiry        DATE          NOT NULL,
  strike        NUMERIC(10,2) NOT NULL,
  option_type   CHAR(2)       NOT NULL,          -- CE / PE
  open          NUMERIC(12,2),
  high          NUMERIC(12,2),
  low           NUMERIC(12,2),
  close         NUMERIC(12,2),
  settle        NUMERIC(12,2),
  volume        BIGINT,
  open_interest BIGINT,
  change_in_oi  BIGINT,
  iv            NUMERIC(8,4),                    -- implied vol % (annualized)
  PRIMARY KEY (trade_date, underlying, expiry, strike, option_type)
);
CREATE INDEX IF NOT EXISTS idx_opt_chain_underlying_date
  ON options_chain_daily(underlying, trade_date DESC);
CREATE INDEX IF NOT EXISTS idx_opt_chain_expiry
  ON options_chain_daily(underlying, expiry);


-- 3. Index futures daily (F&O spot + near/next/far month futures).
--    Spot goes to price_candles (intraday); this is EOD F&O.
CREATE TABLE IF NOT EXISTS index_futures_daily (
  trade_date    DATE          NOT NULL,
  underlying    VARCHAR(20)   NOT NULL,
  expiry        DATE          NOT NULL,
  open          NUMERIC(12,2),
  high          NUMERIC(12,2),
  low           NUMERIC(12,2),
  close         NUMERIC(12,2),
  settle        NUMERIC(12,2),
  volume        BIGINT,
  open_interest BIGINT,
  change_in_oi  BIGINT,
  PRIMARY KEY (trade_date, underlying, expiry)
);


-- 4. Index constituents over time (weights change quarterly on rebalance).
--    Lets us attribute index moves to stock-level contributions.
CREATE TABLE IF NOT EXISTS index_constituents (
  index_name   VARCHAR(20)   NOT NULL,           -- NIFTY50, BANKNIFTY, SENSEX, NIFTYIT
  symbol       VARCHAR(20)   NOT NULL,
  weight_pct   NUMERIC(6,3),
  effective_from DATE        NOT NULL,
  effective_to   DATE,                           -- null = current
  PRIMARY KEY (index_name, symbol, effective_from)
);
CREATE INDEX IF NOT EXISTS idx_constituents_current
  ON index_constituents(index_name) WHERE effective_to IS NULL;


-- 5. Pre-computed options analytics per (underlying, expiry, trade_date).
--    Populated by worker/app/analytics/options.py after each day's chain ingest.
CREATE TABLE IF NOT EXISTS options_analytics_daily (
  trade_date          DATE         NOT NULL,
  underlying          VARCHAR(20)  NOT NULL,
  expiry              DATE         NOT NULL,
  spot_close          NUMERIC(12,2),
  max_pain_strike     NUMERIC(10,2),
  pcr_oi              NUMERIC(8,4),             -- put/call OI ratio
  pcr_volume          NUMERIC(8,4),
  atm_strike          NUMERIC(10,2),
  atm_straddle_price  NUMERIC(12,2),            -- ATM CE + PE close
  atm_iv              NUMERIC(8,4),
  iv_skew_25d         NUMERIC(8,4),             -- 25-delta put IV minus 25-delta call IV
  total_call_oi       BIGINT,
  total_put_oi        BIGINT,
  days_to_expiry      SMALLINT,
  computed_at         TIMESTAMPTZ DEFAULT NOW(),
  PRIMARY KEY (trade_date, underlying, expiry)
);


-- 6. India regime tags (RBI rate cycle + FII flow regime) per day.
--    Analogue to fed_regime for the US path.
CREATE TABLE IF NOT EXISTS india_regime_daily (
  trade_date   DATE PRIMARY KEY,
  repo_rate    NUMERIC(6,3),
  rbi_cycle    VARCHAR(30),                     -- 'hiking', 'cutting', 'hold'
  fii_regime   VARCHAR(30),                     -- 'net_buyer', 'net_seller', 'mixed'
  vix_close    NUMERIC(8,4),                    -- India VIX
  macro_tags   TEXT[]
);


-- 7. India-specific event reactions (separate from event_reactions to keep
--    US FRED pipeline unchanged; same shape but references india_events).
CREATE TABLE IF NOT EXISTS india_event_reactions (
  reaction_id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  event_id               UUID REFERENCES india_events(event_id) ON DELETE CASCADE,
  instrument             VARCHAR(20) NOT NULL,
  lead_up_drift_points   NUMERIC(10,2),
  drift_direction        SMALLINT,
  spike_points           NUMERIC(10,2),
  slippage_range_points  NUMERIC(10,2),
  initial_direction      SMALLINT,
  directional_hold_15    BOOLEAN,
  directional_hold_60    BOOLEAN,
  directional_hold_240   BOOLEAN,
  reversion_minute       SMALLINT,
  max_drawdown_points    NUMERIC(10,2),
  resolution_direction   SMALLINT,
  computed_at            TIMESTAMPTZ DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_india_reaction_event_instrument
  ON india_event_reactions(event_id, instrument);
CREATE INDEX IF NOT EXISTS idx_india_reactions_instrument
  ON india_event_reactions(instrument);
