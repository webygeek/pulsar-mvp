import { useEffect, useState } from "react";
import { api } from "../api";

export default function Sectors() {
  const [window, setWindow] = useState(63);
  const [rotation, setRotation] = useState<any>(null);
  const [breadth, setBreadth] = useState<any>(null);
  const [bt, setBt] = useState<any>(null);
  const [btCfg, setBtCfg] = useState({ lookback_days: 63, top_n: 3, rebalance_freq_days: 21, start_days_ago: 500 });
  const [btBusy, setBtBusy] = useState(false);

  useEffect(() => {
    Promise.all([
      api.equity.sectorsRotation(window),
      api.equity.sectorsBreadth(30),
    ]).then(([r, b]) => { setRotation(r); setBreadth(b); });
  }, [window]);

  const runBacktest = async () => {
    setBtBusy(true);
    try {
      const res = await fetch(`/api/rotation/backtest`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify(btCfg),
      }).then(r => r.json());
      setBt(res);
    } finally { setBtBusy(false); }
  };

  return (
    <div className="p-4 space-y-4">
      <section className="bg-panel border border-border rounded p-4">
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-sm font-semibold text-accent">Sector rotation — {window}d cumulative</h3>
          <div className="flex gap-1">
            {[21, 63, 126, 252].map(d => (
              <button key={d} onClick={() => setWindow(d)}
                      className={`px-2 py-0.5 text-xs rounded border ${
                        window === d ? "bg-accent/20 text-accent border-accent/40" : "text-muted border-border"
                      }`}>
                {d}d
              </button>
            ))}
          </div>
        </div>
        {rotation?.sectors?.length ? (
          <div className="space-y-1">
            {rotation.sectors.map((s: any) => {
              const ret = Number(s.cum_return_pct || 0);
              const color = ret > 0 ? "bg-ok/50" : "bg-bad/50";
              const width = Math.min(Math.abs(ret) * 2, 100);
              return (
                <div key={s.sector} className="flex items-center gap-2 text-xs">
                  <div className="w-44 truncate">{s.sector}</div>
                  <div className="flex-1 bg-border/30 rounded h-4 relative overflow-hidden">
                    <div className={`absolute top-0 bottom-0 ${color} rounded`}
                         style={{
                           left: ret < 0 ? `${50 - width / 2}%` : "50%",
                           width: `${width / 2}%`,
                         }} />
                    <div className="absolute top-0 bottom-0 left-1/2 w-px bg-muted" />
                  </div>
                  <div className={`w-16 text-right font-mono ${ret > 0 ? "text-ok" : ret < 0 ? "text-bad" : "text-muted"}`}>
                    {ret > 0 ? "+" : ""}{ret.toFixed(2)}%
                  </div>
                  <div className="w-16 text-right font-mono text-muted">
                    {Number(s.avg_breadth || 0).toFixed(0)}%
                  </div>
                </div>
              );
            })}
          </div>
        ) : <div className="text-muted text-xs">loading…</div>}
        <div className="text-[10px] text-muted mt-2">
          Right column = avg daily breadth (% of stocks above prior close)
        </div>
      </section>

      <section className="bg-panel border border-border rounded p-4">
        <h3 className="text-sm font-semibold text-accent mb-3">Sector-rotation strategy backtester</h3>
        <div className="grid grid-cols-4 gap-3 text-xs mb-3">
          <label>
            <span className="text-muted">Lookback days</span>
            <input type="number" className="bg-ink border border-border rounded px-2 py-1 ml-2 w-20"
                   value={btCfg.lookback_days}
                   onChange={e => setBtCfg({...btCfg, lookback_days: Number(e.target.value)})} />
          </label>
          <label>
            <span className="text-muted">Top N sectors</span>
            <input type="number" className="bg-ink border border-border rounded px-2 py-1 ml-2 w-20"
                   value={btCfg.top_n}
                   onChange={e => setBtCfg({...btCfg, top_n: Number(e.target.value)})} />
          </label>
          <label>
            <span className="text-muted">Rebalance days</span>
            <input type="number" className="bg-ink border border-border rounded px-2 py-1 ml-2 w-20"
                   value={btCfg.rebalance_freq_days}
                   onChange={e => setBtCfg({...btCfg, rebalance_freq_days: Number(e.target.value)})} />
          </label>
          <label>
            <span className="text-muted">Start days ago</span>
            <input type="number" className="bg-ink border border-border rounded px-2 py-1 ml-2 w-20"
                   value={btCfg.start_days_ago}
                   onChange={e => setBtCfg({...btCfg, start_days_ago: Number(e.target.value)})} />
          </label>
        </div>
        <button onClick={runBacktest} disabled={btBusy}
                className="px-3 py-1 bg-accent/20 text-accent border border-accent/40 rounded text-sm">
          {btBusy ? "Running…" : "Run backtest"}
        </button>
        {bt?.summary && (
          <>
            <div className="mt-3 grid grid-cols-4 gap-2 text-xs font-mono">
              <div className="border border-border rounded p-2">
                <div className="text-[10px] uppercase text-muted">Total return</div>
                <div className={bt.summary.total_return_pct > 0 ? "text-ok" : "text-bad"}>
                  {bt.summary.total_return_pct > 0 ? "+" : ""}{bt.summary.total_return_pct}%
                </div>
              </div>
              <div className="border border-border rounded p-2">
                <div className="text-[10px] uppercase text-muted">Benchmark (Nifty)</div>
                <div>{bt.summary.benchmark_return_pct > 0 ? "+" : ""}{bt.summary.benchmark_return_pct}%</div>
              </div>
              <div className="border border-border rounded p-2">
                <div className="text-[10px] uppercase text-muted">Outperformance</div>
                <div className={bt.summary.outperformance_pct > 0 ? "text-ok" : "text-bad"}>
                  {bt.summary.outperformance_pct > 0 ? "+" : ""}{bt.summary.outperformance_pct}%
                </div>
              </div>
              <div className="border border-border rounded p-2">
                <div className="text-[10px] uppercase text-muted">Sharpe</div>
                <div>{bt.summary.sharpe ?? "—"}</div>
              </div>
              <div className="border border-border rounded p-2">
                <div className="text-[10px] uppercase text-muted">Ann return</div>
                <div>{bt.summary.ann_return_pct}%</div>
              </div>
              <div className="border border-border rounded p-2">
                <div className="text-[10px] uppercase text-muted">Ann vol</div>
                <div>{bt.summary.ann_volatility_pct}%</div>
              </div>
              <div className="border border-border rounded p-2">
                <div className="text-[10px] uppercase text-muted">Max DD</div>
                <div className="text-bad">{bt.summary.max_drawdown_pct}%</div>
              </div>
              <div className="border border-border rounded p-2">
                <div className="text-[10px] uppercase text-muted">Rebalances</div>
                <div>{bt.summary.n_rebalances}</div>
              </div>
            </div>
            <div className="mt-3 max-h-48 overflow-auto">
              <h4 className="text-xs text-muted mb-1">Recent rebalances</h4>
              <table className="w-full text-xs">
                <thead className="text-muted">
                  <tr className="border-b border-border"><th className="text-left p-1">Date</th><th className="text-left p-1">Sectors picked</th></tr>
                </thead>
                <tbody>
                  {bt.rebalances?.slice(-10).reverse().map((r: any, i: number) => (
                    <tr key={i} className="border-b border-border/40">
                      <td className="p-1 font-mono">{r.date}</td>
                      <td className="p-1">{r.sectors.join(", ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}
      </section>

      <section className="bg-panel border border-border rounded p-4">
        <h3 className="text-sm font-semibold text-accent mb-3">Breadth heatmap — last 30d</h3>
        {breadth?.rows?.length ? (
          <div className="overflow-auto">
            <HeatMap rows={breadth.rows} />
          </div>
        ) : <div className="text-muted text-xs">loading…</div>}
      </section>
    </div>
  );
}

function HeatMap({ rows }: { rows: any[] }) {
  // Group by date descending, one column per date, one row per sector
  const byDate: Record<string, Record<string, any>> = {};
  const sectors = new Set<string>();
  for (const r of rows) {
    byDate[r.trade_date] ??= {};
    byDate[r.trade_date][r.sector] = r;
    sectors.add(r.sector);
  }
  const dates = Object.keys(byDate).sort().reverse().slice(0, 20).reverse();
  const sectorList = Array.from(sectors).sort();

  const cell = (v: number | null) => {
    if (v == null) return "transparent";
    const clamp = Math.max(-5, Math.min(5, v));
    if (clamp > 0) return `rgba(31,191,117,${Math.min(clamp / 3, 1) * 0.6})`;
    return `rgba(227,78,78,${Math.min(Math.abs(clamp) / 3, 1) * 0.6})`;
  };

  return (
    <table className="text-[10px] font-mono">
      <thead>
        <tr>
          <th></th>
          {dates.map(d => <th key={d} className="px-1 text-muted text-[9px]">{d.slice(5)}</th>)}
        </tr>
      </thead>
      <tbody>
        {sectorList.map(s => (
          <tr key={s}>
            <td className="pr-2 text-muted truncate max-w-[180px]">{s}</td>
            {dates.map(d => {
              const v = byDate[d]?.[s]?.avg_return_pct;
              return (
                <td key={d} className="w-8 h-5 text-center"
                    style={{ backgroundColor: cell(v != null ? Number(v) : null) }}>
                  {v != null ? Number(v).toFixed(1) : ""}
                </td>
              );
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
