import { useEffect, useState } from "react";
import { api } from "../api";
import StockChart from "./StockChart";

export default function Stocks() {
  const [q, setQ] = useState("");
  const [results, setResults] = useState<any[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<any>(null);
  const [dipOrTop, setDipOrTop] = useState<any>(null);
  const [actions, setActions] = useState<any>(null);
  const [watchlist, setWatchlist] = useState<any>(null);
  const [tag, setTag] = useState<"EXIT" | "TRIM" | "HOLD">("EXIT");
  const [stopOpt, setStopOpt] = useState<any>(null);
  const [bestExit, setBestExit] = useState<any>(null);

  useEffect(() => {
    api.equity.search(q).then(r => setResults(r.results || []));
  }, [q]);

  useEffect(() => {
    api.equity.exitWatchlist(tag).then(setWatchlist);
  }, [tag]);

  useEffect(() => {
    if (!selected) { setDetail(null); return; }
    Promise.all([
      api.equity.signals(selected),
      api.equity.dipOrTop(selected).catch(() => null),
      api.equity.actions(selected).catch(() => null),
      api.portfolioExt.trailingStopOptimizer(selected).catch(() => null),
      api.portfolioExt.bestExitDay(selected, "RBI_MPC", 10).catch(() => null),
    ]).then(([s, d, a, o, be]) => {
      setDetail(s); setDipOrTop(d); setActions(a); setStopOpt(o); setBestExit(be);
    });
  }, [selected]);

  return (
    <div className="flex gap-4 p-4 h-full">
      <aside className="w-64 shrink-0 space-y-3">
        <section className="bg-panel border border-border rounded p-3">
          <input
            value={q}
            onChange={e => setQ(e.target.value)}
            placeholder="Search stock"
            className="w-full bg-ink border border-border rounded px-2 py-1 text-sm"
          />
          <div className="mt-2 max-h-[40vh] overflow-auto">
            {results.map(r => (
              <button key={r.symbol} onClick={() => setSelected(r.symbol)}
                      className={`w-full text-left px-2 py-1 text-xs rounded ${
                        selected === r.symbol ? "bg-accent/20 text-accent" : "hover:bg-border/30"
                      }`}>
                <span className="font-mono">{r.symbol}</span>
                <span className="text-muted ml-2 text-[10px]">{r.sector}</span>
              </button>
            ))}
          </div>
        </section>

        <section className="bg-panel border border-border rounded p-3">
          <h3 className="text-xs uppercase text-muted tracking-wider mb-2">Exit watchlist</h3>
          <div className="flex gap-1 mb-2">
            {(["EXIT", "TRIM", "HOLD"] as const).map(t => (
              <button key={t} onClick={() => setTag(t)}
                      className={`px-2 py-0.5 text-[11px] rounded border ${
                        tag === t ? "bg-accent/20 text-accent border-accent/40" : "text-muted border-border"
                      }`}>
                {t}
              </button>
            ))}
          </div>
          {watchlist?.stocks?.length ? (
            <div className="space-y-1 max-h-[35vh] overflow-auto">
              {watchlist.stocks.slice(0, 20).map((s: any) => (
                <button key={s.symbol} onClick={() => setSelected(s.symbol)}
                        className="w-full text-left px-2 py-1 hover:bg-border/30 rounded">
                  <div className="flex justify-between text-xs">
                    <span className="font-mono">{s.symbol}</span>
                    <span className={`font-mono ${
                      tag === "EXIT" ? "text-bad" : tag === "TRIM" ? "text-warn" : "text-ok"
                    }`}>{Number(s.exit_score).toFixed(0)}</span>
                  </div>
                  <div className="text-[10px] text-muted">
                    RSI {s.rsi_14 ? Number(s.rsi_14).toFixed(0) : "—"} ·
                    {s.pct_from_52w_high ? ` ${Number(s.pct_from_52w_high).toFixed(1)}% from 52wH` : ""}
                  </div>
                </button>
              ))}
            </div>
          ) : <div className="text-muted text-xs">None flagged.</div>}
        </section>
      </aside>

      <main className="flex-1 min-w-0">
        {!detail ? (
          <div className="text-muted p-6">Pick a stock on the left.</div>
        ) : (
          <div className="space-y-3">
            <section className="bg-panel border border-border rounded p-4 h-[440px] flex flex-col">
              <StockChart symbol={detail.symbol} />
            </section>
            <section className="bg-panel border border-border rounded p-4">
              <div className="flex items-baseline justify-between">
                <div>
                  <div className="text-lg font-semibold">{detail.master?.name}</div>
                  <div className="text-xs text-muted">{detail.master?.sector} · {detail.symbol}</div>
                </div>
                <div className="text-right">
                  <div className="text-2xl font-mono">₹{detail.signal?.close?.toFixed(2) ?? "—"}</div>
                  {detail.signal?.exit_tag && (
                    <div className="mt-1">
                      <Pill tone={detail.signal.exit_tag === "EXIT" ? "bad" :
                                  detail.signal.exit_tag === "TRIM" ? "warn" : "ok"}>
                        {detail.signal.exit_tag} · score {Number(detail.signal.exit_score).toFixed(0)}
                      </Pill>
                    </div>
                  )}
                </div>
              </div>
            </section>

            <section className="grid grid-cols-4 gap-2">
              <Card label="RSI 14" value={detail.signal?.rsi_14 ? Number(detail.signal.rsi_14).toFixed(1) : "—"}
                    tone={detail.signal?.rsi_14 > 70 ? "bad" : detail.signal?.rsi_14 < 30 ? "ok" : "muted"} />
              <Card label="From 52w high" value={detail.signal?.pct_from_52w_high != null ? `${Number(detail.signal.pct_from_52w_high).toFixed(1)}%` : "—"} />
              <Card label="From 52w low" value={detail.signal?.pct_from_52w_low != null ? `+${Number(detail.signal.pct_from_52w_low).toFixed(1)}%` : "—"} />
              <Card label="12m momentum" value={detail.signal?.momentum_12m != null ? `${Number(detail.signal.momentum_12m).toFixed(1)}%` : "—"}
                    tone={(detail.signal?.momentum_12m || 0) > 0 ? "ok" : "bad"} />
              <Card label="ATR 14" value={detail.signal?.atr_14 ? Number(detail.signal.atr_14).toFixed(2) : "—"} />
              <Card label="Suggested stop" value={detail.signal?.suggested_stop ? `₹${Number(detail.signal.suggested_stop).toFixed(2)}` : "—"}
                    tone="warn" />
              <Card label="Vol percentile" value={detail.signal?.vol_percentile != null ? `${Number(detail.signal.vol_percentile).toFixed(0)}%` : "—"} />
              <Card label="ADTV 90d" value={detail.signal?.adtv_90d ? `₹${(detail.signal.adtv_90d / 1e7).toFixed(1)}Cr` : "—"} />
              <Card label="Drawdown" value={detail.signal?.drawdown_from_peak_pct != null ? `${Number(detail.signal.drawdown_from_peak_pct).toFixed(1)}%` : "—"}
                    tone={(detail.signal?.drawdown_from_peak_pct || 0) < -15 ? "bad" : "muted"} />
              <Card label="RS score" value={detail.signal?.rs_score != null ? Number(detail.signal.rs_score).toFixed(1) : "—"}
                    tone={(detail.signal?.rs_score || 0) > 0 ? "ok" : "bad"} />
            </section>

            {dipOrTop && dipOrTop.samples > 0 && (
              <section className="bg-panel border border-border rounded p-4">
                <h3 className="text-sm font-semibold text-accent mb-1">Dip or Top?</h3>
                <div className="text-xs text-muted">
                  In the last {dipOrTop.samples} analogous 5%-drops from 20d high,
                  price recovered {dipOrTop.recovery_rate_pct}% of the time within 30 days.
                </div>
                <div className={`mt-1 font-mono ${
                  dipOrTop.verdict === "dip" ? "text-ok" :
                  dipOrTop.verdict === "top" ? "text-bad" : "text-warn"
                }`}>
                  Verdict: {dipOrTop.verdict.toUpperCase()}
                </div>
              </section>
            )}

            {detail.results_playbook && (
              <section className="bg-panel border border-border rounded p-4">
                <h3 className="text-sm font-semibold text-accent mb-2">Results playbook</h3>
                <div className="grid grid-cols-4 gap-2 text-xs">
                  <Card label="Beat rate" value={`${detail.results_playbook.beat_rate_pct?.toFixed(0)}%`} />
                  <Card label="Avg post-move" value={`${detail.results_playbook.avg_post_move_pct?.toFixed(2)}%`} />
                  <Card label="Median" value={`${detail.results_playbook.median_post_move_pct?.toFixed(2)}%`} />
                  <Card label="Gap fill" value={detail.results_playbook.gap_fill_rate_pct ? `${detail.results_playbook.gap_fill_rate_pct.toFixed(0)}%` : "—"} />
                </div>
                {detail.next_result && (
                  <div className="text-xs text-muted mt-2">
                    Next: <span className="text-text font-mono">{detail.next_result.quarter}</span> on{" "}
                    <span className="text-text font-mono">{detail.next_result.announce_date}</span>
                  </div>
                )}
              </section>
            )}

            {bestExit?.samples > 0 && (
              <section className="bg-panel border border-border rounded p-4">
                <h3 className="text-sm font-semibold text-accent mb-2">
                  Best exit day after RBI MPC · {bestExit.samples} historical events
                </h3>
                <div className="text-xs text-muted mb-2">
                  Optimal exit: <span className="text-accent">D+{bestExit.best_exit_day}</span>
                  {" "}with avg <span className="font-mono">{bestExit.best_exit_avg_pct}%</span>
                </div>
                <div className="flex gap-1 items-end h-20">
                  {bestExit.avg_curve_pct?.map((p: any, i: number) => {
                    const max = Math.max(...bestExit.avg_curve_pct.map((x: any) => Math.abs(x.avg_return_pct)));
                    const h = max > 0 ? Math.abs(p.avg_return_pct) / max * 70 : 0;
                    const isBest = p.day === bestExit.best_exit_day;
                    return (
                      <div key={i} className="flex-1 flex flex-col items-center">
                        <div style={{ height: `${h}px` }}
                             className={`w-full ${
                               isBest ? "bg-accent/60" :
                               p.avg_return_pct > 0 ? "bg-ok/40" : "bg-bad/40"
                             }`} />
                        <div className="text-[10px] text-muted mt-1">D+{p.day}</div>
                        <div className={`text-[9px] font-mono ${
                          p.avg_return_pct > 0 ? "text-ok" : "text-bad"
                        }`}>{p.avg_return_pct.toFixed(1)}</div>
                      </div>
                    );
                  })}
                </div>
              </section>
            )}

            {stopOpt?.results?.length > 0 && (
              <section className="bg-panel border border-border rounded p-4">
                <h3 className="text-sm font-semibold text-accent mb-2">
                  Trailing-stop optimizer · recommended {stopOpt.recommended}× ATR
                </h3>
                <div className="text-xs text-muted mb-2">
                  Current ATR: {stopOpt.current_atr} · Suggested stop: ₹{stopOpt.current_suggested_stop}
                </div>
                <table className="w-full text-xs">
                  <thead className="text-muted">
                    <tr className="border-b border-border">
                      <th className="text-left p-1">ATR×</th>
                      <th className="text-left p-1">Exit price</th>
                      <th className="text-left p-1">Days held</th>
                      <th className="text-left p-1">Stop P&L</th>
                      <th className="text-left p-1">Buy-hold P&L</th>
                      <th className="text-left p-1">Preserved</th>
                      <th className="text-left p-1">Stopped?</th>
                    </tr>
                  </thead>
                  <tbody>
                    {stopOpt.results.map((r: any, i: number) => (
                      <tr key={i} className={`border-b border-border/40 ${
                        r.atr_multiplier === stopOpt.recommended ? "bg-accent/10" : ""
                      }`}>
                        <td className="p-1 font-mono">{r.atr_multiplier}×</td>
                        <td className="p-1 font-mono">₹{r.exit_price}</td>
                        <td className="p-1 font-mono">{r.days_held}</td>
                        <td className={`p-1 font-mono ${r.stop_pnl_pct > 0 ? "text-ok" : "text-bad"}`}>
                          {r.stop_pnl_pct > 0 ? "+" : ""}{r.stop_pnl_pct}%
                        </td>
                        <td className={`p-1 font-mono ${r.buy_hold_pnl_pct > 0 ? "text-ok" : "text-bad"}`}>
                          {r.buy_hold_pnl_pct > 0 ? "+" : ""}{r.buy_hold_pnl_pct}%
                        </td>
                        <td className="p-1 font-mono">{r.preserved_pct_of_bh != null ? `${r.preserved_pct_of_bh}%` : "—"}</td>
                        <td className="p-1">{r.stopped_out ? "✓" : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            )}

            {actions?.actions?.length > 0 && (
              <section className="bg-panel border border-border rounded p-4">
                <h3 className="text-sm font-semibold text-accent mb-2">Upcoming / recent corporate actions</h3>
                <table className="w-full text-xs">
                  <thead className="text-muted">
                    <tr className="border-b border-border">
                      <th className="text-left py-1">Type</th><th className="text-left py-1">Ex-date</th>
                      <th className="text-left py-1">Record date</th>
                    </tr>
                  </thead>
                  <tbody>
                    {actions.actions.slice(0, 10).map((a: any, i: number) => (
                      <tr key={i} className="border-b border-border/40">
                        <td className="py-1"><Pill tone="muted">{a.action_type}</Pill></td>
                        <td className="py-1 font-mono">{a.ex_date}</td>
                        <td className="py-1 font-mono">{a.record_date || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </section>
            )}
          </div>
        )}
      </main>
    </div>
  );
}

function Card({ label, value, tone }:
  { label: string; value: string | number; tone?: "ok" | "warn" | "bad" | "muted" }) {
  const cls = tone === "ok" ? "text-ok" : tone === "warn" ? "text-warn" : tone === "bad" ? "text-bad" : "text-text";
  return (
    <div className="border border-border rounded p-2">
      <div className="text-[10px] uppercase text-muted tracking-wider">{label}</div>
      <div className={`font-mono ${cls}`}>{value}</div>
    </div>
  );
}

function Pill({ tone, children }: { tone: "ok" | "warn" | "bad" | "muted"; children: React.ReactNode }) {
  const cls = tone === "ok" ? "bg-ok/20 text-ok border-ok/40" :
              tone === "warn" ? "bg-warn/20 text-warn border-warn/40" :
              tone === "bad" ? "bg-bad/20 text-bad border-bad/40" :
              "bg-border/40 text-muted border-border";
  return <span className={`px-1.5 py-0.5 text-[11px] rounded border ${cls}`}>{children}</span>;
}
