import type {
  BacktestRequest, BacktestResult, Candle, Distributions, EnvelopePoint,
  EventRow, IndicatorSeries, PatternMatchResult, Reaction, RegimeRow, Summary,
} from "./types";
import type {
  ExpiryPlaybookResponse, IndiaEventRow, IndiaReaction, IndiaRegimeRow,
  IndiaSummary, LiveDeviation, LiveSpot, OptionsAnalyticsRow,
  OptionsChainRow, RBIPlaybookResponse,
} from "./indiaTypes";

const BASE = "/api";

async function j<T>(path: string): Promise<T> {
  const r = await fetch(`${BASE}${path}`);
  if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
  return r.json();
}

const q = (params: Record<string, string | number | boolean | undefined | null>) =>
  Object.entries(params)
    .filter(([, v]) => v !== undefined && v !== null && v !== "")
    .map(([k, v]) => `${k}=${encodeURIComponent(String(v))}`)
    .join("&");

export const api = {
  // ---- Forex / US FRED surface (existing) ----
  listEvents: (eventType: string, limit = 100) =>
    j<{ events: EventRow[] }>(`/events?event_type=${eventType}&limit=${limit}`).then(x => x.events),
  getReaction: (eventId: string, instrument: string) =>
    j<Reaction>(`/events/${eventId}/reaction?instrument=${instrument}`),
  getCandles: (instrument: string, fromIso: string, toIso: string, timeframe = "1m", indicators?: string) =>
    j<{ candles: Candle[]; indicators?: IndicatorSeries[] }>(
      `/candles?${q({ instrument, from_: fromIso, to: toIso, timeframe, indicators })}`,
    ),
  summary: (eventType: string, instrument: string, regime?: string, surprise?: string) =>
    j<Summary>(`/reactions/summary?${q({ event_type: eventType, instrument, regime, surprise })}`),
  envelope: (eventType: string, instrument: string, regime?: string) =>
    j<{ envelope: EnvelopePoint[] }>(`/reactions/envelope?${q({ event_type: eventType, instrument, regime })}`).then(x => x.envelope),
  backtest: (req: BacktestRequest) =>
    fetch(`${BASE}/backtest`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req),
    }).then(r => {
      if (!r.ok) throw new Error(`${r.status} ${r.statusText}`);
      return r.json() as Promise<BacktestResult>;
    }),
  byRegime: (eventType: string, instrument: string) =>
    j<{ by_regime: RegimeRow[] }>(`/reactions/by-regime?event_type=${eventType}&instrument=${instrument}`).then(x => x.by_regime),
  distributions: (eventType: string, instrument: string, regime?: string, surprise?: string) =>
    j<Distributions>(`/reactions/distributions?${q({ event_type: eventType, instrument, regime, surprise })}`),
  patternMatch: (eventId: string, instrument: string, atMinute = 5, k = 5) =>
    j<PatternMatchResult>(`/pattern-match?${q({ event_id: eventId, instrument, at_minute: atMinute, k })}`),
  eventsByType: () =>
    j<{ events: { event_type: string; n: number }[] }>(`/events/by-type`).then(x => x.events),

  // ---- India ----
  india: {
    eventsByType: () =>
      j<{ events: { event_type: string; n: number; earliest: string; latest: string }[] }>(
        `/india/events/by-type`,
      ).then(x => x.events),

    listEvents: (eventType: string, limit = 100, regime?: string) =>
      j<{ events: IndiaEventRow[] }>(
        `/india/events?${q({ event_type: eventType, limit, regime })}`,
      ).then(x => x.events),

    reactionsSummary: (eventType: string, instrument: string, regime?: string) =>
      j<IndiaSummary>(
        `/india/reactions/summary?${q({ event_type: eventType, instrument, regime })}`,
      ),

    reactionsByRegime: (eventType: string, instrument: string) =>
      j<{ by_regime: IndiaRegimeRow[] }>(
        `/india/reactions/by-regime?${q({ event_type: eventType, instrument })}`,
      ).then(x => x.by_regime),

    eventReaction: (eventId: string, instrument: string) =>
      // reuse pattern from the generic endpoint later; for now, pulled via /india event_id path
      j<IndiaReaction>(`/india/events/${eventId}`).then(() => { throw new Error("use events/:id for now"); }),

    optionsAnalytics: (underlying: string, tradeDate?: string, expiry?: string) =>
      j<{ analytics: OptionsAnalyticsRow[] }>(
        `/india/options/analytics?${q({ underlying, trade_date: tradeDate, expiry })}`,
      ).then(x => x.analytics),

    optionsChain: (underlying: string, tradeDate: string, expiry: string) =>
      j<{ chain: OptionsChainRow[] }>(
        `/india/options/chain?${q({ underlying, trade_date: tradeDate, expiry })}`,
      ).then(x => x.chain),

    optionsExpiries: (underlying: string, tradeDate?: string) =>
      j<{ expiries: { expiry: string; trade_date: string; strikes_count: number }[] }>(
        `/india/options/expiries?${q({ underlying, trade_date: tradeDate })}`,
      ).then(x => x.expiries),

    expiryPlaybook: (underlying: string, lookback = 20) =>
      j<ExpiryPlaybookResponse>(
        `/india/expiry-playbook?${q({ underlying, lookback_expiries: lookback })}`,
      ),

    rbiPlaybook: (instrument: string, regime?: string) =>
      j<RBIPlaybookResponse>(
        `/india/rbi-playbook?${q({ instrument, regime })}`,
      ),

    liveChain: (underlying: string, expiry?: string) =>
      j<{ underlying: string; source: string; trade_date?: string; expiry?: string; chain: OptionsChainRow[]; analytics?: any }>(
        `/india/live/chain?${q({ underlying, expiry })}`,
      ),

    liveSpot: (underlying: string) =>
      j<LiveSpot>(`/india/live/spot?${q({ underlying })}`),

    liveDeviation: (underlying: string) =>
      j<LiveDeviation>(`/india/live/deviation?${q({ underlying })}`),

    // v2
    budgetPlaybook: (instrument: string) =>
      j<any>(`/india/budget-playbook?${q({ instrument })}`),
    usCpiToNifty: () => j<any>(`/india/us-cpi-to-nifty`),
    resultsHeavyweights: () => j<any>(`/india/results-heavyweights`),
    bankNiftyRateBasket: () => j<any>(`/india/banknifty-rate-basket`),
    fiiPositioning: () => j<any>(`/india/fii-positioning`),
    fiiDiiCash: () => j<any>(`/india/fii-dii-cash`),
    vixRegime: () => j<any>(`/india/vix-regime`),
    oiBuildup: (underlying: string) =>
      j<any>(`/india/oi-buildup?${q({ underlying })}`),
    pcrExtremes: (underlying: string) =>
      j<any>(`/india/pcr-extremes?${q({ underlying })}`),
    rollover: (underlying: string) =>
      j<any>(`/india/rollover?${q({ underlying })}`),
    correlation: () => j<any>(`/india/correlation`),
    pinRisk: (underlying: string) =>
      j<any>(`/india/pin-risk?${q({ underlying })}`),
    ivCrush: (event_type: string, underlying: string) =>
      j<any>(`/india/iv-crush?${q({ event_type, underlying })}`),
  },
  equity: {
    search: (q: string) => j<any>(`/stocks/search?${q ? `q=${encodeURIComponent(q)}` : ""}`),
    signals: (symbol: string) => j<any>(`/stocks/${symbol}/signals`),
    candles: (symbol: string, days = 252) => j<any>(`/stocks/${symbol}/candles?days=${days}`),
    results: (symbol: string) => j<any>(`/stocks/${symbol}/results`),
    actions: (symbol: string) => j<any>(`/stocks/${symbol}/actions`),
    dipOrTop: (symbol: string) => j<any>(`/stocks/${symbol}/dip-or-top`),
    exitWatchlist: (tag: "EXIT" | "TRIM" | "HOLD" = "EXIT") =>
      j<any>(`/stocks/exit-watchlist?tag=${tag}`),
    sectorsRotation: (windowDays = 63) =>
      j<any>(`/sectors/rotation?window_days=${windowDays}`),
    sectorsBreadth: (days = 30) =>
      j<any>(`/sectors/breadth?limit_days=${days}`),
    portfolio: (email: string) =>
      fetch(`/api/portfolio`, { headers: { "X-User-Email": email } }).then(r => r.json()),
    importPortfolio: (email: string, holdings: any[]) =>
      fetch(`/api/portfolio/import`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-User-Email": email },
        body: JSON.stringify({ holdings }),
      }).then(r => r.json()),
    concentration: (email: string) =>
      fetch(`/api/portfolio/concentration`, { headers: { "X-User-Email": email } }).then(r => r.json()),
    correlation: (email: string) =>
      fetch(`/api/portfolio/correlation`, { headers: { "X-User-Email": email } }).then(r => r.json()),
    taxLoss: (email: string) =>
      fetch(`/api/portfolio/tax-loss`, { headers: { "X-User-Email": email } }).then(r => r.json()),

    risk: (email: string) =>
      fetch(`/api/portfolio/risk`, { headers: { "X-User-Email": email } }).then(r => r.json()),

    // Scanners (GET — public)
    goldenCross: (universe = "nifty100") =>
      j<any>(`/scanners/golden-cross?universe=${universe}`),
    deathCross: (universe = "nifty100") =>
      j<any>(`/scanners/death-cross?universe=${universe}`),
    high52w: (universe = "nifty500") =>
      j<any>(`/scanners/52w-high-breakout?universe=${universe}`),
    low52w: (universe = "nifty500") =>
      j<any>(`/scanners/52w-low-breakdown?universe=${universe}`),
    volumeSpike: (universe = "nifty500", mult = 3) =>
      j<any>(`/scanners/volume-spike?universe=${universe}&mult=${mult}`),
    maCrossover: (fast: number, slow: number, direction: "bullish" | "bearish", universe = "nifty200") =>
      j<any>(`/scanners/ma-crossover?fast=${fast}&slow=${slow}&direction=${direction}&universe=${universe}`),
    relativeValue: (universe = "nifty200") =>
      j<any>(`/scanners/relative-value?universe=${universe}`),
    peerRank: (symbol: string) =>
      j<any>(`/scanners/peer-rank?symbol=${symbol}`),
    dcaSchedule: (symbol?: string, email?: string) =>
      j<any>(`/scanners/dca-schedule?${q({ symbol, email })}`),
    momentumTop: (universe = "nifty500") =>
      j<any>(`/scanners/momentum-top-decile?universe=${universe}`),
    oversold: (universe = "nifty500") =>
      j<any>(`/scanners/oversold-bounce?universe=${universe}`),
    overbought: (universe = "nifty500") =>
      j<any>(`/scanners/overbought-fade?universe=${universe}`),

    // Pairs
    pairsCandidates: (sector?: string) =>
      j<any>(`/pairs/candidates?${q({ sector })}`),

    // Backtests
    stockBacktest: (body: any) =>
      fetch(`/api/backtest/stock`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }).then(r => r.json()),

    // Studies
    caStudy: (action_type: string, days = 30) =>
      j<any>(`/stocks/corporate-action-study?${q({ action_type, days })}`),
    stockEventReactions: (symbol: string, event_type: string, window_days = 5) =>
      j<any>(`/stocks/${symbol}/event-reactions?${q({ event_type, window_days })}`),
    earningsAggregate: (sector?: string) =>
      j<any>(`/earnings-aggregate?${q({ sector })}`),
    breadthRegime: () => j<any>(`/breadth/regime`),

    // Watchlists
    watchlists: (email: string) =>
      fetch(`/api/watchlists`, { headers: { "X-User-Email": email } }).then(r => r.json()),
    createWatchlist: (email: string, name: string) =>
      fetch(`/api/watchlists`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-User-Email": email },
        body: JSON.stringify({ name }),
      }).then(r => r.json()),
    getWatchlist: (email: string, wl_id: string) =>
      fetch(`/api/watchlists/${wl_id}`, { headers: { "X-User-Email": email } }).then(r => r.json()),
    addToWatchlist: (email: string, wl_id: string, symbol: string) =>
      fetch(`/api/watchlists/${wl_id}/symbols`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-User-Email": email },
        body: JSON.stringify({ symbol }),
      }).then(r => r.json()),
    deleteWatchlist: (email: string, wl_id: string) =>
      fetch(`/api/watchlists/${wl_id}`, {
        method: "DELETE",
        headers: { "X-User-Email": email },
      }).then(r => r.json()),

    // F&O scanners
    straddleEdgeScan: (underlying: string, dte_min = 1, dte_max = 30) =>
      j<any>(`/fno/straddle-edge-scan?${q({ underlying, dte_min, dte_max })}`),
    strangleEdgeScan: (underlying: string, otm_pct = 2, dte_min = 1, dte_max = 30) =>
      j<any>(`/fno/strangle-edge-scan?${q({ underlying, otm_pct, dte_min, dte_max })}`),
    pinHeatmap: (underlying: string) =>
      j<any>(`/fno/pin-heatmap?${q({ underlying })}`),
    oiVelocity: (underlying: string) =>
      j<any>(`/fno/oi-velocity?${q({ underlying })}`),
    maxOiWalls: (underlying: string) =>
      j<any>(`/fno/max-oi-walls?${q({ underlying })}`),
    butterflyEdge: (body: any) =>
      fetch(`/api/fno/butterfly-edge`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }).then(r => r.json()),
  },

  // ---- Macro lens ----
  macro: {
    indicators: (limit = 365) => j<any>(`/macro/indicators?limit=${limit}`),
    surprisePercentile: (event_type: string) =>
      j<any>(`/macro/surprise-percentile?${q({ event_type })}`),
    wpiCpiLead: () => j<any>(`/macro/wpi-cpi-lead`),
    iipMomentum: () => j<any>(`/macro/iip-momentum`),
    fiscalImpulse: () => j<any>(`/macro/fiscal-impulse`),
    gstTrajectory: () => j<any>(`/macro/gst-trajectory`),
    realYield: () => j<any>(`/macro/real-yield`),
    erp: () => j<any>(`/macro/erp`),
    taylorRule: () => j<any>(`/macro/taylor-rule`),
    fedRbiDivergence: () => j<any>(`/macro/fed-rbi-divergence`),
    crossAssetRegime: () => j<any>(`/macro/cross-asset-regime`),
  },

  // ---- Decision helper ----
  decision: {
    eventSectorWinners: (event_type: string, regime = "ALL", surprise_dir = 99) =>
      j<any>(`/decision/event-sector-winners?${q({ event_type, regime, surprise_dir })}`),
    eventStockLeaderboard: (event_type: string, regime = "ALL", surprise_dir = 99,
                             order: "conviction" | "avg_return" | "up_rate" = "conviction") =>
      j<any>(`/decision/event-stock-leaderboard?${q({ event_type, regime, surprise_dir, order })}`),
    similarSetup: (event_type: string, regime = "ALL", surprise_bucket = 99) =>
      j<any>(`/decision/similar-setup?${q({ event_type, regime, surprise_bucket })}`),
    regimeExpectedReturn: (symbol: string, event_type = "RBI_MPC") =>
      j<any>(`/decision/regime-expected-return?${q({ symbol, event_type })}`),
    portfolioEventCalendar: (email: string, days_ahead = 60) =>
      fetch(`/api/decision/portfolio-event-calendar?days_ahead=${days_ahead}`,
            { headers: { "X-User-Email": email } }).then(r => r.json()),
    catalystClusters: (days = 10) => j<any>(`/decision/catalyst-clusters?days=${days}`),
    stanceChanges: (window_days = 30) =>
      j<any>(`/decision/stance-changes?window_days=${window_days}`),
    voteSplitImpact: (instrument: string) =>
      j<any>(`/decision/vote-split-impact?${q({ instrument })}`),
  },
  // ---- User data (saved scans + alerts) ----
  user: {
    listScans: (email: string) =>
      fetch(`/api/scans`, { headers: { "X-User-Email": email } }).then(r => r.json()),
    createScan: (email: string, body: any) =>
      fetch(`/api/scans`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-User-Email": email },
        body: JSON.stringify(body),
      }).then(r => r.json()),
    deleteScan: (email: string, id: string) =>
      fetch(`/api/scans/${id}`, {
        method: "DELETE", headers: { "X-User-Email": email },
      }).then(r => r.json()),
    listAlerts: (email: string) =>
      fetch(`/api/alerts`, { headers: { "X-User-Email": email } }).then(r => r.json()),
    createAlert: (email: string, body: any) =>
      fetch(`/api/alerts`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-User-Email": email },
        body: JSON.stringify(body),
      }).then(r => r.json()),
    toggleAlert: (email: string, id: string, active: boolean) =>
      fetch(`/api/alerts/${id}?active=${active}`, {
        method: "PATCH", headers: { "X-User-Email": email },
      }).then(r => r.json()),
    deleteAlert: (email: string, id: string) =>
      fetch(`/api/alerts/${id}`, {
        method: "DELETE", headers: { "X-User-Email": email },
      }).then(r => r.json()),
  },
  // ---- Portfolio extensions ----
  portfolioExt: {
    concentrationDecay: (email: string, shock_pct = 10) =>
      fetch(`/api/portfolio/concentration-decay?shock_pct=${shock_pct}`,
            { headers: { "X-User-Email": email } }).then(r => r.json()),
    trailingStopOptimizer: (symbol: string) =>
      j<any>(`/sizing/trailing-stop-optimizer?${q({ symbol })}`),
    bestExitDay: (symbol: string, event_type = "RBI_MPC", days = 10) =>
      j<any>(`/sizing/best-exit-day-finder?${q({ symbol, event_type, days })}`),
    correlationAdjustedSizing: (symbols: string[], window_days = 90) =>
      fetch(`/api/sizing/correlation-adjusted-sizing`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ symbols, window_days }),
      }).then(r => r.json()),
    outputGap: () => j<any>(`/macro/output-gap`),
    exitQuality: (email: string) =>
      fetch(`/api/portfolio/exit-quality`, { headers: { "X-User-Email": email } }).then(r => r.json()),
    csvExportUrl: () => `/api/portfolio/export.csv`,
    runSavedScan: (email: string, scan_id: string) =>
      fetch(`/api/scans/${scan_id}/run`, {
        method: "POST", headers: { "X-User-Email": email },
      }).then(r => r.json()),
  },
  // ---- Learn ----
  learn: {
    list: (category?: string, search?: string, market?: string) =>
      j<any>(`/learn/terms?${q({ category, q: search, market })}`),
    term: (slug: string) => j<any>(`/learn/term/${slug}`),
    replayWeek: (start_date?: string) =>
      j<any>(`/learn/replay/week?${q({ start_date })}`),
    quiz: (n = 5) => j<any>(`/learn/quiz?n=${n}`),
    depGraph: () => j<any>(`/learn/dependency-graph`),
    weeklyDigest: () => j<any>(`/learn/weekly-digest`),
    annotatedNifty: (days = 365) => j<any>(`/learn/annotated-nifty?days=${days}`),
  },

  // ---- Sizing ----
  sizing: {
    kelly: (body: any) =>
      fetch(`/api/sizing/kelly`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }).then(r => r.json()),
    riskParity: (symbols: string[], window_days = 90) =>
      fetch(`/api/sizing/risk-parity`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ symbols, window_days }),
      }).then(r => r.json()),
    eventDay: (body: any) =>
      fetch(`/api/sizing/event-day`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }).then(r => r.json()),
    hedgeCost: (body: any) =>
      fetch(`/api/sizing/hedge-cost`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }).then(r => r.json()),
    momentumTier: (symbol: string) =>
      j<any>(`/sizing/momentum-tier?${q({ symbol })}`),
    tailRisk: (universe = "nifty100", threshold_sigma = 3) =>
      j<any>(`/sizing/tail-risk?${q({ universe, threshold_sigma })}`),
  },
  fno: {
    greeks: (body: any) =>
      fetch(`/api/fno/greeks`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }).then(r => r.json()),
    payoff: (body: any) =>
      fetch(`/api/fno/payoff`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }).then(r => r.json()),
    condorEdge: (body: any) =>
      fetch(`/api/fno/condor-edge`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }).then(r => r.json()),
    strategyBacktest: (body: any) =>
      fetch(`/api/fno/strategy-backtest`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }).then(r => r.json()),
  },

  // ---- Daily Extremes ----
  // (also exported as `extremesApi` below for ergonomic imports)

  // ---- Commodities (daily-window reactions across 6 instruments) ----
  commodities: {
    instruments: () => j<{ instruments: any[] }>(`/commodities/instruments`).then(x => x.instruments),
    eventsByType: () =>
      j<{ events: { event_type: string; n: number; earliest: string; latest: string }[] }>(
        `/commodities/events/by-type`,
      ).then(x => x.events),
    summary: (eventType: string, instrument: string, regime?: string, surprise?: string) =>
      j<any>(`/commodities/reactions/summary?${q({ event_type: eventType, instrument, regime, surprise })}`),
    byRegime: (eventType: string, instrument: string) =>
      j<{ by_regime: any[] }>(`/commodities/reactions/by-regime?${q({ event_type: eventType, instrument })}`).then(x => x.by_regime),
    byInstrument: (eventType: string, regime?: string) =>
      j<{ by_instrument: any[] }>(`/commodities/reactions/by-instrument?${q({ event_type: eventType, regime })}`).then(x => x.by_instrument),
    listEvents: (eventType: string, limit = 50) =>
      j<{ events: any[] }>(`/commodities/events?${q({ event_type: eventType, limit })}`).then(x => x.events),
    eventStats: (eventType: string, instrument?: string, regime = "ALL", surpriseDir = 99) =>
      j<{ stats: any[] }>(`/commodities/event-stats?${q({ event_type: eventType, instrument, regime, surprise_dir: surpriseDir })}`).then(x => x.stats),
    chinaMacro: (days = 365) =>
      j<{ latest: any; series: any[]; verdict: string }>(`/commodities/china-macro?days=${days}`),
    lmeStocks: (metal = "COPPER", days = 365) =>
      j<{ metal: string; series: any[] }>(`/commodities/lme-stocks?${q({ metal, days })}`),
    validation: () =>
      j<{ gold_cpi_by_regime: any[]; wti_eia_by_surprise: any[]; coverage_grid: any[] }>(`/commodities/validation`),
    reaction: (eventId: string, instrument: string) =>
      j<any>(`/commodities/reaction?${q({ event_id: eventId, instrument })}`),
  },
};

export const extremesApi = {
  all: () =>
    j<{ pairs: any[] }>(`/signals/daily_extremes/all`).then(x => x.pairs),
  one: (pair: string) =>
    j<any>(`/signals/daily_extremes/${pair}`),
  signals: (pair: string, day?: string) =>
    j<{ signals: any[] }>(`/signals/daily_extremes/${pair}/signals?${q({ day })}`).then(x => x.signals),
  levels: (pair: string, day?: string) =>
    j<any>(`/signals/daily_extremes/${pair}/levels?${q({ day })}`),
  factors: (pair: string) =>
    j<{ weights: any[] }>(`/signals/daily_extremes/${pair}/factors`).then(x => x.weights),
  hitRate: (days = 30, max_pips = 20) =>
    j<{ results: any[] }>(`/signals/daily_extremes/hit-rate?${q({ days, max_pips })}`).then(x => x.results),
  enqueueBacktest: (body: { pair: string; start_date: string; end_date: string;
                            arm_threshold?: number; fire_threshold?: number }) =>
    fetch(`/api/signals/daily_extremes/backtest`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then(r => { if (!r.ok) throw new Error(`${r.status}`); return r.json(); }),
  listBacktests: (pair?: string, limit = 20) =>
    j<{ runs: any[] }>(`/signals/daily_extremes/backtest?${q({ pair, limit })}`).then(x => x.runs),
  getBacktest: (run_id: string) =>
    j<any>(`/signals/daily_extremes/backtest/${run_id}`),
  backtestSignals: (run_id: string) =>
    j<{ signals: any[] }>(`/signals/daily_extremes/backtest/${run_id}/signals`).then(x => x.signals),
};

export const signalsApi = {
  surpriseBuckets: (event_type: string, instrument: string) =>
    j<any>(`/signals/surprise-buckets?${q({ event_type, instrument })}`),
  crossAssetChain: (event_type: string, surprise_dir = 1) =>
    j<any>(`/signals/cross-asset/chain?${q({ event_type, surprise_dir })}`),
  probability: (event_type: string, instrument: string, surprise_z?: number, regime?: string) =>
    j<any>(`/signals/probability?${q({ event_type, instrument, surprise_z, regime })}`),
  calibration: (metric?: string, instrument?: string) =>
    j<any>(`/signals/calibration?${q({ metric, instrument })}`),
  reliabilityDiagram: (metric: string, instrument: string, bins = 10) =>
    j<any>(`/signals/calibration/reliability?${q({ metric, instrument, bins })}`),
};
