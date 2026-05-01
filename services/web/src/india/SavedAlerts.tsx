import { useEffect, useState } from "react";
import { api } from "../api";

const USER_KEY = "pulsar_user_email";

export default function SavedAlerts() {
  const email = localStorage.getItem(USER_KEY) || "";
  const [scans, setScans] = useState<any[]>([]);
  const [alerts, setAlerts] = useState<any[]>([]);
  const [scanForm, setScanForm] = useState({ name: "", scan_type: "relative_value", params: '{"universe":"nifty200"}' });
  const [alertForm, setAlertForm] = useState({ kind: "price_above", symbol: "RELIANCE", threshold: 3000 });
  const [err, setErr] = useState<string | null>(null);

  const load = async () => {
    if (!email) return;
    try {
      const [s, a] = await Promise.all([
        api.user.listScans(email).catch(() => ({ scans: [] })),
        api.user.listAlerts(email).catch(() => ({ alerts: [] })),
      ]);
      setScans(s.scans || []);
      setAlerts(a.alerts || []);
    } catch (e: any) { setErr(String(e)); }
  };

  useEffect(() => { load(); /* eslint-disable-next-line */ }, [email]);

  if (!email) {
    return <div className="p-6 text-muted">Set email in Portfolio tab first.</div>;
  }

  const saveScan = async () => {
    setErr(null);
    try {
      const params = JSON.parse(scanForm.params);
      await api.user.createScan(email, { name: scanForm.name, scan_type: scanForm.scan_type, params });
      await load();
      setScanForm({ ...scanForm, name: "" });
    } catch (e: any) { setErr(String(e)); }
  };

  const saveAlert = async () => {
    setErr(null);
    try {
      await api.user.createAlert(email, alertForm);
      await load();
    } catch (e: any) { setErr(String(e)); }
  };

  return (
    <div className="p-4 grid grid-cols-2 gap-4">
      {err && <div className="col-span-2 text-bad text-xs">{err}</div>}

      {/* Saved scans */}
      <section className="bg-panel border border-border rounded p-4">
        <h3 className="text-sm font-semibold text-accent mb-3">Saved scans</h3>
        <div className="space-y-2 mb-3 text-xs">
          <input value={scanForm.name} onChange={e => setScanForm({...scanForm, name: e.target.value})}
                 placeholder="Scan name" className="bg-ink border border-border rounded px-2 py-1 w-full" />
          <select value={scanForm.scan_type} onChange={e => setScanForm({...scanForm, scan_type: e.target.value})}
                  className="bg-ink border border-border rounded px-2 py-1 w-full">
            <option value="breakout">breakout</option>
            <option value="crossover">crossover</option>
            <option value="relative_value">relative_value</option>
            <option value="custom">custom</option>
          </select>
          <textarea value={scanForm.params} onChange={e => setScanForm({...scanForm, params: e.target.value})}
                    placeholder='{"universe":"nifty200"}' rows={2}
                    className="bg-ink border border-border rounded px-2 py-1 w-full font-mono" />
          <button onClick={saveScan}
                  className="px-3 py-1 bg-accent/20 text-accent border border-accent/40 rounded">
            Save
          </button>
        </div>
        <div className="space-y-1 max-h-[40vh] overflow-auto">
          {scans.length === 0 ? <div className="text-muted text-xs">No saved scans yet.</div> :
           scans.map((s: any) => (
            <div key={s.scan_id} className="flex items-center justify-between border border-border rounded px-2 py-1 text-xs">
              <div>
                <div className="font-mono">{s.name}</div>
                <div className="text-muted text-[10px]">{s.scan_type}</div>
              </div>
              <div className="flex gap-2">
                <button onClick={async () => {
                  const r = await api.portfolioExt.runSavedScan(email, s.scan_id);
                  const matches = r?.result?.results || r?.result?.candidates || [];
                  console.log("[scan]", r);
                  alert(`Scan "${s.name}": ${matches.length} matches. See console for details.`);
                }} className="text-accent hover:underline">▶ Run</button>
                <button onClick={async () => { await api.user.deleteScan(email, s.scan_id); load(); }}
                        className="text-bad hover:text-red-300">×</button>
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Alerts */}
      <section className="bg-panel border border-border rounded p-4">
        <h3 className="text-sm font-semibold text-accent mb-3">Alert subscriptions</h3>
        <div className="grid grid-cols-3 gap-2 mb-3 text-xs">
          <select value={alertForm.kind} onChange={e => setAlertForm({...alertForm, kind: e.target.value})}
                  className="bg-ink border border-border rounded px-2 py-1">
            <option value="price_above">price_above</option>
            <option value="price_below">price_below</option>
            <option value="exit_tag">exit_tag</option>
            <option value="event_proximity">event_proximity</option>
          </select>
          <input value={alertForm.symbol} onChange={e => setAlertForm({...alertForm, symbol: e.target.value.toUpperCase()})}
                 placeholder="Symbol" className="bg-ink border border-border rounded px-2 py-1" />
          <input type="number" value={alertForm.threshold}
                 onChange={e => setAlertForm({...alertForm, threshold: Number(e.target.value)})}
                 placeholder="Threshold" className="bg-ink border border-border rounded px-2 py-1" />
        </div>
        <button onClick={saveAlert}
                className="px-3 py-1 bg-accent/20 text-accent border border-accent/40 rounded text-xs">
          Add alert
        </button>
        <div className="space-y-1 mt-3 max-h-[40vh] overflow-auto">
          {alerts.length === 0 ? <div className="text-muted text-xs">No alerts.</div> :
           alerts.map((a: any) => (
            <div key={a.sub_id} className="flex items-center justify-between border border-border rounded px-2 py-1 text-xs">
              <div>
                <span className="font-mono">{a.symbol ?? "—"}</span>
                <span className="text-muted ml-2">{a.kind}</span>
                {a.threshold != null && <span className="ml-1 font-mono">@ {a.threshold}</span>}
              </div>
              <div className="flex items-center gap-1">
                <button onClick={async () => { await api.user.toggleAlert(email, a.sub_id, !a.active); load(); }}
                        className={`px-1 rounded ${a.active ? "text-ok" : "text-muted"}`}>
                  {a.active ? "● ON" : "○ OFF"}
                </button>
                <button onClick={async () => { await api.user.deleteAlert(email, a.sub_id); load(); }}
                        className="text-bad hover:text-red-300">×</button>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
