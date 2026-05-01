export type IndiaEventRow = {
  event_id: string;
  event_type: string;
  release_time_utc: string;
  actual: number | null;
  prior: number | null;
  surprise_raw: number | null;
  surprise_norm: number | null;
  repo_rate: number | null;
  stance: string | null;
  vote_split: string | null;
  rbi_regime: string | null;
  fiscal_deficit_pct: number | null;
  capex_growth_pct: number | null;
};

export type IndiaReaction = {
  lead_up_drift_points: number;
  drift_direction: number;
  spike_points: number;
  slippage_range_points: number;
  initial_direction: number;
  directional_hold_15: boolean | null;   // D+1
  directional_hold_60: boolean | null;   // D+3
  directional_hold_240: boolean | null;  // D+5
  reversion_minute: number | null;       // day offset in daily mode
  max_drawdown_points: number;
  resolution_direction: number;
};

export type IndiaSummary = {
  event_type: string;
  instrument: string;
  regime: string;
  sample_size: number;
  avg_spike_points: number | null;
  avg_abs_drift_points: number | null;
  avg_slippage_points: number | null;
  hold_d3_pct: number | null;
  hold_d5_pct: number | null;
  reversion_rate_pct: number | null;
  avg_reversion_day: number | null;
  avg_max_dd_points: number | null;
  first_release: string | null;
  last_release: string | null;
};

export type IndiaRegimeRow = {
  regime: string | null;
  n: number;
  avg_spike_points: number;
  hold_d3_pct: number;
  hold_d5_pct: number;
  avg_max_dd_points: number;
};

export type OptionsChainRow = {
  strike: number;
  option_type: "CE" | "PE";
  close: number | null;
  settle?: number | null;
  volume: number | null;
  open_interest: number | null;
  change_in_oi: number | null;
  iv: number | null;
};

export type OptionsAnalyticsRow = {
  trade_date: string;
  underlying: string;
  expiry: string;
  spot_close: number | null;
  max_pain_strike: number | null;
  pcr_oi: number | null;
  pcr_volume: number | null;
  atm_strike: number | null;
  atm_straddle_price: number | null;
  atm_iv: number | null;
  iv_skew_25d: number | null;
  total_call_oi: number | null;
  total_put_oi: number | null;
  days_to_expiry: number | null;
};

export type ExpiryPlaybookSample = {
  expiry: string;
  setup_date: string;
  setup_spot: number;
  atm_strike: number;
  atm_straddle_price: number | null;
  atm_iv: number | null;
  pcr_oi: number | null;
  max_pain_strike: number | null;
  expiry_close: number;
  expiry_range: number;
  straddle_edge_points: number | null;
  max_pain_drift_points: number | null;
  max_pain_hit: boolean | null;
};

export type ExpiryPlaybookSummary = {
  sample_size: number;
  avg_expiry_range_points: number | null;
  avg_atm_straddle_price: number | null;
  avg_straddle_edge_points: number | null;
  short_straddle_win_rate_pct: number | null;
  avg_max_pain_drift_points: number | null;
  max_pain_touch_rate_pct: number | null;
  avg_atm_iv: number | null;
  avg_pcr_oi: number | null;
};

export type ExpiryPlaybookResponse = {
  underlying: string;
  samples: ExpiryPlaybookSample[];
  summary: ExpiryPlaybookSummary | null;
};

export type RBIRecentReaction = {
  release_time_utc: string;
  repo_rate: number | null;
  stance: string | null;
  rbi_regime: string | null;
  lead_up_drift_points: number | null;
  spike_points: number | null;
  initial_direction: number | null;
  max_drawdown_points: number | null;
  resolution_direction: number | null;
};

export type LiveDeviation = {
  underlying: string;
  current: {
    trade_date: string;
    expiry: string;
    spot_close: number | null;
    atm_strike: number | null;
    atm_straddle_price: number | null;
    atm_iv: number | null;
    pcr_oi: number | null;
    max_pain_strike: number | null;
    days_to_expiry: number | null;
  } | null;
  analog: {
    n: number;
    median_straddle: number | null;
    median_iv: number | null;
    median_pcr: number | null;
    median_mp_distance: number | null;
    sd_straddle: number | null;
    sd_iv: number | null;
  } | null;
  z_scores: { straddle?: number | null; iv?: number | null };
};

export type LiveSpot = {
  underlying: string;
  source: "live" | "eod" | "none";
  last?: number;
  ts?: number;
};

export type RBIPlaybookResponse = {
  instrument: string;
  regime_filter: string | null;
  next_meeting: {
    event_id: string;
    release_time_utc: string;
    repo_rate: number | null;
    stance: string | null;
    rbi_regime: string | null;
  } | null;
  time_to_meeting: string | null;
  summary: {
    n: number;
    avg_spike_points: number | null;
    avg_abs_drift_points: number | null;
    hold_d3_pct: number | null;
    hold_d5_pct: number | null;
    reversion_rate_pct: number | null;
    avg_max_dd_points: number | null;
  };
  by_regime: IndiaRegimeRow[];
  recent: RBIRecentReaction[];
};
