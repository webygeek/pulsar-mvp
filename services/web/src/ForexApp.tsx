import { useEffect, useMemo, useState } from "react";
import EventPicker, { TZ_OPTIONS } from "./components/EventPicker";
import ReactionChart from "./components/ReactionChart";
import StatsSidebar from "./components/StatsSidebar";
import Backtester from "./components/Backtester";
import Distributions from "./components/Distributions";
import PatternMatch from "./components/PatternMatch";
import ForexGuide from "./global/ForexGuide";
import SignalsGuide from "./global/SignalsGuide";
import SignalsView from "./global/SignalsView";
import { api } from "./api";
import type { Candle, EnvelopePoint, EventRow, IndicatorSeries, Reaction, RegimeRow, Summary } from "./types";

const EXCLUDED_TYPES = new Set(["FED_FUNDS"]);
const LEAD_UP_MIN = 60;
const RESOLUTION_HR = 4;

const PIP_SIZE: Record<string, number> = { EURUSD: 0.0001, GBPUSD: 0.0001, USDJPY: 0.01 };

type View = "chart" | "backtest" | "distributions" | "pattern" | "signals";

export default function ForexApp() {
  const [eventTypes, setEventTypes] = useState<string[]>([]);
  const [selectedType, setSelectedType] = useState<string>("CORE_CPI");
  const [events, setEvents] = useState<EventRow[]>([]);
  const [selectedEventId, setSelectedEventId] = useState<string | null>(null);
  const [instrument, setInstrument] = useState<string>("EURUSD");

  const [candles, setCandles]   = useState<Candle[]>([]);
  const [reaction, setReaction] = useState<Reaction | null>(null);
  const [summary, setSummary]   = useState<Summary | null>(null);
  const [byRegime, setByRegime] = useState<RegimeRow[]>([]);
  const [envelope, setEnvelope] = useState<EnvelopePoint[]>([]);
  const [loading, setLoading]   = useState(false);
  const [regime, setRegime]     = useState<string | null>(null);
  const [surprise, setSurprise] = useState<string | null>(null);
  const [showEnvelope, setShowEnvelope] = useState<boolean>(true);
  const [view, setView]         = useState<View>("chart");
  const [timeframe, setTimeframe] = useState<string>("1m");
  const [selectedInds, setSelectedInds] = useState<string[]>([]);
  const [indicators, setIndicators] = useState<IndicatorSeries[]>([]);
  const [showGuide, setShowGuide] = useState(false);
  const [showSignalsGuide, setShowSignalsGuide] = useState(false);
  const [timezone, setTimezone] = useState<string>("UTC");
  const [chartTimezone, setChartTimezone] = useState<string>("UTC");

  useEffect(() => {
    api.eventsByType().then(rows => {
      const types = rows.map(r => r.event_type).filter(t => !EXCLUDED_TYPES.has(t)).sort();
      setEventTypes(types);
      if (!types.includes(selectedType) && types.length > 0) setSelectedType(types[0]);
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!selectedType) return;
    const params = new URLSearchParams({ event_type: selectedType, limit: "200" });
    if (regime) params.set("regime", regime);
    fetch(`/api/events?${params}`).then(r => r.json()).then(({ events }: { events: EventRow[] }) => {
      setEvents(events);
      const withData = events.find(r => new Date(r.release_time_utc) < new Date("2025-12-15"));
      setSelectedEventId((withData ?? events[0])?.event_id ?? null);
    });
  }, [selectedType, regime]);

  const selectedEvent = useMemo(
    () => events.find(e => e.event_id === selectedEventId) ?? null,
    [events, selectedEventId],
  );

  const releaseTimeSec = useMemo(() => {
    if (!selectedEvent) return 0;
    return Math.floor(new Date(selectedEvent.release_time_utc).getTime() / 1000);
  }, [selectedEvent]);

  useEffect(() => {
    if (!selectedEvent) { setCandles([]); setReaction(null); setLoading(false); return; }
    const T = new Date(selectedEvent.release_time_utc);
    const from = new Date(T.getTime() - LEAD_UP_MIN * 60_000);
    const to   = new Date(T.getTime() + RESOLUTION_HR * 3600_000);
    setLoading(true); setCandles([]); setReaction(null); setIndicators([]);
    const indSpec = selectedInds.length ? selectedInds.join(",") : undefined;
    Promise.all([
      api.getCandles(instrument, from.toISOString(), to.toISOString(), timeframe, indSpec)
        .catch(() => ({ candles: [] as Candle[], indicators: [] as IndicatorSeries[] })),
      api.getReaction(selectedEvent.event_id, instrument).catch(() => null as Reaction | null),
    ]).then(([res, r]) => {
      setCandles(res.candles);
      setIndicators(res.indicators ?? []);
      setReaction(r);
      setLoading(false);
    });
  }, [selectedEvent, instrument, timeframe, selectedInds]);

  useEffect(() => {
    if (!selectedType) return;
    api.summary(selectedType, instrument, regime ?? undefined, surprise ?? undefined)
      .then(setSummary).catch(() => setSummary(null));
    api.byRegime(selectedType, instrument).then(setByRegime).catch(() => setByRegime([]));
  }, [selectedType, instrument, regime, surprise]);

  useEffect(() => {
    if (!selectedType) { setEnvelope([]); return; }
    api.envelope(selectedType, instrument, regime ?? undefined)
      .then(setEnvelope)
      .catch(() => setEnvelope([]));
  }, [selectedType, instrument, regime]);

  return (
    <div className="flex flex-col h-full w-full overflow-hidden">
      {showGuide && <ForexGuide onClose={() => setShowGuide(false)} />}
      {showSignalsGuide && <SignalsGuide onClose={() => setShowSignalsGuide(false)} />}
      <div className="flex items-center justify-end px-4 pt-2">
        <button
          onClick={() => setShowGuide(true)}
          className="px-2 py-1 text-xs rounded border border-accent/40 text-accent hover:bg-accent/20"
        >
          ? How to use this tab
        </button>
      </div>
      <EventPicker
        eventTypes={eventTypes}
        selectedType={selectedType}
        onTypeChange={setSelectedType}
        events={events}
        selectedEventId={selectedEventId}
        onEventChange={setSelectedEventId}
        instrument={instrument}
        onInstrumentChange={setInstrument}
        regime={regime}
        onRegimeChange={setRegime}
        surprise={surprise}
        onSurpriseChange={setSurprise}
        timezone={timezone}
        onTimezoneChange={setTimezone}
      />

      {/* View switcher + envelope toggle */}
      <div className="flex items-center gap-2 border-b border-border bg-panel px-4 py-1.5">
        <button
          onClick={() => setView("chart")}
          className={`px-3 py-1 text-xs rounded font-mono border ${
            view === "chart" ? "bg-accent text-ink border-accent" : "bg-ink border-border text-muted hover:text-text"
          }`}
        >Chart</button>
        <button
          onClick={() => setView("backtest")}
          className={`px-3 py-1 text-xs rounded font-mono border ${
            view === "backtest" ? "bg-accent text-ink border-accent" : "bg-ink border-border text-muted hover:text-text"
          }`}
        >Backtester</button>
        <button
          onClick={() => setView("distributions")}
          className={`px-3 py-1 text-xs rounded font-mono border ${
            view === "distributions" ? "bg-accent text-ink border-accent" : "bg-ink border-border text-muted hover:text-text"
          }`}
        >Distributions</button>
        <button
          onClick={() => setView("pattern")}
          className={`px-3 py-1 text-xs rounded font-mono border ${
            view === "pattern" ? "bg-accent text-ink border-accent" : "bg-ink border-border text-muted hover:text-text"
          }`}
        >Pattern-Match</button>
        <button
          onClick={() => setView("signals")}
          className={`px-3 py-1 text-xs rounded font-mono border ${
            view === "signals" ? "bg-accent text-ink border-accent" : "bg-ink border-border text-muted hover:text-text"
          }`}
        >Signals</button>

        {view === "chart" && (
          <div className="ml-auto flex items-center gap-3">
            <div className="flex items-center gap-1">
              <span className="text-muted text-xs mr-1">TIMEFRAME</span>
              {["1m", "5m", "15m", "1h", "4h", "1d"].map(tf => (
                <button
                  key={tf}
                  onClick={() => setTimeframe(tf)}
                  className={`px-2 py-0.5 text-xs rounded font-mono border ${
                    timeframe === tf
                      ? "bg-accent text-ink border-accent"
                      : "bg-ink border-border text-muted hover:text-text"
                  }`}
                >{tf}</button>
              ))}
            </div>
            <div className="flex items-center gap-1">
              <span className="text-muted text-xs mr-1">TZ</span>
              <select
                className="bg-ink border border-border rounded px-2 py-0.5 text-xs font-mono"
                value={chartTimezone}
                onChange={e => setChartTimezone(e.target.value)}
              >
                {TZ_OPTIONS.map(t => (
                  <option key={t.value} value={t.value}>{t.abbr}</option>
                ))}
              </select>
            </div>
            <div className="flex items-center gap-1">
              <span className="text-muted text-xs mr-1">INDICATORS</span>
              {[
                { key: "sma:20", label: "SMA20" },
                { key: "ema:9",  label: "EMA9" },
                { key: "ema:21", label: "EMA21" },
                { key: "bb:20:2", label: "BB20" },
              ].map(i => {
                const active = selectedInds.includes(i.key);
                return (
                  <button
                    key={i.key}
                    onClick={() => setSelectedInds(
                      active ? selectedInds.filter(x => x !== i.key) : [...selectedInds, i.key]
                    )}
                    className={`px-2 py-0.5 text-xs rounded font-mono border ${
                      active ? "bg-accent text-ink border-accent"
                             : "bg-ink border-border text-muted hover:text-text"
                    }`}
                  >{i.label}</button>
                );
              })}
            </div>
            <label className="flex items-center gap-2 text-xs text-muted cursor-pointer">
              <input
                type="checkbox"
                checked={showEnvelope}
                onChange={e => setShowEnvelope(e.target.checked)}
                className="accent-accent"
              />
              Envelope ({envelope.length ? `${envelope[0].n} events` : "…"})
            </label>
          </div>
        )}
      </div>

      <div className="flex flex-1 min-h-0">
        <main className="flex-1 relative min-w-0">
          {view === "chart" ? (
            loading ? (
              <div className="flex items-center justify-center h-full text-muted">loading price data…</div>
            ) : candles.length > 0 ? (
              <ReactionChart
                candles={candles}
                releaseTimeSec={releaseTimeSec}
                envelope={envelope}
                impactOpen={reaction?.impact_open ?? null}
                pipSize={PIP_SIZE[instrument] ?? 0.0001}
                showEnvelope={showEnvelope}
                indicators={indicators}
                timezone={chartTimezone}
              />
            ) : selectedEvent ? (
              <div className="flex flex-col items-center justify-center h-full text-muted gap-2">
                <div>No price data for this release</div>
                <div className="text-xs">Pick an earlier release from the dropdown.</div>
              </div>
            ) : (
              <div className="flex items-center justify-center h-full text-muted">select an event</div>
            )
          ) : view === "backtest" ? (
            <Backtester
              eventType={selectedType}
              instrument={instrument}
              regime={regime}
              surprise={surprise}
            />
          ) : view === "distributions" ? (
            <Distributions
              eventType={selectedType}
              instrument={instrument}
              regime={regime}
              surprise={surprise}
            />
          ) : view === "signals" ? (
            <>
              <div className="flex items-center justify-end px-4 pt-2">
                <button
                  onClick={() => setShowSignalsGuide(true)}
                  className="px-2 py-1 text-xs rounded border border-accent/40 text-accent hover:bg-accent/20"
                >
                  ? How to use this tab
                </button>
              </div>
              <SignalsView eventType={selectedType} instrument={instrument} />
            </>
          ) : (
            <PatternMatch
              eventId={selectedEventId}
              instrument={instrument}
              releaseTimeUtc={selectedEvent?.release_time_utc ?? null}
              onJumpToEvent={(id) => { setSelectedEventId(id); setView("chart"); }}
            />
          )}
        </main>
        {view === "chart" && (
          /* Stats sidebar only shown in Chart view; Backtester/Distributions/Pattern have their own sidebars */
          <StatsSidebar
            reaction={reaction}
            summary={summary}
            byRegime={byRegime}
            eventType={selectedType}
            instrument={instrument}
            regime={regime}
            onRegimeSelect={setRegime}
          />
        )}
      </div>
    </div>
  );
}
