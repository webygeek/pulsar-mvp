import { useEffect, useState } from "react";
import { api } from "../api";

export default function WeeklyDigest() {
  const [d, setD] = useState<any>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    api.learn.weeklyDigest().then(setD);
  }, []);

  if (!d) return <div className="p-6 text-muted">Loading digest…</div>;

  const copy = () => {
    navigator.clipboard.writeText(d.markdown);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <div className="p-4 space-y-3 max-w-3xl">
      <header className="bg-panel border border-border rounded p-4 flex items-center justify-between">
        <div>
          <h2 className="text-sm font-semibold text-accent">Weekly Digest</h2>
          <div className="text-xs text-muted mt-1">
            {d.period.start} → {d.period.end} · {d.n_events} India events
          </div>
        </div>
        <button onClick={copy}
                className="px-3 py-1 text-xs bg-accent/20 text-accent border border-accent/40 rounded">
          {copied ? "✓ Copied" : "📋 Copy markdown"}
        </button>
      </header>
      <section className="bg-panel border border-border rounded p-4">
        <pre className="text-xs text-text whitespace-pre-wrap font-mono">{d.markdown}</pre>
      </section>
      <div className="text-xs text-muted italic">
        Hook this to email/Telegram by piping <code className="text-text">d.markdown</code> into your bot.
      </div>
    </div>
  );
}
