import { useState } from "react";
import { api } from "../api";

type Props = { underlying: "NIFTY" | "BANKNIFTY" | "SENSEX" };

export default function FnoProTools({ underlying }: Props) {
  const [tab, setTab] = useState<"greeks" | "condor" | "backtest" | "payoff" | "multileg">("greeks");

  return (
    <div className="p-4 space-y-4">
      <div className="flex gap-1 flex-wrap">
        <SubTab active={tab === "greeks"}   onClick={() => setTab("greeks")}>Greeks</SubTab>
        <SubTab active={tab === "payoff"}   onClick={() => setTab("payoff")}>Payoff</SubTab>
        <SubTab active={tab === "condor"}   onClick={() => setTab("condor")}>Iron Condor Edge</SubTab>
        <SubTab active={tab === "backtest"} onClick={() => setTab("backtest")}>Strategy Backtest</SubTab>
        <SubTab active={tab === "multileg"} onClick={() => setTab("multileg")}>Multi-Leg Backtest</SubTab>
      </div>
      {tab === "greeks" && <GreeksPanel />}
      {tab === "payoff" && <PayoffPanel />}
      {tab === "condor" && <CondorPanel underlying={underlying} />}
      {tab === "backtest" && <BacktestPanel underlying={underlying} />}
      {tab === "multileg" && <MultiLegPanel underlying={underlying} />}
    </div>
  );
}

function MultiLegPanel({ underlying }: Props) {
  const [legs, setLegs] = useState([
    { option_type: "PE", strike_offset_pct: -2.0, qty: 1 },
    { option_type: "PE", strike_offset_pct: -1.0, qty: -1 },
    { option_type: "CE", strike_offset_pct: 1.0, qty: -1 },
    { option_type: "CE", strike_offset_pct: 2.0, qty: 1 },
  ] as any[]);
  const [entryDte, setEntryDte] = useState(7);
  const [lotSize, setLotSize] = useState(25);
  const [maxExpiries, setMaxExpiries] = useState(40);
  const [out, setOut] = useState<any>(null);
  const [busy, setBusy] = useState(false);

  const run = async () => {
    setBusy(true);
    try {
      const res = await fetch(`/api/fno/multi-leg-backtest`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ underlying, legs, entry_dte: entryDte, lot_size: lotSize, max_expiries: maxExpiries }),
      }).then(r => r.json());
      setOut(res);
    } finally { setBusy(false); }
  };

  return (
    <section className="bg-panel border border-border rounded p-4">
      <h2 className="text-sm font-semibold text-accent mb-3">Multi-leg backtest · {underlying}</h2>
      <div className="grid grid-cols-3 gap-3 text-sm mb-3">
        <label>
          <span className="text-muted text-xs">Entry DTE</span>
          <input type="number" className="bg-ink border border-border rounded px-2 py-1 ml-2 w-20"
                 value={entryDte} onChange={e => setEntryDte(Number(e.target.value))} />
        </label>
        <label>
          <span className="text-muted text-xs">Lot size</span>
          <input type="number" className="bg-ink border border-border rounded px-2 py-1 ml-2 w-20"
                 value={lotSize} onChange={e => setLotSize(Number(e.target.value))} />
        </label>
        <label>
          <span className="text-muted text-xs">Max expiries</span>
          <input type="number" className="bg-ink border border-border rounded px-2 py-1 ml-2 w-20"
                 value={maxExpiries} onChange={e => setMaxExpiries(Number(e.target.value))} />
        </label>
      </div>
      <table className="w-full text-xs mb-2">
        <thead className="text-muted"><tr><th className="text-left p-1">Type</th><th className="text-left p-1">Strike offset %</th><th className="text-left p-1">Qty (± = long/short)</th></tr></thead>
        <tbody>
          {legs.map((leg, i) => (
            <tr key={i} className="border-b border-border/40">
              <td className="p-1">
                <select value={leg.option_type}
                        onChange={e => { const c = [...legs]; c[i].option_type = e.target.value; setLegs(c); }}
                        className="bg-ink border border-border rounded px-1">
                  <option value="CE">CE</option><option value="PE">PE</option>
                </select>
              </td>
              <td className="p-1">
                <input type="number" step={0.25} className="bg-ink border border-border rounded px-1 w-20"
                       value={leg.strike_offset_pct}
                       onChange={e => { const c = [...legs]; c[i].strike_offset_pct = Number(e.target.value); setLegs(c); }} />
              </td>
              <td className="p-1">
                <input type="number" className="bg-ink border border-border rounded px-1 w-14"
                       value={leg.qty}
                       onChange={e => { const c = [...legs]; c[i].qty = Number(e.target.value); setLegs(c); }} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <button onClick={run} disabled={busy}
              className="px-3 py-1 bg-accent/20 text-accent border border-accent/40 rounded text-sm">
        {busy ? "Running…" : "Run through history"}
      </button>
      {out?.summary && (
        <div className="mt-4 grid grid-cols-4 gap-2 text-sm font-mono">
          <Tile label="Trades" value={out.summary.n_trades} />
          <Tile label="Win rate" value={`${out.summary.win_rate_pct}%`}
                tone={out.summary.win_rate_pct > 60 ? "ok" : out.summary.win_rate_pct > 40 ? "warn" : "bad"} />
          <Tile label="Total P&L" value={`₹${out.summary.total_pnl_inr.toLocaleString("en-IN")}`}
                tone={out.summary.total_pnl_inr > 0 ? "ok" : "bad"} />
          <Tile label="Avg P&L" value={`₹${out.summary.avg_pnl_inr.toLocaleString("en-IN")}`} />
          <div className="col-span-2 border border-border rounded p-2">
            <div className="text-[10px] uppercase text-muted">Best</div>
            <div>{out.summary.best_trade?.expiry} → ₹{out.summary.best_trade?.pnl_inr.toLocaleString("en-IN")}</div>
          </div>
          <div className="col-span-2 border border-border rounded p-2">
            <div className="text-[10px] uppercase text-muted">Worst</div>
            <div>{out.summary.worst_trade?.expiry} → ₹{out.summary.worst_trade?.pnl_inr.toLocaleString("en-IN")}</div>
          </div>
        </div>
      )}
    </section>
  );
}

function Tile({ label, value, tone }: { label: string; value: any; tone?: "ok" | "warn" | "bad" }) {
  const cls = tone === "ok" ? "text-ok" : tone === "warn" ? "text-warn" : tone === "bad" ? "text-bad" : "";
  return (
    <div className="border border-border rounded p-2">
      <div className="text-[10px] uppercase text-muted">{label}</div>
      <div className={cls}>{value}</div>
    </div>
  );
}

function GreeksPanel() {
  const [form, setForm] = useState({
    spot: 24000, strike: 24000, days_to_expiry: 7, iv_pct: 14, rate_pct: 6.5,
    option_type: "CE" as "CE" | "PE",
  });
  const [out, setOut] = useState<any>(null);
  const run = async () => setOut(await api.fno.greeks(form));

  return (
    <section className="bg-panel border border-border rounded p-4">
      <h2 className="text-sm font-semibold text-accent mb-3">Black-Scholes Greeks</h2>
      <div className="grid grid-cols-3 gap-3 text-sm">
        <Field label="Spot"   value={form.spot}   onChange={v => setForm({...form, spot: v})} />
        <Field label="Strike" value={form.strike} onChange={v => setForm({...form, strike: v})} />
        <Field label="DTE"    value={form.days_to_expiry} onChange={v => setForm({...form, days_to_expiry: v})} />
        <Field label="IV %"   value={form.iv_pct} onChange={v => setForm({...form, iv_pct: v})} step={0.1} />
        <Field label="Rate %" value={form.rate_pct} onChange={v => setForm({...form, rate_pct: v})} step={0.1} />
        <div>
          <label className="text-muted text-xs">Type</label>
          <select className="bg-ink border border-border rounded px-2 py-1 ml-2"
                  value={form.option_type}
                  onChange={e => setForm({...form, option_type: e.target.value as "CE" | "PE"})}>
            <option value="CE">CE</option><option value="PE">PE</option>
          </select>
        </div>
      </div>
      <button onClick={run} className="mt-3 px-3 py-1 bg-accent/20 text-accent border border-accent/40 rounded text-sm">
        Calculate
      </button>
      {out && (
        <div className="mt-4 grid grid-cols-3 gap-2 text-sm font-mono">
          {Object.entries(out).map(([k, v]) => (
            <div key={k} className="flex justify-between border border-border rounded px-2 py-1">
              <span className="text-muted">{k}</span>
              <span>{typeof v === "number" ? v.toFixed(4) : String(v)}</span>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}

function PayoffPanel() {
  const [spot, setSpot] = useState(24000);
  const [legs, setLegs] = useState([
    { strike: 23800, option_type: "PE" as "CE" | "PE", qty: 1,  entry_price: 40 },
    { strike: 24000, option_type: "PE" as "CE" | "PE", qty: -1, entry_price: 90 },
    { strike: 24000, option_type: "CE" as "CE" | "PE", qty: -1, entry_price: 85 },
    { strike: 24200, option_type: "CE" as "CE" | "PE", qty: 1,  entry_price: 35 },
  ]);
  const [out, setOut] = useState<any>(null);
  const run = async () => setOut(await api.fno.payoff({ spot, legs, lot_size: 25 }));

  return (
    <section className="bg-panel border border-border rounded p-4">
      <h2 className="text-sm font-semibold text-accent mb-3">Multi-Leg Payoff</h2>
      <div className="mb-3">
        <label className="text-muted text-xs mr-2">Spot</label>
        <input className="bg-ink border border-border rounded px-2 py-1 w-24" type="number"
               value={spot} onChange={e => setSpot(Number(e.target.value))} />
      </div>
      <table className="w-full text-xs">
        <thead className="text-muted">
          <tr><th className="text-left p-1">Strike</th><th className="text-left p-1">Type</th><th className="text-left p-1">Qty</th><th className="text-left p-1">Entry ₹</th></tr>
        </thead>
        <tbody>
          {legs.map((leg, i) => (
            <tr key={i} className="border-b border-border/40">
              <td className="p-1">
                <input className="bg-ink border border-border rounded px-1 w-20" type="number"
                       value={leg.strike}
                       onChange={e => { const c = [...legs]; c[i].strike = Number(e.target.value); setLegs(c); }} />
              </td>
              <td className="p-1">
                <select className="bg-ink border border-border rounded px-1"
                        value={leg.option_type}
                        onChange={e => { const c = [...legs]; c[i].option_type = e.target.value as any; setLegs(c); }}>
                  <option value="CE">CE</option><option value="PE">PE</option>
                </select>
              </td>
              <td className="p-1">
                <input className="bg-ink border border-border rounded px-1 w-14" type="number"
                       value={leg.qty}
                       onChange={e => { const c = [...legs]; c[i].qty = Number(e.target.value); setLegs(c); }} />
              </td>
              <td className="p-1">
                <input className="bg-ink border border-border rounded px-1 w-20" type="number"
                       value={leg.entry_price}
                       onChange={e => { const c = [...legs]; c[i].entry_price = Number(e.target.value); setLegs(c); }} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <button onClick={run} className="mt-3 px-3 py-1 bg-accent/20 text-accent border border-accent/40 rounded text-sm">
        Build payoff
      </button>
      {out && (
        <div className="mt-3 text-sm font-mono grid grid-cols-3 gap-2">
          <div className="border border-border rounded px-2 py-1">Max profit: <span className="text-ok">₹{out.max_profit}</span></div>
          <div className="border border-border rounded px-2 py-1">Max loss: <span className="text-bad">₹{out.max_loss}</span></div>
          <div className="border border-border rounded px-2 py-1">Breakevens: {out.break_evens?.join(", ")}</div>
        </div>
      )}
    </section>
  );
}

function CondorPanel({ underlying }: Props) {
  const [form, setForm] = useState({ underlying, days_to_expiry: 7, short_strike_distance_pct: 2.0, wing_distance_pct: 1.5 });
  const [out, setOut] = useState<any>(null);
  const run = async () => setOut(await api.fno.condorEdge({ ...form, underlying }));
  return (
    <section className="bg-panel border border-border rounded p-4">
      <h2 className="text-sm font-semibold text-accent mb-3">Iron Condor Historical Edge</h2>
      <div className="grid grid-cols-2 gap-3 text-sm">
        <Field label="DTE" value={form.days_to_expiry} onChange={v => setForm({...form, days_to_expiry: v})} />
        <Field label="Short strike distance %" value={form.short_strike_distance_pct}
               onChange={v => setForm({...form, short_strike_distance_pct: v})} step={0.25} />
      </div>
      <button onClick={run} className="mt-3 px-3 py-1 bg-accent/20 text-accent border border-accent/40 rounded text-sm">
        Run historical edge
      </button>
      {out && (
        <div className="mt-4 text-sm">
          <div className="font-mono">n = <b>{out.n}</b>, win rate = <b className={
            out.win_rate_pct >= 70 ? "text-ok" : out.win_rate_pct >= 50 ? "text-warn" : "text-bad"
          }>{out.win_rate_pct}%</b></div>
        </div>
      )}
    </section>
  );
}

function BacktestPanel({ underlying }: Props) {
  const [form, setForm] = useState({
    event_type: "RBI_MPC",
    instrument: underlying,
    action: "buy" as "buy" | "sell",
    entry: "release_close" as "release_open" | "release_close",
    exit_day_offset: 3,
    regime: "",
  });
  const [out, setOut] = useState<any>(null);
  const run = async () => setOut(await api.fno.strategyBacktest({ ...form, instrument: underlying, regime: form.regime || undefined }));
  return (
    <section className="bg-panel border border-border rounded p-4">
      <h2 className="text-sm font-semibold text-accent mb-3">Strategy Backtest</h2>
      <div className="grid grid-cols-2 gap-3 text-sm">
        <div>
          <label className="text-muted text-xs">Event</label>
          <select className="bg-ink border border-border rounded px-2 py-1 ml-2"
                  value={form.event_type}
                  onChange={e => setForm({...form, event_type: e.target.value})}>
            {["RBI_MPC","UNION_BUDGET","IN_CPI","IN_WPI","IN_IIP","IN_GST","IN_GDP"].map(v =>
              <option key={v} value={v}>{v}</option>
            )}
          </select>
        </div>
        <div>
          <label className="text-muted text-xs">Action</label>
          <select className="bg-ink border border-border rounded px-2 py-1 ml-2"
                  value={form.action}
                  onChange={e => setForm({...form, action: e.target.value as "buy" | "sell"})}>
            <option value="buy">Buy</option><option value="sell">Sell</option>
          </select>
        </div>
        <Field label="Exit after D+" value={form.exit_day_offset}
               onChange={v => setForm({...form, exit_day_offset: v})} />
        <div>
          <label className="text-muted text-xs">Regime (opt)</label>
          <input className="bg-ink border border-border rounded px-2 py-1 ml-2 w-32"
                 value={form.regime}
                 placeholder="hiking / cutting / hold"
                 onChange={e => setForm({...form, regime: e.target.value})} />
        </div>
      </div>
      <button onClick={run} className="mt-3 px-3 py-1 bg-accent/20 text-accent border border-accent/40 rounded text-sm">
        Run backtest
      </button>
      {out && (
        <div className="mt-4 text-sm font-mono grid grid-cols-4 gap-2">
          <div className="border border-border rounded px-2 py-1">Trades: <b>{out.n_trades}</b></div>
          <div className="border border-border rounded px-2 py-1">Win rate: <b>{out.win_rate_pct ?? "—"}%</b></div>
          <div className="border border-border rounded px-2 py-1">Total: <b>{out.total_pnl_points}</b> pts</div>
          <div className="border border-border rounded px-2 py-1">Avg: <b>{out.avg_pnl_points ?? "—"}</b> pts</div>
        </div>
      )}
    </section>
  );
}

function Field({ label, value, onChange, step = 1 }:
  { label: string; value: number; onChange: (v: number) => void; step?: number }) {
  return (
    <div>
      <label className="text-muted text-xs">{label}</label>
      <input type="number" step={step}
             className="bg-ink border border-border rounded px-2 py-1 ml-2 w-24"
             value={value} onChange={e => onChange(Number(e.target.value))} />
    </div>
  );
}

function SubTab({ active, onClick, children }:
  { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button onClick={onClick}
            className={`px-3 py-1 text-sm rounded ${active
              ? "bg-accent/20 text-accent border border-accent/40"
              : "text-muted hover:text-text border border-border"}`}>
      {children}
    </button>
  );
}
