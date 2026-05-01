import { useEffect, useRef, useState } from "react";
import { createChart, IChartApi, ISeriesApi, UTCTimestamp } from "lightweight-charts";
import { api } from "../api";

const EVENT_COLOR: Record<string, string> = {
  RBI_MPC: "#5b8cff",
  UNION_BUDGET: "#e8a63a",
  IN_CPI: "#1fbf75",
  IN_WPI: "#4fd1c5",
  IN_IIP: "#b794f4",
  IN_GST: "#f687b3",
  IN_GDP: "#e34e4e",
};

export default function AnnotatedNifty() {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const [days, setDays] = useState(365);
  const [data, setData] = useState<any>(null);
  const [enabled, setEnabled] = useState<Record<string, boolean>>({
    RBI_MPC: true, UNION_BUDGET: true, IN_CPI: true,
    IN_WPI: false, IN_IIP: false, IN_GST: false, IN_GDP: true,
  });

  useEffect(() => {
    if (!containerRef.current) return;
    const chart = createChart(containerRef.current, {
      layout: { background: { color: "#14171c" }, textColor: "#b9c0c9" },
      grid: { vertLines: { color: "#1f242b" }, horzLines: { color: "#1f242b" } },
      timeScale: { timeVisible: false, borderColor: "#1f242b" },
      rightPriceScale: { borderColor: "#1f242b" },
      autoSize: true,
    });
    seriesRef.current = chart.addCandlestickSeries({
      upColor: "#1fbf75", downColor: "#e34e4e",
      borderUpColor: "#1fbf75", borderDownColor: "#e34e4e",
      wickUpColor: "#1fbf75", wickDownColor: "#e34e4e",
    });
    chartRef.current = chart;
    return () => chart.remove();
  }, []);

  useEffect(() => {
    api.learn.annotatedNifty(days).then(setData);
  }, [days]);

  useEffect(() => {
    if (!data || !seriesRef.current || !chartRef.current) return;
    const candles = data.candles.map((c: any) => ({
      time: c.time as UTCTimestamp,
      open: c.open, high: c.high, low: c.low, close: c.close,
    }));
    seriesRef.current.setData(candles);

    // Build markers
    const markers = data.events
      .filter((e: any) => enabled[e.type])
      .map((e: any) => {
        const t = Math.floor(new Date(e.date).getTime() / 1000) as UTCTimestamp;
        const closest = candles.reduce((a: any, b: any) =>
          Math.abs(b.time - t) < Math.abs(a.time - t) ? b : a, candles[0]);
        return {
          time: closest.time,
          position: "aboveBar" as const,
          color: EVENT_COLOR[e.type] ?? "#7a828e",
          shape: "arrowDown" as const,
          text: e.type.replace("IN_", ""),
        };
      });
    seriesRef.current.setMarkers(markers);
    chartRef.current.timeScale().fitContent();
  }, [data, enabled]);

  return (
    <div className="p-4 space-y-3">
      <section className="bg-panel border border-border rounded p-3 flex items-center gap-3 flex-wrap">
        <span className="text-muted text-xs">Window</span>
        {[180, 365, 730].map(d => (
          <button key={d} onClick={() => setDays(d)}
                  className={`px-2 py-0.5 text-xs rounded border ${
                    days === d ? "bg-accent/20 text-accent border-accent/40" : "text-muted border-border"
                  }`}>{d}d</button>
        ))}
        <span className="text-muted text-xs ml-4">Markers</span>
        {Object.keys(EVENT_COLOR).map(t => (
          <button key={t} onClick={() => setEnabled({ ...enabled, [t]: !enabled[t] })}
                  className="px-2 py-0.5 text-[11px] rounded border"
                  style={{
                    borderColor: enabled[t] ? EVENT_COLOR[t] : "#3a4250",
                    color: enabled[t] ? EVENT_COLOR[t] : "#7a828e",
                  }}>
            {enabled[t] ? "●" : "○"} {t.replace("IN_", "")}
          </button>
        ))}
      </section>
      <div ref={containerRef} className="w-full h-[500px] bg-panel border border-border rounded" />
      <div className="text-xs text-muted">
        Markers above each candle = India macro release on that date. Click markers in TradingView toolbar to inspect.
      </div>
    </div>
  );
}
