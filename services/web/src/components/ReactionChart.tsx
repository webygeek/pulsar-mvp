import { useEffect, useMemo, useRef, useState } from "react";
import {
  createChart, IChartApi, ISeriesApi, LineStyle, UTCTimestamp,
} from "lightweight-charts";
import type { Candle, EnvelopePoint, IndicatorSeries } from "../types";

type Props = {
  candles: Candle[];
  releaseTimeSec: number;
  envelope?: EnvelopePoint[];
  impactOpen?: number | null;
  pipSize?: number;            // 0.0001 for EUR/USD / GBP/USD, 0.01 for USD/JPY
  showEnvelope?: boolean;
  indicators?: IndicatorSeries[];
  timezone?: string;          // e.g. "UTC", "Asia/Kolkata", "America/New_York"
};

const INDICATOR_COLORS = ["#f5a623", "#e8a63a", "#b794f4", "#4fd1c5", "#f687b3"];

type Zone = { left: number; width: number; color: string; label: string };

const AXIS_BOTTOM_PX = 28;

/**
 * Convert a UTC Unix timestamp to display as a different timezone.
 * Returns the Unix timestamp that, when displayed as UTC, shows the target timezone time.
 * This shifts the visual position on the chart to the target timezone.
 */
function utcToTz(utcSec: number, tz: string): number {
  const d = new Date(utcSec * 1000);
  const utcStr = new Intl.DateTimeFormat("en-US", {
    timeZone: "UTC",
    year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
  }).format(d);
  const tzStr = new Intl.DateTimeFormat("en-US", {
    timeZone: tz,
    year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
  }).format(d);
  const utcParts = utcStr.match(/\d+/g)!.map(Number);
  const tzParts = tzStr.match(/\d+/g)!.map(Number);
  // Format: MM/DD/YYYY HH:MM:SS → indices: 0=month, 1=day, 2=year, 3=hour, 4=minute, 5=second
  const utcDay = utcParts[0] * 10000 + utcParts[1] * 100 + utcParts[2];
  const tzDay = tzParts[0] * 10000 + tzParts[1] * 100 + tzParts[2];
  const utcSecs = utcParts[3] * 3600 + utcParts[4] * 60 + utcParts[5];
  const tzSecs = tzParts[3] * 3600 + tzParts[4] * 60 + tzParts[5];
  const dayDiff = tzDay - utcDay;
  const offset = (dayDiff * 86400) + (tzSecs - utcSecs);
  return utcSec + offset;
}

/** Convert all candles from UTC timestamps to target timezone. */
function convertCandles(candles: Candle[], tz: string): Candle[] {
  return candles.map(c => ({ ...c, time: utcToTz(c.time, tz) as UTCTimestamp }));
}

/** Convert indicator values from UTC to target timezone. */
function convertIndicatorValues(values: { time: number; value: number }[], tz: string) {
  return values.map(p => ({ time: utcToTz(p.time, tz) as UTCTimestamp, value: p.value }));
}

export default function ReactionChart({
  candles, releaseTimeSec, envelope = [], impactOpen = null,
  pipSize = 0.0001, showEnvelope = true, indicators = [],
  timezone = "UTC",
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const seriesRef = useRef<ISeriesApi<"Candlestick"> | null>(null);
  const envSeriesRef = useRef<{
    median?: ISeriesApi<"Line">;
    p16?: ISeriesApi<"Line">;
    p84?: ISeriesApi<"Line">;
  }>({});
  const indSeriesRef = useRef<ISeriesApi<"Line">[]>([]);
  const [zones, setZones] = useState<Zone[]>([]);

  // Pre-compute timezone-converted timestamps once per change
  const convertedCandles = useMemo(() => convertCandles(candles, timezone), [candles, timezone]);
  const releaseConverted = useMemo(() => utcToTz(releaseTimeSec, timezone), [releaseTimeSec, timezone]);
  const tLead = useMemo(() => releaseConverted - 60 * 60, [releaseConverted]);
  const tImp  = useMemo(() => releaseConverted + 5 * 60, [releaseConverted]);
  const tRes  = useMemo(() => releaseConverted + 4 * 3600, [releaseConverted]);

  // init chart once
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
    const series = chart.addCandlestickSeries({
      upColor: "#1fbf75", downColor: "#e34e4e",
      borderUpColor: "#1fbf75", borderDownColor: "#e34e4e",
      wickUpColor: "#1fbf75", wickDownColor: "#e34e4e",
    });
    chartRef.current = chart;
    seriesRef.current = series;
    return () => {
      chart.remove();
      chartRef.current = null;
      seriesRef.current = null;
      envSeriesRef.current = {};
    };
  }, []);

  // render candles + markers + zones
  useEffect(() => {
    const series = seriesRef.current;
    const chart  = chartRef.current;
    if (!series || !chart || convertedCandles.length === 0) return;

    series.setData(convertedCandles.map(c => ({
      time: c.time as UTCTimestamp,
      open: c.open, high: c.high, low: c.low, close: c.close,
    })));
    series.setMarkers([{
      time: releaseConverted as UTCTimestamp,
      position: "aboveBar",
      color: "#e8a63a",
      shape: "arrowDown",
      text: "T",
    }]);
    chart.timeScale().fitContent();

    const recompute = () => {
      const ts = chart.timeScale();
      const xLead = ts.timeToCoordinate(tLead as UTCTimestamp);
      const xT    = ts.timeToCoordinate(releaseConverted as UTCTimestamp);
      const xImp  = ts.timeToCoordinate(tImp as UTCTimestamp);
      const xRes  = ts.timeToCoordinate(tRes as UTCTimestamp);
      if (xLead == null || xT == null || xImp == null || xRes == null) return;
      setZones([
        { left: xLead, width: xT - xLead,  color: "rgba(122,130,142,0.10)", label: "LEAD-UP 60m" },
        { left: xT,    width: xImp - xT,   color: "rgba(227,78,78,0.22)",   label: "IMPACT 5m" },
        { left: xImp,  width: xRes - xImp, color: "rgba(31,191,117,0.10)",  label: "RESOLUTION 4h" },
      ]);
    };
    const raf1 = requestAnimationFrame(() => requestAnimationFrame(recompute));
    chart.timeScale().subscribeVisibleTimeRangeChange(recompute);
    const resizeObs = new ResizeObserver(() => requestAnimationFrame(recompute));
    if (containerRef.current) resizeObs.observe(containerRef.current);

    return () => {
      cancelAnimationFrame(raf1);
      chart.timeScale().unsubscribeVisibleTimeRangeChange(recompute);
      resizeObs.disconnect();
    };
  }, [convertedCandles, releaseConverted, tLead, tImp, tRes]);

  // envelope overlay
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;

    // clear existing envelope series
    const cur = envSeriesRef.current;
    (["median","p16","p84"] as const).forEach(k => {
      const s = cur[k];
      if (s) { try { chart.removeSeries(s); } catch { /* ignore */ } }
    });
    envSeriesRef.current = {};

    if (!showEnvelope || envelope.length === 0 || impactOpen == null) return;

    const toPrice = (pips: number) => impactOpen + pips * pipSize;
    const toLineData = (key: "median" | "p16" | "p84") =>
      envelope.map(e => ({
        time: (releaseConverted + e.minute_offset * 60) as UTCTimestamp,
        value: toPrice(e[key]),
      }));

    const median = chart.addLineSeries({
      color: "rgba(91,140,255,0.75)", lineWidth: 2,
      priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
    });
    const p16 = chart.addLineSeries({
      color: "rgba(91,140,255,0.35)", lineWidth: 1, lineStyle: LineStyle.Dashed,
      priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
    });
    const p84 = chart.addLineSeries({
      color: "rgba(91,140,255,0.35)", lineWidth: 1, lineStyle: LineStyle.Dashed,
      priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
    });
    median.setData(toLineData("median"));
    p16.setData(toLineData("p16"));
    p84.setData(toLineData("p84"));

    envSeriesRef.current = { median, p16, p84 };
  }, [envelope, impactOpen, pipSize, showEnvelope, releaseConverted]);

  // indicator overlays
  useEffect(() => {
    const chart = chartRef.current;
    if (!chart) return;

    // clear existing
    indSeriesRef.current.forEach(s => { try { chart.removeSeries(s); } catch { /* ignore */ } });
    indSeriesRef.current = [];

    indicators.forEach((ind, i) => {
      const color = INDICATOR_COLORS[i % INDICATOR_COLORS.length];
      if (ind.kind === "line") {
        const s = chart.addLineSeries({
          color, lineWidth: 1, priceLineVisible: false,
          lastValueVisible: false, crosshairMarkerVisible: false,
        });
        s.setData(convertIndicatorValues(ind.values, timezone));
        indSeriesRef.current.push(s);
      } else if (ind.kind === "band") {
        const mid = chart.addLineSeries({
          color, lineWidth: 1, priceLineVisible: false,
          lastValueVisible: false, crosshairMarkerVisible: false,
        });
        const upper = chart.addLineSeries({
          color, lineWidth: 1, lineStyle: LineStyle.Dashed,
          priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
        });
        const lower = chart.addLineSeries({
          color, lineWidth: 1, lineStyle: LineStyle.Dashed,
          priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
        });
        mid.setData(convertIndicatorValues(ind.mid, timezone));
        upper.setData(convertIndicatorValues(ind.upper, timezone));
        lower.setData(convertIndicatorValues(ind.lower, timezone));
        indSeriesRef.current.push(mid, upper, lower);
      }
    });
  }, [indicators, timezone]);

  return (
    <div className="relative h-full w-full">
      <div ref={containerRef} className="absolute inset-0" />
      <div className="pointer-events-none absolute inset-0" style={{ bottom: AXIS_BOTTOM_PX }}>
        {zones.map((z, i) => (
          <div
            key={i}
            className="absolute top-0 bottom-0 flex items-start justify-center"
            style={{ left: z.left, width: Math.max(0, z.width), background: z.color }}
          >
            <span className="text-[10px] font-mono text-muted mt-1 px-1 bg-panel rounded border border-border">
              {z.label}
            </span>
          </div>
        ))}
      </div>
      {showEnvelope && envelope.length > 0 && (
        <div className="pointer-events-none absolute top-2 right-4 text-[10px] font-mono text-muted bg-panel/80 border border-border rounded px-2 py-1">
          <span className="text-accent">──</span> cohort median
          <span className="ml-2 text-accent opacity-50">- -</span> p16 / p84
        </div>
      )}
      {indicators.length > 0 && (
        <div className="pointer-events-none absolute top-2 left-4 text-[10px] font-mono bg-panel/80 border border-border rounded px-2 py-1 flex gap-2 flex-wrap">
          {indicators.map((ind, i) => (
            <span key={ind.key} style={{ color: INDICATOR_COLORS[i % INDICATOR_COLORS.length] }}>
              ── {ind.label}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}
