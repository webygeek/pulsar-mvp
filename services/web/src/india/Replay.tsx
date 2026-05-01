import { useEffect, useState } from "react";
import { api } from "../api";

export default function Replay() {
  const [data, setData] = useState<any>(null);
  const [revealed, setRevealed] = useState(false);
  const [predict, setPredict] = useState<"up" | "down" | "flat" | null>(null);
  const [busy, setBusy] = useState(false);

  const newWeek = async () => {
    setBusy(true); setRevealed(false); setPredict(null);
    setData(await api.learn.replayWeek());
    setBusy(false);
  };

  useEffect(() => { newWeek(); /* eslint-disable-next-line */ }, []);

  if (busy || !data) return <div className="p-6 text-muted">Loading replay…</div>;

  const change = data.week_change_pct;
  const userCorrect =
    predict === "up"   && change > 0.5 ? true :
    predict === "down" && change < -0.5 ? true :
    predict === "flat" && Math.abs(change) <= 0.5 ? true : false;

  return (
    <div className="p-4 space-y-4 max-w-4xl">
      <header className="bg-panel border border-border rounded p-4">
        <div className="flex items-center justify-between">
          <h2 className="text-sm font-semibold text-accent">
            Replay week — {data.start_date} → {data.end_date}
          </h2>
          <button onClick={newWeek}
                  className="text-xs px-2 py-1 bg-accent/20 text-accent border border-accent/40 rounded">
            ↻ New random week
          </button>
        </div>
        <div className="text-xs text-muted mt-1">
          {data.n_events} events released. Predict what Nifty did.
        </div>
      </header>

      <section className="bg-panel border border-border rounded p-4">
        <h3 className="text-xs uppercase text-muted mb-2">Events that released that week</h3>
        {data.events.length === 0 ? (
          <div className="text-muted text-xs">No events.</div>
        ) : (
          <table className="w-full text-xs">
            <thead className="text-muted">
              <tr className="border-b border-border">
                <th className="text-left p-1">Date</th>
                <th className="text-left p-1">Country</th>
                <th className="text-left p-1">Type</th>
                <th className="text-left p-1">Actual</th>
                <th className="text-left p-1">Surprise</th>
                <th className="text-left p-1">Stance</th>
              </tr>
            </thead>
            <tbody>
              {data.events.map((e: any, i: number) => (
                <tr key={i} className="border-b border-border/40">
                  <td className="p-1 font-mono">{new Date(e.release_time).toLocaleDateString("en-IN")}</td>
                  <td className="p-1">{e.country}</td>
                  <td className="p-1 font-mono">{e.type}</td>
                  <td className="p-1 font-mono">{e.actual ?? "—"}</td>
                  <td className={`p-1 font-mono ${
                    (e.surprise ?? 0) > 0 ? "text-ok" :
                    (e.surprise ?? 0) < 0 ? "text-bad" : ""
                  }`}>
                    {e.surprise != null ? `${e.surprise > 0 ? "+" : ""}${e.surprise.toFixed(2)}` : "—"}
                  </td>
                  <td className="p-1 text-muted">{e.stance ?? ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="bg-panel border border-border rounded p-4">
        <h3 className="text-xs uppercase text-muted mb-3">Your prediction — Nifty over this week</h3>
        <div className="flex gap-2">
          {(["up", "flat", "down"] as const).map(p => (
            <button key={p} onClick={() => setPredict(p)}
                    className={`px-4 py-2 rounded border text-sm ${
                      predict === p
                        ? "bg-accent/20 text-accent border-accent/40"
                        : "border-border text-text hover:bg-border/30"
                    }`}>
              {p === "up" ? "↑ Up (>+0.5%)" : p === "down" ? "↓ Down (<-0.5%)" : "→ Flat (±0.5%)"}
            </button>
          ))}
        </div>
        <button onClick={() => setRevealed(true)}
                disabled={!predict}
                className="mt-3 px-4 py-2 bg-warn/20 text-warn border border-warn/40 rounded text-sm disabled:opacity-30">
          Reveal what happened
        </button>
      </section>

      {revealed && (
        <section className={`border rounded p-4 ${
          userCorrect ? "bg-ok/10 border-ok/40" : "bg-bad/10 border-bad/40"
        }`}>
          <div className="text-sm">
            Nifty went from <span className="font-mono">{data.nifty_start_close?.toFixed(0)}</span>
            {" → "}<span className="font-mono">{data.nifty_week_end_close?.toFixed(0)}</span>
            {" "}<span className={`font-mono font-bold ${
              change > 0 ? "text-ok" : "text-bad"
            }`}>({change > 0 ? "+" : ""}{change}%)</span>
          </div>
          <div className="text-xs text-muted mt-2">
            5 days after week-end: {data.nifty_5d_after_close?.toFixed(0)} ({data.five_d_change_pct > 0 ? "+" : ""}{data.five_d_change_pct}%)
          </div>
          <div className={`text-sm mt-3 font-semibold ${userCorrect ? "text-ok" : "text-bad"}`}>
            {userCorrect ? "✓ Your prediction was correct." : "✗ Your prediction was off."}
          </div>
        </section>
      )}
    </div>
  );
}
