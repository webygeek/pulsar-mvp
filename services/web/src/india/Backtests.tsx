import { useState } from "react";
import { api } from "../api";

const RULES = [
  { id: "rsi_below",      label: "Buy when RSI < X", defaultParam: 30, defaultSlow: 50 },
  { id: "rsi_above",      label: "Short when RSI > X", defaultParam: 75, defaultSlow: 50 },
  { id: "dma_cross_up",   label: "Golden cross (fast×slow)", defaultParam: 20, defaultSlow: 50 },
  { id: "dma_cross_down", label: "Death cross (fast×slow)", defaultParam: 20, defaultSlow: 50 },
  { id: "52w_high_break", label: "52w high breakout",  defaultParam: 0, defaultSlow: 50 },
  { id: "52w_low_break",  label: "52w low breakdown",  defaultParam: 0, defaultSlow: 50 },
];

export default function Backtests() {
  const [form, setForm] = useState<any>({
    symbol: "RELIANCE",
    entry_rule: "rsi_below",
    entry_param: 30,
    slow_param: 50,
    exit_days: 10,
    stop_loss_pct: 5,
    take_profit_pct: 10,
  });
  const [out, setOut] = useState<any>(null);
  const [busy, setBusy] = useState(false);

  const run = async () => {
    setBusy(true);
    try { setOut(await api.equity.stockBacktest(form)); }
    finally { setBusy(false); }
  };

  return (
    <div className="p-4 space-y-3">
      <section className="bg-panel border border-border rounded p-4">
        <h3 className="text-sm font-semibold text-accent mb-3">Single-stock rule backtest</h3>
        <div className="grid grid-cols-4 gap-3 text-sm">
          <F label="Symbol">
            <input className="bg-ink border border-border rounded px-2 py-1"
                   value={form.symbol} onChange={e => setForm({...form, symbol: e.target.value.toUpperCase()})} />
          </F>
          <F label="Rule">
            <select className="bg-ink border border-border rounded px-2 py-1"
                    value={form.entry_rule}
                    onChange={e => {
                      const r = RULES.find(r => r.id === e.target.value)!;
                      setForm({...form, entry_rule: e.target.value, entry_param: r.defaultParam});
                    }}>
              {RULES.map(r => <option key={r.id} value={r.id}>{r.label}</option>)}
            </select>
          </F>
          <F label="Param (X)">
            <input className="bg-ink border border-border rounded px-2 py-1 w-24" type="number"
                   value={form.entry_param}
                   onChange={e => setForm({...form, entry_param: Number(e.target.value)})} />
          </F>
          <F label="Slow MA (for cross)">
            <input className="bg-ink border border-border rounded px-2 py-1 w-24" type="number"
                   value={form.slow_param}
                   onChange={e => setForm({...form, slow_param: Number(e.target.value)})} />
          </F>
          <F label="Exit after days">
            <input className="bg-ink border border-border rounded px-2 py-1 w-24" type="number"
                   value={form.exit_days}
                   onChange={e => setForm({...form, exit_days: Number(e.target.value)})} />
          </F>
          <F label="Stop loss %">
            <input className="bg-ink border border-border rounded px-2 py-1 w-24" type="number" step={0.5}
                   value={form.stop_loss_pct}
                   onChange={e => setForm({...form, stop_loss_pct: Number(e.target.value)})} />
          </F>
          <F label="Target %">
            <input className="bg-ink border border-border rounded px-2 py-1 w-24" type="number" step={0.5}
                   value={form.take_profit_pct ?? 0}
                   onChange={e => setForm({...form, take_profit_pct: Number(e.target.value) || null})} />
          </F>
        </div>
        <button onClick={run} disabled={busy}
                className="mt-3 px-3 py-1 bg-accent/20 text-accent border border-accent/40 rounded text-sm">
          {busy ? "Running…" : "Run backtest"}
        </button>
      </section>

      {out?.summary && (
        <section className="bg-panel border border-border rounded p-4">
          <div className="grid grid-cols-4 gap-2 text-sm font-mono mb-3">
            <Tile label="Trades" value={out.summary.n_trades} />
            <Tile label="Win rate"  value={`${out.summary.win_rate_pct ?? "—"}%`} tone={(out.summary.win_rate_pct ?? 0) > 50 ? "ok" : "bad"} />
            <Tile label="Total P&L" value={`${out.summary.total_pnl_pct}%`} tone={(out.summary.total_pnl_pct ?? 0) > 0 ? "ok" : "bad"} />
            <Tile label="Avg P&L"   value={`${out.summary.avg_pnl_pct ?? "—"}%`} />
          </div>
          {out.trades?.length > 0 && (
            <div className="overflow-auto max-h-[50vh]">
              <table className="w-full text-xs">
                <thead className="text-muted"><tr className="border-b border-border">
                  <th className="text-left p-1">Entry date</th>
                  <th className="text-left p-1">Entry</th>
                  <th className="text-left p-1">Exit</th>
                  <th className="text-left p-1">Days</th>
                  <th className="text-left p-1">P&L%</th>
                  <th className="text-left p-1">Reason</th>
                </tr></thead>
                <tbody>
                  {out.trades.map((t: any, i: number) => (
                    <tr key={i} className="border-b border-border/40">
                      <td className="p-1 font-mono">{t.entry_date}</td>
                      <td className="p-1 font-mono">{t.entry}</td>
                      <td className="p-1 font-mono">{t.exit}</td>
                      <td className="p-1 font-mono">{t.days_held}</td>
                      <td className={`p-1 font-mono ${t.pnl_pct > 0 ? "text-ok" : "text-bad"}`}>
                        {t.pnl_pct > 0 ? "+" : ""}{t.pnl_pct}%
                      </td>
                      <td className="p-1 text-muted">{t.exit_reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}

function F({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1">
      <span className="text-muted text-xs">{label}</span>
      {children}
    </label>
  );
}

function Tile({ label, value, tone }:
  { label: string; value: any; tone?: "ok" | "bad" | "warn" }) {
  const cls = tone === "ok" ? "text-ok" : tone === "bad" ? "text-bad" : tone === "warn" ? "text-warn" : "text-text";
  return (
    <div className="border border-border rounded p-2">
      <div className="text-[10px] uppercase text-muted tracking-wider">{label}</div>
      <div className={`font-mono ${cls}`}>{value}</div>
    </div>
  );
}
