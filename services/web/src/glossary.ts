/**
 * Human-readable descriptions for jargon shown in the UI.
 * Extend freely as we add more terms.
 */

export const REGIME_DESCRIPTIONS: Record<string, { title: string; body: string }> = {
  all: {
    title: "No regime filter",
    body: "All events in the dataset combined, regardless of Fed cycle.",
  },
  zirp: {
    title: "ZIRP · Zero Interest Rate Policy",
    body: "Fed Funds rate pinned below 0.25%. Post-GFC 2010–2015 and COVID 2020–2022. Markets largely ignore macro data — all eyes are on QE and liquidity instead.",
  },
  on_hold: {
    title: "On hold · Fed pause",
    body: "Rates flat between policy cycles. Data-dependent pause. Reactions tend to be volatile and mean-reverting as the market probes for the next direction.",
  },
  rate_hiking: {
    title: "Rate hiking cycle",
    body: "Fed actively raising rates (Δ > +0.25% over 3 months). Inflation data gets amplified. Largest, most sustained moves of any regime — e.g. 2015–2018, 2022–2023.",
  },
  rate_cutting: {
    title: "Rate cutting cycle",
    body: "Fed actively cutting rates (Δ < −0.25% over 3 months). Reactions often muted or quickly reversed — the market has usually priced in the dovish path — e.g. 2019, late-2024 onward.",
  },
};

export const SURPRISE_DESCRIPTIONS: Record<string, { title: string; body: string }> = {
  all: {
    title: "All prints",
    body: "No surprise filter — every release regardless of whether it beat, missed, or matched the trailing mean.",
  },
  positive: {
    title: "Positive surprise (beat)",
    body: "Actual came in higher than the trailing 12-month mean for this indicator. Statistical proxy for 'market consensus beat' until a real forecast feed is wired.",
  },
  negative: {
    title: "Negative surprise (miss)",
    body: "Actual came in lower than the trailing 12-month mean. Proxy for 'miss vs consensus'.",
  },
};

export const STAT_DESCRIPTIONS: Record<string, { title: string; body: string }> = {
  envelope: {
    title: "Historical Reaction Envelope",
    body: "Ghost bands show the p16/median/p84 path of every historical reaction in the current cohort. 'Is today's move inside or outside the normal envelope?' — a visual anomaly detector.",
  },
  backtester: {
    title: "Strategy Backtester",
    body: "Define a simple rule (entry minute, exit minute, direction relative to initial reaction), run it across every historical event matching the current filter cohort, get P&L, win rate, Sharpe, max drawdown.",
  },
};

export const EVENT_DESCRIPTIONS: Record<string, { title: string; body: string }> = {
  CPI: {
    title: "CPI · Consumer Price Index",
    body: "Headline US inflation. Monthly, 08:30 ET, ~2nd week of the month. Core of the Fed's inflation mandate.",
  },
  CORE_CPI: {
    title: "Core CPI",
    body: "US CPI excluding food and energy. More stable than headline. Released alongside CPI at 08:30 ET.",
  },
  NFP: {
    title: "NFP · Non-Farm Payrolls",
    body: "Monthly US job creation. 1st Friday, 08:30 ET. The biggest single-event spike in forex — max volatility window in the dataset.",
  },
  UNEMPLOYMENT: {
    title: "US Unemployment Rate",
    body: "Released alongside NFP from the same Employment Situation report. Lagging indicator; confirms NFP direction.",
  },
  GDP: {
    title: "GDP · Real Gross Domestic Product (Advance)",
    body: "Quarterly, ~end of month following quarter end, 08:30 ET. Slow-burn 4-hour reaction pattern vs. NFP's sharp spike.",
  },
  PCE: {
    title: "PCE · Personal Consumption Expenditures Price Index",
    body: "Monthly, 08:30 ET. Broader inflation measure than CPI.",
  },
  CORE_PCE: {
    title: "Core PCE",
    body: "PCE excluding food and energy. The Fed's preferred inflation gauge. Same release as PCE.",
  },
};
