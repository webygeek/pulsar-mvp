-- Commodities layer: 6 instruments (WTI, BRENT, GOLD, SILVER, COPPER, NATGAS)
-- Reuses economic_events + price_candles (instrument col is generic varchar).
-- Adds commodity-specific metadata, event detail, and a parallel reaction table
-- with daily-window semantics (FRED is daily; no intraday for v0).

CREATE TABLE IF NOT EXISTS commodity_instruments (
  symbol          VARCHAR(20) PRIMARY KEY,
  display_name    TEXT NOT NULL,
  asset_class     VARCHAR(20) NOT NULL,   -- 'energy' | 'precious_metal' | 'base_metal'
  reaction_unit   VARCHAR(10) NOT NULL,   -- 'usd' (WTI, gold, etc.)
  fred_series_id  VARCHAR(30),
  data_source     VARCHAR(30)
);

INSERT INTO commodity_instruments (symbol, display_name, asset_class, reaction_unit, fred_series_id, data_source) VALUES
  ('WTI',     'WTI Crude Oil',      'energy',          'usd', 'DCOILWTICO',            'FRED'),
  ('BRENT',   'Brent Crude Oil',    'energy',          'usd', 'DCOILBRENTEU',          'FRED'),
  ('GOLD',    'Gold Spot (LBMA)',   'precious_metal',  'usd', 'GOLDAMGBD228NLBM',      'FRED'),
  ('SILVER',  'Silver Spot',        'precious_metal',  'usd', 'SLVPRUSD',              'FRED'),
  ('COPPER',  'Copper Futures',     'base_metal',      'usd', 'PCOPPUSDM',             'FRED'),
  ('NATGAS',  'Henry Hub Natural Gas','energy',        'usd', 'DHHNGSP',               'FRED')
ON CONFLICT (symbol) DO UPDATE SET
  display_name   = EXCLUDED.display_name,
  asset_class    = EXCLUDED.asset_class,
  fred_series_id = EXCLUDED.fred_series_id;

-- Commodity-specific detail on economic_events rows (EIA inventories, OPEC,
-- Baker Hughes rigs, COT positioning).
CREATE TABLE IF NOT EXISTS commodity_event_detail (
  event_id        UUID PRIMARY KEY REFERENCES economic_events(event_id) ON DELETE CASCADE,
  instrument_hint VARCHAR(20),                      -- primary commodity driven
  inventory_units NUMERIC(14,2),                    -- bbl (mn), bcf, or whatever unit
  inventory_unit  VARCHAR(20),                      -- 'mn_bbl' | 'bcf' | 'rigs'
  rig_count       INT,
  opec_decision   VARCHAR(20),                      -- 'cut' | 'hold' | 'increase'
  opec_quota_mbd  NUMERIC(8,2),                     -- million barrels per day
  cot_net_spec    INT,                              -- CFTC speculator net position (contracts)
  cot_commercial_net INT
);

-- Cross-asset context snapshot at event release time (DXY, real yields, spots)
CREATE TABLE IF NOT EXISTS commodity_context (
  event_id        UUID PRIMARY KEY REFERENCES economic_events(event_id) ON DELETE CASCADE,
  dxy_level       NUMERIC(8,3),
  us_10y_nominal  NUMERIC(6,3),
  us_10y_real     NUMERIC(6,3),
  wti_spot        NUMERIC(8,2),
  brent_spot      NUMERIC(8,2),
  gold_spot       NUMERIC(8,2),
  copper_spot     NUMERIC(8,3),
  natgas_spot     NUMERIC(8,3)
);

-- Daily-window reaction table, parallel to event_reactions (minute-window).
-- Used for all commodity × event pairs.
CREATE TABLE IF NOT EXISTS commodity_event_reactions (
  reaction_id       UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  event_id          UUID REFERENCES economic_events(event_id) ON DELETE CASCADE,
  instrument        VARCHAR(20) NOT NULL,
  pre_close         NUMERIC(12,4),                  -- close on day before release
  d0_close          NUMERIC(12,4),                  -- close on release day
  d1_close          NUMERIC(12,4),
  d3_close          NUMERIC(12,4),
  d5_close          NUMERIC(12,4),
  d0_move_pct       NUMERIC(8,3),
  d1_move_pct       NUMERIC(8,3),
  d3_move_pct       NUMERIC(8,3),
  d5_move_pct       NUMERIC(8,3),
  lead_up_drift_5d_pct NUMERIC(8,3),                -- drift over the 5 trading days BEFORE release
  initial_direction    SMALLINT,                    -- sign(d0_close - pre_close)
  directional_hold_d1  BOOLEAN,
  directional_hold_d3  BOOLEAN,
  directional_hold_d5  BOOLEAN,
  max_drawdown_pct     NUMERIC(8,3),
  resolution_direction SMALLINT,
  computed_at       TIMESTAMPTZ DEFAULT NOW()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_commodity_reaction
  ON commodity_event_reactions(event_id, instrument);
CREATE INDEX IF NOT EXISTS idx_commodity_reaction_instrument
  ON commodity_event_reactions(instrument);

-- China macro series (PMI, CPI, IP) — drives copper and base metals
CREATE TABLE IF NOT EXISTS china_macro_daily (
  trade_date      DATE PRIMARY KEY,
  pmi_mfg         NUMERIC(6,2),
  pmi_nonmfg      NUMERIC(6,2),
  cpi_yoy         NUMERIC(6,2),
  ind_prod_yoy    NUMERIC(6,2),
  data_source     VARCHAR(30)
);

-- LME metal stocks (warehouse inventories) — drives copper
CREATE TABLE IF NOT EXISTS lme_stocks_daily (
  trade_date      DATE NOT NULL,
  metal           VARCHAR(20) NOT NULL,             -- 'COPPER' | 'ALUMINUM' | 'ZINC' | etc.
  tonnes_on_warrant  BIGINT,
  tonnes_cancelled   BIGINT,
  tonnes_total       BIGINT,
  PRIMARY KEY (trade_date, metal)
);

-- Pre-aggregated stats for commodities decision surface
CREATE TABLE IF NOT EXISTS commodity_event_stats (
  event_type       VARCHAR(50) NOT NULL,
  regime           VARCHAR(20) NOT NULL,            -- 'ALL' | zirp | rate_hiking | rate_cutting | on_hold
  surprise_dir     INT NOT NULL,                    -- -1 | 0 | 1 | 99 (any)
  instrument       VARCHAR(20) NOT NULL,
  n_samples        INT NOT NULL,
  avg_d1_move_pct  NUMERIC(8,3),
  avg_d5_move_pct  NUMERIC(8,3),
  median_d1_pct    NUMERIC(8,3),
  median_d5_pct    NUMERIC(8,3),
  up_rate_d1_pct   NUMERIC(6,2),
  up_rate_d5_pct   NUMERIC(6,2),
  avg_abs_d1_pct   NUMERIC(8,3),
  computed_at      TIMESTAMPTZ DEFAULT NOW(),
  PRIMARY KEY (event_type, regime, surprise_dir, instrument)
);
