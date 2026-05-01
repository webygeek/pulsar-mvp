-- User-scoped data: watchlists, saved scans, alert subscriptions.
-- Auth is stubbed via X-User-Email until Supabase lands.

CREATE TABLE IF NOT EXISTS watchlists (
  watchlist_id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  user_email   VARCHAR(200) NOT NULL,
  name         VARCHAR(100) NOT NULL,
  created_at   TIMESTAMPTZ DEFAULT NOW(),
  UNIQUE (user_email, name)
);
CREATE INDEX IF NOT EXISTS idx_watchlists_user ON watchlists(user_email);

CREATE TABLE IF NOT EXISTS watchlist_symbols (
  watchlist_id UUID REFERENCES watchlists(watchlist_id) ON DELETE CASCADE,
  symbol       VARCHAR(20) NOT NULL,
  added_at     TIMESTAMPTZ DEFAULT NOW(),
  PRIMARY KEY (watchlist_id, symbol)
);

CREATE TABLE IF NOT EXISTS saved_scans (
  scan_id      UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  user_email   VARCHAR(200) NOT NULL,
  name         VARCHAR(100) NOT NULL,
  scan_type    VARCHAR(40) NOT NULL,   -- breakout / crossover / relative_value / custom
  params       JSONB NOT NULL,
  created_at   TIMESTAMPTZ DEFAULT NOW(),
  UNIQUE (user_email, name)
);

CREATE TABLE IF NOT EXISTS alert_subscriptions (
  sub_id       UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
  user_email   VARCHAR(200) NOT NULL,
  kind         VARCHAR(40) NOT NULL,   -- price_above / price_below / exit_tag / event_proximity
  symbol       VARCHAR(20),
  threshold    NUMERIC(14,4),
  params       JSONB,
  active       BOOLEAN DEFAULT TRUE,
  created_at   TIMESTAMPTZ DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_alerts_user_active ON alert_subscriptions(user_email, active);
