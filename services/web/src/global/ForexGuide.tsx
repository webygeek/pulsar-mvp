/**
 * In-app guide for the Forex / US Macro tab. Mirrors the commodities guide
 * but adapted for minute-window pip reactions, the 4 views (chart / backtest /
 * distributions / pattern), and the regime + surprise filters.
 */

export default function ForexGuide({ onClose }: { onClose: () => void }) {
  return (
    <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4 overflow-auto">
      <div className="bg-panel border border-border rounded max-w-4xl w-full max-h-[90vh] overflow-auto p-6 relative">
        <button
          onClick={onClose}
          className="absolute top-3 right-4 text-muted hover:text-text text-xl"
          aria-label="Close"
        >×</button>

        <h1 className="text-xl font-semibold text-accent mb-1">Forex / US Macro — How to use this tab</h1>
        <p className="text-xs text-muted mb-6">
          Same engine as Commodities, but measured in <B>pips</B> across <B>minute</B> windows because forex
          intraday moves are sharp, fast, and short-lived. Every number answers: "when this US macro event
          lands, what does this currency pair do in the first 5 minutes / 1 hour / 4 hours, and how reliably?"
        </p>

        <Section title="1 · The basic flow">
          <P>Pick an <B>event type</B> (left) and an <B>instrument</B> (EURUSD / GBPUSD / USDJPY). The chart
          renders one specific event's actual reaction; the sidebar shows aggregate stats across <em>every</em>
          past event of that type for the same pair.</P>
          <P>Use the <B>regime</B> and <B>surprise</B> filters at the top of the sidebar to narrow the cohort.
          The aggregate stats update to that subset.</P>
        </Section>

        <Section title="2 · The 4 views (top toolbar)">
          <Bullets items={[
            ["Chart", "The reaction itself — minute candles around T-60 to T+240, with the median envelope of all past similar events overlaid in shaded bands. Compare today's setup to history at a glance."],
            ["Backtest", "Pick a direction, entry minute, exit minute, regime, and surprise filter — get the historical PnL of that exact rule across the whole DB. Tells you if a 'long EUR/USD on hot CPI in hiking regimes, enter T+5, exit T+60' rule actually made money."],
            ["Distributions", "Histogram of spike sizes, drawdowns, reversion times. Tells you not just the average but the shape — is the 25-pip average from a tight cluster around 25, or 50% of events with 5-pip moves and 50% with 50-pip moves? Hugely different trade sizing."],
            ["Pattern Match", "Pick a target event, ask 'what are the 5 most similar past events as of T+5min, and what did each do over the next 4 hours?' Shows the analog set + a verdict + a trade setup. The headline 'Live Pattern Match' feature."],
          ]} />
        </Section>

        <Section title="3 · The Stats sidebar — what each number means">
          <table className="w-full text-xs my-2">
            <thead><tr className="text-muted text-left">
              <th>Metric</th><th>Means</th><th>How to use</th>
            </tr></thead>
            <tbody>
              <Row m="Sample size" what="Past events of this type with a sliced reaction."
                   use="≥40 events = trust the average. <20 = anecdote." />
              <Row m="Avg spike pips" what="Average peak-to-trough range in pips during the first 5 minutes after release."
                   use="Position sizing. If avg spike is 25 pips, a stop tighter than 15 pips will get hit too often." />
              <Row m="Avg drift pips (lead-up)" what="Average absolute pip move in the 60 min BEFORE release."
                   use="Big drift = positioning leaks pre-release. If drift is half the spike, half the move is already gone." />
              <Row m="Avg slippage" what="Worst point-to-point gap during the impact window — what you actually pay if your fill is delayed."
                   use="If slippage averages 8 pips, market orders during the spike are expensive." />
              <Row m="Hold 60 / Hold 240" what="% of events where the initial direction persisted to T+60 / T+240."
                   use="High hold rate = trend-follow the spike. Low hold = fade it." />
              <Row m="Reversion rate" what="% of events that crossed back through the impact-open price within 4h."
                   use="High reversion = mean-revert play. Low reversion = trend continuation." />
              <Row m="Avg reversion minute" what="If a reversion happened, when on average."
                   use="Helps time the fade entry — typical reversions cluster in a window." />
              <Row m="Avg max DD" what="Average max drawdown from impact close in the initial direction over 4h."
                   use="Stop-loss sizing. A 15-pip stop on a setup with avg DD of 22 is too tight." />
            </tbody>
          </table>
        </Section>

        <Section title="4 · Regime filter (the headline edge)">
          <P>Every economic event is tagged with the Fed regime at release time:
            <code> zirp / rate_hiking / rate_cutting / on_hold</code>. Click a regime filter to constrain the
            cohort to just that subset.</P>
          <P>This is where the validated pitch lives. <B>CORE_CPI × EUR/USD</B> for example:</P>
          <ul className="text-sm list-disc list-inside ml-2 my-1 space-y-1">
            <li><code>zirp</code>: 21 pips spike (n=96)</li>
            <li><code>on_hold</code>: 31 pips (n=55)</li>
            <li><code>rate_hiking</code>: <B>49 pips</B> (n=26) — 2.4× the ZIRP reaction</li>
            <li><code>rate_cutting</code>: 24 pips (n=13), with only 23% directional hold at 4h</li>
          </ul>
          <P><B>How to use:</B> check what the Fed is currently doing. Filter to that regime. The numbers under
          that filter are the only numbers that matter for the trade you're about to take. Ignore the others
          (or use them to size confidence — wider regime spread = more edge in being regime-aware).</P>
        </Section>

        <Section title="5 · Surprise filter">
          <P>Splits the cohort into <B>positive</B> (actual &gt; prior) vs <B>negative</B> (actual &lt; prior).
          For directional plays, this matters more than regime — a hot CPI print and a cold CPI print push
          forex in opposite directions.</P>
          <P><B>Caveat:</B> our surprise is computed against the <em>prior period</em> not against analyst
          consensus, so for level indices like CPI it's a weaker signal than a true forecast-based surprise.
          For NFP / GDP / unemployment (where prior IS roughly the consensus by convention), it's reliable.</P>
        </Section>

        <Section title="6 · Pattern Match — the live trader feature">
          <P>This simulates how the engine would advise on a live event. Pick any past event, set "as of T+5min",
          click run. The engine:</P>
          <ol className="list-decimal list-inside text-sm space-y-1 my-1">
            <li>Looks at the event's regime, surprise, and the price action so far.</li>
            <li>Finds the K most similar past events using a signature distance.</li>
            <li>Reports each analog's actual outcome over the next 4 hours.</li>
            <li>Issues a verdict (long / short / fade / skip) with a stop and target.</li>
          </ol>
          <P><B>Why this matters:</B> the aggregate stats answer "what does this event type usually do." Pattern
          Match answers "what does <em>today's</em> setup, conditioning on what we've seen so far, suggest will
          happen over the next 4 hours." Closer to a real trade signal.</P>
        </Section>

        <Section title="7 · Backtester — verifying a rule">
          <P>Once Stats + Pattern Match suggest a setup, the Backtester lets you specify the rule precisely
          (direction, entry minute, exit minute, regime filter, surprise filter) and runs it against the entire
          historical cohort. Output: win rate, avg pips per trade, total pips, distribution of outcomes.</P>
          <P><B>Use it to:</B> sanity-check intuitions before live trading. If a rule looks great on the
          aggregate stats but the backtester shows a 50/50 win rate after slippage, the edge is illusory.</P>
        </Section>

        <Section title="8 · Worked example — trading the next CPI print">
          <ol className="list-decimal list-inside text-sm space-y-2 my-2">
            <li>Pick <B>CORE_CPI</B>, instrument <B>EURUSD</B>.</li>
            <li>Filter regime = <B>rate_hiking</B>. Sidebar shows avg spike 49 pips, hold 60 = 73%, hold 240 = 73%.</li>
            <li>Open <B>Distributions</B> view → confirm spike sizes are clustered (not bimodal) and drawdowns &lt; 25 pips for most events.</li>
            <li>Open <B>Backtester</B> → run "long EUR/USD on positive CPI surprise, enter T+5, exit T+240, regime hiking" → check the win rate is &gt; 55% and avg pips per trade clears typical retail spread + slippage.</li>
            <li>On release day, watch the live tape for 5 minutes after T. If the move is in line with the bias, enter long. Stop just below pre-release price (~30 pips), target +50 pips by T+4h.</li>
            <li>If you want a live verdict instead of pre-trade prep, use <B>Pattern Match</B> at T+5min on the live event.</li>
          </ol>
          <P className="text-muted text-xs italic">All numbers are historical. Real markets can break the pattern
          on any single release. Position size accordingly.</P>
        </Section>

        <div className="border-t border-border mt-6 pt-4 text-xs text-muted">
          The forex layer is the most validated surface in the app — 1-min reactions across 15 years,
          regime-tagged. When in doubt, this is where the cleanest signal lives.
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
function P({ children }: { children: React.ReactNode }) {
  return <p className="text-sm text-text/90 leading-relaxed">{children}</p>;
}
function B({ children }: { children: React.ReactNode }) {
  return <strong className="text-text font-semibold">{children}</strong>;
}
function Bullets({ items }: { items: [string, string][] }) {
  return (
    <ul className="text-sm space-y-1.5 my-1">
      {items.map(([label, body], i) => (
        <li key={i} className="text-text/90">
          <span className="text-accent font-semibold">{label}:</span> {body}
        </li>
      ))}
    </ul>
  );
}
function Row({ m, what, use }: { m: string; what: string; use: string }) {
  return (
    <tr className="border-t border-border align-top">
      <td className="py-1 pr-2 font-mono whitespace-nowrap">{m}</td>
      <td className="py-1 pr-2 text-text/80">{what}</td>
      <td className="py-1 text-muted">{use}</td>
    </tr>
  );
}
