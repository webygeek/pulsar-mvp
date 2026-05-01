CREATE EXTENSION IF NOT EXISTS timescaledb;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

CREATE TABLE IF NOT EXISTS economic_events (
  event_id          UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  event_type        VARCHAR(50) NOT NULL,
  country           VARCHAR(10) NOT NULL,
  release_time_utc  TIMESTAMPTZ NOT NULL,
  actual            NUMERIC(12,4),
  forecast          NUMERIC(12,4),
  prior             NUMERIC(12,4),
  surprise_raw      NUMERIC(12,4),
  surprise_norm     NUMERIC(12,4),
  fed_regime        VARCHAR(30),
  macro_tags        TEXT[],
  data_source       VARCHAR(50),
  created_at        TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_events_type_time
  ON economic_events(event_type, release_time_utc DESC);
CREATE UNIQUE INDEX IF NOT EXISTS uq_events_type_country_time
  ON economic_events(event_type, country, release_time_utc);

CREATE TABLE IF NOT EXISTS price_candles (
  time         TIMESTAMPTZ NOT NULL,
  instrument   VARCHAR(20) NOT NULL,
  open         NUMERIC(12,5) NOT NULL,
  high         NUMERIC(12,5) NOT NULL,
  low          NUMERIC(12,5) NOT NULL,
  close        NUMERIC(12,5) NOT NULL,
  volume       BIGINT,
  is_synthetic BOOLEAN DEFAULT FALSE,
  PRIMARY KEY (instrument, time)
);
SELECT create_hypertable('price_candles', 'time', if_not_exists => TRUE);

CREATE TABLE IF NOT EXISTS event_reactions (
  reaction_id           UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  event_id              UUID REFERENCES economic_events(event_id) ON DELETE CASCADE,
  instrument            VARCHAR(20) NOT NULL,
  lead_up_drift_pips    NUMERIC(8,2),
  drift_direction       SMALLINT,
  spike_pips            NUMERIC(8,2),
  slippage_range_pips   NUMERIC(8,2),
  initial_direction     SMALLINT,
  directional_hold_15   BOOLEAN,
  directional_hold_60   BOOLEAN,
  directional_hold_240  BOOLEAN,
  reversion_minute      SMALLINT,
  max_drawdown_pips     NUMERIC(8,2),
  resolution_direction  SMALLINT,
  computed_at           TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_reactions_event ON event_reactions(event_id);
CREATE INDEX IF NOT EXISTS idx_reactions_instrument ON event_reactions(instrument);

CREATE TABLE IF NOT EXISTS event_revisions (
  event_id        UUID REFERENCES economic_events(event_id) ON DELETE CASCADE,
  vintage_date    DATE NOT NULL,
  actual          NUMERIC(12,4),
  prior_as_known  NUMERIC(12,4),
  PRIMARY KEY (event_id, vintage_date)
);
