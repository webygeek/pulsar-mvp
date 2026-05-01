import { useEffect, useState } from "react";
import { api } from "../api";
import type { Distributions as DistData, HistoBucket } from "../types";

type Props = {
  eventType: string;
  instrument: string;
  regime: string | null;
  surprise: string | null;
};

export default function Distributions({ eventType, instrument, regime, surprise }: Props) {
  const [data, setData] = useState<DistData | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    setData(null); setErr(null);
    api.distributions(eventType, instrument, regime ?? undefined, surprise ?? undefined)
      .then(setData)
      .catch(e => setErr(String(e)));
  }, [eventType, instrument, regime, surprise]);

  if (err) return <div className="p-6 text-sm text-bad">{err}</div>;
  if (!data) return <div className="p-6 text-sm text-muted">loading distributions…</div>;
  if (data.sample === 0) return <div className="p-6 text-sm text-muted">No events in this filter cohort.</div>;

  return (
    <div className="flex-1 overflow-y-auto p-6 space-y-6">
      <div className="flex items-center gap-3 text-xs text-muted font-mono">
        <div>
          Cohort: <span className="text-text">{data.event_type} × {data.instrument}</span>
          {data.regime   !== "all" && <span> · regime={data.regime}</span>}
          {data.surprise !== "all" && <span> · surprise={data.surprise}</span>}
          <span className="ml-2">· n={data.sample}</span>
        </div>
        <a
          href={`/api/export/reactions.csv?event_type=${encodeURIComponent(eventType)}&instrument=${encodeURIComponent(instrument)}${regime ? `&regime=${regime}` : ""}${surprise ? `&surprise=${surprise}` : ""}`}
          className="ml-auto px-2 py-1 rounded border border-border text-muted hover:text-accent hover:border-accent"
          title="Download this cohort as CSV"
        >
          ↓ export csv
        </a>
      </div>

      {/* Consistency */}
      <Section title="Consistency · stat spread across the cohort">
        <div className="flex gap-3 flex-wrap">
          <Metric label="Avg spike" value={`${data.consistency.spike_mean} pips`} />
          <Metric label="Spike stdev" value={`${data.consistency.spike_std} pips`} />
          <Metric
            label="Coeff. of variation"
            value={data.consistency.spike_cv !== null ? data.consistency.spike_cv.toFixed(2) : "—"}
            tone={data.consistency.spike_cv !== null && data.consistency.spike_cv < 0.5 ? "ok" : undefined}
            help="stdev / mean — lower means more consistent spike sizes (<0.5 = highly consistent)"
          />
          <Metric
            label="% up initial"
            value={data.consistency.pct_up !== null ? `${data.consistency.pct_up}%` : "—"}
            help="% of events where initial 5-min direction was up"
          />
          <Metric
            label="Direction consensus"
            value={data.consistency.direction_agreement_pct !== null
              ? `${data.consistency.direction_agreement_pct}%`
              : "—"}
            tone={
              data.consistency.direction_agreement_pct !== null &&
              data.consistency.direction_agreement_pct >= 65 ? "ok" : undefined
            }
            help="Higher means events go the same way more often. Below 55% = coin flip."
          />
        </div>
      </Section>

      {/* Histograms */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <Histogram title="Spike magnitude (pips)" data={data.spike_hist} barColor="bg-accent" />
        <Histogram title="Max drawdown (pips)"    data={data.dd_hist}    barColor="bg-bad" />
        <Histogram title="Reversion minute"       data={data.rev_hist}   barColor="bg-ok" />
      </div>

      {/* Cross-pair */}
      <Section title={`Cross-pair comparison · ${eventType} across all instruments`}>
        <table className="w-full text-sm font-mono">
          <thead>
            <tr className="text-muted border-b border-border text-xs">
              <th className="text-left py-1">pair</th>
              <th className="text-right">n</th>
              <th className="text-right">avg spike</th>
              <th className="text-right">hold 60</th>
              <th className="text-right">hold 240</th>
              <th className="text-right">avg DD</th>
            </tr>
          </thead>
          <tbody>
            {data.cross_pair.map(p => {
              const active = p.instrument === instrument;
              return (
                <tr key={p.instrument} className={`border-b border-border/40 ${active ? "bg-accent/10" : ""}`}>
                  <td className="py-1">{p.instrument}{active && <span className="ml-2 text-[10px] text-accent">◀ selected</span>}</td>
                  <td className="text-right">{p.n}</td>
                  <td className="text-right">{p.avg_spike_pips?.toFixed(1)} pips</td>
                  <td className="text-right">{p.hold_60_pct?.toFixed(0)}%</td>
                  <td className="text-right">{p.hold_240_pct?.toFixed(0)}%</td>
                  <td className="text-right">{p.avg_max_dd_pips?.toFixed(1)} pips</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        <div className="text-[11px] text-muted mt-2">
          Cross-pair view ignores regime/surprise filters by design — gives you the full-sample comparison
          to spot which pair this event moves most reliably.
        </div>
      </Section>
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h3 className="text-xs uppercase tracking-wider text-muted mb-2">{title}</h3>
      {children}
    </section>
  );
}

function Metric({ label, value, tone, help }: { label: string; value: string; tone?: "ok" | "bad"; help?: string }) {
  const cls = tone === "ok" ? "text-ok" : tone === "bad" ? "text-bad" : "text-text";
  return (
    <div className="px-3 py-2 bg-panel border border-border rounded min-w-[140px]" title={help}>
      <div className="text-[11px] text-muted uppercase tracking-wider">{label}</div>
      <div className={`font-mono text-sm ${cls}`}>{value}</div>
    </div>
  );
}

function Histogram({ title, data, barColor }: { title: string; data: HistoBucket[]; barColor: string }) {
  const maxN = Math.max(1, ...data.map(d => d.n));
  const total = data.reduce((s, d) => s + d.n, 0);
  return (
    <div className="bg-panel border border-border rounded p-3">
      <div className="text-xs uppercase tracking-wider text-muted mb-3">{title}</div>
      <div className="space-y-1.5">
        {data.map(d => {
          const pct = total > 0 ? (d.n / total) * 100 : 0;
          return (
            <div key={d.bucket} className="flex items-center gap-2 text-xs font-mono">
              <div className="w-16 text-muted text-right">{d.bucket}</div>
              <div className="flex-1 bg-ink rounded overflow-hidden">
                <div
                  className={`h-4 ${barColor} opacity-80`}
                  style={{ width: `${(d.n / maxN) * 100}%` }}
                />
              </div>
              <div className="w-12 text-right">{d.n}</div>
              <div className="w-10 text-right text-muted">{pct.toFixed(0)}%</div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
