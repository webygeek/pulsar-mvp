/**
 * In-app guide for the Signals tab — "The edge layer".
 *
 * This tab sits on top of the raw event-reaction data and adds three things:
 *   1. SURPRISE vs CONSENSUS   — is the print stronger or weaker than the street expected?
 *   2. CROSS-ASSET CHAINS      — which assets move next after this data prints?
 *   3. CALIBRATED PROBABILITIES — what are the odds, and how much should you trust them?
 *
 * The guide below explains each concept, why it matters, and how to use every
 * sub-section in a live trading workflow.
 */

export default function SignalsGuide({ onClose }: { onClose: () => void }) {
  return (
    <div className="fixed inset-0 z-50 bg-black/70 flex items-start justify-center p-4 overflow-auto">
      <div className="bg-panel border border-border rounded max-w-5xl w-full max-h-[92vh] overflow-auto p-6 relative">
        <button
          onClick={onClose}
          className="absolute top-3 right-4 text-muted hover:text-text text-xl"
          aria-label="Close guide"
        >×</button>

        <h1 className="text-xl font-semibold text-accent mb-1">The Signals Tab — How to use this</h1>
        <p className="text-xs text-muted mb-5">
          The Signals tab answers the question: "given what this print just showed,
          what do I do next?" — with numbers you can act on. Three layers sit on top of
          the raw reaction data: surprise vs consensus, cross-asset chains, and calibrated
          probabilities. Read the full guide below before trading.
        </p>

        {/* ══════════════════════════════════════════
            SECTION 1 — WHY RAW ACTUALS ARE NOT ENOUGH
        ══════════════════════════════════════════ */}
        <Section title="1 — Why raw actuals are not enough">
          <P>
            The Forex / US Macro tab shows you how a pair reacted to each print.
            But the same CPI of <B>+0.3% m/m</B> can mean very different things depending on what
            the market expected:
          </P>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 mt-2 mb-1">
            <Example
              label="Bearish surprise"
              sub="Actual 0.3% · Street expected 0.5%"
              body="Market was positioned for hawkish Fed. Print comes in cooler than expected.
               DXY drops, EURUSD rallies. A trader short EURUSD at the print would have won."
            />
            <Example
              label="Bullish surprise"
              sub="Actual 0.3% · Street expected 0.1%"
              body="Market expected a mild print. Actual comes in hot.
               DXY surges, EURUSD falls. A trader long EURUSD at the print would have lost."
            />
          </div>
          <P>
            <B>The direction of the trade is not determined by the raw number — it is
            determined by the surprise: actual minus consensus.</B> This is the foundation
            of everything in the Signals tab.
          </P>
        </Section>

        {/* ══════════════════════════════════════════
            SECTION 2 — CONCEPT: SURPRISE Z-SCORE
        ══════════════════════════════════════════ */}
        <Section title="2 — What is a surprise z-score?">
          <P>
            The surprise z-score converts "how far from consensus" into a statistical
            standard-deviation unit. It tells you not just direction (hot vs cold) but
            <B> magnitude: how extreme was this print relative to recent history?</B>
          </P>

          <div className="bg-ink/50 border border-border rounded p-3 my-2 space-y-1">
            <B>Formula</B>
            <div className="font-mono text-xs text-accent">
              surprise_z = (actual − consensus) / rolling_stddev(actual − consensus)
            </div>
            <div className="text-xs text-text/70">
              Denominator uses the trailing 12 consensus events for the same event type.
              If no consensus data is loaded yet, falls back to the trailing-12 actual mean.
            </div>
          </div>

          <P><B>How to read the bucket labels:</B></P>
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-1.5 my-1">
            {[
              ["very_neg", "z < −1.0", "Deep bearish surprise", "text-red-400"],
              ["neg",       "−1.0 to −0.3", "Bearish surprise",    "text-orange-400"],
              ["neutral",   "−0.3 to +0.3", "In-line with street", "text-green-400"],
              ["pos",       "+0.3 to +1.0", "Bullish surprise",    "text-yellow-400"],
              ["very_pos",  "z > +1.0",    "Deep bullish surprise","text-red-400"],
            ].map(([bucket, range, desc, color]) => (
              <div key={bucket} className="border border-border rounded p-2 text-center">
                <div className={`text-xs font-mono font-bold ${color}`}>{bucket.replace("_", " ")}</div>
                <div className="text-xs text-muted">{range}</div>
                <div className="text-xs text-text/70">{desc}</div>
              </div>
            ))}
          </div>

          <P>
            <B>Why this matters for sizing:</B> A CPI print at z = +2.0 (very hot) is
            historically 2 standard deviations above what the series typically produces.
            The market reaction is likely to be larger than for a print at z = +0.5 (just
            barely above consensus). The <B>Surprise Buckets</B> view shows exactly this:
            average spike size, hold rate, and drawdown for each bucket.
          </P>
        </Section>

        {/* ══════════════════════════════════════════
            SECTION 3 — SURPRISE BUCKETS EXPLAINED
        ══════════════════════════════════════════ */}
        <Section title="3 — Surprise Buckets: reading the data">
          <P>
            The Surprise Buckets view splits all historical reactions for your selected
            (event_type, instrument) by surprise bucket. For each bucket it shows:
          </P>
          <Bullets items={[
            ["n", "How many events fell in this bucket. N ≥ 8 means the bucket is well-powered. N &lt; 8 means treat stats as directional hints, not rules."],
            ["pct_consensus_backed", "What % of those events had a real consensus estimate (vs trailing-12 proxy). Higher = more reliable."],
            ["avg_spike_pips", "Average absolute pip move in the 4 hours after the release. Your size envelope."],
            ["avg_max_dd_pips", "Average worst drawdown from the spike peak. Tells you the reversion risk."],
            ["pct_up / hold_60 / hold_240", "Direction bias and directional hold rate at 1h / 4h. Key for deciding position horizon."],
            ["reversion_rate_pct", "% of events where price fully reverted within the 4-hour window."],
          ]} />

          <P className="mt-2">
            <B>Example:</B> CORE_CPI on EURUSD, bucket = "very_pos" (hot print).
            avg_spike_pips = 55, hold_60_pct = 68%, reversion_rate_pct = 31%.
            Interpretation: when CPI comes in very hot, EUR/USD drops ~55 pips in the first
            hour and <B>68% of the time it holds through the hour</B> (i.e. you can use a
            1h stop instead of a 15min stop). But 31% of the time it reverts fully — watch
            for the 15-30min reversal signal.
          </P>
        </Section>

        {/* ══════════════════════════════════════════
            SECTION 4 — CROSS-ASSET CHAINS
        ══════════════════════════════════════════ */}
        <Section title="4 — Cross-Asset Chains: domino effect mapping">
          <P>
            Economic data doesn't just move one asset — it sets off a chain of reactions
            across FX, commodities, and equities. The Chain view maps these domino effects
            so you can position in <B>secondary instruments</B> before the primary pair
            even moves.
          </P>

          <div className="bg-ink/50 border border-border rounded p-3 my-2">
            <B>Example chain: CORE_CPI hot (positive surprise)</B>
            <div className="flex flex-wrap gap-2 mt-1 items-center text-xs">
              <ChainNode label="CORE_CPI" color="text-accent" />
              <Arrow />
              <ChainNode label="DXY +0.40%" color="text-green-400" />
              <Arrow />
              <ChainNode label="EURUSD −35 pips" color="text-red-400" />
              <Arrow />
              <ChainNode label="USDJPY +45 pips" color="text-green-400" />
              <Arrow />
              <ChainNode label="USDINR +0.15%" color="text-red-400" />
              <Arrow />
              <ChainNode label="GOLD −0.80%" color="text-red-400" />
              <Arrow />
              <ChainNode label="NIFTY −0.45%" color="text-red-400" />
            </div>
          </div>

          <P>
            Each edge in the chain shows:
          </P>
          <Bullets items={[
            ["downstream_instrument", "The asset that moves after this event."],
            ["expected_direction", "Move direction on a positive surprise. Multiply by −1 for negative surprise."],
            ["magnitude_avg", "Average historical |move| (pips for FX, % for equities/commodities). Your TP estimate."],
            ["confidence", "Direction-agreement: 0.50 = random noise, 1.00 = always the same direction. Only act on edges with confidence ≥ 0.65."],
            ["sample_size", "How many historical events back this edge. ≥ 8 = empirically grounded."],
            ["source", "'empirical' = built from your own reaction data (preferred when N ≥ 8). 'macro_logic' = expert-curated mapping."],
          ]} />

          <P className="mt-2">
            <B>Trading use:</B> Before a CORE_CPI release, check the chain.
            If you think the print will be hot (your surprise estimate is z &gt; 0.3):
            consider shorting GOLD or USDJPY long alongside your EURUSD short.
            The chain gives you the conviction to size secondary positions.
          </P>
        </Section>

        {/* ══════════════════════════════════════════
            SECTION 5 — PROBABILITY FORECASTS
        ══════════════════════════════════════════ */}
        <Section title="5 — Probability forecasts: what are the odds?">
          <P>
            The Probability endpoint gives you <B>live, cohort-derived P(outcomes)</B>
            for the next print of any (event_type, instrument) pair — conditional on
            your estimated surprise z-score and the current Fed regime.
          </P>

          <P>
            <B>What each probability means:</B>
          </P>
          <div className="space-y-2 my-1">
            {[
              ["spike_gt_30", "P(|spike| > 30 pips in 4h)", "Use for volatility-targeting: if P=0.72, size for a 30-pip move."],
              ["spike_gt_50", "P(|spike| > 50 pips in 4h)", "High-conviction signal. P=0.55+ means half+ of events were large moves — scalpers take note."],
              ["hold_60",     "P(directional hold through 1 hour)", "Key for intraday vs swing: high P(hold_60) = keep the position through the first hour."],
              ["reverts_60", "P(full reversion within 60 min)", "High P(reverts_60) = scalper's game only. Don't swing trade this event."],
              ["dir_up",      "P(direction is UP)", "Pure directional bias. P(dir_up)=0.75 means 3 out of 4 events were UP — trade with the bias."],
            ].map(([key, label, usage]) => (
              <div key={key} className="border border-border rounded p-2 flex gap-3">
                <div className="font-mono text-xs text-accent min-w-[80px]">{key}</div>
                <div>
                  <div className="text-xs text-text/90"><B>{label}</B></div>
                  <div className="text-xs text-text/60">{usage}</div>
                </div>
              </div>
            ))}
          </div>

          <P className="mt-2">
            <B>How cohort matching works:</B> The system finds all prior events of the same
            type, released under the same Fed regime, with a similar surprise z-score bucket.
            It then asks: "in those prior events, what fraction had the outcome we care about?"
            This is <B>strictly out-of-sample</B> — each forecast uses only events that
            happened before the target event.
          </P>

          <P>
            <B>well_powered flag:</B> If cohort_size &lt; 8, the probability is
            directional but noisy. Treat P=0.80 with N=3 as a hint, not a signal.
            Always check cohort_size before sizing on a low-powered probability.
          </P>
        </Section>

        {/* ══════════════════════════════════════════
            SECTION 6 — CALIBRATION AND BRIER SCORES
        ══════════════════════════════════════════ */}
        <Section title="6 — Calibration: are the probabilities trustworthy?">
          <P>
            A probability forecast of "P(spike &gt; 30) = 0.72" is only useful if
            events marked 72% likely actually happen 72% of the time.
            The <B>Brier score</B> measures this: <B>lower = better calibrated.</B>
          </P>

          <div className="bg-ink/50 border border-border rounded p-3 my-2">
            <B>Brier score formula</B>
            <div className="font-mono text-xs text-accent mt-1">
              Brier = (predicted_prob − actual_outcome)&sup2;
            </div>
            <div className="text-xs text-text/70 mt-1">
              actual_outcome = 1 if the event happened, 0 if it didn't.
            </div>
          </div>

          <P><B>How to interpret Brier scores:</B></P>
          <Bullets items={[
            ["Brier = 0.00", "Perfect oracle — never happens in practice."],
            ["Brier &lt; 0.10", "Excellent. The probabilities are well-calibrated."],
            ["Brier 0.10–0.16", "Good. Reasonable calibration, useful for sizing."],
            ["Brier 0.16–0.22", "Okay. Calibration is present but noisy — use as directional hints."],
            ["Brier &gt; 0.22", "Poor. The probability is not informative — size down or skip."],
            ["Brier = 0.25", "Degenerate: always predicting 50/50 gives Brier 0.25. This is the baseline to beat."],
          ]} />

          <P className="mt-2">
            The <B>Reliability Diagram</B> goes a step further: it buckets forecasts by
            predicted probability and shows the actual empirical frequency in each bucket.
            A perfectly calibrated model sits on the y=x diagonal.
            If your 0.7–0.8 bucket only produces outcomes 50% of the time, the
            probabilities in that range are overconfident — discount them.
          </P>
        </Section>

        {/* ══════════════════════════════════════════
            SECTION 7 — WORKED EXAMPLE
        ══════════════════════════════════════════ */}
        <Section title="7 — Worked example: trading CORE_CPI on a Thursday">
          <ol className="list-decimal list-inside text-sm space-y-2 my-2">
            <li>
              <B>Estimate your surprise:</B> Your macroeconomic analysis suggests
              consensus (0.3%) is too high given recent energy price drops.
              You estimate actual CPI at 0.1% → surprise_z ≈ −0.8 (neg bucket).
            </li>
            <li>
              <B>Check Surprise Buckets:</B> For CORE_CPI on EURUSD, bucket "neg"
              shows avg_spike_pips = 28, hold_60_pct = 58%, reversion_rate = 44%.
              EURUSD tends to rally ~28 pips on cold CPI but reverts half the time —
              <B> scalp the rally, don't swing it.</B>
            </li>
            <li>
              <B>Check Cross-Asset Chain (surprise_dir = −1):</B> Cold CPI → DXY down
              → EURUSD up. Secondary: USDJPY down −42 pips, GOLD up +0.55%.
              If you have conviction on the CPI miss, <B>longing GOLD</B> alongside
              EURUSD is a cleaner setup with higher confidence (0.64) than EURUSD alone.
            </li>
            <li>
              <B>Check Probability:</B> For surprise_z = −0.8, regime = HIKING:
              P(dir_up) = 0.71, P(spike_gt_30) = 0.45, P(hold_60) = 0.58.
              High P(dir_up) with moderate P(hold_60) → <B>enter at release, take profit
              at 30 pips, set stop at −20 pips, don't hold past the 1-hour mark.</B>
            </li>
            <li>
              <B>Size the position:</B> Use Kelly sizing with P(dir_up) = 0.71,
              reward/risk = 30/20 = 1.5. Alternatively, use event-day sizing from
              the India tab's Sizing tool with the probabilities above.
            </li>
            <li>
              <B>After the release:</B> Compare actual vs your estimate.
              If actual was 0.15% and surprise_z confirmed at −0.8, the trade thesis held.
              The calibrator records this as a scored forecast — it improves future
              probability estimates automatically.
            </li>
          </ol>
        </Section>

        {/* ══════════════════════════════════════════
            SECTION 8 — DATA REQUIREMENTS
        ══════════════════════════════════════════ */}
        <Section title="8 — Data requirements and current limitations">
          <Bullets items={[
            ["Consensus data", "Currently requires manual CSV upload to /data/consensus/. Format and instructions are in data/consensus/README.md. Without consensus, the system falls back to trailing-12 actuals (less accurate but functional)."],
            ["Consensus sources", "investing.com (free, manual scrape), TradingEconomics API ($50/mo), Bloomberg/Reuters (paid). Even 2-3 recent consensus values per event type meaningfully improve signal quality."],
            ["Surprise z ranges", "Valid surprise_z requires at least 4 prior consensus events. Events with fewer than 4 consensus prints show 'unknown' bucket and use proxy fallback."],
            ["Empirical chains", "Require ≥ 8 reaction events to generate an empirical edge. Fewer than 8 → macro_logic seed is used instead. Both sources coexist in the 'all_edges' response for transparency."],
            ["Calibration", "Needs scored forecasts before it shows meaningful Brier scores. The calibrator runs daily — after 2-3 weeks of real prints, the calibration tab becomes informative."],
            ["India equity chains", "Currently seeded with macro_logic edges (INFY.NS, TCS.NS, HDFCBANK.NS etc). Empirical India equity chains from india_event_reactions are on the roadmap."],
          ]} />
        </Section>

        {/* ══════════════════════════════════════════
            SECTION 9 — RELIABILITY QUICK REFERENCE
        ══════════════════════════════════════════ */}
        <Section title="9 — Quick reliability reference">
          <div className="overflow-x-auto">
            <table className="w-full text-xs border-collapse">
              <thead>
                <tr className="border-b border-border">
                  <th className="text-left p-1.5 text-accent">Feature</th>
                  <th className="text-left p-1.5 text-accent">Min. data needed</th>
                  <th className="text-left p-1.5 text-accent">Best use</th>
                  <th className="text-left p-1.5 text-accent">Watch out for</th>
                </tr>
              </thead>
              <tbody className="text-text/85">
                {[
                  ["Surprise Buckets", "8 events per bucket", "Sizing envelope, hold decisions", "Small bucket N = noisy stats"],
                  ["Cross-Asset Chain", "8 reactions per edge", "Secondary position sizing", "Low confidence (&lt;0.65) = noise"],
                  ["Probability (high power)", "cohort_size ≥ 8", "Entry sizing, directional bias", "Low cohort = directional hint only"],
                  ["Probability (low power)", "cohort_size &lt; 8", "Direction only", "Don't size on noisy probabilities"],
                  ["Brier Score &lt; 0.16", "20+ scored forecasts", "Trust probabilities for sizing", "Low sample = unreliable Brier"],
                  ["Reliability Diagram", "50+ scored forecasts", "Identify over/under-confident zones", "Sparse bins = meaningless"],
                ].map(([feat, min, use, watch]) => (
                  <tr key={feat} className="border-b border-border/50">
                    <td className="p-1.5 font-medium">{feat}</td>
                    <td className="p-1.5 text-muted">{min}</td>
                    <td className="p-1.5 text-green-400/80">{use}</td>
                    <td className="p-1.5 text-orange-400/80">{watch}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Section>

        <div className="border-t border-border mt-5 pt-3 text-xs text-muted">
          The Signals tab improves automatically as more consensus data is loaded and more
          reactions are scored. The Brier scores converge toward reliable within 2-4 weeks
          of regular use after a CPI/NFP/FOMC print cycle. Start with the Surprise Buckets
          (no data required) and Cross-Asset Chains (macro_logic edges always present).
          Graduate to calibrated probabilities as the cohort sizes grow.
        </div>

      </div>
    </div>
  );
}

// ─── Small UI components ───────────────────────────────────────────────────

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mb-6">
      <h2 className="text-sm font-semibold text-accent border-b border-border pb-1 mb-3">{title}</h2>
      <div className="space-y-2">{children}</div>
    </section>
  );
}

function P({ children }: { children: React.ReactNode }) {
  return <p className="text-xs text-text/85 leading-relaxed">{children}</p>;
}

function B({ children }: { children: React.ReactNode }) {
  return <strong className="text-text font-semibold">{children}</strong>;
}

function Example({ label, sub, body }: { label: string; sub: string; body: string }) {
  const isBullish = label.toLowerCase().includes("bullish");
  const border = isBullish ? "border-green-500/50" : "border-red-500/50";
  const labelColor = isBullish ? "text-green-400" : "text-red-400";
  return (
    <div className={`border ${border} rounded p-2.5`}>
      <div className={`text-xs font-bold ${labelColor}`}>{label}</div>
      <div className="text-xs text-muted font-mono mt-0.5">{sub}</div>
      <div className="text-xs text-text/75 mt-1 leading-relaxed">{body}</div>
    </div>
  );
}

function ChainNode({ label, color }: { label: string; color: string }) {
  return (
    <div className={`border border-border rounded px-2 py-1 ${color}`}>
      {label}
    </div>
  );
}

function Arrow() {
  return <span className="text-muted text-lg mx-1">→</span>;
}

function Bullets({ items }: { items: [string, string][] }) {
  return (
    <ul className="text-xs space-y-1 my-1 ml-2">
      {items.map(([label, body], i) => (
        <li key={i} className="text-text/85">
          <span className="text-accent font-mono">• {label}:</span> {body}
        </li>
      ))}
    </ul>
  );
}
