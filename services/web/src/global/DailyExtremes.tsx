import { useEffect, useMemo, useState } from "react";
import { extremesApi } from "../api";

type Status = "OFF" | "ARMED" | "FIRED";

type StateRow = {
  pair: string;
  asof: string;
  trading_day: string;
  status: Status;
  side: "high" | "low" | null;
  zone_prob: number;
  zone_factors: Record<string, number>;
  bias_dir: number | null;
  bias_strength: number | null;
  bias_drivers: Array<{ event_type: string; surprise_z: number; expected_dir: number; via: string; weight: number }> | null;
  armed_patterns: Array<{ pattern: string; weight: number; side: string; tf: string }> | null;
  confidence: number;
  current_high: number;
  current_high_at: string;
  current_low: number;
  current_low_at: string;
  adr_pips: number;
  range_used_pct: number;
};

type SignalRow = {
  signal_id: string;
  pair: string;
  trading_day: string;
  fired_at: string;
  side: string;
  level_price: number;
  confidence: number;
  zone_prob: number;
  pattern_weight: number;
  patterns_fired: any[];
  resolved: boolean;
  actual_extreme: number | null;
  pips_distance: number | null;
};

type HitRateRow = {
  pair: string; side: string; n_signals: number; n_hit: number;
  avg_pips_distance: number; avg_confidence: number;
};

type BacktestRun = {
  run_id: string; pair: string; start_date: string; end_date: string; status: string;
  n_signals: number | null; n_hit_within_20p: number | null; hit_rate: number | null;
  avg_pips_distance: number | null; median_pips_dist: number | null;
  started_at: string; finished_at: string | null; error_msg: string | null;
};

const PAIRS = ["EURUSD", "GBPUSD", "USDJPY"];

const STATUS_COLOR: Record<Status, string> = {
  OFF:   "bg-zinc-700 text-zinc-300 border-zinc-600",
  ARMED: "bg-amber-700/40 text-amber-200 border-amber-500",
  FIRED: "bg-emerald-700/40 text-emerald-200 border-emerald-400",
};

const FACTOR_LABELS: Record<string, string> = {
  time_cluster:         "Time-of-day cluster",
  adr_completion:       "ADR completion",
  event_proximity:      "Event proximity",
  liquidity_pool:       "Liquidity pool",
  session_phase:        "Session phase",
  higher_tf_exhaustion: "Higher-TF exhaustion",
  pivot_proximity:      "Pivot proximity",
  vwap_deviation:       "VWAP deviation",
  correlated_pair:      "DXY alignment",
  fundamentals_bias:    "Fundamentals bias",
};

export default function DailyExtremes() {
  const [states, setStates]     = useState<Record<string, StateRow>>({});
  const [hitrate, setHitrate]   = useState<HitRateRow[]>([]);
  const [selected, setSelected] = useState<string>("EURUSD");
  const [signals, setSignals]   = useState<SignalRow[]>([]);

  // refresh state every 15s
  useEffect(() => {
    let stop = false;
    async function pull() {
      try {
        const all = await extremesApi.all();
        if (stop) return;
        const map: Record<string, StateRow> = {};
        for (const r of all) map[r.pair] = r;
        setStates(map);
      } catch {}
    }
    pull();
    const id = setInterval(pull, 15000);
    return () => { stop = true; clearInterval(id); };
  }, []);

  useEffect(() => {
    extremesApi.hitRate(30, 20).then(setHitrate).catch(() => setHitrate([]));
  }, []);

  useEffect(() => {
    extremesApi.signals(selected).then(setSignals).catch(() => setSignals([]));
  }, [selected, states[selected]?.confidence]);

  const cur = states[selected];

  return (
    <div className="flex flex-col h-full overflow-y-auto p-4 gap-4 bg-ink text-text">
      <Header />

      <div className="grid grid-cols-3 gap-3">
        {PAIRS.map(p => (
          <PairCard key={p}
                    pair={p}
                    state={states[p]}
                    selected={selected === p}
                    onClick={() => setSelected(p)} />
        ))}
      </div>

      {cur ? <DetailPanel state={cur} /> : <Empty msg="Engine has not ticked yet — wait ~1 min." />}

      <div className="grid grid-cols-2 gap-3">
        <SignalsPanel pair={selected} signals={signals} />
        <HitRatePanel rows={hitrate} />
      </div>

      <BacktestPanel />
    </div>
  );
}

function Header() {
  return (
    <div className="border-b border-border pb-2">
      <div className="text-lg font-semibold text-accent">Daily Extremes</div>
      <div className="text-xs text-muted">
        Two-stage gate: zone prior (10 factors incl. fundamentals bias) → price-action confirmation.
        Patterns are suppressed unless zone is hot. Updates every 15s.
      </div>
    </div>
  );
}

function PairCard({
  pair, state, selected, onClick,
}: { pair: string; state: StateRow | undefined; selected: boolean; onClick: () => void }) {
  const status: Status = state?.status ?? "OFF";
  const conf = state?.confidence ? Math.round(state.confidence * 100) : 0;
  const zp = state?.zone_prob ? Math.round(state.zone_prob * 100) : 0;
  return (
    <button onClick={onClick}
            className={`text-left rounded border p-3 ${STATUS_COLOR[status]} ${selected ? "ring-2 ring-accent" : ""}`}>
      <div className="flex items-baseline justify-between">
        <div className="text-base font-semibold">{pair}</div>
        <div className="text-xs uppercase tracking-wide">{status}</div>
      </div>
      {state && (
        <div className="mt-2 text-xs space-y-1">
          <div>side: <span className="font-mono">{state.side ?? "—"}</span></div>
          <div>zone: <span className="font-mono">{zp}%</span> · conf: <span className="font-mono">{conf}%</span></div>
          <div>ADR used: <span className="font-mono">{Math.round((state.range_used_pct ?? 0) * 100)}%</span></div>
          {state.bias_dir !== null && state.bias_dir !== 0 && (
            <div>bias: <span className="font-mono">{state.bias_dir > 0 ? "↑ bull" : "↓ bear"} ({Math.round((state.bias_strength ?? 0) * 100)}%)</span></div>
          )}
        </div>
      )}
    </button>
  );
}

function DetailPanel({ state }: { state: StateRow }) {
  const factors = useMemo(() => {
    const xs = Object.entries(state.zone_factors ?? {}).sort((a, b) => b[1] - a[1]);
    return xs;
  }, [state]);
  const max = factors.reduce((m, [, v]) => Math.max(m, v), 0.001);

  return (
    <div className="bg-panel border border-border rounded p-3">
      <div className="flex items-baseline justify-between mb-2">
        <div className="font-semibold">{state.pair} — factor breakdown</div>
        <div className="text-xs text-muted">asof {new Date(state.asof).toLocaleString()}</div>
      </div>
      <div className="grid grid-cols-2 gap-x-6 gap-y-1">
        {factors.map(([k, v]) => (
          <div key={k} className="text-xs flex items-center gap-2">
            <div className="w-40 truncate">{FACTOR_LABELS[k] ?? k}</div>
            <div className="flex-1 h-1.5 bg-border rounded overflow-hidden">
              <div className="h-full bg-accent" style={{ width: `${(v / max) * 100}%` }} />
            </div>
            <div className="w-12 text-right font-mono">{(v * 100).toFixed(1)}%</div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-3 gap-3 mt-3 text-xs">
        <Stat label="Current high" value={state.current_high?.toFixed(5)}
              sub={state.current_high_at ? new Date(state.current_high_at).toLocaleTimeString() : ""} />
        <Stat label="Current low"  value={state.current_low?.toFixed(5)}
              sub={state.current_low_at ? new Date(state.current_low_at).toLocaleTimeString() : ""} />
        <Stat label="ADR(14)"      value={`${Math.round(state.adr_pips ?? 0)} pips`}
              sub={`used ${Math.round((state.range_used_pct ?? 0) * 100)}%`} />
      </div>

      {(state.bias_drivers?.length ?? 0) > 0 && (
        <div className="mt-3 text-xs">
          <div className="text-muted mb-1">Fundamentals bias drivers</div>
          <table className="w-full">
            <thead className="text-muted">
              <tr><th className="text-left">event</th><th className="text-right">surprise z</th>
                  <th className="text-right">dir</th><th className="text-right">via</th><th className="text-right">weight</th></tr>
            </thead>
            <tbody>
              {state.bias_drivers!.map((d, i) => (
                <tr key={i} className="font-mono">
                  <td>{d.event_type}</td>
                  <td className="text-right">{d.surprise_z?.toFixed?.(2) ?? "—"}</td>
                  <td className={`text-right ${d.expected_dir > 0 ? "text-emerald-400" : "text-rose-400"}`}>{d.expected_dir > 0 ? "↑" : "↓"}</td>
                  <td className="text-right text-muted">{d.via}</td>
                  <td className="text-right">{d.weight.toFixed(3)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {(state.armed_patterns?.length ?? 0) > 0 && (
        <div className="mt-3 text-xs">
          <div className="text-muted mb-1">Armed patterns</div>
          <div className="flex flex-wrap gap-1.5">
            {state.armed_patterns!.map((p, i) => (
              <span key={i} className="px-2 py-0.5 rounded border border-amber-500/40 bg-amber-700/20 text-amber-200">
                {p.pattern} <span className="text-muted">({p.tf}, w={p.weight.toFixed(2)})</span>
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function Stat({ label, value, sub }: { label: string; value: string | number; sub?: string }) {
  return (
    <div className="bg-ink/40 border border-border rounded px-2 py-1">
      <div className="text-muted">{label}</div>
      <div className="font-mono text-sm">{value}</div>
      {sub && <div className="text-muted text-[10px]">{sub}</div>}
    </div>
  );
}

function SignalsPanel({ pair, signals }: { pair: string; signals: SignalRow[] }) {
  return (
    <div className="bg-panel border border-border rounded p-3">
      <div className="font-semibold mb-2">{pair} — today's fired signals ({signals.length})</div>
      {signals.length === 0 ? (
        <div className="text-xs text-muted">No signals fired yet today.</div>
      ) : (
        <table className="w-full text-xs">
          <thead className="text-muted">
            <tr><th className="text-left">time</th><th className="text-left">side</th>
                <th className="text-right">level</th><th className="text-right">conf</th>
                <th className="text-right">actual</th><th className="text-right">Δ pips</th></tr>
          </thead>
          <tbody>
            {signals.map(s => (
              <tr key={s.signal_id} className="font-mono">
                <td>{new Date(s.fired_at).toLocaleTimeString()}</td>
                <td className={s.side === "high" ? "text-rose-400" : "text-emerald-400"}>{s.side}</td>
                <td className="text-right">{Number(s.level_price).toFixed(5)}</td>
                <td className="text-right">{Math.round(s.confidence * 100)}%</td>
                <td className="text-right">{s.actual_extreme != null ? Number(s.actual_extreme).toFixed(5) : "—"}</td>
                <td className={`text-right ${s.pips_distance != null && s.pips_distance <= 20 ? "text-emerald-400" : ""}`}>
                  {s.pips_distance != null ? Number(s.pips_distance).toFixed(1) : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

function HitRatePanel({ rows }: { rows: HitRateRow[] }) {
  return (
    <div className="bg-panel border border-border rounded p-3">
      <div className="font-semibold mb-2">Hit rate (30d, ≤20 pips from actual)</div>
      {rows.length === 0 ? (
        <div className="text-xs text-muted">No resolved signals yet.</div>
      ) : (
        <table className="w-full text-xs">
          <thead className="text-muted">
            <tr><th className="text-left">pair</th><th className="text-left">side</th>
                <th className="text-right">n</th><th className="text-right">hit</th>
                <th className="text-right">hit%</th><th className="text-right">avg Δ pips</th>
                <th className="text-right">avg conf</th></tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i} className="font-mono">
                <td>{r.pair}</td>
                <td>{r.side}</td>
                <td className="text-right">{r.n_signals}</td>
                <td className="text-right">{r.n_hit}</td>
                <td className="text-right">{r.n_signals ? Math.round(r.n_hit / r.n_signals * 100) : 0}%</td>
                <td className="text-right">{Number(r.avg_pips_distance).toFixed(1)}</td>
                <td className="text-right">{Number(r.avg_confidence).toFixed(3)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}

function BacktestPanel() {
  const [pair, setPair]   = useState("EURUSD");
  const [start, setStart] = useState(isoDaysAgo(30));
  const [end, setEnd]     = useState(isoDaysAgo(0));
  const [arm, setArm]     = useState(0.55);
  const [fire, setFire]   = useState(0.45);
  const [runs, setRuns]   = useState<BacktestRun[]>([]);
  const [busy, setBusy]   = useState(false);

  const refresh = async () => {
    try { setRuns(await extremesApi.listBacktests(undefined, 20)); } catch {}
  };
  useEffect(() => { refresh(); const id = setInterval(refresh, 5000); return () => clearInterval(id); }, []);

  const submit = async () => {
    setBusy(true);
    try {
      await extremesApi.enqueueBacktest({ pair, start_date: start, end_date: end,
                                           arm_threshold: arm, fire_threshold: fire });
      await refresh();
    } finally { setBusy(false); }
  };

  return (
    <div className="bg-panel border border-border rounded p-3">
      <div className="flex items-baseline justify-between mb-2">
        <div className="font-semibold">Backtest replay</div>
        <div className="text-xs text-muted">enqueues a worker job — picks up within 30s</div>
      </div>
      <div className="grid grid-cols-6 gap-2 text-xs">
        <Field label="pair">
          <select value={pair} onChange={e => setPair(e.target.value)} className="w-full bg-ink border border-border rounded px-2 py-1">
            {PAIRS.map(p => <option key={p} value={p}>{p}</option>)}
          </select>
        </Field>
        <Field label="start"><input type="date" value={start} onChange={e => setStart(e.target.value)} className="w-full bg-ink border border-border rounded px-2 py-1" /></Field>
        <Field label="end"><input type="date" value={end} onChange={e => setEnd(e.target.value)} className="w-full bg-ink border border-border rounded px-2 py-1" /></Field>
        <Field label="arm thr"><input type="number" step="0.01" min={0} max={1} value={arm} onChange={e => setArm(parseFloat(e.target.value))} className="w-full bg-ink border border-border rounded px-2 py-1 font-mono" /></Field>
        <Field label="fire thr"><input type="number" step="0.01" min={0} max={1} value={fire} onChange={e => setFire(parseFloat(e.target.value))} className="w-full bg-ink border border-border rounded px-2 py-1 font-mono" /></Field>
        <div className="flex items-end">
          <button onClick={submit} disabled={busy} className="w-full bg-accent text-ink rounded px-3 py-1 disabled:opacity-40">
            {busy ? "Queueing..." : "Run"}
          </button>
        </div>
      </div>

      <div className="mt-3">
        {runs.length === 0 ? (
          <div className="text-xs text-muted">No backtest runs yet.</div>
        ) : (
          <table className="w-full text-xs">
            <thead className="text-muted">
              <tr>
                <th className="text-left">started</th>
                <th className="text-left">pair</th>
                <th className="text-left">range</th>
                <th className="text-left">status</th>
                <th className="text-right">n</th>
                <th className="text-right">hit</th>
                <th className="text-right">hit%</th>
                <th className="text-right">avg Δ</th>
                <th className="text-right">median Δ</th>
              </tr>
            </thead>
            <tbody>
              {runs.map(r => (
                <tr key={r.run_id} className="font-mono">
                  <td>{new Date(r.started_at).toLocaleString()}</td>
                  <td>{r.pair}</td>
                  <td>{r.start_date}→{r.end_date}</td>
                  <td className={
                    r.status === "done" ? "text-emerald-400" :
                    r.status === "error" ? "text-rose-400" :
                    "text-amber-400"
                  }>{r.status}</td>
                  <td className="text-right">{r.n_signals ?? "—"}</td>
                  <td className="text-right">{r.n_hit_within_20p ?? "—"}</td>
                  <td className="text-right">{r.hit_rate != null ? `${Math.round(r.hit_rate * 100)}%` : "—"}</td>
                  <td className="text-right">{r.avg_pips_distance?.toFixed?.(1) ?? "—"}</td>
                  <td className="text-right">{r.median_pips_dist?.toFixed?.(1) ?? "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="text-muted mb-0.5">{label}</div>
      {children}
    </div>
  );
}

function Empty({ msg }: { msg: string }) {
  return <div className="bg-panel border border-border rounded p-4 text-xs text-muted">{msg}</div>;
}

function isoDaysAgo(n: number): string {
  const d = new Date();
  d.setUTCDate(d.getUTCDate() - n);
  return d.toISOString().slice(0, 10);
}
