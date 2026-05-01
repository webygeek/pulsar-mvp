import { useEffect, useState } from "react";
import { api } from "../api";

type Props = { underlying: "NIFTY" | "BANKNIFTY" | "SENSEX" };

export default function Intelligence({ underlying }: Props) {
  const [vix, setVix]             = useState<any>(null);
  const [fiiCash, setFiiCash]     = useState<any>(null);
  const [fiiPos, setFiiPos]       = useState<any>(null);
  const [pcr, setPcr]             = useState<any>(null);
  const [rollover, setRollover]   = useState<any>(null);
  const [corr, setCorr]           = useState<any>(null);
  const [pinRisk, setPinRisk]     = useState<any>(null);
  const [ivCrush, setIvCrush]     = useState<any>(null);
  const [basket, setBasket]       = useState<any>(null);
  const [budget, setBudget]       = useState<any>(null);
  const [heavy, setHeavy]         = useState<any>(null);
  const [usCpi, setUsCpi]         = useState<any>(null);
  const [buildup, setBuildup]     = useState<any>(null);

  useEffect(() => {
    Promise.all([
      api.india.vixRegime().catch(() => null),
      api.india.fiiDiiCash().catch(() => null),
      api.india.fiiPositioning().catch(() => null),
      api.india.pcrExtremes(underlying).catch(() => null),
      api.india.rollover(underlying).catch(() => null),
      api.india.correlation().catch(() => null),
      api.india.pinRisk(underlying).catch(() => null),
      api.india.ivCrush("RBI_MPC", underlying).catch(() => null),
      api.india.bankNiftyRateBasket().catch(() => null),
      api.india.budgetPlaybook(underlying).catch(() => null),
      api.india.resultsHeavyweights().catch(() => null),
      api.india.usCpiToNifty().catch(() => null),
      api.india.oiBuildup(underlying).catch(() => null),
    ]).then(([v, fc, fp, p, ro, co, pr, ic, bk, bd, hv, uc, bu]) => {
      setVix(v); setFiiCash(fc); setFiiPos(fp); setPcr(p); setRollover(ro);
      setCorr(co); setPinRisk(pr); setIvCrush(ic); setBasket(bk); setBudget(bd);
      setHeavy(hv); setUsCpi(uc); setBuildup(bu);
    });
  }, [underlying]);

  return (
    <div className="p-4 grid grid-cols-2 gap-4">

      <Card title={`India VIX — ${vix?.current_regime ?? "…"}`}>
        {vix ? (
          <>
            <div className="text-2xl font-mono">{vix.current_vix?.toFixed(2)}</div>
            <div className="text-xs text-muted mt-1">{vix.trading_bias}</div>
          </>
        ) : <Loading />}
      </Card>

      <Card title="Pin Risk (nearest expiry)">
        {pinRisk?.pin_strike ? (
          <>
            <div className="text-2xl font-mono">{pinRisk.pin_strike}</div>
            <div className="text-xs text-muted mt-1">
              Spot: {pinRisk.current_spot?.toFixed(0)} · distance: {pinRisk.distance_points?.toFixed(0)} pts
            </div>
          </>
        ) : <Loading />}
      </Card>

      <Card title="PCR Extremes (last)">
        {pcr?.series?.length ? (
          <Table
            headers={["Date","PCR","Z","Signal"]}
            rows={pcr.series.slice(0, 6).map((r: any) => [
              r.trade_date,
              Number(r.pcr_oi).toFixed(2),
              Number(r.z_score).toFixed(2),
              <Pill tone={r.signal.includes("contrarian") ? "warn" : "muted"}>{r.signal}</Pill>,
            ])}
          />
        ) : <Loading />}
      </Card>

      <Card title="Rollover">
        {rollover?.series?.length ? (
          <Table
            headers={["Date","Rollover%","3mAvg","Signal"]}
            rows={rollover.series.slice(0, 6).map((r: any) => [
              r.trade_date,
              r.rollover_pct ? `${Number(r.rollover_pct).toFixed(1)}%` : "—",
              r.avg_3m_rollover ? `${Number(r.avg_3m_rollover).toFixed(1)}%` : "—",
              <Pill tone={r.signal?.includes("bias") ? "warn" : "muted"}>{r.signal}</Pill>,
            ])}
          />
        ) : <Loading />}
      </Card>

      <Card title="Nifty ↔ Bank Nifty correlation">
        {corr?.series?.length ? (
          <Table
            headers={["Date","Beta","Z","Signal"]}
            rows={corr.series.slice(0, 6).map((r: any) => [
              r.trade_date,
              Number(r.nifty_bn_beta).toFixed(2),
              Number(r.z_beta).toFixed(2),
              <Pill tone={r.signal === "neutral" ? "muted" : "warn"}>{r.signal}</Pill>,
            ])}
          />
        ) : <Loading />}
      </Card>

      <Card title="IV Crush (RBI MPC)">
        {ivCrush?.median_drop_pct != null ? (
          <>
            <div className="text-xl font-mono">median drop {ivCrush.median_drop_pct}%</div>
            <div className="text-xs text-muted">n={ivCrush.n} past events</div>
          </>
        ) : <div className="text-muted text-xs">Not enough history yet</div>}
      </Card>

      <Card title="FII / DII cash flow (last days)">
        {fiiCash?.flows?.length ? (
          <Table
            headers={["Date","FII (₹cr)","DII (₹cr)"]}
            rows={fiiCash.flows.slice(0, 6).map((r: any) => [
              r.trade_date,
              <Num v={r.fii_net} />, <Num v={r.dii_net} />,
            ])}
          />
        ) : <div className="text-muted text-xs">Run FII/DII ingestor first</div>}
      </Card>

      <Card title="FII F&O positioning (last rows)">
        {fiiPos?.positioning?.length ? (
          <Table
            headers={["Date","Instrument","Long OI","Short OI"]}
            rows={fiiPos.positioning.slice(0, 6).map((r: any) => [
              r.trade_date, r.instrument, r.long_oi, r.short_oi,
            ])}
          />
        ) : <div className="text-muted text-xs">Run FII/DII ingestor first</div>}
      </Card>

      <Card title="Bank Nifty rate-sensitive basket">
        {basket?.basket?.length ? (
          <>
            <div className="text-xs text-muted mb-1">
              {basket.combined_weight_pct}% of Bank Nifty
            </div>
            <Table
              headers={["Symbol","Weight%"]}
              rows={basket.basket.map((r: any) => [r.symbol, Number(r.weight_pct).toFixed(1)])}
            />
          </>
        ) : <Loading />}
      </Card>

      <Card title="Union Budget — next & history">
        {budget ? (
          <>
            <div className="text-xs text-muted">Next:</div>
            <div className="font-mono">
              {budget.next_budget ? new Date(budget.next_budget.release_time_utc).toLocaleDateString("en-IN") : "—"}
            </div>
            <div className="text-xs text-muted mt-2">
              Historical avg day-range: {budget.summary?.avg_spike?.toFixed(0) ?? "—"} pts
              · D+5 hold: {budget.summary?.hold_d5_pct?.toFixed(0) ?? "—"}%
            </div>
          </>
        ) : <Loading />}
      </Card>

      <Card title="Q-Results heavyweights weight">
        {heavy ? (
          <>
            <div className="text-xl font-mono">{heavy.combined_weight_pct}%</div>
            <div className="text-xs text-muted">{heavy.note}</div>
          </>
        ) : <Loading />}
      </Card>

      <Card title="US CPI → Nifty next-day (last 40)">
        {usCpi?.summary ? (
          <>
            <div className="text-xs text-muted">n={usCpi.summary.n}</div>
            <div className="font-mono">
              avg {usCpi.summary.avg_change_pct}% · up {usCpi.summary.up_day_pct}%
            </div>
          </>
        ) : <Loading />}
      </Card>

      <Card title="OI Buildup — latest snapshot" span={2}>
        {buildup?.strikes?.length ? (
          <div className="max-h-48 overflow-auto">
            <Table
              headers={["Strike","Type","ΔPrice%","ΔOI%","Tag"]}
              rows={buildup.strikes.filter((r: any) => r.buildup_tag !== "neutral").slice(0, 20).map((r: any) => [
                r.strike, r.option_type,
                Number(r.d_price_pct).toFixed(2),
                Number(r.d_oi_pct).toFixed(2),
                <Pill tone={r.buildup_tag.includes("buildup") ? "warn" : "ok"}>{r.buildup_tag}</Pill>,
              ])}
            />
          </div>
        ) : <Loading />}
      </Card>

    </div>
  );
}

function Card({ title, span = 1, children }:
  { title: string; span?: 1 | 2; children: React.ReactNode }) {
  return (
    <section className={`bg-panel border border-border rounded p-4 ${span === 2 ? "col-span-2" : ""}`}>
      <h3 className="text-xs uppercase tracking-wider text-muted mb-2">{title}</h3>
      {children}
    </section>
  );
}

function Loading() { return <div className="text-muted text-xs">loading…</div>; }

function Pill({ tone, children }: { tone: "ok" | "warn" | "bad" | "muted"; children: React.ReactNode }) {
  const cls = tone === "ok" ? "bg-ok/20 text-ok border-ok/40" :
              tone === "warn" ? "bg-warn/20 text-warn border-warn/40" :
              tone === "bad" ? "bg-bad/20 text-bad border-bad/40" :
              "bg-border/40 text-muted border-border";
  return <span className={`px-1.5 py-0.5 text-[10px] rounded border ${cls}`}>{children}</span>;
}

function Num({ v }: { v: any }) {
  if (v == null) return <>—</>;
  const n = Number(v);
  return <span className={n > 0 ? "text-ok" : n < 0 ? "text-bad" : "text-muted"}>{n > 0 ? "+" : ""}{n.toFixed(0)}</span>;
}

function Table({ headers, rows }: { headers: string[]; rows: any[][] }) {
  return (
    <table className="w-full text-xs">
      <thead className="text-muted">
        <tr className="border-b border-border">
          {headers.map(h => <th key={h} className="text-left font-normal py-1">{h}</th>)}
        </tr>
      </thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={i} className="border-b border-border/40">
            {r.map((c, j) => <td key={j} className="py-1 font-mono">{c}</td>)}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
