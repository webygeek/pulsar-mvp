"""
Learn API — glossary + auto-populated historical examples.

Each term has:
  - Definition (what it is)
  - Why it matters (what trade decision it informs)
  - Category (macro / options / technical / risk / regime)
  - event_type (if it maps to an india_events row → enables live latest reading)
  - related_terms (for cross-linking)

The /learn/term/{slug} endpoint enriches each term with the latest reading from
the DB and the most-impactful past example, computed live from existing tables.
"""

from __future__ import annotations

import random
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException
from sqlalchemy import text

from .db import engine

router = APIRouter(prefix="/learn", tags=["learn"])


# Static glossary — the source of truth for every term we use in the UI.
GLOSSARY: dict[str, dict] = {
    # ---------- MACRO INDICATORS ----------
    "in_cpi": {
        "term": "India CPI",
        "category": "macro",
        "event_type": "IN_CPI",
        "definition": "Consumer Price Index — measures the average change in prices paid by urban Indian consumers for a basket of goods and services. Released ~12th of each month at 17:30 IST by MoSPI.",
        "why_matters": "RBI's official inflation target. CPI > 6% historically triggers rate hikes; CPI < 4% opens room for cuts. Drives bond yields, INR, and rate-sensitive equity sectors (banks, autos, real estate).",
        "trade_decision": "If CPI surprises >0.3% above forecast → rate-hike fears → short Bank Nifty + auto stocks; long INR. Below forecast → opposite.",
        "related": ["in_wpi", "rbi_mpc", "real_yield", "taylor_rule"],
    },
    "in_wpi": {
        "term": "India WPI",
        "category": "macro",
        "event_type": "IN_WPI",
        "definition": "Wholesale Price Index — tracks prices at the wholesale level (commodities, fuel, manufactured goods). Released ~14th monthly at 12:00 IST by DPIIT.",
        "why_matters": "Leading indicator for CPI by 3-4 weeks. WPI surprises feed through to consumer prices, driving the next RBI MPC decision.",
        "trade_decision": "Use WPI as a 30-day forward signal. WPI spike → expect CPI hot next month → start positioning for rate-hike outcomes early.",
        "related": ["in_cpi", "rbi_mpc"],
    },
    "in_iip": {
        "term": "India IIP",
        "category": "macro",
        "event_type": "IN_IIP",
        "definition": "Index of Industrial Production — measures month-on-month change in factory output across mining, manufacturing, electricity sectors.",
        "why_matters": "Real-economy demand gauge. Used in Taylor-rule output-gap calculation. Strong IIP supports cyclical sectors (capital goods, metals, autos).",
        "trade_decision": "IIP > 5% YoY in cutting regime = early-cycle recovery — overweight cyclicals; IIP < 2% in hold regime = stagflation risk — defensives win.",
        "related": ["in_cpi", "taylor_rule", "output_gap"],
    },
    "in_gst": {
        "term": "GST Collections",
        "category": "macro",
        "event_type": "IN_GST",
        "definition": "Monthly Goods & Services Tax collected, published by the Ministry of Finance on the 1st of each month. ₹ in crore.",
        "why_matters": "Real-time fiscal-health gauge. Strong GST = healthy consumption + compliance, supports government capex spending.",
        "trade_decision": "GST YoY > 10% supports consumer/discretionary stocks; weak GST flags slowing demand.",
        "related": ["union_budget", "in_iip"],
    },
    "in_gdp": {
        "term": "India GDP",
        "category": "macro",
        "event_type": "IN_GDP",
        "definition": "Quarterly Gross Domestic Product growth (YoY %). Released end-of-Feb/May/Aug/Nov by MoSPI.",
        "why_matters": "Headline growth number. Influences FII flows, currency, and broad equity multiples.",
        "trade_decision": "GDP beat → INR rally + FII inflows → broad market lift; GDP miss → defensive rotation (FMCG, pharma).",
        "related": ["in_iip", "in_cpi"],
    },
    "rbi_mpc": {
        "term": "RBI MPC Decision",
        "category": "macro",
        "event_type": "RBI_MPC",
        "definition": "Reserve Bank of India's Monetary Policy Committee meets bi-monthly to set the repo rate, stance, and liquidity tone. 6-member committee, decisions at 10:00 IST on announcement day.",
        "why_matters": "The single most-watched India macro event. Drives bond yields, INR, Bank Nifty, and rate-sensitive equity sectors.",
        "trade_decision": "Cut + dovish stance → long Bank Nifty + realty; Hike + hawkish → short rate-sensitive; Hold + neutral → range-bound, sell straddle.",
        "related": ["repo_rate", "stance", "vote_split", "taylor_rule"],
    },
    "union_budget": {
        "term": "Union Budget",
        "category": "macro",
        "event_type": "UNION_BUDGET",
        "definition": "Annual government budget presented Feb 1 at 11:00 IST by the Finance Minister. Sets fiscal deficit target, capex outlay, tax changes.",
        "why_matters": "India's biggest annual macro event. Sector-allocation winners can rally 5-15% over the next 30 days.",
        "trade_decision": "High capex → infra/cement/L&T benefit; tax relief → consumer/auto; tax hike on a sector → short that sector.",
        "related": ["fiscal_impulse", "capex_growth"],
    },

    # ---------- US MACRO ----------
    "us_cpi": {
        "term": "US CPI",
        "category": "macro",
        "event_type": "CPI",
        "definition": "US Consumer Price Index — released monthly at 8:30 AM ET by BLS.",
        "why_matters": "Drives Fed rate path → impacts DXY → impacts INR → impacts Indian IT sector + commodity sectors.",
        "trade_decision": "Hot US CPI → DXY rally → INR weakens → Nifty IT (TCS/INFY) gains; cool CPI → INR strength → IT lags.",
        "related": ["fed_funds", "fed_rbi_divergence"],
    },
    "fed_funds": {
        "term": "Fed Funds Rate",
        "category": "macro",
        "event_type": "FED_FUNDS",
        "definition": "Target overnight lending rate set by the FOMC. Foundation of all USD interest rates.",
        "why_matters": "Anchor for global capital flows. Higher Fed Funds = stronger USD = INR pressure = FII outflows from Indian equities.",
        "trade_decision": "Track Fed-RBI gap. Wide gap = INR carry favorable, sustains FII inflows; narrowing gap = INR pressure.",
        "related": ["us_cpi", "fed_rbi_divergence", "dxy"],
    },

    # ---------- OPTIONS / F&O ----------
    "max_pain": {
        "term": "Max Pain",
        "category": "options",
        "definition": "The strike price at which option writers (sellers) lose the least money if held to expiry. Sum of CE & PE intrinsic values is minimized at this strike.",
        "why_matters": "Acts as a 'magnet' near expiry — price often drifts toward max pain in the last 1-3 days of expiry week.",
        "trade_decision": "On expiry day, if spot is far from max pain, fade the divergence (sell the OTM strike that would lose if max pain is hit).",
        "related": ["pin_risk", "atm_straddle", "expiry_playbook"],
    },
    "pcr_oi": {
        "term": "PCR (OI)",
        "category": "options",
        "definition": "Put-Call Ratio by Open Interest = Total Put OI ÷ Total Call OI for the underlying.",
        "why_matters": "Sentiment gauge. PCR > 1.3 = bearish positioning (often contrarian bullish); PCR < 0.7 = bullish positioning (often contrarian bearish).",
        "trade_decision": "PCR at z-score > 1.5σ from rolling mean = contrarian fade signal.",
        "related": ["max_pain", "iv_skew", "pcr_extremes"],
    },
    "atm_straddle": {
        "term": "ATM Straddle",
        "category": "options",
        "definition": "Buying both Call and Put at the at-the-money strike, same expiry. Profits if the stock moves a lot in either direction.",
        "why_matters": "Straddle price = market's implied move. If actual range > straddle → buyer wins; if actual < straddle → seller wins.",
        "trade_decision": "Straddle priced 1σ above 90-day median = seller edge (sell the straddle); 1σ below = buyer edge (buy it).",
        "related": ["iv_crush", "straddle_edge", "max_pain"],
    },
    "iv_crush": {
        "term": "IV Crush",
        "category": "options",
        "definition": "Sharp drop in implied volatility immediately after a known event (earnings, RBI MPC). Option sellers profit; option buyers often lose despite a directional move.",
        "why_matters": "Buying options before an event is dangerous — even a correct direction can lose money if IV crush wipes out premium faster than spot moves.",
        "trade_decision": "Pre-event: short volatility (sell straddle/strangle). Avoid buying long options unless expecting >1σ move.",
        "related": ["atm_straddle", "iv_skew"],
    },
    "iv_skew": {
        "term": "IV Skew (25-delta)",
        "category": "options",
        "definition": "Difference between put IV and call IV at 25-delta strikes (~5% OTM). Positive skew = puts more expensive than calls = downside fear.",
        "why_matters": "Tail-risk gauge. Steep put skew flags institutional hedging — often precedes corrections.",
        "trade_decision": "Skew > +5% with VIX spike = defensive setup. Skew flat = complacency.",
        "related": ["india_vix", "iv_crush"],
    },
    "max_oi_walls": {
        "term": "Max-OI Walls",
        "category": "options",
        "definition": "Strikes with the highest open interest in calls (resistance) and puts (support).",
        "why_matters": "Acts as psychological/mechanical S/R levels. Heavy CE OI at 24500 = sellers defend that level — likely resistance.",
        "trade_decision": "Trade between max put-wall (support) and max call-wall (resistance) for range-bound days.",
        "related": ["max_pain", "pcr_oi"],
    },
    "pin_risk": {
        "term": "Pin Risk",
        "category": "options",
        "definition": "On expiry day, the tendency of price to gravitate toward the max-OI strike (the pin). Settlement at that exact strike causes 'pinning'.",
        "why_matters": "Holding options near pin strike at expiry creates assignment uncertainty — strike value can swing dramatically.",
        "trade_decision": "Avoid being long ATM options into expiry if pin strike is nearby; consider closing or rolling.",
        "related": ["max_pain", "max_oi_walls"],
    },
    "iron_condor": {
        "term": "Iron Condor",
        "category": "options",
        "definition": "4-leg neutral strategy: short OTM put, long farther OTM put (lower wing), short OTM call, long farther OTM call (upper wing). Profits if price stays between the short strikes at expiry.",
        "why_matters": "Premium-collection strategy with defined risk. Best deployed when implied vol is high and you expect range-bound action.",
        "trade_decision": "Sell condors before high-IV events; close at 50% profit target or 21 DTE — whichever first.",
        "related": ["atm_straddle", "iv_crush", "butterfly"],
    },
    "rollover_pct": {
        "term": "Rollover %",
        "category": "options",
        "definition": "% of next-month OI relative to (near + next) total OI in the last 5 trading days of the expiry month.",
        "why_matters": "High rollover (>75%) = traders extending positions = trend-following; low (<55%) = reduction = position-cut.",
        "trade_decision": "Rollover above 3-month avg + positive price action = continuation bias for next month.",
        "related": ["fii_positioning"],
    },
    "oi_buildup": {
        "term": "OI Buildup",
        "category": "options",
        "definition": "Classification of strike activity: long buildup (price↑ + OI↑), short buildup (price↓ + OI↑), short covering (price↑ + OI↓), long unwinding (price↓ + OI↓).",
        "why_matters": "Reveals smart-money positioning. Long buildup at a strike = fresh longs defending it; short buildup = fresh shorts attacking.",
        "trade_decision": "Trade with buildup direction; fade unwinding when momentum confirms.",
        "related": ["max_oi_walls", "rollover_pct"],
    },

    # ---------- TECHNICAL ----------
    "rsi": {
        "term": "RSI (14)",
        "category": "technical",
        "definition": "Relative Strength Index — momentum oscillator (0-100). >70 typically overbought, <30 oversold. 14-period default.",
        "why_matters": "Quick mean-reversion gauge. RSI extremes don't always reverse, but combined with trend, they're high-probability setups.",
        "trade_decision": "RSI <30 in long-term uptrend (12m mom > 0) = oversold-bounce candidate. RSI >75 in downtrend = exit signal.",
        "related": ["momentum_12m", "atr"],
    },
    "atr": {
        "term": "ATR (14)",
        "category": "technical",
        "definition": "Average True Range — average of true daily range over 14 days. Measures absolute volatility in price units.",
        "why_matters": "Sets risk-appropriate stop distances. 2× ATR is the canonical trailing-stop multiplier — wide enough to ride trends, tight enough to protect.",
        "trade_decision": "Suggested stop = current close − 2 × ATR. Use trailing-stop optimizer to test 1.5× / 2× / 2.5× / 3× per stock.",
        "related": ["trailing_stop", "vol_percentile"],
    },
    "dma_50_200": {
        "term": "50/200-DMA",
        "category": "technical",
        "definition": "Daily moving averages over 50 and 200 sessions. The 50-DMA is the medium-term trend; 200-DMA is the long-term trend.",
        "why_matters": "Golden cross (50 crossing above 200) = bullish regime change; death cross (50 below 200) = bearish.",
        "trade_decision": "Long-only above 200-DMA; trend-following entries on golden cross.",
        "related": ["golden_cross", "death_cross", "momentum_12m"],
    },
    "momentum_12m": {
        "term": "12m Momentum",
        "category": "technical",
        "definition": "Total return over the past 252 trading days (~1 year).",
        "why_matters": "Strongest single equity factor in academic finance. High 12m momentum predicts continued outperformance.",
        "trade_decision": "Top decile by 12m momentum is a winning strategy in trending markets; rotate monthly.",
        "related": ["relative_value", "rs_score"],
    },
    "rs_score": {
        "term": "Relative Strength",
        "category": "technical",
        "definition": "Stock's 63-day return minus its sector's average 63-day return. Positive = outperforming sector peers.",
        "why_matters": "Sector-neutral momentum. Buying RS leaders within strong sectors compounds two factors.",
        "trade_decision": "Filter scans by RS > +5 to focus on names already showing leadership.",
        "related": ["momentum_12m", "sector_rotation"],
    },
    "vol_percentile": {
        "term": "Vol Percentile (30d)",
        "category": "technical",
        "definition": "Where today's 30-day realized volatility ranks vs the stock's own 2-year history (0-100).",
        "why_matters": "Vol > 80th percentile = stock is in a stress regime; expand stops, reduce size.",
        "trade_decision": "When vol regime shifts from low to high decile, treat existing stops as too tight.",
        "related": ["atr", "vix_regime"],
    },
    "trailing_stop": {
        "term": "Trailing Stop",
        "category": "technical",
        "definition": "Dynamic stop that moves up as price rises but never down. Locks in gains while letting trends run.",
        "why_matters": "Pure ATR-based trailing stops outperform fixed-% stops on most stocks because they adapt to volatility.",
        "trade_decision": "Use trailing-stop optimizer per stock to find the multiplier that preserves max P&L.",
        "related": ["atr", "vol_percentile"],
    },

    # ---------- RISK / STATS ----------
    "sharpe": {
        "term": "Sharpe Ratio",
        "category": "risk",
        "definition": "Annualized excess return ÷ annualized volatility. (return − risk-free) / σ.",
        "why_matters": "Standard risk-adjusted return metric. Sharpe > 1 = good; > 2 = great; < 0.5 = portfolio is taking risk without reward.",
        "trade_decision": "If portfolio Sharpe < 0.5, either improve picks or de-leverage. Doesn't penalize upside vol — see Sortino.",
        "related": ["sortino", "max_drawdown"],
    },
    "sortino": {
        "term": "Sortino Ratio",
        "category": "risk",
        "definition": "Like Sharpe but penalizes only downside volatility. (return − risk-free) / downside σ.",
        "why_matters": "Better than Sharpe for asymmetric strategies (options selling, momentum). Doesn't punish you for upside spikes.",
        "trade_decision": "Sortino > Sharpe by a wide margin = asymmetric upside; you have a positively-skewed strategy.",
        "related": ["sharpe", "max_drawdown"],
    },
    "max_drawdown": {
        "term": "Max Drawdown",
        "category": "risk",
        "definition": "Worst peak-to-trough decline over the measurement window.",
        "why_matters": "Tells you the historical 'pain' of a strategy. Most retail can't stomach >20% drawdowns.",
        "trade_decision": "Match drawdown tolerance to position sizing. If max DD > 25%, halve the size.",
        "related": ["sharpe", "kelly", "vol_percentile"],
    },
    "kelly": {
        "term": "Kelly Criterion",
        "category": "risk",
        "definition": "Optimal bet size = (p×b − q) / b, where p=win rate, q=loss rate, b=avg-win/avg-loss ratio.",
        "why_matters": "Mathematically maximizes long-run growth. Most pros use 0.25× to 0.5× Kelly for safety (full Kelly is volatile).",
        "trade_decision": "If your backtest gives 60% win rate with 1.5× win/loss, full Kelly = 33%; use 16% (half Kelly) in production.",
        "related": ["risk_parity", "max_drawdown"],
    },
    "risk_parity": {
        "term": "Risk Parity",
        "category": "risk",
        "definition": "Position weights = 1/σ — each stock contributes equal risk. Lower-vol names get higher allocation.",
        "why_matters": "Smoother equity curve than equal-weight; avoids one volatile name dominating portfolio risk.",
        "trade_decision": "Use risk-parity for multi-stock portfolios; combine with correlation-adjusted sizing for clusters.",
        "related": ["correlation_adjusted", "kelly"],
    },
    "real_yield": {
        "term": "Real Yield",
        "category": "risk",
        "definition": "Nominal interest rate minus expected inflation. India: repo − CPI; US: 10Y Treasury − CPI.",
        "why_matters": "Positive real yields favor bonds over equities. Negative real yields drive equity multiples higher (TINA — there is no alternative).",
        "trade_decision": "India real yield > 2% = restrictive, equity headwind; < 0% = accommodative, equity tailwind.",
        "related": ["taylor_rule", "erp"],
    },
    "erp": {
        "term": "Equity Risk Premium",
        "category": "risk",
        "definition": "Earnings yield (1/P/E) minus the long-term bond yield. Tells you how much extra return you're paid for owning stocks vs bonds.",
        "why_matters": "Asset-allocation gauge. ERP > 2% = stocks attractive vs bonds; ERP < 0 = bonds preferred.",
        "trade_decision": "When ERP narrows below 0, rotate from equities to bonds at the asset-class level.",
        "related": ["real_yield", "fed_rbi_divergence"],
    },
    "taylor_rule": {
        "term": "Taylor Rule",
        "category": "risk",
        "definition": "Fair central-bank rate = neutral + 1.5×(CPI − target) + 0.5×(output gap). Compare to actual repo to gauge if RBI is too tight or too loose.",
        "why_matters": "Tells you when RBI is 'behind the curve' — actual repo above Taylor fair = hawkish, below = dovish.",
        "trade_decision": "RBI hawkish vs rule = expect future easing surprise; dovish = expect tightening surprise.",
        "related": ["rbi_mpc", "real_yield", "output_gap"],
    },
    "yield_curve": {
        "term": "Yield Curve (10Y-2Y)",
        "category": "risk",
        "definition": "Spread between 10-year and 2-year US Treasury yields. Negative = inversion (recession warning).",
        "why_matters": "Most reliable historical recession indicator. Inversions have preceded every US recession in the last 50 years.",
        "trade_decision": "Sustained inversion → de-risk equities, increase quality bonds. Use NY Fed logit model for 12-month recession odds.",
        "related": ["fed_funds", "real_yield"],
    },

    # ---------- REGIMES ----------
    "rbi_regime": {
        "term": "RBI Regime",
        "category": "regime",
        "definition": "Current phase of the RBI rate cycle: hiking, cutting, or hold (pause).",
        "why_matters": "Same indicator surprise produces different reactions in different regimes (e.g., CPI beat in hiking regime is much more bearish for stocks than in cutting).",
        "trade_decision": "Filter all event playbooks by current regime. Today's 'cutting' regime → use cutting-cycle analogs only.",
        "related": ["rbi_mpc", "stance"],
    },
    "stance": {
        "term": "RBI Stance",
        "category": "regime",
        "definition": "RBI's forward-guidance language: 'accommodative', 'neutral', 'withdrawal of accommodation', 'calibrated tightening'.",
        "why_matters": "Often more market-moving than the rate decision itself. Stance change = pivot signal.",
        "trade_decision": "Stance shift hawkish→neutral or vice versa is a strong pivot signal — see stance-change reaction history.",
        "related": ["rbi_mpc", "rbi_regime"],
    },
    "vote_split": {
        "term": "Vote Split",
        "category": "regime",
        "definition": "How the 6-member MPC voted on the rate decision (e.g., 6-0, 5-1, 4-2). Dissents reveal future direction.",
        "why_matters": "A 4-2 split means 2 members already want a different decision — points to where the next move will be.",
        "trade_decision": "Wider splits historically precede policy changes within 2 meetings.",
        "related": ["rbi_mpc", "stance"],
    },
    "vix_regime": {
        "term": "India VIX Regime",
        "category": "regime",
        "definition": "Current level of India VIX (30-day forward implied vol of Nifty options). <13 = complacent, 13-20 = normal, 20-30 = elevated, >30 = stress.",
        "why_matters": "Determines option-selling vs option-buying edge. Low VIX = sellers eat; high VIX = buyers eat.",
        "trade_decision": "VIX < 13 = sell straddles; VIX > 22 = buy puts as portfolio hedge.",
        "related": ["iv_skew", "iv_crush"],
    },
    "cross_asset_regime": {
        "term": "Cross-Asset Regime",
        "category": "regime",
        "definition": "Composite of Nifty 21d return + sector breadth + VIX level → risk_on / neutral / risk_off classification.",
        "why_matters": "Single number summary of market mood. Risk-on regimes favor cyclicals + small caps; risk-off favors defensives + cash.",
        "trade_decision": "Adjust gross exposure by regime: risk_on = 100%, neutral = 70%, risk_off = 40%.",
        "related": ["vix_regime", "breadth_regime"],
    },
    "breadth_regime": {
        "term": "Breadth Regime",
        "category": "regime",
        "definition": "% of Nifty-500 stocks trading above their 50-DMA (and 200-DMA). >70% = risk-on; <30% = risk-off.",
        "why_matters": "Reveals if the index is being held up by a few mega-caps (narrow) or broad participation (healthy).",
        "trade_decision": "Narrow breadth in a rising market = sell rally; broad breadth = trend continues.",
        "related": ["cross_asset_regime", "rs_score"],
    },

    # ---------- SCORES / DERIVED ----------
    "exit_score": {
        "term": "Exit Score",
        "category": "score",
        "definition": "Composite 0-100: combines RSI extremes, distance from 52w high, momentum failure, earnings proximity, vol regime. ≥70 = EXIT, ≥45 = TRIM, else HOLD.",
        "why_matters": "Single-number action signal that aggregates 5 weaker signals into a strong one.",
        "trade_decision": "EXIT tag on a holding → trim 50% immediately; TRIM → tighten stop to 1× ATR.",
        "related": ["rsi", "momentum_12m", "vol_percentile"],
    },
    "conviction_score": {
        "term": "Conviction Score",
        "category": "score",
        "definition": "0-100 confidence in a stock's reaction to a specific event type. Combines avg directional return + consistency (Sharpe-like) + sample size.",
        "why_matters": "Prevents 'overfitting to one good outcome' — gives proper weight to repeatability and sample.",
        "trade_decision": "Trade only setups with conviction score ≥ 60 and sample size ≥ 10.",
        "related": ["event_stock_stats", "consistency"],
    },
    "straddle_edge": {
        "term": "Straddle Edge",
        "category": "score",
        "definition": "ATM straddle price minus realized expiry-day range. Positive = straddle was overpriced (seller wins); negative = underpriced.",
        "why_matters": "Direct profitability signal for short-straddle strategy. Aggregate across history → win rate.",
        "trade_decision": "If 90-day average straddle edge is positive AND today's IV is in top quartile → sell straddle.",
        "related": ["atm_straddle", "iv_crush"],
    },
    "surprise_norm": {
        "term": "Normalized Surprise (σ)",
        "category": "score",
        "definition": "(Actual − rolling mean) / rolling stdev. Lets you compare surprises across eras and indicators.",
        "why_matters": "A 0.3% CPI surprise in 2010 vs 2024 has very different market impact. Normalizing makes them comparable.",
        "trade_decision": "Surprises > ±2σ are 'extreme' historically — widest market reactions; use as the signal threshold.",
        "related": ["surprise_percentile"],
    },

    # ---------- MARKET MICROSTRUCTURE ----------
    "fii_dii": {
        "term": "FII / DII Flow",
        "category": "macro",
        "definition": "Daily net buy (or sell) of Indian equities by Foreign Institutional Investors and Domestic Institutional Investors (mutual funds, insurance).",
        "why_matters": "FII flow drives short-term direction; DII supports drawdowns. Persistent FII selling = currency + equity pressure.",
        "trade_decision": "5+ consecutive days of FII selling = bearish; FII buy + DII buy day = strong bullish confirmation.",
        "related": ["fed_rbi_divergence", "dxy"],
    },
    "fed_rbi_divergence": {
        "term": "Fed-RBI Rate Gap",
        "category": "macro",
        "definition": "US Fed Funds rate minus India repo rate. Positive = US offers higher rates than India.",
        "why_matters": "Drives INR. Wide positive gap = INR pressure (capital flows to USD); narrow = INR support.",
        "trade_decision": "Gap widening rapidly = short USD/INR pair, short Nifty IT (loses on INR strength reversal).",
        "related": ["fed_funds", "rbi_mpc"],
    },
    "fiscal_impulse": {
        "term": "Fiscal Impulse",
        "category": "macro",
        "definition": "Year-on-year change in budget capex + fiscal deficit. Positive impulse = stimulative; negative = contractionary.",
        "why_matters": "Predicts cyclical sector performance over 6-12 months. Stimulative fiscal → infra/cement/auto rally.",
        "trade_decision": "Capex growth Δ > +5% YoY → overweight L&T, ABB, Siemens, Cummins for 6 months.",
        "related": ["union_budget", "in_iip"],
    },
    "output_gap": {
        "term": "Output Gap",
        "category": "macro",
        "definition": "Difference between actual and potential GDP. Positive = above capacity (inflationary); negative = slack (deflationary).",
        "why_matters": "Feeds into Taylor rule. Used by RBI to calibrate hawkish/dovish bias beyond just CPI.",
        "trade_decision": "Output gap negative + CPI in target = strong rate-cut window — long bonds, long Bank Nifty.",
        "related": ["taylor_rule", "in_iip", "in_gdp"],
    },
}


# ============================================================
# Market tagging — each term applies to global / commodities / india / all
# ============================================================
# Convention:
#   - india terms (RBI, Union Budget, Indian indicators, India F&O) → "india"
#   - global terms (US/Fed, treasury yield, DXY) → "global"
#   - commodities terms (EIA, OPEC, WTI/Brent/Gold, China PMI, LME) → "commodities"
#   - cross-cutting analytics (RSI, ATR, Sharpe, Kelly, etc.) → "all"

MARKET_BY_SLUG: dict[str, str] = {
    # India macro
    "in_cpi": "india", "in_wpi": "india", "in_iip": "india",
    "in_gst": "india", "in_gdp": "india",
    "rbi_mpc": "india", "union_budget": "india",
    "fii_dii": "india", "fed_rbi_divergence": "india",
    "fiscal_impulse": "india", "output_gap": "india",
    # US / global macro
    "us_cpi": "global", "fed_funds": "global", "yield_curve": "global",
    # India options / F&O
    "max_pain": "india", "pcr_oi": "india", "atm_straddle": "india",
    "iv_crush": "india", "iv_skew": "india", "max_oi_walls": "india",
    "pin_risk": "india", "iron_condor": "india", "rollover_pct": "india",
    "oi_buildup": "india",
    # India regimes
    "rbi_regime": "india", "stance": "india", "vote_split": "india",
    "vix_regime": "india",
    "cross_asset_regime": "india", "breadth_regime": "india",
    # India composite scores
    "exit_score": "india", "conviction_score": "india",
    "straddle_edge": "india", "surprise_norm": "all",
    # Cross-cutting analytics → all markets
    "rsi": "all", "atr": "all", "dma_50_200": "all",
    "momentum_12m": "all", "rs_score": "all", "vol_percentile": "all",
    "trailing_stop": "all",
    "sharpe": "all", "sortino": "all", "max_drawdown": "all",
    "kelly": "all", "risk_parity": "all",
    "real_yield": "all", "erp": "all", "taylor_rule": "all",
}


# ============================================================
# Additional global + commodities terms (extend GLOSSARY in place)
# ============================================================
_EXTRA: dict[str, dict] = {
    "nfp": {
        "term": "Non-Farm Payrolls",
        "category": "macro",
        "event_type": "NFP",
        "definition": "Monthly US employment report (jobs added, unemployment, wages). Released first Friday at 8:30 AM ET by BLS.",
        "why_matters": "Single biggest USD-mover of the month. Drives Fed rate path → DXY → INR → IT sector pass-through.",
        "trade_decision": "Hot NFP → DXY rally → short Nifty IT; cool NFP → DXY weakness → long IT.",
        "related": ["us_cpi", "fed_funds"],
    },
    "us_pce": {
        "term": "US PCE",
        "category": "macro",
        "event_type": "PCE",
        "definition": "Personal Consumption Expenditures price index — Fed's preferred inflation gauge. Monthly.",
        "why_matters": "More market-relevant than CPI for predicting Fed decisions because the Fed targets PCE.",
        "trade_decision": "PCE surprise above forecast = hawkish Fed = USD strength = INR pressure.",
        "related": ["us_cpi", "fed_funds"],
    },
    "fomc": {
        "term": "FOMC Decision",
        "category": "macro",
        "event_type": "FED_FUNDS",
        "definition": "Federal Open Market Committee announces rate decision + statement + dot-plot. 8 times/year, 2:00 PM ET.",
        "why_matters": "Sets global risk-on/off. Hawkish surprise crushes EM equities; dovish surprise lifts Indian IT, banks via FII inflows.",
        "trade_decision": "Two-act play: decision then press conference. Often the press conference reverses the initial reaction.",
        "related": ["fed_funds", "us_cpi", "fed_rbi_divergence"],
    },
    "dxy": {
        "term": "DXY (Dollar Index)",
        "category": "macro",
        "definition": "Trade-weighted basket of USD vs EUR, JPY, GBP, CAD, SEK, CHF. Range typically 90-115.",
        "why_matters": "Inverse-correlated with risk assets and EM currencies including INR.",
        "trade_decision": "DXY breakout above range = INR pressure + commodity headwind. Watch for trend changes.",
        "related": ["fed_funds", "us_cpi"],
    },
    "ecb_rate": {
        "term": "ECB Rate Decision",
        "category": "macro",
        "definition": "European Central Bank deposit rate. 8x/year, statement at 13:45 CET, press conference 14:30 CET.",
        "why_matters": "Drives EUR/USD. Often more market-moving than the rate itself is the press conference language.",
        "trade_decision": "Press conference often reverses initial decision-candle. Wait for full statement before fading.",
        "related": ["us_cpi", "fed_funds"],
    },

    # ---------- Commodities ----------
    "eia_inventory": {
        "term": "EIA Crude Inventory",
        "category": "macro",
        "definition": "US Energy Information Administration weekly petroleum stocks. Released Wed 10:30 ET. Surprise builds/draws of >3M bbl move WTI by $1.50-3.00.",
        "why_matters": "The 'NFP for oil'. Single biggest weekly catalyst for crude prices.",
        "trade_decision": "Pre-announcement: short straddle if expected change is small; surprise builds → short WTI for 4-hr move.",
        "related": ["wti", "brent"],
    },
    "opec_meeting": {
        "term": "OPEC+ Meeting",
        "category": "macro",
        "definition": "Production cut/increase decisions by OPEC+ (OPEC + Russia + 9 allies). Roughly bi-monthly.",
        "why_matters": "Supply-side shock to crude. Voluntary cuts above 1M bbl/day produce $5-10 crude rallies.",
        "trade_decision": "Pre-meeting positioning: lean long if previous quote signaled cuts; fade if 'extension' is the most likely outcome (no surprise).",
        "related": ["wti", "brent", "eia_inventory"],
    },
    "wasde": {
        "term": "USDA WASDE",
        "category": "macro",
        "definition": "World Agricultural Supply and Demand Estimates — monthly USDA report, primary driver for corn, wheat, soybeans.",
        "why_matters": "Surprise revisions to harvest yield estimates produce 3-5% intraday moves in agri futures.",
        "trade_decision": "Position-size cut on report day — agri products are wide-range.",
        "related": [],
    },
    "wti": {
        "term": "WTI Crude",
        "category": "macro",
        "definition": "West Texas Intermediate crude oil futures. US benchmark. Trades on NYMEX.",
        "why_matters": "Primary energy benchmark for North America. Drives gasoline, refiners, OMC stocks (BPCL, HPCL, IOC in India).",
        "trade_decision": "WTI > $90 sustained = upstream stocks (ONGC, OIL India) win; WTI < $70 = downstream (BPCL, HPCL) win on margin.",
        "related": ["brent", "eia_inventory", "opec_meeting"],
    },
    "brent": {
        "term": "Brent Crude",
        "category": "macro",
        "definition": "Brent crude futures — global oil benchmark. Trades on ICE.",
        "why_matters": "More relevant for Asian/European markets including India. Brent-WTI spread reveals shipping/transport bottlenecks.",
        "trade_decision": "Brent-WTI spread > $5 = arbitrage; > $10 = supply shock signal.",
        "related": ["wti", "eia_inventory"],
    },
    "china_pmi": {
        "term": "China PMI",
        "category": "macro",
        "definition": "Purchasing Managers' Index — manufacturing activity proxy. Above 50 = expansion, below = contraction.",
        "why_matters": "China's industrial demand drives global commodities. PMI > 52 → metals + crude rally; < 48 → commodity sell-off.",
        "trade_decision": "PMI uptick → long metals (Hindalco, Tata Steel); downtick → short metals.",
        "related": ["wti", "brent"],
    },
    "lme_copper": {
        "term": "LME Copper Stocks",
        "category": "macro",
        "definition": "London Metal Exchange copper warehouse inventory. Falling stocks = tightening supply = bullish copper.",
        "why_matters": "Copper price = global growth proxy ('Dr. Copper'). LME stocks lead price moves by 1-2 weeks.",
        "trade_decision": "LME stocks down 15%+ in 4 weeks = bullish for Hindalco, Vedanta, Hindustan Copper.",
        "related": ["china_pmi"],
    },
    "gold": {
        "term": "Gold",
        "category": "macro",
        "definition": "Gold spot price. Driven by real yields, USD, central bank buying, and crisis demand.",
        "why_matters": "Inverse to real yields, inverse to USD. Hedge vs inflation. India is world's 2nd largest consumer.",
        "trade_decision": "Long gold when real yields negative + USD weakening; short when real yields > 2% + USD rising.",
        "related": ["real_yield", "dxy"],
    },
    "natgas": {
        "term": "Natural Gas",
        "category": "macro",
        "definition": "Henry Hub natural gas futures. Highly seasonal (winter heating demand peaks).",
        "why_matters": "Wide intraday ranges. EIA storage report (Thursday 10:30 ET) is the weekly catalyst.",
        "trade_decision": "Natgas best traded as a short-vol instrument outside winter weather events.",
        "related": ["eia_inventory"],
    },
}


# Add market tags to extras
for slug in ("nfp","us_pce","fomc","dxy","ecb_rate"):
    MARKET_BY_SLUG[slug] = "global"
for slug in ("eia_inventory","opec_meeting","wasde","wti","brent",
             "china_pmi","lme_copper","gold","natgas"):
    MARKET_BY_SLUG[slug] = "commodities"

GLOSSARY.update(_EXTRA)


# ============================================================
# Forex-specific glossary — pairs, concepts, sessions, central banks
# ============================================================
_FOREX: dict[str, dict] = {
    # ---------- Currency pairs ----------
    "eurusd": {
        "term": "EUR/USD",
        "category": "macro",
        "definition": "Euro vs US Dollar. The world's most-traded currency pair (~25% of global FX volume).",
        "why_matters": "Lowest spreads, deepest liquidity, cleanest reactions to US macro releases. The default starting pair for new forex traders.",
        "trade_decision": "Most reactive to FOMC, US CPI, NFP, ECB. Trade major-event playbooks here first.",
        "related": ["dxy", "us_cpi", "fed_funds", "ecb_rate"],
    },
    "gbpusd": {
        "term": "GBP/USD (Cable)",
        "category": "macro",
        "definition": "British Pound vs US Dollar. Nicknamed 'Cable' from the trans-Atlantic cable that transmitted prices in the 19th century.",
        "why_matters": "More volatile than EUR/USD — wider intraday ranges. Very sensitive to UK political news + BOE.",
        "trade_decision": "Carries higher pip-cost; size positions ~20% smaller than EUR/USD. Best traded around BOE or US events.",
        "related": ["boe", "us_cpi"],
    },
    "usdjpy": {
        "term": "USD/JPY",
        "category": "macro",
        "definition": "US Dollar vs Japanese Yen. JPY is the classic safe-haven currency — strengthens in risk-off.",
        "why_matters": "Inverse correlation with risk assets (S&P, Nifty). Falling USD/JPY = JPY strengthening = risk-off signal.",
        "trade_decision": "Hawkish Fed → USD/JPY up; risk-off → JPY rallies → USD/JPY down. Watch for BOJ intervention above 150.",
        "related": ["boj", "fed_funds", "safe_haven"],
    },
    "audusd": {
        "term": "AUD/USD",
        "category": "macro",
        "definition": "Australian Dollar vs US Dollar. AUD is a 'commodity currency' — driven by iron ore, China demand, and RBA rates.",
        "why_matters": "Best forex proxy for China growth + global risk appetite. Often called the 'risk currency'.",
        "trade_decision": "Long AUD/USD on China stimulus headlines or commodity rally; short on China slowdown.",
        "related": ["china_pmi", "rba"],
    },
    "usdcad": {
        "term": "USD/CAD",
        "category": "macro",
        "definition": "US Dollar vs Canadian Dollar. CAD is heavily oil-correlated (Canada exports crude).",
        "why_matters": "WTI rally → CAD strengthens → USD/CAD falls. Useful as a forex proxy for crude direction.",
        "trade_decision": "Cross-asset trade: long WTI + short USD/CAD when crude breaks out.",
        "related": ["wti", "boc"],
    },
    "usdchf": {
        "term": "USD/CHF",
        "category": "macro",
        "definition": "US Dollar vs Swiss Franc. CHF is a safe-haven currency (along with JPY).",
        "why_matters": "Inverse to EUR/USD historically (~−0.95 correlation). Often used as a hedge.",
        "trade_decision": "If long EUR/USD and want to hedge USD risk, short USD/CHF gives directional offset.",
        "related": ["safe_haven", "snb"],
    },
    "nzdusd": {
        "term": "NZD/USD (Kiwi)",
        "category": "macro",
        "definition": "New Zealand Dollar vs US Dollar. NZD is sensitive to dairy prices and RBNZ rates.",
        "why_matters": "Most volatile of the major USD pairs. Often moves in sympathy with AUD.",
        "trade_decision": "Wider spreads + smaller volume → reduce position size. Trade RBNZ + NZ employment closely.",
        "related": ["audusd"],
    },
    "majors_minors": {
        "term": "Majors / Minors / Exotics",
        "category": "macro",
        "definition": "Pair categories. Majors = USD-paired with EUR/JPY/GBP/CHF/CAD/AUD/NZD (7 pairs, tightest spreads). Minors = G10 cross-pairs without USD (e.g. EUR/GBP). Exotics = USD vs emerging market currencies (USD/INR, USD/TRY).",
        "why_matters": "Spreads + liquidity scale dramatically by category. Majors have 0.1-1 pip spread; exotics can have 50+ pips.",
        "trade_decision": "Beginners stick to majors. Exotics need wider stops + smaller size to compensate for spread cost.",
        "related": ["pip", "spread"],
    },
    "cross_pairs": {
        "term": "Cross-Pairs",
        "category": "macro",
        "definition": "Currency pairs that don't include USD: EUR/JPY, EUR/GBP, GBP/JPY, AUD/JPY, etc.",
        "why_matters": "Cleaner expression of relative central-bank divergence (e.g. ECB vs BOJ via EUR/JPY) — strips out USD noise.",
        "trade_decision": "EUR/JPY = great risk-on/off proxy; GBP/JPY = highest-volatility major cross — only trade with experience.",
        "related": ["majors_minors", "carry_trade"],
    },

    # ---------- Mechanics ----------
    "pip": {
        "term": "Pip",
        "category": "technical",
        "definition": "Smallest standard price increment for a forex pair. EUR/USD pip = 0.0001 (4th decimal). USD/JPY pip = 0.01 (2nd decimal because JPY is high-value).",
        "why_matters": "All forex P&L is measured in pips. Knowing pip size per pair = knowing your position's $ exposure per tick.",
        "trade_decision": "1 standard lot of EUR/USD = $10 per pip; mini lot = $1; micro lot = $0.10. Size to risk per trade.",
        "related": ["lot_size", "leverage"],
    },
    "lot_size": {
        "term": "Lot Size",
        "category": "technical",
        "definition": "Standard lot = 100,000 units of base currency. Mini = 10,000. Micro = 1,000. Nano = 100.",
        "why_matters": "Drives both your pip-value and your margin requirement. Larger lots = larger swings + larger margin.",
        "trade_decision": "Risk no more than 1-2% per trade. Calculate: position_size = (account × risk%) / (stop_pips × pip_value).",
        "related": ["pip", "leverage", "margin"],
    },
    "leverage": {
        "term": "Leverage",
        "category": "technical",
        "definition": "Borrowed exposure ratio. 50:1 leverage means a $1,000 deposit can control a $50,000 position.",
        "why_matters": "Amplifies both gains and losses. Most retail forex deaths come from over-leverage, not bad analysis.",
        "trade_decision": "Just because the broker offers 500:1 doesn't mean use it. Pros run effective leverage of 5-10:1.",
        "related": ["lot_size", "margin"],
    },
    "margin": {
        "term": "Margin",
        "category": "technical",
        "definition": "Capital your broker locks up to support an open position. Free margin = balance − margin used.",
        "why_matters": "Margin call triggers if equity falls below required margin → forced position close at the worst moment.",
        "trade_decision": "Keep margin used < 25% of account. Leaves room for adverse moves without auto-liquidation.",
        "related": ["leverage", "lot_size"],
    },
    "spread": {
        "term": "Bid-Ask Spread",
        "category": "technical",
        "definition": "Difference between the bid (sell) and ask (buy) price. Your immediate cost-to-trade.",
        "why_matters": "On EUR/USD, typical spread is 0.5-1 pip. On exotics it can be 20-100 pips. Spread eats your edge.",
        "trade_decision": "Trade in liquid hours (London/NY overlap) for tightest spreads. Avoid trading 5 minutes before/after major events when spreads blow out.",
        "related": ["forex_sessions", "slippage"],
    },
    "slippage": {
        "term": "Slippage",
        "category": "technical",
        "definition": "Difference between expected fill price and actual fill price. Worse during news, gap opens, illiquid hours.",
        "why_matters": "Stop orders can fill 5-50 pips worse than the stop level during fast moves — destroys risk math.",
        "trade_decision": "Use guaranteed-stop orders (paid) for event-day trades; use limit orders instead of market orders during news.",
        "related": ["spread"],
    },
    "forex_sessions": {
        "term": "Forex Sessions",
        "category": "macro",
        "definition": "Forex trades 24h on weekdays via 4 overlapping sessions: Sydney (22:00-07:00 UTC), Tokyo (00:00-09:00), London (08:00-17:00), New York (13:00-22:00).",
        "why_matters": "Volatility + liquidity peak during London-NY overlap (13:00-17:00 UTC). Asian session is quietest.",
        "trade_decision": "Trade pairs whose home currencies are in active session. EUR/USD best in London-NY; USD/JPY best in Tokyo-London.",
        "related": ["spread"],
    },
    "carry_trade": {
        "term": "Carry Trade",
        "category": "macro",
        "definition": "Borrow in low-yielding currency (JPY, CHF), invest in high-yielding currency (AUD, NZD, EM). Profit from interest rate differential + favorable spot move.",
        "why_matters": "Drives long-term forex trends. AUD/JPY is the classic carry pair.",
        "trade_decision": "Carry works in low-vol regimes; unwinds violently in risk-off (carry pairs collapse). Track VIX as carry risk gauge.",
        "related": ["fed_rbi_divergence", "interest_diff", "safe_haven"],
    },
    "interest_diff": {
        "term": "Interest Rate Differential",
        "category": "macro",
        "definition": "Difference in policy rates between two currencies' central banks. Drives long-term forex trends + swap costs.",
        "why_matters": "Currency with higher rate tends to appreciate over time, all else equal. Captures the carry-trade edge.",
        "trade_decision": "Wide and widening differential = strong directional trend; narrowing = mean-reversion candidate.",
        "related": ["carry_trade", "fed_funds", "ecb_rate"],
    },
    "safe_haven": {
        "term": "Safe-Haven Currencies",
        "category": "macro",
        "definition": "Currencies that strengthen during global stress: USD, JPY, CHF (and gold as a non-currency haven).",
        "why_matters": "Risk-off triggers automatic flow into safe havens. Predicts cross-pair behavior in crisis weeks.",
        "trade_decision": "VIX spike + S&P falling → expect JPY/CHF to rally, AUD/NZD/EM to weaken.",
        "related": ["usdjpy", "usdchf", "carry_trade"],
    },
    "qe_qt": {
        "term": "QE / QT (Quantitative Easing/Tightening)",
        "category": "macro",
        "definition": "Central bank balance-sheet expansion (QE = bond buying, currency dilution) or contraction (QT = passive runoff, currency support).",
        "why_matters": "QE weakens currency → equity inflation; QT strengthens currency → equity drag. Long-term regime driver.",
        "trade_decision": "Track Fed balance-sheet weekly H.4.1 release. Inflection from QT to QE often precedes a 10-15% USD decline.",
        "related": ["fed_funds", "fomc"],
    },
    "intervention": {
        "term": "Central Bank Intervention",
        "category": "macro",
        "definition": "Direct currency-market action by a central bank (typically MOF + BOJ for JPY) to weaken or strengthen its currency.",
        "why_matters": "Produces 200-500 pip spikes within minutes. Unhedged shorts get destroyed.",
        "trade_decision": "USD/JPY above 150 = high BOJ intervention risk. Reduce size. Set wider stops or stay flat.",
        "related": ["usdjpy", "boj"],
    },

    # ---------- Other central banks ----------
    "boe": {
        "term": "BOE (Bank of England)",
        "category": "macro",
        "definition": "UK central bank. 9-member MPC, decides Bank Rate 8x/year. Decisions Thursday 12:00 GMT.",
        "why_matters": "Drives GBP/USD + EUR/GBP. Vote-split (e.g. 7-2) is critical — dissents reveal next move.",
        "trade_decision": "BOE typically more market-moving on stance than on the actual rate decision. Trade the 5-min reversal pattern post-statement.",
        "related": ["gbpusd", "ecb_rate"],
    },
    "boj": {
        "term": "BOJ (Bank of Japan)",
        "category": "macro",
        "definition": "Japan's central bank. Famously dovish — held rates at zero/negative for decades.",
        "why_matters": "BOJ stance changes are rare and explosive — 200+ pip moves in USD/JPY when policy shifts.",
        "trade_decision": "Watch yield-curve control (YCC) tweaks. Any shift hawkish = JPY rally + carry-trade unwind.",
        "related": ["usdjpy", "intervention", "carry_trade"],
    },
    "rba": {
        "term": "RBA (Reserve Bank of Australia)",
        "category": "macro",
        "definition": "Australia's central bank. Decides cash rate first Tuesday of most months at 14:30 AEDT.",
        "why_matters": "Drives AUD/USD. RBA tone shifts (hawkish↔dovish) often produce 80-150 pip moves.",
        "trade_decision": "RBA closely linked to China — hawkish RBA + strong China PMI = AUD rally.",
        "related": ["audusd", "china_pmi"],
    },
    "boc": {
        "term": "BOC (Bank of Canada)",
        "category": "macro",
        "definition": "Canada's central bank. Decides overnight rate 8x/year, announcement Wednesday 10:00 ET.",
        "why_matters": "Drives USD/CAD. BOC reactivity to oil moves makes USD/CAD a 'cross' between rate diff and crude.",
        "trade_decision": "BOC + WTI alignment = strong directional CAD trend; divergence = mean-reversion setup.",
        "related": ["usdcad", "wti"],
    },
    "snb": {
        "term": "SNB (Swiss National Bank)",
        "category": "macro",
        "definition": "Switzerland's central bank. Famously intervenes in CHF to manage strength (e.g. removed EUR/CHF floor in 2015 — 30% spike).",
        "why_matters": "Surprise SNB action can produce historic moves. CHF safe-haven flows + SNB pushback create whipsaws.",
        "trade_decision": "SNB rate decisions quarterly (Thu 09:30 CET). Reduce CHF exposure size around announcements.",
        "related": ["usdchf", "intervention", "safe_haven"],
    },
    "ism_pmi": {
        "term": "ISM Manufacturing PMI",
        "category": "macro",
        "definition": "Institute for Supply Management's monthly US manufacturing index. >50 = expansion. Released first business day at 10:00 ET.",
        "why_matters": "Leading indicator for NFP (typically by 1 month). Strong PMI tends to precede strong NFP.",
        "trade_decision": "Use PMI as a 30-day forward signal for USD direction.",
        "related": ["nfp", "us_cpi"],
    },
    "retail_sales": {
        "term": "US Retail Sales",
        "category": "macro",
        "definition": "Monthly US consumer spending data. Released ~15th at 8:30 ET by Census Bureau.",
        "why_matters": "Consumer = 70% of US GDP. Strong retail = strong economy = hawkish Fed bias.",
        "trade_decision": "Hot retail print → DXY rally + S&P rally (until rate fears overwhelm) → INR pressure.",
        "related": ["us_cpi", "fed_funds"],
    },
    "jobless_claims": {
        "term": "Initial Jobless Claims",
        "category": "macro",
        "definition": "Weekly count of new US unemployment-benefit filings. Released every Thursday 8:30 ET.",
        "why_matters": "Highest-frequency labor data. Sustained climbs above 300k = recession warning.",
        "trade_decision": "4-week MA matters more than single prints. Use as a leading indicator vs NFP.",
        "related": ["nfp", "us_cpi"],
    },
}

GLOSSARY.update(_FOREX)
for slug in _FOREX.keys():
    MARKET_BY_SLUG[slug] = "global"


def _market_for(slug: str) -> str:
    return MARKET_BY_SLUG.get(slug, "all")


# Build slug → category index for the list endpoint
def _list_terms() -> list[dict]:
    return [
        {"slug": slug, "term": v["term"], "category": v["category"],
         "market": _market_for(slug),
         "why_matters": v["why_matters"][:120]}
        for slug, v in GLOSSARY.items()
    ]


@router.get("/terms")
async def list_terms(category: str | None = None, market: str | None = None, q: str | None = None):
    items = _list_terms()
    if category:
        items = [t for t in items if t["category"] == category]
    if market and market != "all":
        items = [t for t in items if t["market"] in (market, "all")]
    if q:
        ql = q.lower()
        items = [t for t in items if ql in t["term"].lower() or ql in t["slug"].lower()]
    items.sort(key=lambda x: x["term"])
    return {"terms": items,
            "categories": sorted({t["category"] for t in _list_terms()}),
            "markets": ["global", "commodities", "india"]}


@router.get("/term/{slug}")
async def term_detail(slug: str):
    g = GLOSSARY.get(slug.lower())
    if not g:
        raise HTTPException(404, f"unknown term '{slug}'")

    # Enrich with live data when this term maps to a real event_type
    out: dict = {"slug": slug, "market": _market_for(slug), **g}
    et = g.get("event_type")
    if et and et in {"IN_CPI","IN_WPI","IN_IIP","IN_GST","IN_GDP","RBI_MPC","UNION_BUDGET"}:
        async with engine.connect() as conn:
            latest = (await conn.execute(text("""
                SELECT release_time_utc, actual, prior, surprise_raw, surprise_norm,
                       repo_rate, stance, rbi_regime
                FROM india_events
                WHERE event_type = :et AND actual IS NOT NULL
                ORDER BY release_time_utc DESC LIMIT 1
            """), {"et": et})).first()
            if latest:
                m = latest._mapping
                out["latest_release"] = {
                    "release_time": m["release_time_utc"].isoformat(),
                    "actual": float(m["actual"]) if m["actual"] is not None else None,
                    "prior": float(m["prior"]) if m["prior"] is not None else None,
                    "surprise_raw": float(m["surprise_raw"]) if m["surprise_raw"] is not None else None,
                    "surprise_norm": float(m["surprise_norm"]) if m["surprise_norm"] is not None else None,
                    "repo_rate": float(m["repo_rate"]) if m["repo_rate"] is not None else None,
                    "stance": m["stance"], "regime": m["rbi_regime"],
                }
            # Most-impactful past example: highest absolute Nifty 5d move
            example = (await conn.execute(text("""
                WITH evs AS (
                  SELECT e.release_time_utc, e.release_time_utc::date AS d, e.actual, e.surprise_raw
                  FROM india_events e
                  WHERE e.event_type = :et AND e.release_time_utc < CURRENT_DATE - INTERVAL '5 days'
                ),
                paired AS (
                  SELECT ev.d, ev.actual, ev.surprise_raw,
                         (SELECT close FROM price_candles WHERE instrument='NIFTY' AND time::date <= ev.d
                          ORDER BY time DESC LIMIT 1) AS pre,
                         (SELECT close FROM price_candles WHERE instrument='NIFTY' AND time::date >= ev.d + INTERVAL '5 days'
                          ORDER BY time ASC LIMIT 1) AS post
                  FROM evs ev
                )
                SELECT d, actual, surprise_raw, pre, post,
                       (post - pre) / pre * 100 AS pct
                FROM paired WHERE pre IS NOT NULL AND post IS NOT NULL
                ORDER BY ABS((post - pre) / pre) DESC NULLS LAST LIMIT 1
            """), {"et": et})).first()
            if example:
                em = example._mapping
                out["most_impactful_example"] = {
                    "date": str(em["d"]),
                    "actual": float(em["actual"]) if em["actual"] is not None else None,
                    "surprise_raw": float(em["surprise_raw"]) if em["surprise_raw"] is not None else None,
                    "nifty_pre": float(em["pre"]),
                    "nifty_post_5d": float(em["post"]),
                    "nifty_5d_change_pct": round(float(em["pct"]), 2),
                }
            # Aggregate impact summary
            agg = (await conn.execute(text("""
                WITH evs AS (
                  SELECT e.release_time_utc::date AS d FROM india_events e
                  WHERE e.event_type = :et
                ),
                paired AS (
                  SELECT (SELECT close FROM price_candles WHERE instrument='NIFTY' AND time::date <= ev.d
                          ORDER BY time DESC LIMIT 1) AS pre,
                         (SELECT close FROM price_candles WHERE instrument='NIFTY' AND time::date >= ev.d + INTERVAL '5 days'
                          ORDER BY time ASC LIMIT 1) AS post
                  FROM evs ev
                )
                SELECT COUNT(*) AS n,
                       AVG((post - pre) / pre * 100) AS avg_pct,
                       100.0 * COUNT(*) FILTER (WHERE post > pre) / NULLIF(COUNT(*), 0) AS up_rate
                FROM paired WHERE pre IS NOT NULL AND post IS NOT NULL
            """), {"et": et})).first()
            if agg:
                am = agg._mapping
                out["historical_summary"] = {
                    "n_releases": am["n"],
                    "avg_nifty_5d_pct": round(float(am["avg_pct"]), 2) if am["avg_pct"] is not None else None,
                    "up_rate_pct": round(float(am["up_rate"]), 1) if am["up_rate"] is not None else None,
                }
    return out


# ============================================================
# REPLAY MODE — pick a past week, see events that released, blind-predict
# ============================================================

@router.get("/replay/week")
async def replay_week(start_date: date | None = None):
    """Returns all India + US events released in the 7-day window starting `start_date`
    (default: a random past week with events). Includes Nifty start/end + per-event
    actual outcome for the reveal step."""
    async with engine.connect() as conn:
        if start_date is None:
            # Pick a random past week that had ≥2 events
            row = (await conn.execute(text("""
                WITH wk AS (
                  SELECT date_trunc('week', release_time_utc)::date AS w, COUNT(*) AS n
                  FROM india_events
                  WHERE release_time_utc < CURRENT_DATE - INTERVAL '14 days'
                    AND release_time_utc > CURRENT_DATE - INTERVAL '2 years'
                  GROUP BY 1 HAVING COUNT(*) >= 2
                )
                SELECT w FROM wk ORDER BY random() LIMIT 1
            """))).first()
            start_date = row._mapping["w"] if row else date.today() - timedelta(days=14)
        end_date = start_date + timedelta(days=7)

        india = (await conn.execute(text("""
            SELECT event_type, release_time_utc, actual, prior, surprise_raw,
                   repo_rate, stance, rbi_regime
            FROM india_events
            WHERE release_time_utc::date BETWEEN :s AND :e
            ORDER BY release_time_utc
        """), {"s": start_date, "e": end_date})).fetchall()

        us = (await conn.execute(text("""
            SELECT event_type, release_time_utc, actual
            FROM economic_events
            WHERE release_time_utc::date BETWEEN :s AND :e
              AND event_type IN ('CPI','CORE_CPI','NFP','GDP','PCE','CORE_PCE')
            ORDER BY release_time_utc
        """), {"s": start_date, "e": end_date})).fetchall()

        # Nifty open/close at start and end + 5d after
        nifty_start = (await conn.execute(text("""
            SELECT close FROM price_candles
            WHERE instrument='NIFTY' AND time::date <= :d
            ORDER BY time DESC LIMIT 1
        """), {"d": start_date})).scalar()
        nifty_end = (await conn.execute(text("""
            SELECT close FROM price_candles
            WHERE instrument='NIFTY' AND time::date >= :d
            ORDER BY time ASC LIMIT 1
        """), {"d": end_date})).scalar()
        nifty_5d_after = (await conn.execute(text("""
            SELECT close FROM price_candles
            WHERE instrument='NIFTY' AND time::date >= :d
            ORDER BY time ASC LIMIT 1
        """), {"d": end_date + timedelta(days=5)})).scalar()

    events = []
    for r in india:
        m = r._mapping
        events.append({
            "type": m["event_type"], "country": "IN",
            "release_time": m["release_time_utc"].isoformat(),
            "actual": float(m["actual"]) if m["actual"] is not None else None,
            "prior": float(m["prior"]) if m["prior"] is not None else None,
            "surprise": float(m["surprise_raw"]) if m["surprise_raw"] is not None else None,
            "stance": m["stance"], "regime": m["rbi_regime"],
        })
    for r in us:
        m = r._mapping
        events.append({
            "type": m["event_type"], "country": "US",
            "release_time": m["release_time_utc"].isoformat(),
            "actual": float(m["actual"]) if m["actual"] is not None else None,
        })
    events.sort(key=lambda e: e["release_time"])

    pre = float(nifty_start) if nifty_start else None
    post = float(nifty_end) if nifty_end else None
    post_5d = float(nifty_5d_after) if nifty_5d_after else None
    return {
        "start_date": str(start_date),
        "end_date": str(end_date),
        "n_events": len(events),
        "events": events,
        "nifty_start_close": pre,
        "nifty_week_end_close": post,
        "nifty_5d_after_close": post_5d,
        "week_change_pct": round((post - pre) / pre * 100, 2) if pre and post else None,
        "five_d_change_pct": round((post_5d - pre) / pre * 100, 2) if pre and post_5d else None,
    }


# ============================================================
# QUIZ MODE — multiple-choice over real analogs
# ============================================================

@router.get("/quiz")
async def quiz(n: int = 5):
    """Generate N quiz questions: random past event → 'what did Nifty do over the next 5 days?'
    with 4 multiple-choice options derived from the cohort distribution."""
    async with engine.connect() as conn:
        events = (await conn.execute(text("""
            SELECT event_id, event_type, release_time_utc::date AS d, surprise_raw, rbi_regime
            FROM india_events
            WHERE release_time_utc < CURRENT_DATE - INTERVAL '7 days'
              AND release_time_utc > CURRENT_DATE - INTERVAL '2 years'
              AND event_type IN ('RBI_MPC','UNION_BUDGET','IN_CPI','IN_WPI','IN_IIP','IN_GST','IN_GDP')
            ORDER BY random() LIMIT :n
        """), {"n": n})).fetchall()

        questions = []
        for e in events:
            d = e._mapping["d"]
            pre = (await conn.execute(text("""
                SELECT close FROM price_candles WHERE instrument='NIFTY' AND time::date <= :d
                ORDER BY time DESC LIMIT 1
            """), {"d": d})).scalar()
            post = (await conn.execute(text("""
                SELECT close FROM price_candles WHERE instrument='NIFTY' AND time::date >= :d_plus5
                ORDER BY time ASC LIMIT 1
            """), {"d_plus5": d + timedelta(days=5)})).scalar()
            if not pre or not post:
                continue
            actual_pct = (float(post) - float(pre)) / float(pre) * 100
            # Build 4 plausible choices around the true answer
            true_b = bucket_return(actual_pct)
            buckets = ["≤ -3%", "-3% to -1%", "-1% to +1%", "+1% to +3%", "≥ +3%"]
            # Pick 4 options including correct
            choices = list({true_b, *random.sample([b for b in buckets if b != true_b], 3)})
            random.shuffle(choices)
            questions.append({
                "event_id": str(e._mapping["event_id"]),
                "event_type": e._mapping["event_type"],
                "release_date": str(d),
                "surprise": float(e._mapping["surprise_raw"]) if e._mapping["surprise_raw"] is not None else None,
                "regime": e._mapping["rbi_regime"],
                "question": f"After this {e._mapping['event_type']} release on {d}, what did Nifty do over the next 5 trading days?",
                "choices": choices,
                "correct": true_b,
                "actual_pct": round(actual_pct, 2),
                "explanation": f"Nifty went from {float(pre):.0f} to {float(post):.0f}, a {actual_pct:+.2f}% move.",
            })
    return {"questions": questions}


def bucket_return(pct: float) -> str:
    if pct <= -3: return "≤ -3%"
    if pct <= -1: return "-3% to -1%"
    if pct < 1:   return "-1% to +1%"
    if pct < 3:   return "+1% to +3%"
    return "≥ +3%"


# ============================================================
# DEPENDENCY GRAPH — static structural graph for the UI tree visualization
# ============================================================

@router.get("/dependency-graph")
async def dependency_graph():
    """Static graph showing how indicators feed into each other. Used by the UI
    tree visualization to help traders build mental models."""
    return {
        "nodes": [
            {"id": "wpi", "label": "WPI", "category": "macro", "x": 100, "y": 50},
            {"id": "cpi", "label": "CPI", "category": "macro", "x": 300, "y": 100},
            {"id": "iip", "label": "IIP", "category": "macro", "x": 100, "y": 200},
            {"id": "gst", "label": "GST", "category": "macro", "x": 100, "y": 350},
            {"id": "gdp", "label": "GDP", "category": "macro", "x": 100, "y": 500},
            {"id": "output_gap", "label": "Output Gap", "category": "macro", "x": 300, "y": 250},
            {"id": "taylor", "label": "Taylor Rule", "category": "risk", "x": 500, "y": 175},
            {"id": "mpc", "label": "RBI MPC", "category": "macro", "x": 700, "y": 175},
            {"id": "stance", "label": "Stance", "category": "regime", "x": 900, "y": 125},
            {"id": "repo", "label": "Repo Rate", "category": "macro", "x": 900, "y": 225},
            {"id": "bond", "label": "10Y Bond", "category": "macro", "x": 1100, "y": 175},
            {"id": "real_yield", "label": "Real Yield", "category": "risk", "x": 1100, "y": 100},
            {"id": "erp", "label": "ERP", "category": "risk", "x": 1300, "y": 100},
            {"id": "inr", "label": "USD/INR", "category": "macro", "x": 1100, "y": 350},
            {"id": "fed", "label": "Fed Funds", "category": "macro", "x": 700, "y": 400},
            {"id": "fed_rbi", "label": "Fed-RBI Gap", "category": "macro", "x": 900, "y": 400},
            {"id": "sectors", "label": "Sectors", "category": "score", "x": 1300, "y": 250},
            {"id": "nifty", "label": "Nifty / Bank Nifty", "category": "macro", "x": 1500, "y": 250},
            {"id": "fii_dii", "label": "FII / DII Flow", "category": "macro", "x": 1100, "y": 500},
            {"id": "vix", "label": "India VIX", "category": "regime", "x": 1300, "y": 400},
            {"id": "options", "label": "Options Chain", "category": "options", "x": 1500, "y": 400},
            {"id": "fiscal", "label": "Budget/Fiscal", "category": "macro", "x": 100, "y": 650},
        ],
        "edges": [
            {"from": "wpi", "to": "cpi", "label": "leads ~30d"},
            {"from": "cpi", "to": "taylor", "label": "input"},
            {"from": "iip", "to": "output_gap", "label": "proxy"},
            {"from": "output_gap", "to": "taylor", "label": "input"},
            {"from": "taylor", "to": "mpc", "label": "framework"},
            {"from": "mpc", "to": "stance"},
            {"from": "mpc", "to": "repo"},
            {"from": "repo", "to": "bond"},
            {"from": "bond", "to": "real_yield"},
            {"from": "cpi", "to": "real_yield", "label": "subtracts"},
            {"from": "real_yield", "to": "erp"},
            {"from": "erp", "to": "sectors"},
            {"from": "fed", "to": "fed_rbi"},
            {"from": "repo", "to": "fed_rbi"},
            {"from": "fed_rbi", "to": "inr"},
            {"from": "inr", "to": "fii_dii"},
            {"from": "fii_dii", "to": "nifty"},
            {"from": "sectors", "to": "nifty"},
            {"from": "vix", "to": "options"},
            {"from": "mpc", "to": "vix", "label": "event spike"},
            {"from": "fiscal", "to": "sectors", "label": "capex →"},
            {"from": "gst", "to": "fiscal"},
            {"from": "gdp", "to": "fii_dii"},
        ],
    }


# ============================================================
# WEEKLY DIGEST — auto-generate markdown summary of the past 7 days
# ============================================================

@router.get("/weekly-digest")
async def weekly_digest():
    """Generate a markdown digest of the past week's events + what they signaled."""
    end = date.today()
    start = end - timedelta(days=7)
    async with engine.connect() as conn:
        india = (await conn.execute(text("""
            SELECT event_type, release_time_utc, actual, prior, surprise_raw, stance, rbi_regime
            FROM india_events
            WHERE release_time_utc::date BETWEEN :s AND :e
            ORDER BY release_time_utc
        """), {"s": start, "e": end})).fetchall()
        nifty_start = (await conn.execute(text("""
            SELECT close FROM price_candles WHERE instrument='NIFTY' AND time::date <= :d
            ORDER BY time DESC LIMIT 1
        """), {"d": start})).scalar()
        nifty_end = (await conn.execute(text("""
            SELECT close FROM price_candles WHERE instrument='NIFTY' AND time::date <= :d
            ORDER BY time DESC LIMIT 1
        """), {"d": end})).scalar()

    lines = [f"# PULSAR India — Weekly Digest", f"_{start} → {end}_", ""]
    if nifty_start and nifty_end:
        ch = (float(nifty_end) - float(nifty_start)) / float(nifty_start) * 100
        lines.append(f"**Nifty:** {float(nifty_start):.0f} → {float(nifty_end):.0f} ({ch:+.2f}%)\n")

    if not india:
        lines.append("_No India macro releases this week._\n")
    else:
        lines.append("## India Releases\n")
        for r in india:
            m = r._mapping
            line = f"- **{m['event_type']}** ({m['release_time_utc']:%a %d %b}) → actual: `{m['actual']}`"
            if m["prior"] is not None:
                line += f" (prior: {m['prior']})"
            if m["surprise_raw"] is not None:
                arrow = "⬆" if m["surprise_raw"] > 0 else "⬇" if m["surprise_raw"] < 0 else "→"
                line += f" {arrow} surprise {m['surprise_raw']:+.2f}"
            if m["stance"]:
                line += f" — stance: _{m['stance']}_"
            lines.append(line)

    lines.append("\n## Trade context\n")
    lines.append("- Use the [Decision Helper](#) tab to see which sectors historically won given this week's regime.")
    lines.append("- Catalyst clusters and upcoming events: see [Decision Helper → Catalyst Clusters].")

    return {
        "period": {"start": str(start), "end": str(end)},
        "markdown": "\n".join(lines),
        "n_events": len(india),
    }


# ============================================================
# ANNOTATED NIFTY — return Nifty + every India event over a window
# ============================================================

@router.get("/annotated-nifty")
async def annotated_nifty(days: int = 365):
    async with engine.connect() as conn:
        candles = (await conn.execute(text("""
            SELECT time::date AS d, open, high, low, close
            FROM price_candles WHERE instrument = 'NIFTY'
              AND time >= CURRENT_DATE - make_interval(days => :n)
            ORDER BY time
        """), {"n": days})).fetchall()
        events = (await conn.execute(text("""
            SELECT event_type, release_time_utc::date AS d, surprise_raw, stance
            FROM india_events
            WHERE release_time_utc >= CURRENT_DATE - make_interval(days => :n)
            ORDER BY release_time_utc
        """), {"n": days})).fetchall()

    return {
        "candles": [
            {"time": int(datetime.combine(c._mapping["d"], datetime.min.time()).timestamp()),
             "open": float(c._mapping["open"]), "high": float(c._mapping["high"]),
             "low": float(c._mapping["low"]), "close": float(c._mapping["close"])}
            for c in candles
        ],
        "events": [
            {"type": e._mapping["event_type"], "date": str(e._mapping["d"]),
             "surprise": float(e._mapping["surprise_raw"]) if e._mapping["surprise_raw"] is not None else None,
             "stance": e._mapping["stance"]}
            for e in events
        ],
    }
