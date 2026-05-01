import { useEffect, useState } from "react";
import { api } from "../api";

const EVENT_TYPES = ["RBI_MPC", "UNION_BUDGET", "IN_CPI", "IN_WPI", "IN_IIP", "IN_GST", "IN_GDP"];
const USER_KEY = "pulsar_user_email";

export default function DecisionHelper() {
  const [event, setEvent] = useState("RBI_MPC");
  const [regime, setRegime] = useState("ALL");
  const [surprise, setSurprise] = useState<number>(99);
  const [sectors, setSectors] = useState<any[]>([]);
  const [leaderboard, setLeaderboard] = useState<any[]>([]);
  const [analog, setAnalog] = useState<any>(null);
  const [clusters, setClusters] = useState<any>(null);
  const [calendar, setCalendar] = useState<any>(null);
  const [stance, setStance] = useState<any>(null);
  const [voteSplit, setVoteSplit] = useState<any>(null);
  const email = localStorage.getItem(USER_KEY) || "";

  useEffect(() => {
    Promise.all([
      api.decision.eventSectorWinners(event, regime, surprise).then(r => r.sectors || []),
      api.decision.eventStockLeaderboard(event, regime, surprise).then(r => r.stocks || []),
      api.decision.similarSetup(event, regime, surprise === 99 ? 99 : (surprise === 1 ? 1 : -1)).catch(() => null),
    ]).then(([s, l, a]) => {
      setSectors(s); setLeaderboard(l); setAnalog(a);
    });
  }, [event, regime, surprise]);

  useEffect(() => {
    api.decision.catalystClusters(10).then(setClusters);
    api.decision.stanceChanges(30).then(setStance).catch(() => setStance(null));
    api.decision.voteSplitImpact("BANKNIFTY").then(setVoteSplit).catch(() => setVoteSplit(null));
    if (email) {
      api.decision.portfolioEventCalendar(email, 60).then(setCalendar).catch(() => setCalendar(null));
    }
  }, [email]);

  return (
    <div className="p-4 space-y-4">
      {/* Controls */}
      <section className="bg-panel border border-border rounded p-3 flex items-center gap-3 flex-wrap text-sm">
        <label>
          <span className="text-muted text-xs mr-1">Event</span>
          <select value={event} onChange={e => setEvent(e.target.value)}
                  className="bg-ink border border-border rounded px-2 py-1">
            {EVENT_TYPES.map(t => <option key={t} value={t}>{t}</option>)}
          </select>
        </label>
        <label>
          <span className="text-muted text-xs mr-1">RBI regime</span>
          <select value={regime} onChange={e => setRegime(e.target.value)}
                  className="bg-ink border border-border rounded px-2 py-1">
            {["ALL", "hiking", "cutting", "hold"].map(r => <option key={r} value={r}>{r}</option>)}
          </select>
        </label>
        <label>
          <span className="text-muted text-xs mr-1">Surprise</span>
          <select value={surprise} onChange={e => setSurprise(Number(e.target.value))}
                  className="bg-ink border border-border rounded px-2 py-1">
            <option value={99}>all</option>
            <option value={1}>beat (+)</option>
            <option value={-1}>miss (−)</option>
            <option value={0}>inline</option>
          </select>
        </label>
      </section>

      <div className="grid grid-cols-2 gap-4">
        {/* Sector winners */}
        <section className="bg-panel border border-border rounded p-4">
          <h3 className="text-sm font-semibold text-accent mb-2">
            Sector winners · {event} · {regime} · {surprise === 99 ? "any" : surprise > 0 ? "beat" : surprise < 0 ? "miss" : "inline"}
          </h3>
          {sectors.length === 0 ? <div className="text-muted text-xs">No history matches this filter.</div> : (
            <table className="w-full text-xs">
              <thead className="text-muted"><tr className="border-b border-border">
                <th className="text-left p-1">Sector</th><th className="text-left p-1">N</th>
                <th className="text-left p-1">Avg%</th><th className="text-left p-1">Up%</th>
              </tr></thead>
              <tbody>
                {sectors.slice(0, 12).map((s: any) => (
                  <tr key={s.sector} className="border-b border-border/40">
                    <td className="p-1">{s.sector}</td>
                    <td className="p-1 font-mono">{s.n_samples}</td>
                    <td className={`p-1 font-mono ${Number(s.avg_return_pct) > 0 ? "text-ok" : "text-bad"}`}>
                      {Number(s.avg_return_pct) > 0 ? "+" : ""}{Number(s.avg_return_pct).toFixed(2)}%
                    </td>
                    <td className="p-1 font-mono">{Number(s.up_rate_pct).toFixed(0)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>

        {/* Stock leaderboard by conviction */}
        <section className="bg-panel border border-border rounded p-4">
          <h3 className="text-sm font-semibold text-accent mb-2">Top conviction stocks</h3>
          {leaderboard.length === 0 ? <div className="text-muted text-xs">No matches.</div> : (
            <table className="w-full text-xs">
              <thead className="text-muted"><tr className="border-b border-border">
                <th className="text-left p-1">Symbol</th><th className="text-left p-1">Sector</th>
                <th className="text-left p-1">N</th><th className="text-left p-1">Avg%</th>
                <th className="text-left p-1">Up%</th><th className="text-left p-1">Conv</th>
              </tr></thead>
              <tbody>
                {leaderboard.slice(0, 15).map((s: any) => (
                  <tr key={s.symbol} className="border-b border-border/40">
                    <td className="p-1 font-mono">{s.symbol}</td>
                    <td className="p-1 text-muted text-[11px]">{s.sector ?? "—"}</td>
                    <td className="p-1 font-mono">{s.n_samples}</td>
                    <td className={`p-1 font-mono ${Number(s.avg_return_pct) > 0 ? "text-ok" : "text-bad"}`}>
                      {Number(s.avg_return_pct) > 0 ? "+" : ""}{Number(s.avg_return_pct).toFixed(2)}%
                    </td>
                    <td className="p-1 font-mono">{Number(s.up_rate_pct).toFixed(0)}%</td>
                    <td className={`p-1 font-mono ${Number(s.conviction_score) >= 60 ? "text-ok" : Number(s.conviction_score) >= 30 ? "text-warn" : "text-muted"}`}>
                      {Number(s.conviction_score).toFixed(0)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </div>

      {/* Similar-setup analog */}
      <section className="bg-panel border border-border rounded p-4">
        <h3 className="text-sm font-semibold text-accent mb-2">Similar-setup analog finder</h3>
        {analog?.n ? (
          <>
            <div className="text-sm">
              {analog.n} analogs · median Nifty 5d return:{" "}
              <span className={`font-mono ${
                (analog.median_5d_return_pct ?? 0) > 0 ? "text-ok" : "text-bad"
              }`}>
                {analog.median_5d_return_pct > 0 ? "+" : ""}{analog.median_5d_return_pct}%
              </span> · up rate {analog.up_rate_pct}%
            </div>
            <div className="mt-2 max-h-48 overflow-auto">
              <table className="w-full text-xs">
                <thead className="text-muted">
                  <tr className="border-b border-border">
                    <th className="text-left p-1">Date</th><th className="text-left p-1">Regime</th>
                    <th className="text-left p-1">σ bucket</th><th className="text-left p-1">5d return</th>
                  </tr>
                </thead>
                <tbody>
                  {analog.analogs.map((e: any, i: number) => (
                    <tr key={i} className="border-b border-border/40">
                      <td className="p-1 font-mono">{e.release_date}</td>
                      <td className="p-1">{e.regime}</td>
                      <td className="p-1 font-mono">{e.surprise_bucket > 0 ? "+" : ""}{e.surprise_bucket}σ</td>
                      <td className={`p-1 font-mono ${
                        (e.nifty_5d_return_pct ?? 0) > 0 ? "text-ok" : "text-bad"
                      }`}>
                        {e.nifty_5d_return_pct != null ? (e.nifty_5d_return_pct > 0 ? "+" : "") + e.nifty_5d_return_pct + "%" : "—"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : <div className="text-muted text-xs">No analogs yet.</div>}
      </section>

      {/* Portfolio event calendar + catalyst clusters */}
      <div className="grid grid-cols-2 gap-4">
        <section className="bg-panel border border-border rounded p-4">
          <h3 className="text-sm font-semibold text-accent mb-2">Portfolio event calendar (next 60d)</h3>
          {!email ? <div className="text-muted text-xs">Set email in Portfolio tab first.</div> :
           !calendar ? <Loading /> : (
            <>
              <div className="text-xs text-muted mb-2">
                {calendar.holdings_count} holdings · {calendar.macro_events?.length ?? 0} macro events · {calendar.results?.length ?? 0} results
              </div>
              <div className="max-h-56 overflow-auto">
                <table className="w-full text-xs">
                  <thead className="text-muted"><tr className="border-b border-border">
                    <th className="text-left p-1">Date</th><th className="text-left p-1">Type</th>
                    <th className="text-left p-1">Expected move</th>
                  </tr></thead>
                  <tbody>
                    {calendar.macro_events?.slice(0, 15).map((e: any, i: number) => (
                      <tr key={i} className="border-b border-border/40">
                        <td className="p-1 font-mono">{new Date(e.release_time_utc).toLocaleDateString("en-IN")}</td>
                        <td className="p-1">{e.event_type}</td>
                        <td className={`p-1 font-mono ${
                          (e.expected_portfolio_move_pct ?? 0) > 0 ? "text-ok" : (e.expected_portfolio_move_pct ?? 0) < 0 ? "text-bad" : "text-muted"
                        }`}>
                          {e.expected_portfolio_move_pct != null ? (e.expected_portfolio_move_pct > 0 ? "+" : "") + e.expected_portfolio_move_pct + "%" : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </section>

        <section className="bg-panel border border-border rounded p-4">
          <h3 className="text-sm font-semibold text-accent mb-2">Catalyst clusters (2+ events in 10d)</h3>
          {!clusters ? <Loading /> :
           clusters.clusters.length === 0 ? <div className="text-muted text-xs">No clusters in window.</div> : (
            <div className="space-y-2 max-h-56 overflow-auto">
              {clusters.clusters.slice(0, 8).map((c: any, i: number) => (
                <div key={i} className="border border-border rounded p-2 text-xs">
                  <div className="font-mono">{c.start} — {c.count} events</div>
                  <div className="text-muted mt-1">
                    {c.events.map((e: any) => `${e.type} (${e.date})`).join(", ")}
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      <div className="grid grid-cols-2 gap-4">
        <section className="bg-panel border border-border rounded p-4">
          <h3 className="text-sm font-semibold text-accent mb-2">RBI stance-change reaction (30d)</h3>
          {!stance ? <Loading /> : stance.winners?.length ? (
            <>
              <div className="text-xs text-muted mb-2">
                {stance.stance_changes?.length} historical stance changes detected
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <div className="text-[10px] uppercase text-ok mb-1">Winners</div>
                  {stance.winners.slice(0, 6).map((s: any) => (
                    <div key={s.symbol} className="flex justify-between text-xs">
                      <span className="font-mono">{s.symbol}</span>
                      <span className="font-mono text-ok">+{s.avg_return_pct}% ({s.n_changes}n)</span>
                    </div>
                  ))}
                </div>
                <div>
                  <div className="text-[10px] uppercase text-bad mb-1">Losers</div>
                  {stance.losers?.slice(0, 6).map((s: any) => (
                    <div key={s.symbol} className="flex justify-between text-xs">
                      <span className="font-mono">{s.symbol}</span>
                      <span className="font-mono text-bad">{s.avg_return_pct}% ({s.n_changes}n)</span>
                    </div>
                  ))}
                </div>
              </div>
            </>
          ) : <div className="text-muted text-xs">No stance changes in window.</div>}
        </section>

        <section className="bg-panel border border-border rounded p-4">
          <h3 className="text-sm font-semibold text-accent mb-2">Vote-split impact · Bank Nifty</h3>
          {!voteSplit ? <Loading /> : voteSplit.by_vote_split?.length ? (
            <table className="w-full text-xs">
              <thead className="text-muted">
                <tr className="border-b border-border">
                  <th className="text-left p-1">Split</th>
                  <th className="text-left p-1">N</th>
                  <th className="text-left p-1">Range</th>
                  <th className="text-left p-1">D+3 hold</th>
                  <th className="text-left p-1">Avg DD</th>
                </tr>
              </thead>
              <tbody>
                {voteSplit.by_vote_split.map((r: any) => (
                  <tr key={r.vote_split} className="border-b border-border/40">
                    <td className="p-1 font-mono">{r.vote_split}</td>
                    <td className="p-1 font-mono">{r.n}</td>
                    <td className="p-1 font-mono">{r.avg_range != null ? Number(r.avg_range).toFixed(0) : "—"}</td>
                    <td className="p-1 font-mono">{r.hold_d3_pct != null ? `${Number(r.hold_d3_pct).toFixed(0)}%` : "—"}</td>
                    <td className="p-1 font-mono">{r.avg_dd != null ? Number(r.avg_dd).toFixed(0) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <div className="text-muted text-xs">No vote-split history.</div>}
        </section>
      </div>
    </div>
  );
}

function Loading() { return <div className="text-muted text-xs">loading…</div>; }
