import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import type {
  IndiaEventRow, IndiaRegimeRow, IndiaSummary,
} from "../indiaTypes";
import EventChart from "./EventChart";

type Props = { instrument: "NIFTY" | "BANKNIFTY" | "SENSEX" };

const DEFAULT_TYPE = "RBI_MPC";

export default function IndiaEvents({ instrument }: Props) {
  const [eventTypes, setEventTypes] = useState<string[]>([]);
  const [selectedType, setSelectedType] = useState<string>(DEFAULT_TYPE);
  const [events, setEvents] = useState<IndiaEventRow[]>([]);
  const [regime, setRegime] = useState<string | null>(null);
  const [selectedEvent, setSelectedEvent] = useState<IndiaEventRow | null>(null);
  const [summary, setSummary] = useState<IndiaSummary | null>(null);
  const [byRegime, setByRegime] = useState<IndiaRegimeRow[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.india.eventsByType().then(rows => {
      const types = rows.map(r => r.event_type).sort();
      setEventTypes(types);
      if (!types.includes(selectedType) && types.length > 0) setSelectedType(types[0]);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!selectedType) return;
    setLoading(true);
    Promise.all([
      api.india.listEvents(selectedType, 100, regime ?? undefined),
      api.india.reactionsSummary(selectedType, instrument, regime ?? undefined).catch(() => null),
      api.india.reactionsByRegime(selectedType, instrument).catch(() => []),
    ]).then(([evs, s, br]) => {
      setEvents(evs);
      setSummary(s);
      setByRegime(br);
      setLoading(false);
    });
  }, [selectedType, instrument, regime]);

  const regimes = useMemo(() => {
    const set = new Set(byRegime.map(r => r.regime).filter(Boolean) as string[]);
    return ["all", ...set];
  }, [byRegime]);

  return (
    <div className="flex gap-4 p-4 h-full">
      <div className="flex-1 min-w-0 space-y-4">
        <section className="bg-panel border border-border rounded p-4">
          <div className="flex items-center gap-2 mb-3">
            <span className="text-muted text-xs">Event</span>
            <select
              value={selectedType}
              onChange={e => setSelectedType(e.target.value)}
              className="bg-ink border border-border rounded px-2 py-1 text-sm"
            >
              {eventTypes.map(t => <option key={t} value={t}>{t}</option>)}
            </select>
            <span className="text-muted text-xs ml-4">Regime</span>
            <div className="flex gap-1">
              {regimes.map(r => (
                <button
                  key={r}
                  onClick={() => setRegime(r === "all" ? null : r)}
                  className={`px-2 py-0.5 text-xs rounded ${
                    (r === "all" && regime === null) || r === regime
                      ? "bg-accent/20 text-accent border border-accent/40"
                      : "text-muted hover:text-text border border-border"
                  }`}
                >{r}</button>
              ))}
            </div>
          </div>

          {summary && (
            <div className="grid grid-cols-4 gap-x-6 gap-y-2 text-sm">
              <Metric label="Sample" value={summary.sample_size} />
              <Metric label="Avg day range" value={fmtPts(summary.avg_spike_points)} />
              <Metric label="D+3 hold" value={fmtPct(summary.hold_d3_pct)} />
              <Metric label="D+5 hold" value={fmtPct(summary.hold_d5_pct)} />
              <Metric label="Reversion rate" value={fmtPct(summary.reversion_rate_pct)} />
              <Metric label="Avg reversion day" value={summary.avg_reversion_day?.toFixed(1) ?? "—"} />
              <Metric label="Avg drift" value={fmtPts(summary.avg_abs_drift_points)} />
              <Metric label="Avg max DD" value={fmtPts(summary.avg_max_dd_points)} />
            </div>
          )}
        </section>

        {selectedEvent && (
          <section className="bg-panel border border-border rounded p-4">
            <div className="flex items-center justify-between mb-2">
              <h2 className="text-sm font-semibold text-accent">
                {instrument} reaction · {selectedEvent.event_type} ·{" "}
                {formatIST(selectedEvent.release_time_utc)}
              </h2>
              <button onClick={() => setSelectedEvent(null)}
                      className="text-muted text-xs hover:text-text">close</button>
            </div>
            <EventChart instrument={instrument} releaseTimeUtc={selectedEvent.release_time_utc} />
          </section>
        )}

        <section className="bg-panel border border-border rounded p-4">
          <h2 className="text-sm font-semibold mb-3 text-accent">
            {selectedType} — {events.length} releases (click row to chart)
          </h2>
          {loading ? (
            <div className="text-muted">loading…</div>
          ) : (
            <div className="overflow-auto max-h-[55vh]">
              <table className="w-full text-xs">
                <thead className="text-muted sticky top-0 bg-panel">
                  <tr className="border-b border-border">
                    <Th>Date (IST)</Th>
                    <Th>Actual</Th>
                    <Th>Prior</Th>
                    <Th>Surprise</Th>
                    <Th>Repo</Th>
                    <Th>Stance</Th>
                    <Th>Vote</Th>
                    <Th>Regime</Th>
                  </tr>
                </thead>
                <tbody>
                  {events.map(e => (
                    <tr key={e.event_id}
                        onClick={() => setSelectedEvent(e)}
                        className={`border-b border-border/40 cursor-pointer hover:bg-border/30 ${
                          selectedEvent?.event_id === e.event_id ? "bg-accent/10" : ""
                        }`}>
                      <Td mono>{formatIST(e.release_time_utc)}</Td>
                      <Td mono>{e.actual?.toFixed(2) ?? "—"}</Td>
                      <Td mono>{e.prior?.toFixed(2) ?? "—"}</Td>
                      <Td mono className={
                        (e.surprise_raw ?? 0) > 0 ? "text-ok" :
                        (e.surprise_raw ?? 0) < 0 ? "text-bad" : ""
                      }>
                        {e.surprise_raw !== null ? (e.surprise_raw > 0 ? "+" : "") + e.surprise_raw.toFixed(2) : "—"}
                      </Td>
                      <Td mono>{e.repo_rate?.toFixed(2) ?? "—"}</Td>
                      <Td>{e.stance ?? "—"}</Td>
                      <Td mono>{e.vote_split ?? "—"}</Td>
                      <Td><RegimePill regime={e.rbi_regime} /></Td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>

      <aside className="w-[320px] shrink-0 space-y-4">
        <section className="bg-panel border border-border rounded p-4">
          <h2 className="text-sm font-semibold mb-3 text-accent">{instrument} × {selectedType} by regime</h2>
          {byRegime.length === 0 ? (
            <div className="text-muted text-xs">No tagged reactions yet.</div>
          ) : (
            <table className="w-full text-xs">
              <thead className="text-muted">
                <tr className="border-b border-border">
                  <Th>Regime</Th><Th>N</Th><Th>Range</Th><Th>D+3</Th>
                </tr>
              </thead>
              <tbody>
                {byRegime.map(r => (
                  <tr key={r.regime ?? "untagged"} className="border-b border-border/40">
                    <Td><RegimePill regime={r.regime} /></Td>
                    <Td mono>{r.n}</Td>
                    <Td mono>{r.avg_spike_points?.toFixed(0) ?? "—"}</Td>
                    <Td mono>{r.hold_d3_pct?.toFixed(0) ?? "—"}%</Td>
                  </tr>
                ))}
              </tbody>
            </table>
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

function Metric({ label, value }: { label: string; value: string | number | null }) {
  return (
    <div className="flex justify-between gap-2">
      <span className="text-muted">{label}</span>
      <span className="font-mono">{value ?? "—"}</span>
    </div>
  );
}

function Th({ children }: { children: React.ReactNode }) {
  return <th className="text-left font-normal px-2 py-1">{children}</th>;
}
function Td({ children, mono, className = "" }: { children: React.ReactNode; mono?: boolean; className?: string }) {
  return <td className={`px-2 py-1 ${mono ? "font-mono" : ""} ${className}`}>{children}</td>;
}

function formatIST(iso: string) {
  return new Date(iso).toLocaleString("en-IN", {
    day: "2-digit", month: "short", year: "2-digit",
    hour: "2-digit", minute: "2-digit",
    timeZone: "Asia/Kolkata",
  });
}

function fmtPts(n: number | null | undefined) {
  if (n === null || n === undefined) return "—";
  return `${n.toFixed(0)} pts`;
}
function fmtPct(n: number | null | undefined) {
  if (n === null || n === undefined) return "—";
  return `${n.toFixed(1)}%`;
}
