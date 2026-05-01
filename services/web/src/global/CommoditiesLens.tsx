import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import CommoditiesGuide from "./CommoditiesGuide";

type Instrument = {
  symbol: string;
  display_name: string;
  asset_class: string;
  reaction_unit: string;
  fred_series_id?: string;
};

const EVENT_MENU: { key: string; label: string; group: string }[] = [
  { key: "CORE_CPI",            label: "US Core CPI",        group: "Macro" },
  { key: "CPI",                 label: "US CPI",             group: "Macro" },
  { key: "NFP",                 label: "US Non-Farm Payrolls", group: "Macro" },
  { key: "FED_FUNDS",           label: "Fed Funds",          group: "Macro" },
  { key: "PCE",                 label: "US PCE",             group: "Macro" },
  { key: "CORE_PCE",            label: "US Core PCE",        group: "Macro" },
  { key: "GDP",                 label: "US GDP",             group: "Macro" },
  { key: "EIA_CRUDE_STOCKS",    label: "EIA Crude Stocks",   group: "Supply" },
  { key: "EIA_GASOLINE_STOCKS", label: "EIA Gasoline Stocks", group: "Supply" },
  { key: "EIA_NATGAS_STORAGE",  label: "EIA NatGas Storage", group: "Supply" },
  { key: "OPEC_DECISION",       label: "OPEC Decision",      group: "Supply" },
  { key: "CN_PMI",              label: "China Mfg PMI",      group: "China Demand" },
  { key: "CN_CPI",              label: "China CPI",          group: "China Demand" },
  { key: "CN_IP",               label: "China Industrial Prod.", group: "China Demand" },
];

export default function CommoditiesLens() {
  const [instruments, setInstruments] = useState<Instrument[]>([]);
  const [coverage, setCoverage]       = useState<any[]>([]);
  const [china, setChina]             = useState<any>(null);
  const [validation, setValidation]   = useState<any>(null);
  const [selectedEvent, setSelectedEvent] = useState<string>("CORE_CPI");
  const [selectedInst, setSelectedInst]   = useState<string>("GOLD");
  const [summary, setSummary]         = useState<any>(null);
  const [byRegime, setByRegime]       = useState<any[]>([]);
  const [byInstrument, setByInstrument] = useState<any[]>([]);
  const [showGuide, setShowGuide]     = useState(false);

  useEffect(() => {
    api.commodities.instruments().then(setInstruments).catch(() => setInstruments([]));
    api.commodities.eventsByType().then(setCoverage).catch(() => setCoverage([]));
    api.commodities.chinaMacro().then(setChina).catch(() => setChina(null));
    api.commodities.validation().then(setValidation).catch(() => setValidation(null));
  }, []);

  useEffect(() => {
    if (!selectedEvent || !selectedInst) return;
    api.commodities.summary(selectedEvent, selectedInst).then(setSummary).catch(() => setSummary(null));
    api.commodities.byRegime(selectedEvent, selectedInst).then(setByRegime).catch(() => setByRegime([]));
    api.commodities.byInstrument(selectedEvent).then(setByInstrument).catch(() => setByInstrument([]));
  }, [selectedEvent, selectedInst]);

  const coverageByEvent = useMemo(() => {
    const m: Record<string, number> = {};
    coverage.forEach((r: any) => { m[r.event_type] = r.n; });
    return m;
  }, [coverage]);

  return (
    <div className="flex flex-col h-full overflow-auto">
      {showGuide && <CommoditiesGuide onClose={() => setShowGuide(false)} />}
      <div className="flex items-center justify-between px-4 pt-3 pb-1">
        <div className="text-xs text-muted">
          Daily-window reactions across 6 commodities. First time here?
        </div>
        <button
          onClick={() => setShowGuide(true)}
          className="px-2 py-1 text-xs rounded border border-accent/40 text-accent hover:bg-accent/20"
        >
          ? How to use this tab
        </button>
      </div>
      <div className="grid grid-cols-12 gap-4 p-4">

        {/* Event picker */}
        <section className="col-span-3 bg-panel border border-border rounded p-3">
          <h3 className="text-xs uppercase tracking-wider text-muted mb-2">Event</h3>
          {["Macro", "Supply", "China Demand"].map(group => (
            <div key={group} className="mb-3">
              <div className="text-[10px] text-muted uppercase tracking-wider mb-1">{group}</div>
              {EVENT_MENU.filter(e => e.group === group).map(e => (
                <button
                  key={e.key}
                  onClick={() => setSelectedEvent(e.key)}
                  className={`w-full text-left px-2 py-1 text-sm rounded mb-0.5 flex justify-between ${
                    selectedEvent === e.key
                      ? "bg-accent/20 text-accent border border-accent/40"
                      : "text-text hover:bg-border/40"
                  }`}
                >
                  <span>{e.label}</span>
                  <span className="text-[10px] text-muted font-mono">{coverageByEvent[e.key] ?? 0}</span>
                </button>
              ))}
            </div>
          ))}
        </section>

        {/* Instrument picker + summary */}
        <section className="col-span-9 flex flex-col gap-4">
          <div className="bg-panel border border-border rounded p-3">
            <h3 className="text-xs uppercase tracking-wider text-muted mb-2">Instrument</h3>
            <div className="flex flex-wrap gap-2">
              {instruments.map(inst => (
                <button
                  key={inst.symbol}
                  onClick={() => setSelectedInst(inst.symbol)}
                  className={`px-3 py-1 text-sm rounded ${
                    selectedInst === inst.symbol
                      ? "bg-accent/20 text-accent border border-accent/40"
                      : "text-muted hover:text-text hover:bg-border/40"
                  }`}
                >
                  {inst.symbol}
                  <span className="ml-1 text-[10px] text-muted">{inst.asset_class}</span>
                </button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-3 gap-4">
            <Card title="Summary">
              {summary ? (
                <div className="text-sm space-y-1">
                  <div>Samples: <span className="font-mono">{summary.sample_size ?? 0}</span></div>
                  <div>Avg D1 move: <span className={`font-mono ${
                    (summary.avg_d1_move_pct ?? 0) > 0 ? "text-ok" : "text-bad"
                  }`}>{fmtPct(summary.avg_d1_move_pct)}</span></div>
                  <div>Avg D5 move: <span className={`font-mono ${
                    (summary.avg_d5_move_pct ?? 0) > 0 ? "text-ok" : "text-bad"
                  }`}>{fmtPct(summary.avg_d5_move_pct)}</span></div>
                  <div>Avg |D1|: <span className="font-mono">{fmtPct(summary.avg_abs_d1_pct)}</span></div>
                  <div>D1 hold: <span className="font-mono">{fmtPct(summary.hold_d1_pct, true)}</span></div>
                  <div>D5 hold: <span className="font-mono">{fmtPct(summary.hold_d5_pct, true)}</span></div>
                  <div>Max DD: <span className="font-mono text-bad">{fmtPct(summary.avg_max_dd_pct, true)}</span></div>
                </div>
              ) : <Loading />}
            </Card>

            <Card title="By Fed Regime">
              {byRegime.length ? (
                <table className="w-full text-xs">
                  <thead>
                    <tr className="text-muted">
                      <th className="text-left">Regime</th>
                      <th className="text-right">n</th>
                      <th className="text-right">D1%</th>
                      <th className="text-right">D5%</th>
                      <th className="text-right">Hold5</th>
                    </tr>
                  </thead>
                  <tbody>
                    {byRegime.map((r, i) => (
                      <tr key={i} className="border-t border-border">
                        <td className="py-1">{r.regime}</td>
                        <td className="text-right font-mono">{r.n}</td>
                        <td className={`text-right font-mono ${
                          (r.avg_d1_move_pct ?? 0) > 0 ? "text-ok" : "text-bad"
                        }`}>{fmtPct(r.avg_d1_move_pct)}</td>
                        <td className={`text-right font-mono ${
                          (r.avg_d5_move_pct ?? 0) > 0 ? "text-ok" : "text-bad"
                        }`}>{fmtPct(r.avg_d5_move_pct)}</td>
                        <td className="text-right font-mono">{fmtPct(r.hold_d5_pct, true)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : <Loading />}
            </Card>

            <Card title="Cross-Instrument (same event)">
              {byInstrument.length ? (
                <table className="w-full text-xs">
                  <thead>
                    <tr className="text-muted">
                      <th className="text-left">Inst</th>
                      <th className="text-right">n</th>
                      <th className="text-right">|D1|%</th>
                      <th className="text-right">D5%</th>
                    </tr>
                  </thead>
                  <tbody>
                    {byInstrument.map((r, i) => (
                      <tr key={i} className="border-t border-border">
                        <td className="py-1 font-mono">{r.instrument}</td>
                        <td className="text-right font-mono">{r.n}</td>
                        <td className="text-right font-mono">{fmtPct(r.avg_abs_d1_pct)}</td>
                        <td className={`text-right font-mono ${
                          (r.avg_d5_move_pct ?? 0) > 0 ? "text-ok" : "text-bad"
                        }`}>{fmtPct(r.avg_d5_move_pct)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : <Loading />}
            </Card>
          </div>

          <div className="grid grid-cols-3 gap-4">
            <Card title="Validation — WTI × OPEC by Decision">
              {validation?.wti_opec_by_decision?.length ? (
                <table className="w-full text-xs">
                  <thead>
                    <tr className="text-muted">
                      <th className="text-left">Decision</th>
                      <th className="text-right">n</th>
                      <th className="text-right">D1%</th>
                      <th className="text-right">D5%</th>
                      <th className="text-right">|D1|%</th>
                    </tr>
                  </thead>
                  <tbody>
                    {validation.wti_opec_by_decision.map((r: any, i: number) => (
                      <tr key={i} className="border-t border-border">
                        <td className="py-1">{r.decision}</td>
                        <td className="text-right font-mono">{r.n}</td>
                        <td className={`text-right font-mono ${
                          (r.avg_d1_move_pct ?? 0) > 0 ? "text-ok" : "text-bad"
                        }`}>{fmtPct(r.avg_d1_move_pct)}</td>
                        <td className={`text-right font-mono ${
                          (r.avg_d5_move_pct ?? 0) > 0 ? "text-ok" : "text-bad"
                        }`}>{fmtPct(r.avg_d5_move_pct)}</td>
                        <td className="text-right font-mono">{fmtPct(r.avg_abs_d1_pct, true)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : <Loading />}
            </Card>

            <Card title="Validation — GOLD × CORE_CPI by Fed Regime">
              {validation?.gold_cpi_by_regime?.length ? (
                <table className="w-full text-xs">
                  <thead>
                    <tr className="text-muted">
                      <th className="text-left">Regime</th>
                      <th className="text-right">n</th>
                      <th className="text-right">D1%</th>
                      <th className="text-right">D5%</th>
                    </tr>
                  </thead>
                  <tbody>
                    {validation.gold_cpi_by_regime.map((r: any, i: number) => (
                      <tr key={i} className="border-t border-border">
                        <td className="py-1">{r.regime}</td>
                        <td className="text-right font-mono">{r.n}</td>
                        <td className={`text-right font-mono ${
                          (r.avg_d1_move_pct ?? 0) > 0 ? "text-ok" : "text-bad"
                        }`}>{fmtPct(r.avg_d1_move_pct)}</td>
                        <td className={`text-right font-mono ${
                          (r.avg_d5_move_pct ?? 0) > 0 ? "text-ok" : "text-bad"
                        }`}>{fmtPct(r.avg_d5_move_pct)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : <Loading />}
            </Card>

            <Card title="Validation — WTI × EIA_CRUDE by Surprise">
              {validation?.wti_eia_by_surprise?.length ? (
                <table className="w-full text-xs">
                  <thead>
                    <tr className="text-muted">
                      <th className="text-left">Bucket</th>
                      <th className="text-right">n</th>
                      <th className="text-right">D1%</th>
                      <th className="text-right">D5%</th>
                    </tr>
                  </thead>
                  <tbody>
                    {validation.wti_eia_by_surprise.map((r: any, i: number) => (
                      <tr key={i} className="border-t border-border">
                        <td className="py-1">{r.surprise_bucket}</td>
                        <td className="text-right font-mono">{r.n}</td>
                        <td className={`text-right font-mono ${
                          (r.avg_d1_move_pct ?? 0) > 0 ? "text-ok" : "text-bad"
                        }`}>{fmtPct(r.avg_d1_move_pct)}</td>
                        <td className={`text-right font-mono ${
                          (r.avg_d5_move_pct ?? 0) > 0 ? "text-ok" : "text-bad"
                        }`}>{fmtPct(r.avg_d5_move_pct)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : <Loading />}
            </Card>
          </div>

          <Card title="China Demand Snapshot">
            {china?.latest ? (
              <div className="grid grid-cols-4 gap-2 text-sm">
                <Tile label="Mfg PMI"   value={fmtNum(china.latest.pmi_mfg)}      note={china.verdict} />
                <Tile label="CPI YoY"   value={fmtPct(china.latest.cpi_yoy, true)} />
                <Tile label="Ind.Prod." value={fmtPct(china.latest.ind_prod_yoy, true)} />
                <Tile label="As of"     value={String(china.latest.trade_date)} />
              </div>
            ) : <Loading />}
          </Card>
        </section>

      </div>
    </div>
  );
}

function fmtPct(v: number | null | undefined, bare = false): string {
  if (v === null || v === undefined) return "—";
  const s = `${Number(v).toFixed(2)}${bare ? "%" : "%"}`;
  return Number(v) > 0 && !bare ? `+${s}` : s;
}
function fmtNum(v: number | null | undefined): string {
  if (v === null || v === undefined) return "—";
  return Number(v).toFixed(2);
}

function Card({ title, children }: { title: string; children: React.ReactNode }) {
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
