import { useEffect, useState } from "react";
import { api } from "../api";

const SCANS = [
  { id: "golden",       label: "Golden Cross",   fn: (u: string) => api.equity.goldenCross(u),   cols: ["symbol","sector","close","dma50","dma200"] },
  { id: "death",        label: "Death Cross",    fn: (u: string) => api.equity.deathCross(u),    cols: ["symbol","sector","close","dma50","dma200"] },
  { id: "52wHi",        label: "52w High Break", fn: (u: string) => api.equity.high52w(u),       cols: ["symbol","sector","close","high_52w","breakout_pct"] },
  { id: "52wLo",        label: "52w Low Break",  fn: (u: string) => api.equity.low52w(u),        cols: ["symbol","sector","close","low_52w","breakdown_pct"] },
  { id: "volSpike",     label: "Volume Spike",   fn: (u: string) => api.equity.volumeSpike(u),   cols: ["symbol","sector","close","mult","change_pct"] },
  { id: "relValue",     label: "Relative Value", fn: (u: string) => api.equity.relativeValue(u), cols: ["symbol","sector","close","rs_score","momentum_12m","rsi_14"] },
  { id: "momentumTop",  label: "Top Momentum",   fn: (u: string) => api.equity.momentumTop(u),   cols: ["symbol","sector","close","momentum_12m","rs_score"] },
  { id: "oversold",     label: "Oversold Bounce",fn: (u: string) => api.equity.oversold(u),      cols: ["symbol","sector","close","rsi_14","momentum_12m"] },
  { id: "overbought",   label: "Overbought Fade",fn: (u: string) => api.equity.overbought(u),    cols: ["symbol","sector","close","rsi_14","momentum_12m"] },
  { id: "dca",          label: "DCA Candidates", fn: (_u: string) => api.equity.dcaSchedule(),   cols: ["symbol","name","close","rsi_14","momentum_12m"] },
];

export default function Scanners() {
  const [active, setActive] = useState("relValue");
  const [universe, setUniverse] = useState("nifty200");
  const [data, setData] = useState<any>(null);
  const [busy, setBusy] = useState(false);

  const scan = SCANS.find(s => s.id === active)!;

  const run = async () => {
    setBusy(true);
    try { setData(await scan.fn(universe)); } finally { setBusy(false); }
  };

  useEffect(() => { run(); /* eslint-disable-next-line */ }, [active, universe]);

  const rows = data?.results || data?.candidates || [];

  return (
    <div className="p-4 space-y-3">
      <section className="bg-panel border border-border rounded p-3 flex items-center gap-2 flex-wrap">
        <div className="flex flex-wrap gap-1">
          {SCANS.map(s => (
            <button key={s.id} onClick={() => setActive(s.id)}
                    className={`px-2 py-1 text-xs rounded border ${
                      active === s.id ? "bg-accent/20 text-accent border-accent/40" : "text-muted border-border"
                    }`}>{s.label}</button>
          ))}
        </div>
        <div className="ml-auto flex items-center gap-2">
          <span className="text-muted text-xs">Universe</span>
          {["nifty50","nifty100","nifty200","nifty500","all"].map(u => (
            <button key={u} onClick={() => setUniverse(u)}
                    className={`px-2 py-0.5 text-[11px] rounded border ${
                      universe === u ? "bg-accent/20 text-accent border-accent/40" : "text-muted border-border"
                    }`}>{u}</button>
          ))}
        </div>
      </section>

      <section className="bg-panel border border-border rounded p-3">
        <div className="flex items-center justify-between mb-2">
          <h3 className="text-sm font-semibold text-accent">{scan.label}</h3>
          <div className="text-xs text-muted">{busy ? "scanning…" : `${rows.length} results`}</div>
        </div>
        {rows.length === 0 ? (
          <div className="text-muted text-xs">No matches — run the analytics worker if this is unexpected.</div>
        ) : (
          <div className="overflow-auto max-h-[70vh]">
            <table className="w-full text-xs">
              <thead className="text-muted sticky top-0 bg-panel">
                <tr className="border-b border-border">
                  {scan.cols.map(c => <th key={c} className="text-left font-normal p-1">{c}</th>)}
                </tr>
              </thead>
              <tbody>
                {rows.map((r: any, i: number) => (
                  <tr key={i} className="border-b border-border/40">
                    {scan.cols.map(c => <td key={c} className="p-1 font-mono">{fmt(r[c])}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

function fmt(v: any): string {
  if (v == null) return "—";
  if (typeof v === "number") return v.toFixed(2);
  return String(v);
}
