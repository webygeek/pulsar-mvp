import { useEffect, useState } from "react";
import { api } from "../api";

const USER_KEY = "pulsar_user_email";

export default function Portfolio() {
  const [email, setEmail] = useState<string>(() => localStorage.getItem(USER_KEY) || "");
  const [data, setData] = useState<any>(null);
  const [conc, setConc] = useState<any>(null);
  const [corr, setCorr] = useState<any>(null);
  const [taxLoss, setTaxLoss] = useState<any>(null);
  const [risk, setRisk] = useState<any>(null);
  const [decay, setDecay] = useState<any>(null);
  const [watchlists, setWatchlists] = useState<any[]>([]);
  const [csv, setCsv] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const load = async () => {
    if (!email) return;
    setBusy(true); setErr(null);
    try {
      const [p, c, x, t, r, w, d] = await Promise.all([
        api.equity.portfolio(email).catch(() => null),
        api.equity.concentration(email).catch(() => null),
        api.equity.correlation(email).catch(() => null),
        api.equity.taxLoss(email).catch(() => null),
        api.equity.risk(email).catch(() => null),
        api.equity.watchlists(email).catch(() => ({ watchlists: [] })),
        api.portfolioExt.concentrationDecay(email, 10).catch(() => null),
      ]);
      setData(p); setConc(c); setCorr(x); setTaxLoss(t); setRisk(r);
      setWatchlists(w?.watchlists || []); setDecay(d);
    } catch (e: any) {
      setErr(String(e));
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => { load(); /* eslint-disable-next-line */ }, [email]);

  const saveEmail = () => {
    localStorage.setItem(USER_KEY, email);
    load();
  };

  const importCsv = async () => {
    const holdings = csv.split("\n").map(l => l.trim()).filter(Boolean).map(line => {
      // Format: SYMBOL,QTY,AVGCOST[,DATE]
      const [symbol, qty, cost, dt] = line.split(",").map(s => s.trim());
      return {
        symbol,
        quantity: Number(qty),
        avg_cost: Number(cost),
        acquired_on: dt || null,
      };
    }).filter(h => h.symbol && !isNaN(h.quantity) && !isNaN(h.avg_cost));
    if (!holdings.length) { setErr("No valid rows"); return; }
    setBusy(true); setErr(null);
    try {
      await api.equity.importPortfolio(email, holdings);
      setCsv("");
      await load();
    } catch (e: any) {
      setErr(String(e));
    } finally {
      setBusy(false);
    }
  };

  if (!email) {
    return (
      <div className="p-6 max-w-md">
        <h2 className="text-sm font-semibold text-accent mb-3">Set email to get started</h2>
        <p className="text-xs text-muted mb-3">
          Portfolio is keyed to an email (no password — paper-test mode).
          Auth will be wired via Supabase before launch.
        </p>
        <input
          value={email}
          onChange={e => setEmail(e.target.value)}
          placeholder="you@example.com"
          className="bg-ink border border-border rounded px-3 py-2 w-full"
        />
        <button onClick={saveEmail}
                className="mt-3 px-3 py-1 bg-accent/20 text-accent border border-accent/40 rounded text-sm">
          Save
        </button>
      </div>
    );
  }

  return (
    <div className="p-4 space-y-4">
      <div className="flex items-center justify-between">
        <div className="text-xs text-muted">Signed in as <span className="font-mono text-text">{email}</span></div>
        <div className="flex gap-3 text-xs">
          <a href="/api/portfolio/export.csv"
             onClick={async (e) => {
               e.preventDefault();
               const r = await fetch("/api/portfolio/export.csv", { headers: { "X-User-Email": email } });
               const blob = await r.blob();
               const url = URL.createObjectURL(blob);
               const a = document.createElement("a");
               a.href = url; a.download = "pulsar_holdings.csv";
               a.click();
               URL.revokeObjectURL(url);
             }}
             className="text-accent hover:underline cursor-pointer">⬇ CSV export</a>
          <button onClick={async () => {
            const r = await api.portfolioExt.exitQuality(email);
            const missed = r.summary?.n_missed_exits ?? 0;
            alert(`Exit-quality scan: ${r.summary?.n_holdings} holdings · ${missed} missed exits (score ≥70 was flagged but you held). See console for full data.`);
            console.log("[exit-quality]", r);
          }} className="text-warn hover:underline">⤷ Exit-quality scan</button>
          <button onClick={() => { localStorage.removeItem(USER_KEY); setEmail(""); }}
                  className="text-muted hover:text-text">Switch user</button>
        </div>
      </div>

      {err && <div className="text-bad text-xs">{err}</div>}

      {/* Importer */}
      <section className="bg-panel border border-border rounded p-4">
        <h3 className="text-sm font-semibold text-accent mb-2">Import holdings (CSV)</h3>
        <p className="text-xs text-muted mb-2">
          One row per stock, comma-separated: <span className="font-mono">SYMBOL,QTY,AVGCOST,YYYY-MM-DD</span>
        </p>
        <textarea
          value={csv}
          onChange={e => setCsv(e.target.value)}
          placeholder={"RELIANCE,50,2400,2023-08-15\nHDFCBANK,100,1580,2024-01-10\nINFY,80,1680,2023-03-20"}
          rows={4}
          className="w-full bg-ink border border-border rounded p-2 font-mono text-xs"
        />
        <button onClick={importCsv} disabled={busy}
                className="mt-2 px-3 py-1 bg-accent/20 text-accent border border-accent/40 rounded text-sm">
          {busy ? "Importing…" : "Import"}
        </button>
      </section>

      {/* Risk score */}
      {risk?.risk_score != null && (
        <section className="bg-panel border border-border rounded p-4">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-accent">Portfolio risk score</h3>
            <span className={`px-2 py-0.5 rounded border text-xs font-mono ${
              risk.verdict === "high" ? "bg-bad/20 text-bad border-bad/40" :
              risk.verdict === "medium" ? "bg-warn/20 text-warn border-warn/40" :
              "bg-ok/20 text-ok border-ok/40"
            }`}>
              {risk.risk_score}/100 — {risk.verdict}
            </span>
          </div>
          <div className="grid grid-cols-4 gap-2 mt-3 text-xs">
            <Tile label="Ann return" value={`${risk.annualized_return_pct}%`} />
            <Tile label="Ann vol"    value={`${risk.annualized_volatility_pct}%`} />
            <Tile label="Sharpe"     value={risk.sharpe ?? "—"} tone={(risk.sharpe ?? 0) > 1 ? "ok" : "warn"} />
            <Tile label="Sortino"    value={risk.sortino ?? "—"} />
            <Tile label="Beta vs Nifty" value={risk.beta_vs_nifty ?? "—"}
                  tone={(risk.beta_vs_nifty ?? 0) > 1.2 ? "warn" : "muted"} />
            <Tile label="Max DD"     value={`${risk.max_drawdown_pct}%`} tone="bad" />
            <Tile label="If Nifty -10%" value={`${risk.nifty_shock_simulations_pct?.nifty_minus_10 ?? "—"}%`} tone="warn" />
            <Tile label="If Nifty -20%" value={`${risk.nifty_shock_simulations_pct?.nifty_minus_20 ?? "—"}%`} tone="bad" />
          </div>
        </section>
      )}

      {/* Concentration decay simulator */}
      {decay?.scenarios?.length > 0 && (
        <section className="bg-panel border border-border rounded p-4">
          <div className="flex justify-between items-baseline mb-2">
            <h3 className="text-sm font-semibold text-accent">Concentration decay (±10% shock)</h3>
            <span className="text-xs text-muted">
              base top-1: {decay.base_top_1_pct}% · top-3: {decay.base_top_3_pct}%
            </span>
          </div>
          <table className="w-full text-xs">
            <thead className="text-muted">
              <tr className="border-b border-border">
                <th className="text-left p-1">Stock</th>
                <th className="text-left p-1">Shock</th>
                <th className="text-left p-1">New top-1</th>
                <th className="text-left p-1">Δ top-1</th>
                <th className="text-left p-1">New top-3</th>
                <th className="text-left p-1">Δ top-3</th>
              </tr>
            </thead>
            <tbody>
              {decay.scenarios.map((s: any, i: number) => (
                <tr key={i} className="border-b border-border/40">
                  <td className="p-1 font-mono">{s.symbol}</td>
                  <td className={`p-1 font-mono ${s.shock_pct > 0 ? "text-ok" : "text-bad"}`}>
                    {s.shock_pct > 0 ? "+" : ""}{s.shock_pct}%
                  </td>
                  <td className={`p-1 font-mono ${s.new_top_1_pct > decay.warning_threshold ? "text-bad" : ""}`}>
                    {s.new_top_1_pct}%
                  </td>
                  <td className={`p-1 font-mono ${s.delta_top_1_pct > 0 ? "text-warn" : "text-muted"}`}>
                    {s.delta_top_1_pct > 0 ? "+" : ""}{s.delta_top_1_pct}
                  </td>
                  <td className="p-1 font-mono">{s.new_top_3_pct}%</td>
                  <td className="p-1 font-mono">{s.delta_top_3_pct > 0 ? "+" : ""}{s.delta_top_3_pct}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="text-[10px] text-muted mt-1">{decay.note}</div>
        </section>
      )}

      {/* Watchlists */}
      {watchlists.length > 0 && (
        <section className="bg-panel border border-border rounded p-4">
          <h3 className="text-sm font-semibold text-accent mb-2">Your watchlists</h3>
          <div className="flex flex-wrap gap-2">
            {watchlists.map((w: any) => (
              <div key={w.watchlist_id} className="px-3 py-1 border border-border rounded text-xs">
                <span className="font-mono">{w.name}</span>
                <span className="text-muted ml-2">({w.n_symbols})</span>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Totals */}
      {data?.totals && (
        <section className="grid grid-cols-4 gap-2 text-sm">
          <Tile label="Market value" value={`₹${(data.totals.market_value).toLocaleString("en-IN")}`} />
          <Tile label="Cost basis" value={`₹${(data.totals.cost_basis).toLocaleString("en-IN")}`} />
          <Tile label="Unrealized P&L"
                value={`₹${data.totals.unrealized_pnl.toLocaleString("en-IN")}`}
                tone={data.totals.unrealized_pnl > 0 ? "ok" : "bad"} />
          <Tile label="Return"
                value={data.totals.unrealized_pnl_pct != null ? `${data.totals.unrealized_pnl_pct.toFixed(2)}%` : "—"}
                tone={(data.totals.unrealized_pnl_pct || 0) > 0 ? "ok" : "bad"} />
        </section>
      )}

      {/* Concentration + Tax-loss side by side */}
      <div className="grid grid-cols-2 gap-4">
        <section className="bg-panel border border-border rounded p-4">
          <h3 className="text-sm font-semibold text-accent mb-2">Concentration</h3>
          {conc ? (
            <>
              <div className="text-xs grid grid-cols-3 gap-2 mb-3">
                <Tile label="Top 1" value={`${conc.top_1_pct?.toFixed(1)}%`} tone={conc.top_1_pct > 30 ? "warn" : "muted"} />
                <Tile label="Top 3" value={`${conc.top_3_pct?.toFixed(1)}%`} />
                <Tile label="Top 5" value={`${conc.top_5_pct?.toFixed(1)}%`} />
              </div>
              <div className="text-xs text-muted mb-1">By sector</div>
              <div className="space-y-1">
                {conc.by_sector?.slice(0, 8).map((s: any) => (
                  <div key={s.sector} className="flex items-center gap-2 text-xs">
                    <div className="w-32 truncate">{s.sector}</div>
                    <div className="flex-1 bg-border/40 rounded h-2 relative">
                      <div className="absolute left-0 top-0 bottom-0 bg-accent/60 rounded"
                           style={{ width: `${Math.min(s.weight_pct, 100)}%` }} />
                    </div>
                    <div className="w-12 text-right font-mono">{s.weight_pct.toFixed(1)}%</div>
                  </div>
                ))}
              </div>
            </>
          ) : <Loading />}
        </section>

        <section className="bg-panel border border-border rounded p-4">
          <h3 className="text-sm font-semibold text-accent mb-2">Tax-loss harvest</h3>
          {taxLoss ? (
            <>
              <div className="text-xs grid grid-cols-3 gap-2 mb-3">
                <Tile label="STCL" value={`₹${taxLoss.total_stcl?.toLocaleString("en-IN")}`} tone="bad" />
                <Tile label="LTCL" value={`₹${taxLoss.total_ltcl?.toLocaleString("en-IN")}`} tone="bad" />
                <Tile label="Max tax save" value={`₹${taxLoss.max_tax_savings?.toLocaleString("en-IN")}`} tone="ok" />
              </div>
              {taxLoss.losses?.length > 0 ? (
                <Table
                  headers={["Stock","Type","Loss","Days held"]}
                  rows={taxLoss.losses.slice(0, 8).map((l: any) => [
                    l.symbol,
                    <Pill tone={l.classification === "LTCL" ? "ok" : "warn"}>{l.classification}</Pill>,
                    `₹${Math.abs(l.unrealized_pnl).toLocaleString("en-IN")}`,
                    l.days_held ?? "—",
                  ])}
                />
              ) : <div className="text-muted text-xs">No losers right now.</div>}
              <div className="text-xs text-muted mt-2 italic">{taxLoss.note}</div>
            </>
          ) : <Loading />}
        </section>
      </div>

      {/* Holdings table */}
      <section className="bg-panel border border-border rounded p-4">
        <h3 className="text-sm font-semibold text-accent mb-2">Holdings with exit scores</h3>
        {data?.holdings?.length ? (
          <div className="overflow-auto">
            <Table
              headers={["Symbol","Qty","Avg cost","LTP","MV","P&L","RSI","Exit score","Tag","Stop"]}
              rows={data.holdings.map((h: any) => [
                h.symbol,
                h.quantity,
                h.avg_cost?.toFixed(2) ?? "—",
                h.close ? Number(h.close).toFixed(2) : "—",
                h.market_value ? `₹${Number(h.market_value).toLocaleString("en-IN")}` : "—",
                <Num v={h.unrealized_pnl} pct={h.unrealized_pnl_pct} />,
                h.rsi_14 ? Number(h.rsi_14).toFixed(0) : "—",
                h.exit_score != null ? Number(h.exit_score).toFixed(0) : "—",
                <Pill tone={h.exit_tag === "EXIT" ? "bad" : h.exit_tag === "TRIM" ? "warn" : "ok"}>
                  {h.exit_tag || "—"}
                </Pill>,
                h.suggested_stop ? Number(h.suggested_stop).toFixed(2) : "—",
              ])}
            />
          </div>
        ) : <Loading />}
      </section>

      {/* Correlation matrix */}
      {corr?.symbols?.length > 1 && (
        <section className="bg-panel border border-border rounded p-4">
          <h3 className="text-sm font-semibold text-accent mb-2">
            Correlation matrix ({corr.window_days}d)
          </h3>
          <div className="overflow-auto text-xs font-mono">
            <table>
              <thead className="text-muted">
                <tr><th></th>{corr.symbols.map((s: string) => <th key={s} className="px-2 py-1 text-left">{s}</th>)}</tr>
              </thead>
              <tbody>
                {corr.matrix.map((row: any[], i: number) => (
                  <tr key={i}>
                    <td className="pr-2 py-1 text-muted">{corr.symbols[i]}</td>
                    {row.map((v: any, j: number) => (
                      <td key={j} className="px-2 py-1"
                          style={{ backgroundColor: v != null ? `rgba(91,140,255,${Math.abs(v) * 0.35})` : "transparent" }}>
                        {v != null ? v.toFixed(2) : "—"}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="text-xs text-muted mt-1">
            High correlation across holdings = hidden concentration. Target &lt; 0.6 average.
          </div>
        </section>
      )}
    </div>
  );
}

function Tile({ label, value, tone }:
  { label: string; value: string | number; tone?: "ok" | "warn" | "bad" | "muted" }) {
  const cls = tone === "ok" ? "text-ok" : tone === "warn" ? "text-warn" : tone === "bad" ? "text-bad" : "text-text";
  return (
    <div className="border border-border rounded p-2">
      <div className="text-[10px] uppercase text-muted tracking-wider">{label}</div>
      <div className={`font-mono ${cls}`}>{value}</div>
    </div>
  );
}

function Num({ v, pct }: { v: any; pct?: any }) {
  if (v == null) return <>—</>;
  const n = Number(v);
  const cls = n > 0 ? "text-ok" : n < 0 ? "text-bad" : "text-muted";
  return (
    <span className={cls}>
      {n > 0 ? "+" : ""}₹{Math.round(n).toLocaleString("en-IN")}
      {pct != null && <span className="text-muted ml-1">({Number(pct).toFixed(1)}%)</span>}
    </span>
  );
}

function Pill({ tone, children }: { tone: "ok" | "warn" | "bad" | "muted"; children: React.ReactNode }) {
  const cls = tone === "ok" ? "bg-ok/20 text-ok border-ok/40" :
              tone === "warn" ? "bg-warn/20 text-warn border-warn/40" :
              tone === "bad" ? "bg-bad/20 text-bad border-bad/40" :
              "bg-border/40 text-muted border-border";
  return <span className={`px-1.5 py-0.5 text-[10px] rounded border ${cls}`}>{children}</span>;
}

function Loading() { return <div className="text-muted text-xs">loading…</div>; }

function Table({ headers, rows }: { headers: string[]; rows: any[][] }) {
  return (
    <table className="w-full text-xs">
      <thead className="text-muted">
        <tr className="border-b border-border">
          {headers.map(h => <th key={h} className="text-left font-normal py-1 pr-3">{h}</th>)}
        </tr>
      </thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={i} className="border-b border-border/40">
            {r.map((c, j) => <td key={j} className="py-1 pr-3 font-mono">{c}</td>)}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
