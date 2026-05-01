import { useEffect, useState } from "react";
import { api } from "../api";
import TermLink from "./TermLink";

export default function MacroLens() {
  const [realY, setRealY]     = useState<any>(null);
  const [erp, setErp]         = useState<any>(null);
  const [taylor, setTaylor]   = useState<any>(null);
  const [wpiCpi, setWpiCpi]   = useState<any>(null);
  const [iip, setIip]         = useState<any>(null);
  const [fiscal, setFiscal]   = useState<any>(null);
  const [gst, setGst]         = useState<any>(null);
  const [fedRbi, setFedRbi]   = useState<any>(null);
  const [regime, setRegime]   = useState<any>(null);
  const [cpiPct, setCpiPct]   = useState<any>(null);
  const [wpiPct, setWpiPct]   = useState<any>(null);
  const [yc, setYc]           = useState<any>(null);
  const [outputGap, setOutputGap] = useState<any>(null);

  useEffect(() => {
    Promise.all([
      api.macro.realYield().catch(() => null),
      api.macro.erp().catch(() => null),
      api.macro.taylorRule().catch(() => null),
      api.macro.wpiCpiLead().catch(() => null),
      api.macro.iipMomentum().catch(() => null),
      api.macro.fiscalImpulse().catch(() => null),
      api.macro.gstTrajectory().catch(() => null),
      api.macro.fedRbiDivergence().catch(() => null),
      api.macro.crossAssetRegime().catch(() => null),
      api.macro.surprisePercentile("IN_CPI").catch(() => null),
      api.macro.surprisePercentile("IN_WPI").catch(() => null),
      fetch(`/api/macro/yield-curve`).then(r => r.json()).catch(() => null),
      api.portfolioExt.outputGap().catch(() => null),
    ]).then(([r, e, t, w, i, f, g, fr, rg, cp, wp, ycv, og]) => {
      setRealY(r); setErp(e); setTaylor(t); setWpiCpi(w); setIip(i);
      setFiscal(f); setGst(g); setFedRbi(fr); setRegime(rg);
      setCpiPct(cp); setWpiPct(wp); setYc(ycv); setOutputGap(og);
    });
  }, []);

  return (
    <div className="p-4 grid grid-cols-2 gap-4">

      <Card title="Cross-Asset Regime">
        {regime ? (
          <>
            <div className={`text-xl font-mono ${
              regime.regime === "risk_on" ? "text-ok" :
              regime.regime === "risk_off" ? "text-bad" : "text-warn"
            }`}>{regime.regime?.toUpperCase()}</div>
            <div className="text-xs text-muted mt-1">
              Nifty 21d: {regime.nifty_return_21d_pct?.toFixed(2)}% · breadth: {regime.sector_breadth_21d_pct?.toFixed(3)}%
            </div>
          </>
        ) : <Loading />}
      </Card>

      <Card title={<TermLink slug="taylor_rule">Taylor Rule (India)</TermLink>}>
        {taylor ? (
          <>
            <div className="text-sm">
              Fair repo: <span className="font-mono">{taylor.fair_repo_pct}%</span> ·
              Actual: <span className="font-mono">{taylor.current_repo}%</span>
            </div>
            <div className={`mt-1 font-mono ${
              taylor.rbi_stance_vs_rule === "hawkish" ? "text-bad" :
              taylor.rbi_stance_vs_rule === "dovish" ? "text-ok" : "text-muted"
            }`}>
              RBI vs rule: {taylor.rbi_stance_vs_rule} ({taylor.actual_minus_fair > 0 ? "+" : ""}{taylor.actual_minus_fair})
            </div>
          </>
        ) : <Loading />}
      </Card>

      <Card title={<TermLink slug="real_yield">Real Yield</TermLink>}>
        {realY?.india ? (
          <div className="grid grid-cols-2 gap-2 text-sm">
            <Tile label="India real" value={realY.india.real_yield?.toFixed(2) ?? "—"} note={realY.india.regime} />
            <Tile label="US real"    value={realY.us.real_yield?.toFixed(2) ?? "—"}    note={realY.us.regime} />
          </div>
        ) : <Loading />}
      </Card>

      <Card title={<TermLink slug="erp">Equity Risk Premium</TermLink>}>
        {erp ? (
          <>
            <div className="text-sm">Earnings yield: <span className="font-mono">{erp.earnings_yield_pct}%</span></div>
            <div className="text-xs text-muted">US 10Y: {erp.us_10y_yield_pct?.toFixed(2)}% · ERP vs US: {erp.erp_vs_us_10y}</div>
            <div className="text-xs text-muted">India repo: {erp.india_repo_pct}% · ERP vs repo: {erp.erp_vs_india_repo}</div>
            <div className={`mt-1 font-mono text-sm ${
              erp.verdict_india === "equity_attractive" ? "text-ok" :
              erp.verdict_india === "bond_preferred" ? "text-bad" : "text-muted"
            }`}>{erp.verdict_india}</div>
          </>
        ) : <Loading />}
      </Card>

      <Card title={<><TermLink slug="in_wpi">WPI</TermLink> → <TermLink slug="in_cpi">CPI</TermLink> Lead</>}>
        {wpiCpi?.correlation != null ? (
          <>
            <div className="text-sm">
              Correlation: <span className="font-mono">{wpiCpi.correlation}</span>
              ({wpiCpi.n_pairs} pairs)
            </div>
            <div className="text-xs text-muted mt-1">{wpiCpi.interpretation}</div>
          </>
        ) : <Loading />}
      </Card>

      <Card title={<><TermLink slug="in_iip">IIP</TermLink> Momentum</>}>
        {iip?.mom_3m != null ? (
          <>
            <div className="text-xl font-mono">{iip.mom_3m}%</div>
            <div className={`text-xs ${
              iip.direction === "rising" ? "text-ok" :
              iip.direction === "falling" ? "text-bad" : "text-muted"
            }`}>{iip.direction} (prior: {iip.mom_prior_3m}%)</div>
          </>
        ) : <Loading />}
      </Card>

      <Card title="Fiscal Impulse">
        {fiscal?.latest ? (
          <>
            <div className="text-sm">Capex Δ: <span className={`font-mono ${
              (fiscal.latest.capex_delta_pct ?? 0) > 0 ? "text-ok" : "text-bad"
            }`}>{fiscal.latest.capex_delta_pct?.toFixed(1)}%</span></div>
            <div className="text-xs text-muted">Deficit: {fiscal.latest.fiscal_deficit_pct}%</div>
            <div className={`mt-1 font-mono text-sm ${
              fiscal.latest.stance === "stimulative" ? "text-ok" :
              fiscal.latest.stance === "contractionary" ? "text-bad" : "text-muted"
            }`}>{fiscal.latest.stance}</div>
          </>
        ) : <Loading />}
      </Card>

      <Card title="GST Trajectory">
        {gst?.yoy_growth_pct != null ? (
          <>
            <div className="text-xl font-mono">{gst.yoy_growth_pct}% YoY</div>
            <div className={`text-xs ${
              gst.regime === "strong" ? "text-ok" :
              gst.regime === "weak" ? "text-bad" : "text-muted"
            }`}>latest: ₹{(gst.latest / 1e5).toFixed(2)}L cr · regime: {gst.regime}</div>
          </>
        ) : <Loading />}
      </Card>

      <Card title="Fed-RBI Rate Gap">
        {fedRbi?.latest_gap_pct != null ? (
          <>
            <div className="text-xl font-mono">{fedRbi.latest_gap_pct > 0 ? "+" : ""}{fedRbi.latest_gap_pct}%</div>
            <div className="text-xs text-muted mt-1">{fedRbi.interpretation}</div>
          </>
        ) : <Loading />}
      </Card>

      <Card title="Surprise Percentile — India CPI">
        {cpiPct ? <SurpriseCard data={cpiPct} /> : <Loading />}
      </Card>

      <Card title="Surprise Percentile — India WPI">
        {wpiPct ? <SurpriseCard data={wpiPct} /> : <Loading />}
      </Card>

      <Card title={<TermLink slug="output_gap">Output Gap (IIP-derived)</TermLink>}>
        {outputGap?.latest_gap_pct != null ? (
          <>
            <div className={`text-xl font-mono ${
              outputGap.latest_gap_pct > 1 ? "text-bad" :
              outputGap.latest_gap_pct < -1 ? "text-ok" : "text-muted"
            }`}>{outputGap.latest_gap_pct > 0 ? "+" : ""}{outputGap.latest_gap_pct}%</div>
            <div className="text-xs text-muted mt-1">{outputGap.regime}</div>
            <div className="text-[10px] text-muted mt-1">{outputGap.interpretation}</div>
          </>
        ) : <Loading />}
      </Card>

      <Card title={<TermLink slug="yield_curve">US Yield Curve (10Y−2Y)</TermLink>}>
        {yc?.spread_pct != null ? (
          <>
            <div className={`text-xl font-mono ${
              yc.spread_pct < 0 ? "text-bad" : yc.spread_pct < 0.5 ? "text-warn" : "text-ok"
            }`}>{yc.spread_pct > 0 ? "+" : ""}{yc.spread_pct}%</div>
            <div className="text-xs text-muted mt-1">
              10Y: {yc.yield_10y}% · 2Y: {yc.yield_2y}% · regime: <span className="text-text">{yc.regime}</span>
            </div>
            <div className={`mt-1 font-mono text-sm ${
              yc.p_recession_12m_pct > 40 ? "text-bad" :
              yc.p_recession_12m_pct > 20 ? "text-warn" : "text-ok"
            }`}>
              P(recession 12m): {yc.p_recession_12m_pct}%
            </div>
          </>
        ) : <Loading />}
      </Card>

    </div>
  );
}

function SurpriseCard({ data }: { data: any }) {
  if (!data || data.latest_actual == null) return <div className="text-muted text-xs">No data</div>;
  const color =
    data.extreme === "high" ? "text-bad" :
    data.extreme === "elevated" ? "text-warn" : "text-muted";
  return (
    <>
      <div className="text-sm">
        Actual: <span className="font-mono">{data.latest_actual?.toFixed(2)}%</span> ·
        Surprise: <span className={`font-mono ${color}`}>{data.latest_surprise_raw > 0 ? "+" : ""}{data.latest_surprise_raw?.toFixed(2)}</span>
      </div>
      <div className={`mt-1 text-xs ${color}`}>
        {data.percentile?.toFixed(0)}th percentile · {data.extreme?.toUpperCase()}
      </div>
    </>
  );
}

function Card({ title, children }: { title: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="bg-panel border border-border rounded p-4">
      <h3 className="text-xs uppercase tracking-wider text-muted mb-2">{title}</h3>
      {children}
    </section>
  );
}

function Tile({ label, value, note }: { label: string; value: string | number; note?: string }) {
  return (
    <div className="border border-border rounded p-2">
      <div className="text-[10px] uppercase text-muted tracking-wider">{label}</div>
      <div className="font-mono">{value}</div>
      {note && <div className="text-[10px] text-muted mt-0.5">{note}</div>}
    </div>
  );
}

function Loading() { return <div className="text-muted text-xs">loading…</div>; }
