import { useEffect, useRef, useState } from "react";
import { createChart, IChartApi, UTCTimestamp } from "lightweight-charts";
import { api } from "../api";
import type { BacktestRequest, BacktestResult } from "../types";

type Props = {
  eventType: string;
  instrument: string;
  regime: string | null;
  surprise: string | null;
};

const ENTRY_MINUTES = [5, 15, 60] as const;
const EXIT_MINUTES  = [15, 60, 240] as const;
const DIRECTIONS = [
  { key: "with_initial",    label: "Follow initial" },
  { key: "against_initial", label: "Fade initial" },
  { key: "long",            label: "Always long" },
  { key: "short",           label: "Always short" },
] as const;

type Direction = typeof DIRECTIONS[number]["key"];

export default function Backtester({ eventType, instrument, regime, surprise }: Props) {
  const [direction, setDirection]   = useState<Direction>("with_initial");
  const [entryMin, setEntryMin]     = useState<5 | 15 | 60>(5);
  const [exitMin, setExitMin]       = useState<15 | 60 | 240>(60);
  const [result, setResult]         = useState<BacktestResult | null>(null);
  const [loading, setLoading]       = useState(false);
  const [err, setErr]               = useState<string | null>(null);

  const run = () => {
    setLoading(true); setErr(null); setResult(null);
    const req: BacktestRequest = {
      event_type: eventType,
      instrument,
      regime,
      surprise,
      direction,
      entry_minute: entryMin,
      exit_minute: exitMin,
    };
    api.backtest(req)
      .then(setResult)
      .catch(e => setErr(String(e)))
      .finally(() => setLoading(false));
  };

  return (
    <div className="flex h-full">
      {/* Form */}
      <div className="w-80 border-r border-border bg-panel p-4 overflow-y-auto">
        <h3 className="text-xs uppercase tracking-wider text-muted mb-3">Strategy</h3>

        <div className="text-xs text-muted mb-3 leading-snug">
          Cohort filter is inherited from the top bar:
          <br /><span className="text-text font-mono">{eventType} × {instrument}</span>
          {regime   && <span className="font-mono"> · regime={regime}</span>}
          {surprise && <span className="font-mono"> · surprise={surprise}</span>}
        </div>

        <Field label="Direction">
          <select
            className="w-full bg-ink border border-border rounded px-2 py-1 text-sm"
            value={direction}
            onChange={e => setDirection(e.target.value as Direction)}
          >
            {DIRECTIONS.map(d => <option key={d.key} value={d.key}>{d.label}</option>)}
          </select>
        </Field>

        <Field label="Entry at T +">
          <div className="flex gap-1">
            {ENTRY_MINUTES.map(m => (
              <Pill key={m} active={entryMin === m} onClick={() => setEntryMin(m)}>{m}m</Pill>
            ))}
          </div>
        </Field>

        <Field label="Exit at T +">
          <div className="flex gap-1">
            {EXIT_MINUTES.filter(m => m > entryMin).map(m => (
              <Pill key={m} active={exitMin === m} onClick={() => setExitMin(m)}>{m}m</Pill>
            ))}
          </div>
        </Field>

        <button
          onClick={run}
          disabled={loading}
          className="mt-4 w-full py-2 bg-accent text-ink rounded font-mono text-sm hover:opacity-90 disabled:opacity-50"
        >
          {loading ? "running…" : "Run backtest"}
        </button>
        {err && <div className="mt-3 text-xs text-bad">{err}</div>}
      </div>

      {/* Results */}
      <div className="flex-1 min-w-0 overflow-y-auto p-4">
        {!result ? (
          <div className="flex items-center justify-center h-full text-muted text-sm">
            Pick a strategy and hit "Run backtest"
          </div>
        ) : (
          <Results result={result} instrument={instrument} />
        )}
      </div>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="mb-3">
      <label className="block text-xs text-muted mb-1">{label}</label>
      {children}
    </div>
  );
}

function Pill({ active, onClick, children }: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      onClick={onClick}
      className={`px-2 py-1 text-xs rounded font-mono border transition ${
        active ? "bg-accent text-ink border-accent" : "bg-ink border-border text-muted hover:border-muted"
      }`}
    >
      {children}
    </button>
  );
}

function Results({ result, instrument }: { result: BacktestResult; instrument: string }) {
  const a = result.aggregate;
  const positive = (a.total_pips ?? 0) > 0;

  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);

  useEffect(() => {
    if (!containerRef.current) return;
    const chart = createChart(containerRef.current, {
      layout: { background: { color: "#14171c" }, textColor: "#b9c0c9" },
      grid: { vertLines: { color: "#1f242b" }, horzLines: { color: "#1f242b" } },
      timeScale: { timeVisible: false, borderColor: "#1f242b" },
      rightPriceScale: { borderColor: "#1f242b" },
      autoSize: true,
    });
    const series = chart.addLineSeries({
      color: positive ? "#1fbf75" : "#e34e4e",
      lineWidth: 2,
      priceLineVisible: false,
      lastValueVisible: true,
    });
    series.setData(result.equity_curve.map(p => ({
      time: Math.floor(new Date(p.release_time).getTime() / 1000) as UTCTimestamp,
      value: p.equity_pips,
    })));
    chart.timeScale().fitContent();
    chartRef.current = chart;
    return () => { chart.remove(); chartRef.current = null; };
  }, [result, positive]);

  return (
    <div className="flex flex-col gap-4 h-full">
      {/* Headline */}
      <div className="flex gap-4 flex-wrap">
        <Stat label="Trades" value={a.n} />
        <Stat label="Win rate" value={`${a.win_rate_pct}%`} tone={a.win_rate_pct >= 50 ? "ok" : "bad"} />
        <Stat label="Total pips" value={a.total_pips.toFixed(1)} tone={positive ? "ok" : "bad"} big />
        <Stat label="Avg pips/trade" value={a.avg_pips.toFixed(2)} tone={a.avg_pips >= 0 ? "ok" : "bad"} />
        <Stat label="Avg win" value={a.avg_win_pips.toFixed(1)} />
        <Stat label="Avg loss" value={a.avg_loss_pips.toFixed(1)} />
        <Stat label="Sharpe-ish" value={a.sharpe_ish.toFixed(2)} tone={a.sharpe_ish >= 0.3 ? "ok" : a.sharpe_ish < 0 ? "bad" : undefined} />
        <Stat label="Max drawdown" value={a.max_drawdown_pips.toFixed(1)} tone="bad" />
      </div>

      {/* Equity curve */}
      <div>
        <h3 className="text-xs uppercase tracking-wider text-muted mb-2">Equity curve (pips, by release)</h3>
        <div ref={containerRef} className="h-64 w-full border border-border rounded bg-panel" />
        <div className="text-[11px] text-muted mt-1">{instrument} · cumulative P&L across {a.n} historical events</div>
      </div>

      {/* By year */}
      <div>
        <h3 className="text-xs uppercase tracking-wider text-muted mb-2">By year</h3>
        <div className="flex gap-2 flex-wrap text-xs font-mono">
          {Object.entries(result.by_year)
            .sort(([a], [b]) => a.localeCompare(b))
            .map(([y, v]) => (
              <div
                key={y}
                className={`px-2 py-1 rounded border ${v.total_pips >= 0 ? "border-ok/50 text-ok" : "border-bad/50 text-bad"}`}
              >
                {y} · {v.n} trades · {v.total_pips > 0 ? "+" : ""}{v.total_pips} pips
              </div>
            ))}
        </div>
      </div>
    </div>
  );
}

function Stat({ label, value, tone, big }: { label: string; value: string | number; tone?: "ok" | "bad"; big?: boolean }) {
  const colorCls = tone === "ok" ? "text-ok" : tone === "bad" ? "text-bad" : "text-text";
  return (
    <div className="px-3 py-2 bg-panel border border-border rounded min-w-[110px]">
      <div className="text-[11px] text-muted uppercase tracking-wider">{label}</div>
      <div className={`font-mono ${big ? "text-2xl" : "text-sm"} ${colorCls}`}>{value}</div>
    </div>
  );
}
