import { useEffect, useMemo, useRef, useState } from "react";
import { createChart, IChartApi, ISeriesApi, LineStyle, UTCTimestamp } from "lightweight-charts";
import { api } from "../api";
import type { Candle, PatternMatchResult } from "../types";
import { format } from "date-fns";

type Props = {
  eventId: string | null;
  instrument: string;
  releaseTimeUtc: string | null;
  onJumpToEvent: (eventId: string) => void;
};

const SIM_MINUTES = [5, 15, 60] as const;

const VERDICT_STYLE: Record<string, { bg: string; text: string; label: string }> = {
  FOLLOW:       { bg: "bg-ok/15 border-ok",     text: "text-ok",    label: "FOLLOW" },
  FADE:         { bg: "bg-bad/15 border-bad",   text: "text-bad",   label: "FADE" },
  UNCLEAR:      { bg: "bg-warn/15 border-warn", text: "text-warn",  label: "UNCLEAR" },
  INSUFFICIENT: { bg: "bg-muted/15 border-muted", text: "text-muted", label: "INSUFFICIENT" },
};

const CONFIDENCE_STYLE: Record<string, string> = {
  HIGH:   "text-ok",
  MEDIUM: "text-warn",
  LOW:    "text-muted",
};

const ANALOG_COLORS = ["#f5a623", "#e8a63a", "#b794f4", "#4fd1c5", "#f687b3"];

export default function PatternMatch({ eventId, instrument, releaseTimeUtc, onJumpToEvent }: Props) {
  const [atMinute, setAtMinute] = useState<number>(5);
  const [k, setK] = useState<number>(5);
  const [result, setResult] = useState<PatternMatchResult | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [revealed, setRevealed] = useState(false);

  useEffect(() => { setRevealed(false); }, [eventId, atMinute, k]);

  useEffect(() => {
    if (!eventId) { setResult(null); return; }
    setLoading(true); setErr(null);
    api.patternMatch(eventId, instrument, atMinute, k)
      .then(setResult)
      .catch(e => { setErr(String(e)); setResult(null); })
      .finally(() => setLoading(false));
  }, [eventId, instrument, atMinute, k]);

  if (!eventId) return <div className="p-6 text-sm text-muted">Select an event in the top bar to run a pattern match.</div>;
  if (err)      return <div className="p-6 text-sm text-bad">{err}</div>;
  if (loading || !result) return <div className="p-6 text-sm text-muted">running pattern match…</div>;

  const v = VERDICT_STYLE[result.verdict];
  const cCls = CONFIDENCE_STYLE[result.confidence];

  return (
    <div className="flex h-full min-h-0">
      {/* Chart on the left */}
      <div className="flex-1 min-w-0 relative">
        <PatternChart
          releaseTimeUtc={releaseTimeUtc}
          result={result}
          instrument={instrument}
          atMinute={atMinute}
          revealed={revealed}
        />
      </div>

      {/* Sidebar on the right */}
      <aside className="w-[26rem] border-l border-border bg-panel flex flex-col min-h-0">
        {/* Controls */}
        <div className="p-3 border-b border-border">
          <div className="flex items-center gap-2">
            <span className="text-xs text-muted">SIMULATE AT T+</span>
            {SIM_MINUTES.map(m => (
              <button
                key={m}
                onClick={() => setAtMinute(m)}
                className={`px-2 py-0.5 text-xs rounded font-mono border ${
                  atMinute === m ? "bg-accent text-ink border-accent" : "bg-ink border-border text-muted hover:text-text"
                }`}
              >{m}m</button>
            ))}
            <span className="ml-auto text-xs text-muted">K={k}</span>
            <input
              type="range" min={3} max={10} value={k}
              onChange={e => setK(parseInt(e.target.value, 10))}
              className="w-16 accent-accent"
            />
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-3 space-y-3">
          {/* Verdict */}
          <section className={`p-3 rounded border ${v.bg}`}>
            <div className="flex items-center gap-3 mb-1">
              <span className={`font-mono text-lg font-bold ${v.text}`}>{v.label}</span>
              <span className={`text-xs font-mono ${cCls}`}>· {result.confidence} confidence</span>
            </div>
            <div className="text-xs text-muted leading-snug">{result.reason}</div>
            {result.warnings.length > 0 && (
              <ul className="mt-2 text-[11px] text-warn list-disc list-inside">
                {result.warnings.map((w, i) => <li key={i}>{w}</li>)}
              </ul>
            )}
          </section>

          {/* Trade setup */}
          {result.trade_setup && (
            <section className="p-3 rounded border border-border bg-ink/40">
              <h4 className="text-xs uppercase tracking-wider text-muted mb-2">Suggested setup</h4>
              <div className="grid grid-cols-2 gap-2 text-sm font-mono">
                <Kv k="Direction"   v={result.trade_setup.direction.toUpperCase()} cls={result.trade_setup.direction === "long" ? "text-ok" : "text-bad"} />
                <Kv k="Entry (T+5)" v={result.trade_setup.entry_price.toFixed(5)} />
                <Kv k="Stop loss"   v={`${result.trade_setup.sl_pips}p`}  cls="text-bad" />
                <Kv k="TP1"         v={`${result.trade_setup.tp1_pips}p`} cls="text-ok" />
                <Kv k="TP2"         v={`${result.trade_setup.tp2_pips}p`} cls="text-ok opacity-70" />
                <Kv k="Hold"        v={`${result.trade_setup.hold_minutes} min`} />
                <Kv k="P(profit)"   v={result.trade_setup.probability_profitable !== null ? `${result.trade_setup.probability_profitable}%` : "—"} />
                <Kv k="Exp. value"  v={result.trade_setup.expected_value_pips !== null ? `${result.trade_setup.expected_value_pips > 0 ? "+" : ""}${result.trade_setup.expected_value_pips}p` : "—"} cls={result.trade_setup.expected_value_pips && result.trade_setup.expected_value_pips > 0 ? "text-ok" : "text-bad"} />
              </div>
              <div className="text-[11px] text-muted mt-2 leading-snug">
                Setup is derived from analog base rates. SL sized at avg analog drawdown × 1.2.
                TP1 is the analog median outcome at T+60.
              </div>
            </section>
          )}

          {/* Probability */}
          <section>
            <h4 className="text-xs uppercase tracking-wider text-muted mb-2">Probability (n={result.probability.n})</h4>
            <div className="space-y-0.5 text-sm font-mono">
              <PRow k="P(follow @ 60m)"  v={result.probability.pct_follow_60}  unit="%" good={50} />
              <PRow k="P(follow @ 240m)" v={result.probability.pct_follow_240} unit="%" good={50} />
              <PRow k="Reversion rate"   v={result.probability.reversion_rate_pct} unit="%" />
              <PRow k="Avg pips @ 60m"   v={result.probability.avg_pips_60}   unit="p" />
              <PRow k="Avg pips @ 240m"  v={result.probability.avg_pips_240}  unit="p" />
              <PRow k="Avg analog DD"    v={result.probability.avg_max_dd_pips} unit="p" inverse />
              <PRow k="Worst analog DD"  v={result.probability.worst_max_dd_pips} unit="p" inverse />
              <PRow k="Outcome stdev"    v={result.probability.outcome_std_60_pips} unit="p" inverse help="Lower = tighter consensus among analogs" />
            </div>
          </section>

          {/* Analogs */}
          <section>
            <h4 className="text-xs uppercase tracking-wider text-muted mb-2">Top {result.analogs.length} analogs</h4>
            <div className="space-y-1">
              {result.analogs.map((a, i) => {
                const t60 = a.trajectory.find(t => t.minute === 60);
                const t240 = a.trajectory.find(t => t.minute === 240);
                return (
                  <button
                    key={a.event_id}
                    onClick={() => onJumpToEvent(a.event_id)}
                    className="w-full text-left p-2 rounded border border-border hover:border-accent/50 bg-ink/40 transition text-xs font-mono flex items-center gap-2"
                    title="Open this event in the Chart tab"
                  >
                    <span
                      className="inline-block w-2 h-2 rounded-sm"
                      style={{ background: ANALOG_COLORS[i % ANALOG_COLORS.length] }}
                    />
                    <span className="w-24 text-muted">{format(new Date(a.release_time), "yyyy-MM-dd")}</span>
                    <span className="w-10 text-text">{a.similarity_pct.toFixed(0)}%</span>
                    <span className="w-16 text-muted truncate">{a.regime ?? "—"}</span>
                    <span className="ml-auto text-right">
                      <span className="text-muted">t+60 </span>
                      <span className={t60 && t60.pips > 0 ? "text-ok" : "text-bad"}>
                        {t60 ? `${t60.pips > 0 ? "+" : ""}${t60.pips}p` : "—"}
                      </span>
                      <span className="text-muted ml-2">t+240 </span>
                      <span className={t240 && t240.pips > 0 ? "text-ok" : "text-bad"}>
                        {t240 ? `${t240.pips > 0 ? "+" : ""}${t240.pips}p` : "—"}
                      </span>
                    </span>
                  </button>
                );
              })}
            </div>
          </section>

          {/* Reveal */}
          <section className="border-t border-border pt-3">
            {!revealed ? (
              <button
                onClick={() => setRevealed(true)}
                className="w-full py-2 bg-accent text-ink rounded font-mono text-sm hover:opacity-90"
              >
                Reveal actual outcome
              </button>
            ) : (
              <RevealCard result={result} />
            )}
          </section>
        </div>
      </aside>
    </div>
  );
}

function Kv({ k, v, cls }: { k: string; v: string | number; cls?: string }) {
  return (
    <div className="flex justify-between">
      <span className="text-muted">{k}</span>
      <span className={cls ?? "text-text"}>{v}</span>
    </div>
  );
}

function PRow({ k, v, unit, good = 0, inverse, help }: {
  k: string; v: number | null; unit: string; good?: number; inverse?: boolean; help?: string;
}) {
  const show = v === null || v === undefined ? "—" : `${v > 0 ? "+" : ""}${v}${unit}`;
  const cls =
    v === null || v === undefined ? "text-muted"
    : inverse ? "text-bad"
    : v >= good ? "text-ok" : "text-bad";
  return (
    <div className="flex justify-between text-xs" title={help}>
      <span className="text-muted">{k}</span>
      <span className={cls}>{show}</span>
    </div>
  );
}

function RevealCard({ result }: { result: PatternMatchResult }) {
  const a = result.actual_outcome;
  const r = result.realized;
  const isWin = r?.outcome === "take_profit" || (r && r.pips > 0);
  return (
    <div className="space-y-2">
      <div className="text-xs uppercase tracking-wider text-muted">Actual outcome</div>
      <div className="grid grid-cols-2 gap-2 text-xs font-mono">
        <Kv k="close @ 5m"   v={`${a.close_5m_pips > 0 ? "+" : ""}${a.close_5m_pips}p`} />
        <Kv k="close @ 15m"  v={a.close_15m_pips !== null ? `${a.close_15m_pips > 0 ? "+" : ""}${a.close_15m_pips}p` : "—"} />
        <Kv k="close @ 60m"  v={a.close_60m_pips !== null ? `${a.close_60m_pips > 0 ? "+" : ""}${a.close_60m_pips}p` : "—"} />
        <Kv k="close @ 240m" v={a.close_240m_pips !== null ? `${a.close_240m_pips > 0 ? "+" : ""}${a.close_240m_pips}p` : "—"} />
        <Kv k="Max DD"       v={`${a.max_drawdown_pips}p`} cls="text-bad" />
        <Kv k="Reversion"    v={a.reversion_minute !== null ? `min ${a.reversion_minute}` : "never"} />
      </div>
      {r && (
        <div className={`mt-2 p-2 rounded border ${isWin ? "border-ok/60 bg-ok/10" : "border-bad/60 bg-bad/10"}`}>
          <div className="text-xs text-muted uppercase tracking-wider">If you had taken the setup</div>
          <div className={`font-mono text-sm ${isWin ? "text-ok" : "text-bad"}`}>
            {r.outcome.replace("_", " ")}: {r.pips > 0 ? "+" : ""}{r.pips} pips
          </div>
        </div>
      )}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Chart with current candles + analog overlays + actual reveal                */
/* -------------------------------------------------------------------------- */

function PatternChart({
  releaseTimeUtc, result, instrument, atMinute, revealed,
}: {
  releaseTimeUtc: string | null;
  result: PatternMatchResult;
  instrument: string;
  atMinute: number;
  revealed: boolean;
}) {
  const [candles, setCandles] = useState<Candle[]>([]);
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleSeriesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const overlaySeriesRef = useRef<ISeriesApi<"Line">[]>([]);

  const releaseTimeSec = useMemo(() =>
    releaseTimeUtc ? Math.floor(new Date(releaseTimeUtc).getTime() / 1000) : 0
  , [releaseTimeUtc]);

  const pipSize = instrument === "USDJPY" ? 0.01 : 0.0001;

  // Fetch candles once per event
  useEffect(() => {
    if (!releaseTimeUtc) { setCandles([]); return; }
    const T = new Date(releaseTimeUtc);
    const from = new Date(T.getTime() - 60 * 60_000);
    const to   = new Date(T.getTime() + 4 * 3600_000);
    api.getCandles(instrument, from.toISOString(), to.toISOString(), "1m")
      .then(res => setCandles(res.candles))
      .catch(() => setCandles([]));
  }, [releaseTimeUtc, instrument]);

  // init chart
  useEffect(() => {
    if (!containerRef.current) return;
    const chart = createChart(containerRef.current, {
      layout: { background: { color: "#14171c" }, textColor: "#b9c0c9" },
      grid: { vertLines: { color: "#1f242b" }, horzLines: { color: "#1f242b" } },
      timeScale: { timeVisible: true, secondsVisible: false, borderColor: "#1f242b" },
      rightPriceScale: { borderColor: "#1f242b" },
      crosshair: { mode: 0 },
      autoSize: true,
    });
    const s = chart.addCandlestickSeries({
      upColor: "#1fbf75", downColor: "#e34e4e",
      borderUpColor: "#1fbf75", borderDownColor: "#e34e4e",
      wickUpColor: "#1fbf75", wickDownColor: "#e34e4e",
    });
    chartRef.current = chart;
    candleSeriesRef.current = s;
    return () => { chart.remove(); chartRef.current = null; candleSeriesRef.current = null; overlaySeriesRef.current = []; };
  }, []);

  // Render candles — only up to T+atMinute if not revealed
  useEffect(() => {
    const s = candleSeriesRef.current;
    const chart = chartRef.current;
    if (!s || !chart || candles.length === 0) return;

    const cutoff = releaseTimeSec + atMinute * 60;
    const visibleCandles = revealed
      ? candles
      : candles.filter(c => c.time <= cutoff);

    s.setData(visibleCandles.map(c => ({
      time: c.time as UTCTimestamp,
      open: c.open, high: c.high, low: c.low, close: c.close,
    })));
    s.setMarkers([{
      time: releaseTimeSec as UTCTimestamp,
      position: "aboveBar", color: "#e8a63a", shape: "arrowDown", text: "T",
    }]);
    chart.timeScale().fitContent();
  }, [candles, releaseTimeSec, atMinute, revealed]);

  // Analog overlays — pip space converted to absolute price via target.impact_open
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;

    overlaySeriesRef.current.forEach(ls => { try { chart.removeSeries(ls); } catch { /* ignore */ } });
    overlaySeriesRef.current = [];

    const imp = result.target.impact_open;
    if (!imp) return;

    result.analogs.forEach((a, i) => {
      const color = ANALOG_COLORS[i % ANALOG_COLORS.length];
      const series = chart.addLineSeries({
        color, lineWidth: 2, lineStyle: LineStyle.Dashed,
        priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
      });
      // Start each analog at the target's T+atMinute point for fair visual comparison
      series.setData(
        a.trajectory
          .filter(t => t.minute >= atMinute)
          .map(t => ({
            time: (releaseTimeSec + t.minute * 60) as UTCTimestamp,
            value: imp + (t.pips * result.target.initial_direction * pipSize),
          })),
      );
      overlaySeriesRef.current.push(series);
    });
  }, [result, releaseTimeSec, atMinute, pipSize]);

  return (
    <div className="relative h-full w-full">
      <div ref={containerRef} className="absolute inset-0" />
      <div className="pointer-events-none absolute top-2 left-4 text-[10px] font-mono bg-panel/80 border border-border rounded px-2 py-1">
        Simulating at <span className="text-accent">T+{atMinute}m</span>
        {!revealed && <span className="ml-2 text-muted">· future hidden</span>}
      </div>
    </div>
  );
}
