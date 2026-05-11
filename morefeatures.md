# More Features — To Be Built

Features below are planned but not yet complete. As each is finished, remove it from this file.

---

## 1. Auth — Replace header stub with real JWT

**Status:** Not started
**Priority:** High
**Blocks:** Billing, plan gating, saved alerts, portfolio

**Location:** `services/api/app/billing.py` — `current_user_email()` at line 126

**What:** Replace `X-User-Email` header dependency with Supabase or Clerk JWT parsing. The `require_plan()` dependency and `users` table already exist.

**Done when:** All billing and gated endpoints require valid JWT, `X-User-Email` removed.

---

## 2. Kite Connect Live Feed

**Status:** Scaffold complete, TODOs unfilled
**Priority:** High
**Blocks:** India live intraday (spot + options chain + analytics)

**Location:** `services/worker/app/kite_live.py`

**What:** Fill in 3 TODOs:
1. Fetch NFO instrument tokens, filter to NIFTY/BANKNIFTY/SENSEX + nearest 2 expiries
2. Build instrument_token → (underlying, expiry, strike, option_type) mapping table
3. Wire `on_ticks` to dispatch to Redis via `publish_spot` / `publish_chain_strike`

**Requires:** Kite Connect API key + access token (renewed daily at ~08:00 IST via login flow)

**Work estimate:** ~4–6 hrs with credentials ready

**Done when:** Real 5-second ticks in Redis, `/india/live/*` endpoints return live data.

---

## 3. Billing / Razorpay Subscription Flow

**Status:** Endpoint stub returns `subscription_id: "sub_TODO"`
**Priority:** High
**Blocks:** Revenue

**Location:** `services/api/app/billing.py` — `create_subscription()` at line 67

**What:** Wire in `razorpay-python` SDK to create actual subscriptions and return real Razorpay checkout URLs. Webhook handler is already correct.

**Requires:** Real Razorpay keys (`RZP_KEY_ID`, `RZP_KEY_SECRET`) + plan IDs (`RZP_PLAN_FREE`, `RZP_PLAN_PRO`, `RZP_PLAN_EXECUTION`) from Razorpay dashboard.

**Done when:** Users can subscribe and webhooks update `users.plan` correctly.

---

## 4. Telegram Forex Alert Builder

**Status:** Imported but file missing
**Priority:** High
**Blocks:** Pre-event FX Telegram alerts (CPI, NFP, GDP, PCE, Unemployment)

**Location:** `services/worker/app/telegram_bot.py:23` — `from .forex_alerts import build_forex_alert`

**What:** Create `forex_alerts.py` with `build_forex_alert(conn, event_type, release_utc, instrument)` function. Should output a formatted Telegram message with historical cohort stats (median reaction, directional hold %, regime context).

**Done when:** `tick_scheduler()` fires forex alerts 15 min before US macro releases to Telegram channels.

---

## 5. FNO Pro Tools — Backend Verification

**Status:** Endpoints exist, data not verified
**Priority:** Medium

**What to check:**
- `POST /fno/multi-leg-backtest` → `services/api/app/multi_leg_backtest.py`
- Verify all 5 frontend tabs in `FnoProTools.tsx` return real data:
  - Greeks panel
  - Payoff diagram
  - Iron Condor Edge
  - Strategy Backtest
  - Multi-Leg Backtest

**Done when:** All 5 tabs load and display real computed results.

---

## 6. Consensus Data Pipeline

**Status:** Works but manual CSV drop required
**Priority:** Medium
**Blocks:** Surprise-based signal filtering

**Location:** `services/worker/app/consensus_loader.py`

**What:** Automate pulling street consensus from an actual data source (Bloomberg, FactSet, or Investing.com scraping) instead of requiring manual CSV drops to `/data/consensus/`.

**Why it matters:** Surprise = (actual - consensus) / rolling_stddev is the core signal differentiator. Without consensus, you're filtering on trailing-12 proxy only.

**Done when:** Consensus loads automatically on a schedule, `surprise_source = 'consensus'` for real events.

---

## 7. India Equity / Watchlist

**Status:** Files exist, data source unclear
**Priority:** Medium

**What:** Verify `services/api/app/equity.py` and `equity_v2.py` have real NSE-listed equity data. The README mentions watchlists and portfolio risk but coverage is unclear.

**Files:** `services/api/app/equity.py`, `services/api/app/equity_v2.py`

**Done when:** Equity watchlist returns real NSE data, portfolio risk metrics compute correctly.

---

## 8. ISM Manufacturing Data

**Status:** Known gap
**Priority:** Low

**Note from README:** ISM Manufacturing series was discontinued at FRED post-2016. Alternative source needed if this event type is part of the signal calendar.

**Done when:** Either removed from event types, or replaced with a compatible series.

---

## Data Gaps

### India Bhav Copy — Pre-2020 Options Chain

**Status:** Data not available
**Priority:** Low

**What:** NSE Bhav Copy in the new format only covers 2020+. Historical options chain data for 2015–2019 is not available from current feeds.

**Sources to explore:** Global Datafeeds, Dhan historical data, Sensibull historical.

**Done when:** Covered, or documented as out-of-scope.
