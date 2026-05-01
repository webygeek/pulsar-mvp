/**
 * In-app guide for the India F&O tab. The India shell has 14 sub-tabs grouped
 * into Event Playbooks · Trading Tools · Macro/Decision. This guide describes
 * each in one card so users can scan + jump.
 */

export default function IndiaGuide({ onClose }: { onClose: () => void }) {
  return (
    <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4 overflow-auto">
      <div className="bg-panel border border-border rounded max-w-5xl w-full max-h-[90vh] overflow-auto p-6 relative">
        <button
          onClick={onClose}
          className="absolute top-3 right-4 text-muted hover:text-text text-xl"
          aria-label="Close"
        >×</button>

        <h1 className="text-xl font-semibold text-accent mb-1">India F&amp;O — How to use this tab</h1>
        <p className="text-xs text-muted mb-6">
          This tab covers Nifty, Bank Nifty, and Sensex F&amp;O end-to-end: event-driven options playbooks,
          equity stock+sector tooling, scanners and pairs, plus a macro+decision layer that ties everything
          together. The 14 sub-tabs below are grouped into 3 sections — read the one that matches what you're
          trying to do.
        </p>

        <Section title="Underlying selector (top-right)">
          <P>Most tabs are scoped to one underlying. Switch <B>NIFTY / BANKNIFTY / SENSEX</B> in the top-right
          to repoint everything. Some tabs (Macro Lens, Decision Helper, Scanners) are cross-underlying and
          ignore the selector.</P>
        </Section>

        <Group title="Event Playbooks — what to do when a known event releases">
          <Card title="Expiry Playbook">
            <P>Every Thursday is F&amp;O expiry. This tab shows the historical behavior of Nifty/BankNifty on the
            last 20+ expiry days: max-pain levels, settlement direction, intraday distribution, gamma squeeze
            patterns, common pin levels.</P>
            <P><B>How to use:</B> open Wednesday afternoon, decide if you're going to play short straddle,
            iron condor, or stay flat based on what the historical distribution says about volatility on the
            current setup.</P>
          </Card>

          <Card title="RBI MPC">
            <P>Every RBI policy meeting (~6/year). Shows historical Nifty/BankNifty reaction split by repo
            decision (cut / hold / hike) and by stance (accommodative / neutral / withdrawal). Plus
            sector-level reactions: financials, autos, real estate behave very differently.</P>
            <P><B>How to use:</B> hours before the announcement, check what the implied move is in option
            premia vs what historical reactions suggest. Trade the gap.</P>
          </Card>

          <Card title="Events">
            <P>Master list of all India-specific economic events: IN_CPI, IN_WPI, IN_IIP, IN_GDP, GST collections,
            Union Budget, RBI MPC. Click any event type to see all past releases + the actual reactions of
            Nifty / BankNifty / Sensex on each.</P>
            <P><B>How to use:</B> for any upcoming event in the next 30 days, drill into its history first.
            This is the equivalent of the Forex tab for Indian macro data.</P>
          </Card>
        </Group>

        <Group title="Trading Tools — daily trading workflows">
          <Card title="F&O Tools">
            <P>Live options chain for the selected underlying with computed Greeks (delta, gamma, theta, vega),
            payoff diagrams, condor edge calculator, multi-leg strategy backtester. Operational F&amp;O analytics
            for the active expiry.</P>
            <P><B>How to use:</B> when you've decided the setup, this is where you size the strikes. Build a
            payoff diagram, check max profit/loss, run a quick backtest of the same structure on past expiries.</P>
          </Card>

          <Card title="Intelligence">
            <P>OI buildup, PCR extremes, rollover %, FII/DII positioning, FII cash flow, VIX regime, IV crush
            studies. Read-the-tape signals that don't fit elsewhere.</P>
            <P><B>How to use:</B> open this before placing any directional trade. If FIIs are heavily short and
            VIX is elevated, your bullish setup needs a bigger margin of safety.</P>
          </Card>

          <Card title="Portfolio">
            <P>Import your holdings (CSV or manual). Computes concentration, sector exposure, correlation,
            tax-loss harvesting candidates, risk metrics, and a portfolio-aware event calendar (which upcoming
            events will move which holdings).</P>
            <P><B>How to use:</B> drop your portfolio in once. Then every Friday review the upcoming-event
            calendar and decide if you need to hedge before any big release.</P>
          </Card>

          <Card title="Stocks">
            <P>Per-stock deep-dive. Search any Nifty500 symbol → signals (golden/death cross, 52w highs/lows,
            volume spikes), candles, results history, corporate-action study, dip-or-top verdict, event-reaction
            history. Single-stock equivalent of the forex view.</P>
            <P><B>How to use:</B> for any stock you're considering, run through this tab to check it's in a
            reasonable technical setup before you size in.</P>
          </Card>

          <Card title="Sectors">
            <P>Sector rotation, breadth, leadership. Which sectors are gaining/losing momentum over rolling
            windows.</P>
            <P><B>How to use:</B> top-down filter. If banking is rotating out, don't pick bank-stock longs even
            if individual setups look good.</P>
          </Card>

          <Card title="Scanners">
            <P>Cross-universe scanners — golden/death crosses, 52w breakouts/breakdowns, volume spikes, MA
            crossovers, momentum top decile, oversold bounce, overbought fade, relative-value, peer ranking,
            DCA schedule.</P>
            <P><B>How to use:</B> idea generation. Run scanners daily, take the 2-3 most interesting names,
            then deep-dive each in the Stocks tab before sizing.</P>
          </Card>

          <Card title="Pairs">
            <P>Pair-trade candidates by sector — co-integrated stock pairs that historically mean-revert.</P>
            <P><B>How to use:</B> market-neutral ideas. When the overall market is hard to read, a pair trade
            (long laggard / short leader within the same sector) sidesteps direction risk.</P>
          </Card>

          <Card title="Backtests">
            <P>Multi-leg options backtester + stock strategy backtester. Test any rule on historical data.</P>
            <P><B>How to use:</B> never put on a strategy that hasn't been backtested at least once. The win-rate
            and drawdown numbers from this tab are the basis for position sizing.</P>
          </Card>
        </Group>

        <Group title="Macro &amp; Decision — top-down framing">
          <Card title="Macro Lens">
            <P>11 cards: Cross-Asset Regime, Taylor Rule (India), Real Yield (India + US), Equity Risk Premium,
            WPI→CPI Lead, IIP Momentum, Fiscal Impulse, GST Trajectory, Fed-RBI Rate Gap, Surprise Percentile
            for India CPI / WPI.</P>
            <P><B>How to use:</B> open daily. The 11 cards together tell you whether to be net long, net short,
            or flat at the macro level. Examples:</P>
            <Bullets items={[
              ["Taylor rule = hawkish (RBI &gt; fair repo)", "rate cuts coming → favor rate-sensitive sectors"],
              ["Real yield = restrictive", "growth stocks under pressure → favor value"],
              ["Cross-asset regime = risk_off", "shrink position size, hold more cash"],
              ["GST regime = strong + IIP momentum rising", "consumption + capex trade"],
            ]} />
          </Card>

          <Card title="Decision Helper">
            <P>The trader-facing aggregation of everything else. For any (event_type, regime, surprise direction)
            combo, shows: which sectors win, top-N stock leaderboard with conviction scores, similar-setup
            analog finder ("the last 5 times this setup happened, here's what Nifty did"), regime-conditional
            expected returns per stock, portfolio-aware event calendar, catalyst clustering.</P>
            <P><B>How to use:</B> the most direct path from "what just happened in macro" to "what stocks
            should I buy or sell." This is Macro Lens + Stocks fused.</P>
          </Card>

          <Card title="Saved + Alerts">
            <P>Saved searches, watchlists, and Telegram alert subscriptions for events / signals / scans.</P>
            <P><B>How to use:</B> set this up once. Subscribe to alerts for the events you actually trade —
            CPI, RBI, expiry — then let the bot ping you 15 min before each release with the relevant
            playbook link.</P>
          </Card>
        </Group>

        <Section title="Worked example — Nifty around RBI MPC">
          <ol className="list-decimal list-inside text-sm space-y-2 my-2">
            <li>Day before MPC: open <B>Macro Lens</B> → check Taylor Rule, Real Yield, Fed-RBI gap. Get a sense
              of whether RBI is overshooting or undershooting fair repo. This sets your bias for whether a
              cut is coming.</li>
            <li>Open <B>RBI MPC</B> playbook → check the last 10 RBI decisions split by stance and decision.
              Note the typical Nifty / BankNifty 1-day move size and direction.</li>
            <li>Open <B>Decision Helper</B> → set event_type=RBI_MPC, regime=current, surprise direction = your
              expectation. See which sectors and stocks historically win this combo. Build the trade list.</li>
            <li>Open <B>F&amp;O Tools</B> → price up the option structure that expresses the bias (e.g. bull call
              spread on BankNifty if you expect a cut). Check max profit/loss makes sense.</li>
            <li>Open <B>Intelligence</B> → check FII positioning + VIX. If conditions disagree with your trade,
              size down or skip.</li>
            <li>Place the trade Wednesday close. Exit either on RBI day per playbook timing, or at your
              pre-defined target/stop.</li>
          </ol>
        </Section>

        <div className="border-t border-border mt-6 pt-4 text-xs text-muted">
          The India shell is the densest view in the app — 14 tabs is intentional, because Indian retail F&amp;O
          trading is the densest market we cover. Stick to 1-2 tabs daily until the workflow feels familiar,
          then expand.
        </div>

      </div>
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mb-5">
      <h2 className="text-sm uppercase tracking-wider text-accent mb-2">{title}</h2>
      <div className="space-y-2">{children}</div>
    </section>
  );
}
function Group({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="mb-6">
      <h2 className="text-sm uppercase tracking-wider text-accent mb-3 border-b border-border pb-1">{title}</h2>
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">{children}</div>
    </section>
  );
}
function Card({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div className="bg-ink/40 border border-border rounded p-3">
      <div className="text-xs uppercase tracking-wider text-text/90 font-semibold mb-1.5">{title}</div>
      <div className="space-y-1.5">{children}</div>
    </div>
  );
}
function P({ children }: { children: React.ReactNode }) {
  return <p className="text-xs text-text/85 leading-relaxed">{children}</p>;
}
function B({ children }: { children: React.ReactNode }) {
  return <strong className="text-text font-semibold">{children}</strong>;
}
function Bullets({ items }: { items: [string, string][] }) {
  return (
    <ul className="text-xs space-y-1 my-1 ml-2">
      {items.map(([label, body], i) => (
        <li key={i} className="text-text/85">
          <span className="text-accent">• {label}:</span> {body}
        </li>
      ))}
    </ul>
  );
}
