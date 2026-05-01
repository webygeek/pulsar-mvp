import { useEffect, useRef, useState } from "react";
import { createChart, IChartApi, ISeriesApi } from "lightweight-charts";
import { api } from "../api";

type Props = { symbol: string };

export default function StockChart({ symbol }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const candleSeries = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const volSeries = useRef<ISeriesApi<"Histogram"> | null>(null);
  const dma50Series = useRef<ISeriesApi<"Line"> | null>(null);
  const dma200Series = useRef<ISeriesApi<"Line"> | null>(null);
  const [loading, setLoading] = useState(true);
  const [days, setDays] = useState(252);
  const [overlays, setOverlays] = useState({ dma50: true, dma200: true, volume: false });

  // Init chart once
  useEffect(() => {
    if (!containerRef.current) return;
    const chart = createChart(containerRef.current, {
      layout: { background: { color: "#14171c" }, textColor: "#b9c0c9" },
      grid: { vertLines: { color: "#1f242b" }, horzLines: { color: "#1f242b" } },
      timeScale: { timeVisible: false, borderColor: "#1f242b" },
      rightPriceScale: { borderColor: "#1f242b" },
      crosshair: { mode: 0 },
      autoSize: true,
    });
    const cs = chart.addCandlestickSeries({
      upColor: "#1fbf75", downColor: "#e34e4e",
      borderUpColor: "#1fbf75", borderDownColor: "#e34e4e",
      wickUpColor: "#1fbf75", wickDownColor: "#e34e4e",
    });
    chartRef.current = chart;
    candleSeries.current = cs;

    return () => chart.remove();
  }, []);

  // Load candles
  useEffect(() => {
    if (!symbol) return;
    setLoading(true);
    api.equity.candles(symbol, days).then((data: any) => {
      if (!candleSeries.current || !chartRef.current) return;

      // Set candles
      const candles = (data.candles || []).map((c: any) => ({
        time: c.time as any,
        open: c.open, high: c.high, low: c.low, close: c.close,
      }));
      candleSeries.current.setData(candles);

      // Compute DMAs
      const closes = candles.map((c: any) => c.close);
      const times = candles.map((c: any) => c.time);
      const sma = (period: number) => {
        const out: any[] = [];
        for (let i = 0; i < closes.length; i++) {
          if (i < period - 1) continue;
          const slice = closes.slice(i - period + 1, i + 1);
          const avg = slice.reduce((a: number, b: number) => a + b, 0) / period;
          out.push({ time: times[i], value: avg });
        }
        return out;
      };

      // DMA50
      if (dma50Series.current) { chartRef.current.removeSeries(dma50Series.current); dma50Series.current = null; }
      if (overlays.dma50 && closes.length >= 50) {
        const s = chartRef.current.addLineSeries({ color: "#f5a623", lineWidth: 1 });
        s.setData(sma(50));
        dma50Series.current = s;
      }
      // DMA200
      if (dma200Series.current) { chartRef.current.removeSeries(dma200Series.current); dma200Series.current = null; }
      if (overlays.dma200 && closes.length >= 200) {
        const s = chartRef.current.addLineSeries({ color: "#5b8cff", lineWidth: 1 });
        s.setData(sma(200));
        dma200Series.current = s;
      }
      // Volume
      if (volSeries.current) { chartRef.current.removeSeries(volSeries.current); volSeries.current = null; }
      if (overlays.volume) {
        const s = chartRef.current.addHistogramSeries({
          color: "#7a828e", priceScaleId: "", priceFormat: { type: "volume" },
        });
        s.priceScale().applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });
        s.setData(candles.map((c: any, i: number) => ({
          time: c.time,
          value: (data.candles[i].volume ?? 0),
          color: c.close >= c.open ? "#1fbf75aa" : "#e34e4eaa",
        })));
        volSeries.current = s;
      }

      chartRef.current.timeScale().fitContent();
      setLoading(false);
    }).catch(() => setLoading(false));
  }, [symbol, days, overlays.dma50, overlays.dma200, overlays.volume]);

  return (
    <div className="flex flex-col h-full min-h-0">
      <div className="flex items-center gap-2 mb-2 text-xs">
        <span className="text-muted">Range</span>
        {[60, 126, 252, 500].map(d => (
          <button key={d} onClick={() => setDays(d)}
                  className={`px-2 py-0.5 rounded border ${
                    days === d ? "bg-accent/20 text-accent border-accent/40" : "text-muted border-border"
                  }`}>{d}d</button>
        ))}
        <span className="ml-3 text-muted">Overlays</span>
        <Toggle label="50-DMA" on={overlays.dma50} color="#f5a623" onToggle={() => setOverlays({...overlays, dma50: !overlays.dma50})} />
        <Toggle label="200-DMA" on={overlays.dma200} color="#5b8cff" onToggle={() => setOverlays({...overlays, dma200: !overlays.dma200})} />
        <Toggle label="Volume" on={overlays.volume} color="#7a828e" onToggle={() => setOverlays({...overlays, volume: !overlays.volume})} />
        {loading && <span className="ml-auto text-muted">loading…</span>}
      </div>
      <div ref={containerRef} className="flex-1 min-h-[300px]" />
    </div>
  );
}

function Toggle({ label, on, color, onToggle }:
  { label: string; on: boolean; color: string; onToggle: () => void }) {
  return (
    <button onClick={onToggle}
            className={`px-2 py-0.5 rounded border text-[11px] ${
              on ? "border-accent/40" : "border-border"
            }`}
            style={{ color: on ? color : "#7a828e" }}>
      {on ? "●" : "○"} {label}
    </button>
  );
}
