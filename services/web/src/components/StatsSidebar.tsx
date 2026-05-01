import type { Reaction, RegimeRow, Summary } from "../types";

function Stat({ label, value, muted }: { label: string; value: string | number | null | undefined; muted?: boolean }) {
  return (
    <div className="flex justify-between py-1 text-sm">
      <span className="text-muted">{label}</span>
      <span className={`font-mono ${muted ? "text-muted" : "text-text"}`}>
        {value === null || value === undefined ? "—" : value}
      </span>
    </div>
  );
}

function fmtPips(n: number | null | undefined, digits = 1) {
  if (n === null || n === undefined) return "—";
  return `${n.toFixed(digits)} pips`;
}
function fmtPct(n: number | null | undefined, digits = 1) {
  if (n === null || n === undefined) return "—";
  return `${n.toFixed(digits)}%`;
}
function dirLabel(n: number | null | undefined) {
  if (n === 1) return "↑ up";
  if (n === -1) return "↓ down";
  return "—";
}

function holdLabel(v: boolean | null | undefined) {
  if (v === undefined || v === null) return "—";
  return v ? "✓ yes" : "✗ no";
}

const REGIME_COLOR: Record<string, string> = {
  zirp:         "text-purple-300",
  rate_hiking:  "text-ok",
  rate_cutting: "text-bad",
  on_hold:      "text-warn",
  untagged:     "text-muted",
};

type Props = {
  reaction: Reaction | null;
  summary: Summary | null;
  byRegime: RegimeRow[];
  eventType: string;
  instrument: string;
  regime: string | null;
  onRegimeSelect: (r: string | null) => void;
};

export default function StatsSidebar({ reaction, summary, byRegime, eventType, instrument, regime, onRegimeSelect }: Props) {
  return (
    <aside className="flex flex-col gap-4 h-full overflow-y-auto border-l border-border bg-panel p-4 w-96">
      {/* This Event */}
      <section>
        <h3 className="text-xs uppercase tracking-wider text-muted mb-2">This Event</h3>
        <Stat label="Lead-up drift"        value={fmtPips(reaction?.lead_up_drift_pips)} />
        <Stat label="Spike (first 5 min)"  value={fmtPips(reaction?.spike_pips)} />
        <Stat label="Slippage range"       value={fmtPips(reaction?.slippage_range_pips)} />
        <Stat label="Initial direction"    value={dirLabel(reaction?.initial_direction)} />
        <Stat label="Held at 60 min"       value={holdLabel(reaction?.directional_hold_60)} />
        <Stat label="Held at 240 min"      value={holdLabel(reaction?.directional_hold_240)} />
        <Stat label="Reversion minute"     value={reaction?.reversion_minute ?? "—"} />
        <Stat label="Max drawdown"         value={fmtPips(reaction?.max_drawdown_pips)} />
      </section>

      {/* Aggregate */}
      <section>
        <h3 className="text-xs uppercase tracking-wider text-muted mb-2">
          Aggregate · {eventType} × {instrument}
          {regime && <span className="ml-2 text-accent">· {regime}</span>}
        </h3>
        <Stat label="Sample size"          value={summary?.sample_size ?? "—"} />
        <Stat label="Avg spike"            value={fmtPips(summary?.avg_spike_pips)} />
        <Stat label="Avg abs lead drift"   value={fmtPips(summary?.avg_abs_drift_pips)} />
        <Stat label="Hold 60 min"          value={fmtPct(summary?.hold_60_pct)} />
        <Stat label="Hold 240 min"         value={fmtPct(summary?.hold_240_pct)} />
        <Stat label="Reversion rate"       value={fmtPct(summary?.reversion_rate_pct)} />
        <Stat label="Avg reversion min"    value={summary?.avg_reversion_minute ? summary.avg_reversion_minute.toFixed(1) : "—"} />
        <Stat label="Avg max drawdown"     value={fmtPips(summary?.avg_max_dd_pips)} />
      </section>

      {/* By Regime */}
      <section>
        <h3 className="text-xs uppercase tracking-wider text-muted mb-2">By Fed Regime</h3>
        <table className="w-full text-xs font-mono">
          <thead>
            <tr className="text-muted border-b border-border">
              <th className="text-left py-1">regime</th>
              <th className="text-right">n</th>
              <th className="text-right">spike</th>
              <th className="text-right">h60</th>
              <th className="text-right">h240</th>
            </tr>
          </thead>
          <tbody>
            {byRegime.map(r => {
              const active = regime === r.regime;
              return (
                <tr
                  key={r.regime}
                  onClick={() => onRegimeSelect(active ? null : r.regime)}
                  className={`border-b border-border/40 cursor-pointer hover:bg-border/30 ${active ? "bg-accent/10" : ""}`}
                >
                  <td className={`py-1 ${REGIME_COLOR[r.regime] ?? ""}`}>{r.regime}</td>
                  <td className="text-right">{r.n}</td>
                  <td className="text-right">{r.avg_spike_pips?.toFixed(1)}</td>
                  <td className="text-right">{r.hold_60_pct?.toFixed(0)}%</td>
                  <td className="text-right">{r.hold_240_pct?.toFixed(0)}%</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>
    </aside>
  );
}
