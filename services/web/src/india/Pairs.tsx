import { useEffect, useState } from "react";
import { api } from "../api";

export default function Pairs() {
  const [sector, setSector] = useState<string>("");
  const [data, setData] = useState<any>(null);
  const [busy, setBusy] = useState(false);

  const run = async () => {
    setBusy(true);
    try { setData(await api.equity.pairsCandidates(sector || undefined)); }
    finally { setBusy(false); }
  };

  useEffect(() => { run(); /* eslint-disable-next-line */ }, [sector]);

  return (
    <div className="p-4 space-y-3">
      <section className="bg-panel border border-border rounded p-3 flex items-center gap-2">
        <span className="text-muted text-xs">Sector filter</span>
        <input value={sector} onChange={e => setSector(e.target.value)}
               placeholder="e.g. Financial Services"
               className="bg-ink border border-border rounded px-2 py-1 text-sm" />
        <button onClick={run} className="px-2 py-1 text-xs bg-accent/20 text-accent border border-accent/40 rounded">
          {busy ? "scanning…" : "Scan"}
        </button>
      </section>

      <section className="bg-panel border border-border rounded p-3">
        <h3 className="text-sm font-semibold text-accent mb-2">
          Mean-reverting pair candidates ({data?.pairs?.length ?? 0})
        </h3>
        <p className="text-xs text-muted mb-2">
          Same-sector pairs with correlation ≥ 0.70 and current price ratio ≥ 1.5σ from mean.
          Long the z &lt; 0 name, short the z &gt; 0 name.
        </p>
        {data?.pairs?.length ? (
          <table className="w-full text-xs">
            <thead className="text-muted">
              <tr className="border-b border-border">
                <th className="text-left p-1">Long</th>
                <th className="text-left p-1">Short</th>
                <th className="text-left p-1">Sector</th>
                <th className="text-left p-1">Corr</th>
                <th className="text-left p-1">Ratio Z</th>
                <th className="text-left p-1">Current ratio</th>
                <th className="text-left p-1">Mean ratio</th>
              </tr>
            </thead>
            <tbody>
              {data.pairs.map((p: any, i: number) => (
                <tr key={i} className="border-b border-border/40">
                  <td className="p-1 font-mono text-ok">{p.long}</td>
                  <td className="p-1 font-mono text-bad">{p.short}</td>
                  <td className="p-1">{p.sector}</td>
                  <td className="p-1 font-mono">{p.corr}</td>
                  <td className="p-1 font-mono">{p.ratio_z > 0 ? "+" : ""}{p.ratio_z}σ</td>
                  <td className="p-1 font-mono">{p.current_ratio}</td>
                  <td className="p-1 font-mono text-muted">{p.mean_ratio}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <div className="text-muted text-xs">No pairs — try clearing the sector filter.</div>}
      </section>
    </div>
  );
}
