import type { EventRow } from "../types";
import Tooltip from "./Tooltip";
import { EVENT_DESCRIPTIONS, REGIME_DESCRIPTIONS, SURPRISE_DESCRIPTIONS } from "../glossary";

export const TZ_OPTIONS: { value: string; label: string; abbr: string }[] = [
  { value: "UTC",           label: "UTC (London)",        abbr: "UTC" },
  { value: "America/New_York", label: "ET (New York)",      abbr: "ET" },
  { value: "Asia/Kolkata",  label: "IST (Mumbai)",       abbr: "IST" },
  { value: "Asia/Dubai",    label: "GST (Dubai)",        abbr: "GST" },
  { value: "Asia/Tokyo",    label: "JST (Tokyo)",        abbr: "JST" },
  { value: "Australia/Sydney", label: "AEST (Sydney)",   abbr: "AEST" },
];

type Props = {
  eventTypes: string[];
  selectedType: string;
  onTypeChange: (t: string) => void;
  events: EventRow[];
  selectedEventId: string | null;
  onEventChange: (id: string) => void;
  instrument: string;
  onInstrumentChange: (i: string) => void;
  regime: string | null;
  onRegimeChange: (r: string | null) => void;
  surprise: string | null;
  onSurpriseChange: (s: string | null) => void;
  timezone: string;
  onTimezoneChange: (tz: string) => void;
};

const REGIMES: { key: string | null; label: string; cls: string }[] = [
  { key: null,            label: "all",      cls: "text-text" },
  { key: "zirp",          label: "zirp",     cls: "text-purple-300" },
  { key: "on_hold",       label: "on hold",  cls: "text-warn" },
  { key: "rate_hiking",   label: "hiking",   cls: "text-ok" },
  { key: "rate_cutting",  label: "cutting",  cls: "text-bad" },
];

const SURPRISES: { key: string | null; label: string; cls: string }[] = [
  { key: null,       label: "all",  cls: "text-text" },
  { key: "positive", label: "beat", cls: "text-ok" },
  { key: "negative", label: "miss", cls: "text-bad" },
];

function fmtInTz(utcIso: string, tz: string, fmt: Intl.DateTimeFormatOptions): string {
  return new Intl.DateTimeFormat("en-US", {
    timeZone: tz,
    ...fmt,
  }).format(new Date(utcIso));
}

function TooltipBody({ title, body }: { title: string; body: string }) {
  return (
    <span className="block text-left">
      <span className="block font-mono text-accent mb-1">{title}</span>
      <span className="block text-muted">{body}</span>
    </span>
  );
}

export default function EventPicker({
  eventTypes, selectedType, onTypeChange,
  events, selectedEventId, onEventChange,
  instrument, onInstrumentChange,
  regime, onRegimeChange,
  surprise, onSurpriseChange,
  timezone, onTimezoneChange,
}: Props) {
  const eventDesc = EVENT_DESCRIPTIONS[selectedType];
  return (
    <div className="flex flex-wrap items-center gap-3 border-b border-border bg-panel px-4 py-3">
      <div className="font-mono text-accent font-bold tracking-wider">PULSAR</div>

      <div className="ml-2 flex items-center gap-2">
        <label className="text-muted text-xs">EVENT</label>
        <select
          className="bg-ink border border-border rounded px-2 py-1 text-sm"
          value={selectedType}
          onChange={e => onTypeChange(e.target.value)}
        >
          {eventTypes.map(t => <option key={t} value={t}>{t}</option>)}
        </select>
        {eventDesc && (
          <Tooltip
            content={<TooltipBody title={eventDesc.title} body={eventDesc.body} />}
            width="w-72"
            align="start"
          >
            <span className="inline-flex items-center justify-center w-5 h-5 text-muted hover:text-accent border border-border rounded-full text-[10px] cursor-help">
              ?
            </span>
          </Tooltip>
        )}
      </div>

      <div className="flex items-center gap-2">
        <label className="text-muted text-xs">RELEASE</label>
        <select
          className="bg-ink border border-border rounded px-2 py-1 text-sm font-mono w-72"
          value={selectedEventId ?? ""}
          onChange={e => onEventChange(e.target.value)}
        >
          {events.length === 0 && <option value="">— no releases in this filter —</option>}
          {events.map(e => (
            <option key={e.event_id} value={e.event_id}>
              {fmtInTz(e.release_time_utc, timezone, { year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false })}
              {"  ·  "}
              {e.actual ?? "?"}
              {"  ·  "}
              {e.fed_regime ?? "—"}
            </option>
          ))}
        </select>
      </div>

      <div className="flex items-center gap-2">
        <label className="text-muted text-xs">PAIR</label>
        <select
          className="bg-ink border border-border rounded px-2 py-1 text-sm"
          value={instrument}
          onChange={e => onInstrumentChange(e.target.value)}
        >
          <option value="EURUSD">EUR/USD</option>
          <option value="GBPUSD">GBP/USD</option>
          <option value="USDJPY">USD/JPY</option>
        </select>
      </div>

      <div className="flex items-center gap-2">
        <label className="text-muted text-xs">TZ</label>
        <select
          className="bg-ink border border-border rounded px-2 py-1 text-xs font-mono"
          value={timezone}
          onChange={e => onTimezoneChange(e.target.value)}
        >
          {TZ_OPTIONS.map(t => (
            <option key={t.value} value={t.value}>{t.abbr}</option>
          ))}
        </select>
      </div>

      <div className="ml-auto flex items-center gap-2">
        <div className="flex items-center gap-1">
          <span className="text-muted text-xs mr-1">SURPRISE</span>
          {SURPRISES.map(s => {
            const active = (surprise ?? null) === s.key;
            const desc = SURPRISE_DESCRIPTIONS[s.key ?? "all"];
            return (
              <Tooltip
                key={s.label}
                content={<TooltipBody title={desc.title} body={desc.body} />}
                width="w-72"
                align="center"
              >
                <button
                  onClick={() => onSurpriseChange(s.key)}
                  className={`px-2 py-1 text-xs rounded font-mono border transition ${
                    active
                      ? "bg-accent text-ink border-accent"
                      : `bg-ink border-border hover:border-muted ${s.cls}`
                  }`}
                >
                  {s.label}
                </button>
              </Tooltip>
            );
          })}
        </div>

        <div className="flex items-center gap-1">
          <span className="text-muted text-xs mr-1">REGIME</span>
          {REGIMES.map((r, i) => {
            const active = (regime ?? null) === r.key;
            const desc = REGIME_DESCRIPTIONS[r.key ?? "all"];
            const align = i >= REGIMES.length - 2 ? "end" : "center";
            return (
              <Tooltip
                key={r.label}
                content={desc ? <TooltipBody title={desc.title} body={desc.body} /> : r.label}
                width="w-72"
                align={align}
              >
                <button
                  onClick={() => onRegimeChange(r.key)}
                  className={`px-2 py-1 text-xs rounded font-mono border transition ${
                    active
                      ? "bg-accent text-ink border-accent"
                      : `bg-ink border-border hover:border-muted ${r.cls}`
                  }`}
                >
                  {r.label}
                </button>
              </Tooltip>
            );
          })}
        </div>
      </div>
    </div>
  );
}
