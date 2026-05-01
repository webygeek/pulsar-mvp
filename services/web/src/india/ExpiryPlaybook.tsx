import { useEffect, useState } from "react";
import { api } from "../api";
import type {
  ExpiryPlaybookResponse, LiveDeviation, LiveSpot, OptionsAnalyticsRow, OptionsChainRow,
} from "../indiaTypes";

type Props = { underlying: "NIFTY" | "BANKNIFTY" | "SENSEX" };

export default function ExpiryPlaybook({ underlying }: Props) {
  const [playbook, setPlaybook] = useState<ExpiryPlaybookResponse | null>(null);
  const [liveChain, setLiveChain] = useState<OptionsChainRow[]>([]);
  const [liveMeta, setLiveMeta] = useState<{ trade_date?: string; expiry?: string; source: string } | null>(null);
  const [latestAnalytics, setLatestAnalytics] = useState<OptionsAnalyticsRow | null>(null);
  const [deviation, setDeviation] = useState<LiveDeviation | null>(null);
  const [spot, setSpot] = useState<LiveSpot | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    const load = () => Promise.all([
      api.india.expiryPlaybook(underlying, 20).catch(() => null),
      api.india.liveChain(underlying).catch(() => null),
      api.india.optionsAnalytics(underlying).catch(() => []),
      api.india.liveDeviation(underlying).catch(() => null),
      api.india.liveSpot(underlying).catch(() => null),
    ]).then(([pb, live, an, dev, sp]) => {
      if (cancelled) return;
      setPlaybook(pb);
      if (live) {
        setLiveChain(live.chain);
        setLiveMeta({ trade_date: live.trade_date, expiry: live.expiry, source: live.source });
      }
      setLatestAnalytics(an[0] ?? null);
      setDeviation(dev);
      setSpot(sp);
      setLoading(false);
    });
    load();
    // Poll every 15s for live updates
    const iv = window.setInterval(load, 15_000);
    return () => { cancelled = true; window.clearInterval(iv); };
  }, [underlying]);

  if (loading) return <div className="p-6 text-muted">loading expiry playbook…</div>;
  if (!playbook || playbook.samples.length === 0) {
    return (
      <div className="p-6 text-muted">
        <div>No expiry playbook data for {underlying} yet.</div>
        <div className="text-xs mt-1">Run: <code className="text-text">docker-compose run --rm worker python -m app.nse_ingest backfill 2</code></div>
      </div>
    );
  }

  const s = playbook.summary;
  const edge = s?.avg_straddle_edge_points ?? null;
  const edgeLabel = edge === null ? "—" :
    edge > 0 ? `+${edge.toFixed(1)} (seller edge)` : `${edge.toFixed(1)} (buyer edge)`;

  return (
    <div className="flex gap-4 p-4 h-full">
      {/* Left: Historical summary + recent samples */}
      <div className="flex-1 min-w-0 space-y-4">
        <section className="bg-panel border border-border rounded p-4">
          <h2 className="text-sm font-semibold mb-3 text-accent">
            Historical edge — last {s?.sample_size ?? 0} expiries
          </h2>
          <div className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm">
            <Metric label="Avg expiry-day range" value={fmtPts(s?.avg_expiry_range_points)} />
            <Metric label="Avg ATM straddle price" value={fmtPts(s?.avg_atm_straddle_price)} />
            <Metric label="Avg straddle edge" value={edgeLabel} accent={edge !== null ? (edge > 0 ? "ok" : "bad") : undefined} />
            <Metric label="Short-straddle win rate" value={fmtPct(s?.short_straddle_win_rate_pct)} />
            <Metric label="Max pain drift" value={fmtPts(s?.avg_max_pain_drift_points)} />
            <Metric label="Max pain touch rate" value={fmtPct(s?.max_pain_touch_rate_pct)} />
            <Metric label="Avg ATM IV" value={fmtPct(s?.avg_atm_iv)} />
            <Metric label="Avg PCR (OI)" value={s?.avg_pcr_oi?.toFixed(2) ?? "—"} />
          </div>
        </section>

        <section className="bg-panel border border-border rounded p-4">
          <h2 className="text-sm font-semibold mb-3 text-accent">Recent expiries</h2>
          <div className="overflow-auto max-h-[40vh]">
            <table className="w-full text-xs">
              <thead className="text-muted sticky top-0 bg-panel">
                <tr className="border-b border-border">
                  <Th>Expiry</Th><Th>Setup spot</Th><Th>ATM</Th><Th>Straddle</Th>
                  <Th>Range</Th><Th>Edge</Th><Th>Max pain</Th><Th>Close</Th><Th>MP touched</Th>
                </tr>
              </thead>
              <tbody>
                {playbook.samples.map(s => (
                  <tr key={s.expiry} className="border-b border-border/40">
                    <Td>{s.expiry}</Td>
                    <Td mono>{s.setup_spot.toFixed(0)}</Td>
                    <Td mono>{s.atm_strike.toFixed(0)}</Td>
                    <Td mono>{s.atm_straddle_price?.toFixed(1) ?? "—"}</Td>
                    <Td mono>{s.expiry_range.toFixed(0)}</Td>
                    <Td mono className={
                      (s.straddle_edge_points ?? 0) > 0 ? "text-ok" :
                      (s.straddle_edge_points ?? 0) < 0 ? "text-bad" : ""
                    }>
                      {s.straddle_edge_points?.toFixed(1) ?? "—"}
                    </Td>
                    <Td mono>{s.max_pain_strike?.toFixed(0) ?? "—"}</Td>
                    <Td mono>{s.expiry_close.toFixed(0)}</Td>
                    <Td>{s.max_pain_hit === null ? "—" : s.max_pain_hit ? "✓" : "✗"}</Td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      </div>

      {/* Right: Live + deviation + chain */}
      <aside className="w-[360px] shrink-0 space-y-4">
        <section className="bg-panel border border-border rounded p-4">
          <div className="flex items-center justify-between mb-2">
            <h2 className="text-sm font-semibold text-accent">Live</h2>
            <SourcePill source={liveMeta?.source ?? spot?.source ?? "none"} />
          </div>
          <div className="flex items-baseline gap-2">
            <span className="text-2xl font-mono">
              {spot?.last ? spot.last.toFixed(2) : "—"}
            </span>
            <span className="text-xs text-muted">{underlying}</span>
            {spot?.ts && (
              <span className="text-xs text-muted ml-auto">
                {new Date(spot.ts).toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata" })}
              </span>
            )}
          </div>
        </section>

        {deviation?.analog && deviation.analog.n > 2 && (
          <section className="bg-panel border border-border rounded p-4">
            <h2 className="text-sm font-semibold mb-2 text-accent">
              Deviation vs. {deviation.analog.n} analog setups
              <span className="ml-2 text-xs text-muted font-normal">
                (same DTE{deviation.current?.days_to_expiry != null ? `=${deviation.current.days_to_expiry}d` : ""})
              </span>
            </h2>
            <div className="space-y-2 text-sm">
              <DeviationRow
                label="Straddle price"
                current={deviation.current?.atm_straddle_price}
                median={deviation.analog.median_straddle}
                z={deviation.z_scores?.straddle}
                unit="pts"
              />
              <DeviationRow
                label="ATM IV"
                current={deviation.current?.atm_iv}
                median={deviation.analog.median_iv}
                z={deviation.z_scores?.iv}
                unit="%"
              />
              <DeviationRow
                label="PCR (OI)"
                current={deviation.current?.pcr_oi}
                median={deviation.analog.median_pcr}
                z={null}
              />
            </div>
          </section>
        )}

        <section className="bg-panel border border-border rounded p-4">
          <h2 className="text-sm font-semibold mb-2 text-accent">
            Today's setup
            <span className="ml-2 text-xs text-muted font-normal">
              ({liveMeta?.source === "live" ? "LIVE" : "EOD"}
              {liveMeta?.trade_date ? ` · ${liveMeta.trade_date}` : ""}
              {liveMeta?.expiry ? ` · exp ${liveMeta.expiry}` : ""})
            </span>
          </h2>
          {latestAnalytics ? (
            <div className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
              <Metric label="Spot" value={latestAnalytics.spot_close?.toFixed(0) ?? "—"} />
              <Metric label="DTE" value={`${latestAnalytics.days_to_expiry ?? "—"}d`} />
              <Metric label="Max pain" value={latestAnalytics.max_pain_strike?.toFixed(0) ?? "—"} />
              <Metric label="ATM" value={latestAnalytics.atm_strike?.toFixed(0) ?? "—"} />
              <Metric label="Straddle" value={latestAnalytics.atm_straddle_price?.toFixed(1) ?? "—"} />
              <Metric label="ATM IV" value={fmtPct(latestAnalytics.atm_iv)} />
              <Metric label="PCR (OI)" value={latestAnalytics.pcr_oi?.toFixed(2) ?? "—"} />
              <Metric label="IV skew" value={fmtPct(latestAnalytics.iv_skew_25d)} />
            </div>
          ) : (
            <div className="text-muted text-xs">No analytics yet — run the analytics worker.</div>
          )}
        </section>

        <section className="bg-panel border border-border rounded p-4 min-h-0">
          <h2 className="text-sm font-semibold mb-2 text-accent">Chain snapshot</h2>
          {liveChain.length === 0 ? (
            <div className="text-muted text-xs">No chain data.</div>
          ) : (
            <div className="overflow-auto max-h-[50vh]">
              <ChainTable chain={liveChain} atm={latestAnalytics?.atm_strike ?? null} />
            </div>
          )}
        </section>
      </aside>
    </div>
  );
}

function ChainTable({ chain, atm }: { chain: OptionsChainRow[]; atm: number | null }) {
  // Group by strike — side-by-side CE | strike | PE
  const strikeMap: Record<number, { ce?: OptionsChainRow; pe?: OptionsChainRow }> = {};
  for (const row of chain) {
    strikeMap[row.strike] ??= {};
    strikeMap[row.strike][row.option_type === "CE" ? "ce" : "pe"] = row;
  }
  const strikes = Object.keys(strikeMap).map(Number).sort((a, b) => a - b);
  // Show ±10 strikes around ATM if known
  let visible = strikes;
  if (atm !== null) {
    const atmIdx = strikes.findIndex(s => s >= atm);
    const start = Math.max(0, atmIdx - 10);
    visible = strikes.slice(start, start + 21);
  }

  return (
    <table className="w-full text-xs font-mono">
      <thead className="text-muted sticky top-0 bg-panel">
        <tr className="border-b border-border">
          <Th>CE OI</Th><Th>CE LTP</Th><Th className="text-center">Strike</Th><Th>PE LTP</Th><Th>PE OI</Th>
        </tr>
      </thead>
      <tbody>
        {visible.map(k => {
          const { ce, pe } = strikeMap[k];
          const isAtm = atm !== null && Math.abs(k - atm) < 1e-6;
          return (
            <tr key={k} className={`border-b border-border/40 ${isAtm ? "bg-accent/10" : ""}`}>
              <Td mono>{fmtOI(ce?.open_interest)}</Td>
              <Td mono>{ce?.close?.toFixed(1) ?? "—"}</Td>
              <Td className={`text-center ${isAtm ? "text-accent" : ""}`}>{k.toFixed(0)}</Td>
              <Td mono>{pe?.close?.toFixed(1) ?? "—"}</Td>
              <Td mono>{fmtOI(pe?.open_interest)}</Td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

function Metric({
  label, value, accent,
}: { label: string; value: string | number; accent?: "ok" | "bad" | "warn" }) {
  const cls = accent === "ok" ? "text-ok" : accent === "bad" ? "text-bad" : accent === "warn" ? "text-warn" : "text-text";
  return (
    <div className="flex justify-between gap-2">
      <span className="text-muted">{label}</span>
      <span className={`font-mono ${cls}`}>{value}</span>
    </div>
  );
}

function Th({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return <th className={`text-left font-normal px-2 py-1 ${className}`}>{children}</th>;
}
function Td({
  children, mono, className = "",
}: { children: React.ReactNode; mono?: boolean; className?: string }) {
  return <td className={`px-2 py-1 ${mono ? "font-mono" : ""} ${className}`}>{children}</td>;
}

function fmtPts(n: number | null | undefined) {
  if (n === null || n === undefined) return "—";
  return `${n.toFixed(1)} pts`;
}
function fmtPct(n: number | null | undefined) {
  if (n === null || n === undefined) return "—";
  return `${n.toFixed(1)}%`;
}
function SourcePill({ source }: { source: string }) {
  const cls =
    source === "live" ? "bg-ok/20 text-ok border-ok/40" :
    source === "eod"  ? "bg-warn/20 text-warn border-warn/40" :
                        "bg-border/40 text-muted border-border";
  const label = source === "live" ? "LIVE" : source === "eod" ? "EOD" : "—";
  return <span className={`px-2 py-0.5 text-[10px] rounded border ${cls}`}>{label}</span>;
}

function DeviationRow({
  label, current, median, z, unit,
}: {
  label: string; current: number | null | undefined; median: number | null | undefined;
  z: number | null | undefined; unit?: string;
}) {
  const zCls =
    z == null ? "text-muted" :
    Math.abs(z) > 1.5 ? "text-bad" :
    Math.abs(z) > 0.75 ? "text-warn" :
                         "text-ok";
  const fmt = (n: number | null | undefined) =>
    n == null ? "—" : (unit === "%" ? `${n.toFixed(1)}%` : n.toFixed(1));
  return (
    <div>
      <div className="flex justify-between">
        <span className="text-muted text-xs">{label}</span>
        <span className={`font-mono text-xs ${zCls}`}>
          {z == null ? "" : `${z >= 0 ? "+" : ""}${z.toFixed(2)}σ`}
        </span>
      </div>
      <div className="flex justify-between font-mono text-sm">
        <span>{fmt(current)}</span>
        <span className="text-muted">median {fmt(median)}</span>
      </div>
    </div>
  );
}

function fmtOI(n: number | null | undefined) {
  if (n === null || n === undefined) return "—";
  if (n >= 1e7) return `${(n / 1e7).toFixed(1)}Cr`;
  if (n >= 1e5) return `${(n / 1e5).toFixed(1)}L`;
  if (n >= 1e3) return `${(n / 1e3).toFixed(1)}k`;
  return n.toString();
}
