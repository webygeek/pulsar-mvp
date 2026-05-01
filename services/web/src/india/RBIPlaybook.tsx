import { useEffect, useState } from "react";
import { api } from "../api";
import type { RBIPlaybookResponse } from "../indiaTypes";

type Props = { instrument: "NIFTY" | "BANKNIFTY" | "SENSEX" };

const REGIMES = [null, "hiking", "cutting", "hold"] as const;

export default function RBIPlaybook({ instrument }: Props) {
  const [data, setData] = useState<RBIPlaybookResponse | null>(null);
  const [regime, setRegime] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    api.india.rbiPlaybook(instrument, regime ?? undefined)
      .then(setData)
      .catch(() => setData(null))
      .finally(() => setLoading(false));
  }, [instrument, regime]);

  if (loading) return <div className="p-6 text-muted">loading RBI playbook…</div>;
  if (!data) return <div className="p-6 text-muted">no data</div>;

  const next = data.next_meeting;
  const summary = data.summary;
  const future = next && new Date(next.release_time_utc) > new Date();

  return (
    <div className="flex gap-4 p-4 h-full">
      <div className="flex-1 min-w-0 space-y-4">
        {/* Hero: next meeting countdown */}
        <section className="bg-panel border border-border rounded p-4">
          <div className="flex items-start justify-between">
            <div>
              <div className="text-xs text-muted uppercase tracking-wider">
                {future ? "Next RBI MPC" : "Most recent RBI MPC"}
              </div>
              <div className="text-2xl font-semibold mt-1">
                {next ? formatIST(next.release_time_utc) : "—"}
              </div>
              {data.time_to_meeting && (
                <div className="text-accent text-sm mt-1">
                  in {formatDuration(data.time_to_meeting)}
                </div>
              )}
            </div>
            {next && (
              <div className="text-right text-sm">
                <div className="text-muted">Repo rate</div>
                <div className="font-mono text-lg">{next.repo_rate?.toFixed(2)}%</div>
                <div className="text-xs text-muted mt-1">{next.stance ?? "—"}</div>
                <RegimePill regime={next.rbi_regime} />
              </div>
            )}
          </div>
        </section>

        {/* Playbook stats */}
        <section className="bg-panel border border-border rounded p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-semibold text-accent">
              {instrument} historical reaction — n = {summary.n}
            </h2>
            <div className="flex gap-1">
              {REGIMES.map(r => (
                <button
                  key={r ?? "all"}
                  onClick={() => setRegime(r)}
                  className={`px-2 py-0.5 text-xs rounded ${
                    regime === r
                      ? "bg-accent/20 text-accent border border-accent/40"
                      : "text-muted hover:text-text border border-border"
                  }`}
                >
                  {r ?? "all"}
                </button>
              ))}
            </div>
          </div>
          <div className="grid grid-cols-3 gap-x-6 gap-y-2 text-sm">
            <Metric label="Avg day-range" value={fmtPts(summary.avg_spike_points)} />
            <Metric label="Avg lead-up drift" value={fmtPts(summary.avg_abs_drift_points)} />
            <Metric label="D+3 hold rate" value={fmtPct(summary.hold_d3_pct)} />
            <Metric label="D+5 hold rate" value={fmtPct(summary.hold_d5_pct)} />
            <Metric label="Reversion rate" value={fmtPct(summary.reversion_rate_pct)} />
            <Metric label="Avg max DD" value={fmtPts(summary.avg_max_dd_points)} />
          </div>
        </section>

        {/* Regime split */}
        <section className="bg-panel border border-border rounded p-4">
          <h2 className="text-sm font-semibold mb-3 text-accent">By RBI cycle</h2>
          {data.by_regime.length === 0 ? (
            <div className="text-muted text-xs">Not enough tagged history.</div>
          ) : (
            <table className="w-full text-xs">
              <thead className="text-muted">
                <tr className="border-b border-border">
                  <Th>Regime</Th><Th>N</Th><Th>Avg range</Th><Th>D+3 hold</Th><Th>Avg DD</Th>
                </tr>
              </thead>
              <tbody>
                {data.by_regime.map(r => (
                  <tr key={r.regime ?? "untagged"} className="border-b border-border/40">
                    <Td><RegimePill regime={r.regime} /></Td>
                    <Td mono>{r.n}</Td>
                    <Td mono>{r.avg_spike_points?.toFixed(0) ?? "—"}</Td>
                    <Td mono>{r.hold_d3_pct?.toFixed(0) ?? "—"}%</Td>
                    <Td mono>{r.avg_max_dd_points?.toFixed(0) ?? "—"}</Td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </div>

      {/* Right: last 6 reactions */}
      <aside className="w-[380px] shrink-0">
        <section className="bg-panel border border-border rounded p-4">
          <h2 className="text-sm font-semibold mb-3 text-accent">Last 6 MPC reactions</h2>
          {data.recent.length === 0 ? (
            <div className="text-muted text-xs">No reactions computed. Run slicer after NSE backfill.</div>
          ) : (
            <div className="space-y-2">
              {data.recent.map(r => (
                <div key={r.release_time_utc} className="border border-border rounded p-2 text-xs">
                  <div className="flex justify-between items-center">
                    <span className="font-mono">{formatIST(r.release_time_utc, "date")}</span>
                    <span className="font-mono">{r.repo_rate?.toFixed(2)}%</span>
                    <RegimePill regime={r.rbi_regime} />
                  </div>
                  <div className="grid grid-cols-3 gap-x-2 mt-1 text-[11px]">
                    <Metric label="Drift" value={fmtPts(r.lead_up_drift_points)} />
                    <Metric label="Range" value={fmtPts(r.spike_points)} />
                    <Metric
                      label="Res"
                      value={r.resolution_direction === 1 ? "↑" : r.resolution_direction === -1 ? "↓" : "—"}
                      accent={r.resolution_direction === 1 ? "ok" : r.resolution_direction === -1 ? "bad" : undefined}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </aside>
    </div>
  );
}

function RegimePill({ regime }: { regime: string | null }) {
  if (!regime) return <span className="text-muted text-xs">—</span>;
  const color =
    regime === "hiking"  ? "bg-bad/20 text-bad border-bad/40" :
    regime === "cutting" ? "bg-ok/20 text-ok border-ok/40" :
    regime === "hold"    ? "bg-warn/20 text-warn border-warn/40" :
                           "bg-border/40 text-muted border-border";
  return <span className={`px-2 py-0.5 text-[11px] rounded border ${color}`}>{regime}</span>;
}

function Metric({
  label, value, accent,
}: { label: string; value: string | number; accent?: "ok" | "bad" | "warn" }) {
  const cls = accent === "ok" ? "text-ok" : accent === "bad" ? "text-bad" : accent === "warn" ? "text-warn" : "text-text";
  return (
    <div className="flex justify-between gap-1">
      <span className="text-muted">{label}</span>
      <span className={`font-mono ${cls}`}>{value}</span>
    </div>
  );
}

function Th({ children }: { children: React.ReactNode }) {
  return <th className="text-left font-normal px-2 py-1">{children}</th>;
}
function Td({ children, mono }: { children: React.ReactNode; mono?: boolean }) {
  return <td className={`px-2 py-1 ${mono ? "font-mono" : ""}`}>{children}</td>;
}

function fmtPts(n: number | null | undefined) {
  if (n === null || n === undefined) return "—";
  return `${n.toFixed(0)} pts`;
}
function fmtPct(n: number | null | undefined) {
  if (n === null || n === undefined) return "—";
  return `${n.toFixed(1)}%`;
}

function formatIST(iso: string, mode: "full" | "date" = "full") {
  const d = new Date(iso);
  const opts: Intl.DateTimeFormatOptions = mode === "date"
    ? { day: "2-digit", month: "short", year: "2-digit", timeZone: "Asia/Kolkata" }
    : { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata" };
  return d.toLocaleString("en-IN", opts) + (mode === "full" ? " IST" : "");
}

function formatDuration(raw: string) {
  // Python timedelta str: "3 days, 4:12:33.123456" or "4:12:33"
  const m = raw.match(/(?:(\d+)\s+days?,?\s+)?(\d+):(\d+):/);
  if (!m) return raw;
  const days = parseInt(m[1] ?? "0", 10);
  const hours = parseInt(m[2], 10);
  const mins = parseInt(m[3], 10);
  if (days > 0) return `${days}d ${hours}h`;
  if (hours > 0) return `${hours}h ${mins}m`;
  return `${mins}m`;
}
