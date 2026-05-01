import { useEffect, useRef } from "react";
import { createChart, IChartApi, ISeriesApi, UTCTimestamp } from "lightweight-charts";

type Props = {
  instrument: "NIFTY" | "BANKNIFTY" | "SENSEX";
  releaseTimeUtc: string;     // ISO
  daysAround?: number;        // default ±10
};

export default function EventChart({ instrument, releaseTimeUtc, daysAround = 10 }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const lineRef = useRef<HTMLDivElement | null>(null);

  // Init once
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
    seriesRef.current = chart.addCandlestickSeries({
      upColor: "#1fbf75", downColor: "#e34e4e",
      borderUpColor: "#1fbf75", borderDownColor: "#e34e4e",
      wickUpColor: "#1fbf75", wickDownColor: "#e34e4e",
    });
    chartRef.current = chart;
    return () => chart.remove();
  }, []);

  // Load + draw release marker
  useEffect(() => {
    if (!seriesRef.current || !chartRef.current) return;
    const T = new Date(releaseTimeUtc);
    const fromIso = new Date(T.getTime() - daysAround * 86400_000).toISOString();
    const toIso   = new Date(T.getTime() + daysAround * 86400_000).toISOString();
    fetch(`/api/candles?instrument=${instrument}&from_=${encodeURIComponent(fromIso)}&to=${encodeURIComponent(toIso)}`)
      .then(r => r.json())
      .then((data: any) => {
        if (!seriesRef.current) return;
        const candles = (data.candles || []).map((c: any) => ({
          time: c.time as UTCTimestamp,
          open: c.open, high: c.high, low: c.low, close: c.close,
        }));
        seriesRef.current.setData(candles);
        // Mark the release day
        const T_sec = Math.floor(T.getTime() / 1000) as UTCTimestamp;
        const closest = candles.reduce((a: any, b: any) =>
          Math.abs(b.time - T_sec) < Math.abs(a.time - T_sec) ? b : a, candles[0]);
        if (closest) {
          seriesRef.current.setMarkers([{
            time: closest.time,
            position: "aboveBar",
            color: "#5b8cff",
            shape: "arrowDown",
            text: "RELEASE",
          }]);
        }
        chartRef.current?.timeScale().fitContent();
      });
  }, [instrument, releaseTimeUtc, daysAround]);

  return <div ref={containerRef} className="w-full h-[300px]" />;
}
