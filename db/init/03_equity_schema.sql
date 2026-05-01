-- PULSAR equity schema — additive on top of 01 and 02.
-- Stock-level daily OHLCV, fundamentals, corporate actions, results, and portfolios.

-- 1. Per-stock daily OHLCV (hypertable). Shared ticker namespace across NSE
--    and BSE keyed by ISIN in stock_fundamentals.
CREATE TABLE IF NOT EXISTS stock_candles (
  time       TIMESTAMPTZ NOT NULL,
  symbol     VARCHAR(20) NOT NULL,
  open       NUMERIC(14,4),
  high       NUMERIC(14,4),
  low        NUMERIC(14,4),
  close      NUMERIC(14,4),
  volume     BIGINT,
  value      NUMERIC(18,2),              -- traded value (₹), for liquidity metric
  PRIMARY KEY (symbol, time)
);
SELECT create_hypertable('stock_candles', 'time', if_not_exists => TRUE);
CREATE INDEX IF NOT EXISTS idx_stock_candles_time ON stock_candles(time DESC);


-- 2. Nifty 500 master + sector classification
CREATE TABLE IF NOT EXISTS stock_master (
  symbol        VARCHAR(20) PRIMARY KEY,
  name          VARCHAR(200),
  isin          VARCHAR(20),
  sector        VARCHAR(60),
  industry      VARCHAR(80),
  nifty_50      BOOLEAN DEFAULT FALSE,
  nifty_100     BOOLEAN DEFAULT FALSE,
  nifty_200     BOOLEAN DEFAULT FALSE,
  nifty_500     BOOLEAN DEFAULT FALSE,
  nifty_bank    BOOLEAN DEFAULT FALSE,
  nifty_it      BOOLEAN DEFAULT FALSE,
  created_at    TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_stock_master_sector ON stock_master(sector);


-- 3. Stock fundamentals (quarterly snapshot). One row per symbol per report.
CREATE TABLE IF NOT EXISTS stock_fundamentals (
  symbol         VARCHAR(20) NOT NULL,
  as_of          DATE NOT NULL,
  pe_ratio       NUMERIC(10,2),
  pb_ratio       NUMERIC(10,2),
  eps_ttm        NUMERIC(12,4),
  revenue_ttm    NUMERIC(16,2),          -- ₹ cr
  market_cap     NUMERIC(16,2),          -- ₹ cr
  dividend_yield NUMERIC(6,3),
  roe_pct        NUMERIC(6,2),
  debt_equity    NUMERIC(8,3),
  PRIMARY KEY (symbol, as_of)
);


-- 4. Corporate actions (dividends, splits, bonuses, buybacks, rights issues)
CREATE TABLE IF NOT EXISTS corporate_actions (
  action_id   UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  symbol      VARCHAR(20) NOT NULL,
  action_type VARCHAR(30),               -- dividend, split, bonus, buyback, rights, merger, demerger
  ex_date     DATE,
  record_date DATE,
  details     JSONB,                     -- ratio, amount, etc.
  announced_at DATE,
  source      VARCHAR(30)
);
CREATE INDEX IF NOT EXISTS idx_ca_symbol_exdate ON corporate_actions(symbol, ex_date DESC);
CREATE UNIQUE INDEX IF NOT EXISTS uq_ca_symbol_exdate_type
  ON corporate_actions(symbol, ex_date, action_type);


-- 5. Quarterly results calendar + historical actuals
CREATE TABLE IF NOT EXISTS results_calendar (
  symbol          VARCHAR(20) NOT NULL,
  quarter         VARCHAR(10) NOT NULL,   -- Q1FY26 etc.
  announce_date   DATE NOT NULL,
  announce_time   TIME,                   -- usually 14:00-18:00 IST
  eps_actual      NUMERIC(12,4),
  eps_estimate    NUMERIC(12,4),
  revenue_actual  NUMERIC(16,2),
  revenue_estimate NUMERIC(16,2),
  guidance        VARCHAR(30),            -- raised / maintained / lowered / none
  PRIMARY KEY (symbol, quarter)
);
CREATE INDEX IF NOT EXISTS idx_results_date ON results_calendar(announce_date);


-- 6. Pre-computed per-stock analytics, refreshed daily by the worker
CREATE TABLE IF NOT EXISTS stock_signals_daily (
  symbol                VARCHAR(20) NOT NULL,
  trade_date            DATE NOT NULL,
  close                 NUMERIC(14,4),
  pct_from_52w_high     NUMERIC(8,4),
  pct_from_52w_low      NUMERIC(8,4),
  rsi_14                NUMERIC(6,2),
  atr_14                NUMERIC(14,4),
  vol_percentile        NUMERIC(6,2),     -- realized-vol 30d rank in stock's own 2yr history
  adtv_90d              NUMERIC(18,2),    -- avg daily traded value last 90d (₹)
  pe_percentile         NUMERIC(6,2),     -- P/E rank vs own 2yr history
  rs_score              NUMERIC(8,4),     -- relative strength vs sector
  momentum_12m          NUMERIC(8,4),
  drawdown_from_peak_pct NUMERIC(8,4),
  exit_score            NUMERIC(6,2),     -- 0-100 composite, higher = stronger exit signal
  exit_tag              VARCHAR(20),      -- HOLD / TRIM / EXIT
  suggested_stop        NUMERIC(14,4),    -- ATR-based trailing stop level
  computed_at           TIMESTAMPTZ DEFAULT NOW(),
  PRIMARY KEY (symbol, trade_date)
);
CREATE INDEX IF NOT EXISTS idx_stock_signals_tag ON stock_signals_daily(trade_date, exit_tag);


-- 7. Results playbook (pre-aggregated per stock)
CREATE TABLE IF NOT EXISTS results_playbook (
  symbol              VARCHAR(20) PRIMARY KEY,
  quarters_observed   SMALLINT,
  beat_rate_pct       NUMERIC(6,2),
  avg_post_move_pct   NUMERIC(8,4),
  median_post_move_pct NUMERIC(8,4),
  gap_fill_rate_pct   NUMERIC(6,2),       -- % of times after-hours gap filled within 5 sessions
  avg_abs_surprise_pct NUMERIC(8,4),
  computed_at         TIMESTAMPTZ DEFAULT NOW()
);


-- 8. Portfolio holdings (multi-user; user_id = email for now)
CREATE TABLE IF NOT EXISTS portfolio_holdings (
  user_email   VARCHAR(200) NOT NULL,
  symbol       VARCHAR(20) NOT NULL,
  quantity     NUMERIC(18,4),
  avg_cost     NUMERIC(14,4),
  acquired_on  DATE,
  notes        TEXT,
  updated_at   TIMESTAMPTZ DEFAULT NOW(),
  PRIMARY KEY (user_email, symbol)
);


-- 9. Sector daily aggregates (for sector rotation view)
CREATE TABLE IF NOT EXISTS sector_daily (
  trade_date      DATE NOT NULL,
  sector          VARCHAR(60) NOT NULL,
  avg_return_pct  NUMERIC(8,4),
  breadth_pct     NUMERIC(6,2),           -- % of sector stocks above 50-DMA
  flow_proxy      NUMERIC(18,2),          -- sum of traded value
  PRIMARY KEY (trade_date, sector)
);
CREATE INDEX IF NOT EXISTS idx_sector_daily_time ON sector_daily(trade_date DESC);
