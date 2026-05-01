export type EventRow = {
  event_id: string;
  event_type: string;
  country: string;
  release_time_utc: string;
  actual: number | null;
  fed_regime: string | null;
  surprise_raw?: number | null;
};

export type Candle = {
  time: number; // unix seconds
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
};

export type Reaction = {
  lead_up_drift_pips: number;
  drift_direction: number;
  spike_pips: number;
  slippage_range_pips: number;
  initial_direction: number;
  directional_hold_15: boolean | null;
  directional_hold_60: boolean | null;
  directional_hold_240: boolean | null;
  reversion_minute: number | null;
  max_drawdown_pips: number;
  resolution_direction: number;
  impact_open: number | null;
  impact_close: number | null;
  close_5m: number | null;
  close_15m: number | null;
  close_60m: number | null;
  close_240m: number | null;
};

export type Summary = {
  event_type: string;
  instrument: string;
  regime: string;
  surprise?: string;
  sample_size: number;
  avg_spike_pips: number | null;
  avg_abs_drift_pips: number | null;
  avg_slippage_pips: number | null;
  hold_60_pct: number | null;
  hold_240_pct: number | null;
  reversion_rate_pct: number | null;
  avg_reversion_minute: number | null;
  avg_max_dd_pips: number | null;
  first_release: string | null;
  last_release: string | null;
};

export type RegimeRow = {
  regime: string;
  n: number;
  avg_spike_pips: number;
  hold_60_pct: number;
  hold_240_pct: number;
  avg_max_dd_pips: number;
};

export type IndicatorPoint = { time: number; value: number };
export type IndicatorSeries =
  | { key: string; label: string; kind: "line"; values: IndicatorPoint[] }
  | { key: string; label: string; kind: "band";
      mid: IndicatorPoint[]; upper: IndicatorPoint[]; lower: IndicatorPoint[] };

export type EnvelopePoint = {
  minute_offset: number;
  n: number;
  median: number;
  p16: number;
  p84: number;
  p5: number;
  p95: number;
  mean: number;
  std: number;
};

export type BacktestRequest = {
  event_type: string;
  instrument: string;
  regime?: string | null;
  surprise?: string | null;
  direction: "with_initial" | "against_initial" | "long" | "short";
  entry_minute: 5 | 15 | 60;
  exit_minute: 15 | 60 | 240;
};

export type BacktestAggregate = {
  n: number;
  wins: number;
  losses: number;
  win_rate_pct: number;
  total_pips: number;
  avg_pips: number;
  avg_win_pips: number;
  avg_loss_pips: number;
  sharpe_ish: number;
  max_drawdown_pips: number;
};

export type BacktestTrade = {
  event_id: string;
  release_time: string;
  direction: number;
  entry: number;
  exit: number;
  pnl_pips: number;
};

export type BacktestResult = {
  aggregate: BacktestAggregate;
  trades: BacktestTrade[];
  equity_curve: { release_time: string; equity_pips: number }[];
  by_year: Record<string, { n: number; total_pips: number }>;
};

export type HistoBucket = { bucket: string; n: number };

export type CrossPairRow = {
  instrument: string;
  n: number;
  avg_spike_pips: number;
  hold_60_pct: number;
  hold_240_pct: number;
  avg_max_dd_pips: number;
};

export type PatternAnalog = {
  event_id: string;
  release_time: string;
  regime: string | null;
  surprise_raw: number | null;
  similarity_pct: number;
  distance: number;
  initial_direction: number;
  final_direction: number;
  trajectory: { minute: number; pips: number }[];
};

export type PatternMatchResult = {
  target: {
    event_id: string;
    event_type: string;
    instrument: string;
    release_time: string;
    actual: number | null;
    surprise_raw: number | null;
    regime: string | null;
    initial_direction: number;
    impact_open: number;
  };
  simulation: { at_minute: number; known_vector: Record<string, number>; k: number };
  analogs: PatternAnalog[];
  verdict: "FOLLOW" | "FADE" | "UNCLEAR" | "INSUFFICIENT";
  confidence: "HIGH" | "MEDIUM" | "LOW";
  reason: string;
  warnings: string[];
  probability: {
    n: number;
    pct_follow_60: number | null;
    pct_follow_240: number | null;
    avg_pips_60: number | null;
    avg_pips_240: number | null;
    reversion_rate_pct: number;
    avg_max_dd_pips: number;
    worst_max_dd_pips: number;
    outcome_std_60_pips: number;
  };
  trade_setup: null | {
    direction: "long" | "short";
    entry_minute: number;
    entry_price: number;
    sl_pips: number;
    tp1_pips: number;
    tp2_pips: number;
    hold_minutes: number;
    expected_value_pips: number | null;
    probability_profitable: number | null;
  };
  actual_outcome: {
    close_5m_pips: number;
    close_15m_pips: number | null;
    close_60m_pips: number | null;
    close_240m_pips: number | null;
    max_drawdown_pips: number;
    reversion_minute: number | null;
  };
  realized: null | { outcome: "stop_loss" | "take_profit" | "time_exit"; pips: number };
};

export type Distributions = {
  event_type: string;
  instrument: string;
  regime: string;
  surprise: string;
  sample: number;
  spike_hist: HistoBucket[];
  dd_hist: HistoBucket[];
  rev_hist: HistoBucket[];
  consistency: {
    spike_mean: number;
    spike_std: number;
    spike_cv: number | null;
    pct_up: number | null;
    direction_agreement_pct: number | null;
  };
  cross_pair: CrossPairRow[];
};
