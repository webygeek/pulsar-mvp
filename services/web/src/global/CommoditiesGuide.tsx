/**
 * In-app guide for the Commodities tab. Opens as an overlay from the ? button
 * in CommoditiesLens. Structured per-card: what-it-shows, why-it-matters,
 * how-to-act-on-it. Ends with a worked-example trade flow.
 */

export default function CommoditiesGuide({ onClose }: { onClose: () => void }) {
  return (
    <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4 overflow-auto">
      <div className="bg-panel border border-border rounded max-w-4xl w-full max-h-[90vh] overflow-auto p-6 relative">
        <button
          onClick={onClose}
          className="absolute top-3 right-4 text-muted hover:text-text text-xl"
          aria-label="Close"
        >×</button>

        <h1 className="text-xl font-semibold text-accent mb-1">Commodities — How to use this tab</h1>
        <p className="text-xs text-muted mb-6">
          Every number on this tab answers one question: "when event X lands while the Fed is in regime Y, what
          does instrument Z usually do over the next 5 trading days, and how reliable is that pattern?"
          Sections below explain each card and end with a worked-example trade.
        </p>

        <Section title="1 · The basic flow">
          <P>Pick an <B>event</B> on the left, pick an <B>instrument</B> at the top, and the cards refill with
          the historical reaction stats for that pair. The cards never show predictions — only what has happened
          historically across every release of that event.</P>
          <P>The <B>n</B> column on every card is the sample size. Anything with <B>n &lt; 20</B> is fragile —
          treat it as anecdotal. <B>n &gt; 50</B> is where statistical signals start being trustable.</P>
        </Section>

        <Section title="2 · The event groups (left panel)">
          <Bullets items={[
            ["Macro", "US economic releases that drive the dollar and real yields. Affects every commodity but most strongly gold and silver via the real-yield channel."],
            ["Supply", "Physical-market events. EIA inventories drive WTI / NatGas; OPEC decisions drive WTI/Brent. These are the cleanest single-day signals in the dataset."],
            ["China Demand", "China macro releases. Drives copper and base metals via industrial-demand expectations. Reaction magnitudes are smaller because Chinese data is often leaked or anticipated."],
          ]} />
          <P>The <B>number next to each event name</B> is how many of those events have a sliced reaction in the
          DB. Higher = more confidence in the stats.</P>
        </Section>

        <Section title="3 · The Summary card">
          <P>Aggregate stats for the (event × instrument) pair you picked. Read this first — it's the headline.</P>
          <table className="w-full text-xs my-2">
            <thead><tr className="text-muted text-left">
              <th>Metric</th><th>Means</th><th>How to use</th>
            </tr></thead>
            <tbody>
              <Row m="Samples" what="Number of historical events of this type with a reaction recorded."
                   use="≥50 = trust the average. 20-50 = directional hint. <20 = anecdote." />
              <Row m="Avg D1 move" what="Average signed % move from pre-release close to next-day close."
                   use="Sign tells you bias. Magnitude tells you typical first-day reaction." />
              <Row m="Avg D5 move" what="Same, measured 5 trading days out."
                   use="If D5 > D1, the move is building. If D5 < D1 with same sign, partial fade. If sign flips, full reversal." />
              <Row m="Avg |D1|" what="Average absolute D1 move — volatility on event day."
                   use="Position sizing: if |D1| is 2%, a 5% move is a 2.5σ event, not normal." />
              <Row m="D1 hold / D5 hold" what="% of past events where the day-1 direction persisted to D1 / D5."
                   use="High hold% = directional trade is reliable. Low hold% = fade/mean-revert is the play." />
              <Row m="Max DD" what="Avg max adverse excursion during the 5-day window (in the opposite direction of the initial move)."
                   use="Stop-loss sizing: if max DD averages 1.5%, a 1% stop will get hit too often." />
            </tbody>
          </table>
        </Section>

        <Section title="4 · By Fed Regime card">
          <P>The <B>same (event × instrument) pair, split into 4 buckets</B> based on what the Fed was doing at the
          time of release: <code>zirp</code> (rates near 0), <code>rate_hiking</code>, <code>rate_cutting</code>,
          or <code>on_hold</code>.</P>
          <P>This is the most important card on the tab. Most events behave differently depending on the rate
          environment. Example: <B>Gold × CORE_CPI</B> shows almost zero reaction in ZIRP (rates pinned, no
          channel for inflation surprise to move gold) but +0.4% in on_hold and rate_hiking (inflation hedge
          demand kicks in).</P>
          <P><B>How to use:</B> check what regime the Fed is currently in. Only trade the regime row that matches.
          Ignore the others.</P>
        </Section>

        <Section title="5 · Cross-Instrument card">
          <P>The <B>same event, fanned out across all 6 commodities</B>. Sorted by absolute D1 reaction, biggest
          mover at the top.</P>
          <P><B>How to use:</B> when an event is about to release, this tells you which instrument to actually
          trade. Example: NFP day → cross-instrument view shows WTI and BRENT have ~1.8% |D1|, gold has ~0.85%,
          copper has ~1.2%. WTI is the leveraged bet on NFP.</P>
        </Section>

        <Section title="6 · The 3 Validation cards (right column)">
          <P>These are <B>pre-built pitch tables</B> — the splits we'd put in front of a paying user as proof the
          engine works. They show three of the cleanest signals in the dataset:</P>
          <Bullets items={[
            ["WTI × OPEC by Decision", "Hold decisions = strongest sell signal in the dataset (D5 −4.36%, n=9, 67% hold). Cuts get faded (initial pop, then −1.48% by D5). Trade direction: short WTI on OPEC hold announcements; fade the immediate pop on cuts."],
            ["GOLD × CORE_CPI by Fed Regime", "ZIRP gold is dead to CPI (n=96, 77% hold rate, both D1 and D5 essentially zero). On_hold and rate_hiking show +0.40% D1 inflation-hedge bid. Trade direction: skip CPI gold trades during ZIRP; long gold on CPI day in on_hold/hiking regimes, exit by D5 in hiking (move fades), hold through D5 in on_hold (move persists)."],
            ["WTI × EIA Crude Stocks by Surprise", "Bigger-than-prior build → WTI down 0.70% by D5 (n=441). Smaller build / draw → up 0.48% (n=409). 1.18pp spread. Trade direction: take the EIA print direction at 10:30 ET Wednesday and ride for 5 days."],
          ]} />
        </Section>

        <Section title="7 · China Demand Snapshot">
          <P>Latest readings of China Manufacturing PMI, CPI YoY, and Industrial Production YoY, with a
          one-word verdict (<code>expansion</code> / <code>contraction</code>).</P>
          <P><B>How to use:</B> a sanity check before trading copper or base metals. If China is in
          <code>contraction_strong</code>, copper rallies on US events tend to fade faster (no demand follow-through).</P>
        </Section>

        <Section title="8 · Worked example — trading the next CPI print">
          <P>Pretend US CORE_CPI is releasing tomorrow at 08:30 ET. You want to know how to trade it. Step by
          step using this tab:</P>
          <ol className="list-decimal list-inside text-sm space-y-2 my-2">
            <li>Click <B>US Core CPI</B> on the left.</li>
            <li>Click <B>WTI</B> at the top. Look at Cross-Instrument card to see all 6 instruments at once →
              note WTI has the biggest |D1| (~2.0%) of the commodities. WTI is your trade vehicle.</li>
            <li>Switch instrument to <B>WTI</B>. Look at By Fed Regime card → check the row that matches
              today's Fed stance. Suppose Fed is on_hold: row shows positive D5 with 65%+ hold rate. Bias = long.</li>
            <li>Look at Summary card → avg |D1| 2.0%, max DD 1.4%. Plan a 1.5%-tight stop (above the 1.4% avg DD)
              and a 5-day hold target.</li>
            <li>At 08:31 ET, if CPI prints in line with the bias direction, enter long. Exit by close of D5 unless
              the move stalled — re-check the D1 → D5 trajectory in Summary to decide.</li>
          </ol>
          <P className="text-muted text-xs italic">Caveat: none of this is a trade recommendation. Historical
          patterns can break. Position sized so a single losing trade doesn't matter.</P>
        </Section>

        <div className="border-t border-border mt-6 pt-4 text-xs text-muted">
          More patterns to look for: in <B>By Fed Regime</B>, find rows where one regime's D5 has the opposite sign
          of another — those are regime-flip trades and the highest-edge setups in the dataset.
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
