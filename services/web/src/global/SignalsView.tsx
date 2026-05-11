/**
 * SignalsView — "The edge layer" tab in the Forex / US Macro shell.
 *
 * Shows three signal layers for the selected (event_type, instrument):
 *   1. Surprise Buckets  — reaction stats sliced by surprise z-score bucket
 *   2. Cross-Asset Chain — domino-effect downstream instruments
 *   3. Probability        — live cohort-derived P(outcomes) + calibration
 */

import { useEffect, useState } from "react";
import { signalsApi } from "../api";

type Props = {
  eventType: string;
  instrument: string;
};

type View = "buckets" | "chain" | "probability" | "calibration";

export default function SignalsView({ eventType, instrument }: Props) {
  const [view, setView] = useState<View>("buckets");
  const [surpriseZ, setSurpriseZ] = useState<string>("0.0");
  const [chainDir, setChainDir] = useState<1 | -1>(1);

  return (
    <div className="flex flex-col h-full w-full overflow-hidden">
      {/* Sub-tab bar */}
      <div className="flex items-center gap-2 px-4 py-2 border-b border-border bg-panel">
        {([
          ["buckets",     "Surprise Buckets"],
          ["chain",       "Cross-Asset Chain"],
          ["probability", "Probability"],
          ["calibration", "Calibration"],
        ] as [View, string][]).map(([v, label]) => (
          <button
            key={v}
            onClick={() => setView(v)}
            className={`px-3 py-1 text-xs rounded border font-mono ${
              view === v
                ? "bg-accent text-ink border-accent"
                : "bg-ink border-border text-muted hover:text-text"
            }`}
          >
            {label}
          </button>
        ))}

        {view === "probability" && (
          <div className="ml-4 flex items-center gap-2">
            <span className="text-xs text-muted font-mono">your surprise_z:</span>
            <input
              type="number"
              step="0.1"
              value={surpriseZ}
              onChange={e => setSurpriseZ(e.target.value)}
              className="w-16 px-2 py-1 text-xs rounded border border-border bg-ink text-accent font-mono text-center"
            />
            <SurpriseBadge z={parseFloat(surpriseZ) || 0} />
          </div>
        )}

        {view === "chain" && (
          <div className="ml-4 flex items-center gap-2">
            <span className="text-xs text-muted font-mono">surprise direction:</span>
            <button
              onClick={() => setChainDir(1)}
              className={`px-2 py-1 text-xs rounded border font-mono ${
                chainDir === 1 ? "bg-red-500/20 border-red-500/50 text-red-400" : "border-border text-muted"
              }`}
            >
              Hot (+)
            </button>
            <button
              onClick={() => setChainDir(-1)}
              className={`px-2 py-1 text-xs rounded border font-mono ${
                chainDir === -1 ? "bg-blue-500/20 border-blue-500/50 text-blue-400" : "border-border text-muted"
              }`}
            >
              Cold (−)
            </button>
          </div>
        )}
      </div>

      {/* Content */}
      <div className="flex-1 overflow-auto">
        {view === "buckets" && (
          <SurpriseBuckets eventType={eventType} instrument={instrument} />
        )}
        {view === "chain" && (
          <CrossAssetChain eventType={eventType} surpriseDir={chainDir} />
        )}
        {view === "probability" && (
          <ProbabilityView
            eventType={eventType}
            instrument={instrument}
            surpriseZ={parseFloat(surpriseZ) || 0}
          />
        )}
        {view === "calibration" && (
          <CalibrationView instrument={instrument} />
        )}
      </div>
    </div>
  );
}

// ─── Surprise Buckets ───────────────────────────────────────────────────────

function SurpriseBuckets({ eventType, instrument }: Props) {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    signalsApi.surpriseBuckets(eventType, instrument)
      .then(d => { setData(d); setLoading(false); })
      .catch(() => setLoading(false));
  }, [eventType, instrument]);

  if (loading) return <div className="p-6 text-sm text-muted">loading surprise buckets…</div>;
  if (!data?.buckets?.length) return (
    <div className="p-6 text-sm text-muted">
      No reaction data for {eventType} × {instrument} yet. Run the reaction slicer to generate data.
    </div>
  );

  const buckets = data.buckets as any[];

  return (
    <div className="p-4 space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-sm font-semibold text-accent">Surprise Buckets</h3>
          <p className="text-xs text-muted mt-0.5">
            How reactions scale with surprise magnitude — {eventType} on {instrument}
          </p>
        </div>
        <div className="text-xs text-muted">
          Bucket z-score ranges: very_neg &lt; −1.0 · neg −1.0 to −0.3 · neutral −0.3 to +0.3 · pos +0.3 to +1.0 · very_pos &gt; +1.0
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-xs border-collapse">
          <thead>
            <tr className="border-b border-border text-accent">
              {["Bucket", "n", "% Consensus", "Avg Spike (pips)", "Avg Max DD (pips)", "% Up", "Hold 60%", "Hold 240%", "Reversion%"].map(h => (
                <th key={h} className="p-2 text-left font-medium">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {buckets.map(row => (
              <tr key={row.bucket} className="border-b border-border/50 hover:bg-ink/30">
                <td className="p-2">
                  <BucketBadge bucket={row.bucket} />
                </td>
                <td className="p-2 font-mono">
                  <span className={row.n >= 8 ? "text-green-400" : "text-orange-400"}>{row.n}</span>
                  {row.n < 8 && <span className="text-orange-400 ml-1" title="N < 8 = noisy">⚠</span>}
                </td>
                <td className="p-2 font-mono">
                  {row.pct_consensus_backed != null ? `${row.pct_consensus_backed.toFixed(0)}%` : "—"}
                </td>
                <td className="p-2 font-mono">
                  {row.avg_spike_pips != null ? row.avg_spike_pips.toFixed(1) : "—"}
                </td>
                <td className="p-2 font-mono">
                  {row.avg_max_dd_pips != null ? row.avg_max_dd_pips.toFixed(1) : "—"}
                </td>
                <td className="p-2">
                  <BarCell value={row.pct_up} />
                </td>
                <td className="p-2">
                  <BarCell value={row.hold_60_pct} />
                </td>
                <td className="p-2">
                  <BarCell value={row.hold_240_pct} />
                </td>
                <td className="p-2">
                  <ReversionCell value={row.reversion_rate_pct} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="bg-ink/40 border border-border rounded p-3 text-xs text-muted">
        <B>How to read:</B> Each row is all historical events in that surprise bucket.
        "n" = how many events fell in that bucket. n &ge; 8 = well-powered.
        "Hold 60%" = % of events where price held the initial direction through the first hour.
        "Reversion%" = % of events where price fully reverted within 4 hours.
      </div>
    </div>
  );
}

// ─── Cross-Asset Chain ─────────────────────────────────────────────────────

function CrossAssetChain({ eventType, surpriseDir }: { eventType: string; surpriseDir: 1 | -1 }) {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    signalsApi.crossAssetChain(eventType, surpriseDir)
      .then(d => { setData(d); setLoading(false); })
      .catch(() => setLoading(false));
  }, [eventType, surpriseDir]);

  if (loading) return <div className="p-6 text-sm text-muted">loading chain…</div>;
  if (!data?.chain?.length) return (
    <div className="p-6 text-sm text-muted">
      No chain edges for {eventType} yet. Run cross_asset_correlator to generate edges.
    </div>
  );

  const chain = data.chain as any[];

  return (
    <div className="p-4 space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-sm font-semibold text-accent">Cross-Asset Chain</h3>
          <p className="text-xs text-muted mt-0.5">
            Domino-effect downstream moves for <B>{eventType}</B> —
            surprise_dir = <span className={surpriseDir === 1 ? "text-red-400" : "text-blue-400"}>
              {surpriseDir === 1 ? "Hot (+)" : "Cold (−)"}
            </span>
          </p>
        </div>
        <div className="flex items-center gap-1.5 text-xs">
          <span className="text-green-400">●</span><span>empirical (preferred)</span>
          <span className="ml-2 text-yellow-400">●</span><span>macro_logic</span>
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-xs border-collapse">
          <thead>
            <tr className="border-b border-border text-accent">
              {["Instrument", "Expected Move", "Avg Magnitude", "Confidence", "Sample", "Source", "Notes"].map(h => (
                <th key={h} className="p-2 text-left font-medium">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {chain.map((edge: any, i: number) => (
              <tr key={i} className="border-b border-border/50 hover:bg-ink/30">
                <td className="p-2 font-mono font-medium">{edge.downstream_instrument}</td>
                <td className="p-2">
                  <DirectionBadge dir={edge.expected_direction} />
                </td>
                <td className="p-2 font-mono">
                  {edge.magnitude_avg != null ? (
                    <span>
                      {edge.magnitude_avg.toFixed(2)}{" "}
                      <span className="text-muted">{edge.magnitude_unit}</span>
                    </span>
                  ) : "—"}
                </td>
                <td className="p-2">
                  <ConfidenceCell value={edge.confidence} />
                </td>
                <td className="p-2 font-mono text-muted">
                  {edge.sample_size ?? "—"}
                </td>
                <td className="p-2">
                  <SourceBadge source={edge.source} />
                </td>
                <td className="p-2 text-muted max-w-[200px] truncate" title={edge.notes}>
                  {edge.notes || "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="bg-ink/40 border border-border rounded p-3 text-xs text-muted">
        <B>Confidence thresholds:</B> edges shown here are empirically preferred
        (sample &ge; 8 + confidence &ge; 0.65) or macro_logic-seeded.
        Multiply "Expected Move" by &minus;1 for the opposite surprise direction.
        For example, Cold CPI: GOLD expected direction flips from &minus; to +.
      </div>
    </div>
  );
}

// ─── Probability View ───────────────────────────────────────────────────────

function ProbabilityView({ eventType, instrument, surpriseZ }: Props & { surpriseZ: number }) {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    signalsApi.probability(eventType, instrument, surpriseZ)
      .then(d => { setData(d); setLoading(false); })
      .catch(() => setLoading(false));
  }, [eventType, instrument, surpriseZ]);

  if (loading) return <div className="p-6 text-sm text-muted">computing probabilities…</div>;
  if (!data) return <div className="p-6 text-sm text-muted">no data for {eventType} × {instrument}</div>;

  const probs = data.probabilities as Record<string, number | null>;
  const cohortSize = data.cohort_size as number;
  const wellPowered = data.well_powered as boolean;

  return (
    <div className="p-4 space-y-4">
      <div>
        <h3 className="text-sm font-semibold text-accent">Probability Forecast</h3>
        <p className="text-xs text-muted mt-0.5">
          Cohort-derived P(outcomes) for <B>{eventType}</B> on <B>{instrument}</B>{" "}
          conditioned on surprise_z = {surpriseZ} ({data.surprise_bucket ?? "unknown bucket"})
        </p>
      </div>

      {!wellPowered && (
        <div className="bg-orange-900/20 border border-orange-500/40 rounded p-3 text-xs text-orange-300">
          <B>Cohort size = {cohortSize}</B> (&lt; 8). This probability is directional
          but statistically noisy. Treat as a hint, not a signal.
          Size conservatively or skip.
        </div>
      )}

      {wellPowered && (
        <div className="bg-green-900/20 border border-green-500/40 rounded p-2 text-xs text-green-300">
          Cohort size = {cohortSize} (&ge; 8). Well-powered. Probabilities are meaningful for sizing.
        </div>
      )}

      <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
        {[
          ["spike_gt_30", "P(|spike| &gt; 30 pips)", "Volatility envelope for sizing"],
          ["spike_gt_50", "P(|spike| &gt; 50 pips)", "Large-move signal"],
          ["hold_60",     "P(directional hold 1h)", "Intraday vs swing horizon"],
          ["reverts_60",  "P(full reversion &lt; 60m)", "Scalp vs swing"],
          ["dir_up",      "P(direction is UP)", "Directional bias"],
        ].map(([key, label, usage]) => {
          const p = probs?.[key];
          return (
            <div key={key} className="bg-ink/50 border border-border rounded p-3">
              <div className="text-xs text-muted mb-1">{usage}</div>
              <div className="text-2xl font-mono font-bold text-accent">
                {p != null ? `${(p * 100).toFixed(0)}%` : "—"}
              </div>
              <div className="text-xs text-text/70 mt-0.5">{label}</div>
              {p != null && (
                <div className="mt-2 h-2 rounded-full bg-border overflow-hidden">
                  <div
                    className={`h-full rounded-full ${p > 0.65 ? "bg-accent" : p > 0.45 ? "bg-yellow-500" : "bg-border"}`}
                    style={{ width: `${(p * 100).toFixed(0)}%` }}
                  />
                </div>
              )}
            </div>
          );
        })}
      </div>

      <div className="bg-ink/40 border border-border rounded p-3 text-xs text-muted space-y-1">
        <B>How to use these probabilities:</B>
        <ul className="list-disc list-inside space-y-0.5 ml-2">
          <li>If P(spike_gt_30) = 72% → size for a 30-pip move using your Kelly/event-day sizing tool.</li>
          <li>If P(hold_60) is high but P(reverts_60) is also high → scalpers win, swing traders lose. Watch the 15-min reversion signal.</li>
          <li>If P(dir_up) &gt; 65% → trade with the bias. Consider a 1.5× Kelly size.</li>
          <li>Always check "well_powered" flag above before sizing significantly.</li>
        </ul>
      </div>
    </div>
  );
}

// ─── Calibration View ──────────────────────────────────────────────────────

function CalibrationView({ instrument }: { instrument: string }) {
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [selectedMetric, setSelectedMetric] = useState<string>("");

  useEffect(() => {
    setLoading(true);
    signalsApi.calibration(undefined, instrument)
      .then(d => { setData(d); setLoading(false); })
      .catch(() => setLoading(false));
  }, [instrument]);

  if (loading) return <div className="p-6 text-sm text-muted">loading calibration…</div>;
  if (!data?.rows?.length) return (
    <div className="p-6 text-sm text-muted">
      No scored forecasts yet. The calibrator scores forecasts after each reaction
      is recorded — check back after the next CPI / NFP / FOMC release.
    </div>
  );

  const rows = data.rows as any[];

  return (
    <div className="p-4 space-y-4">
      <div>
        <h3 className="text-sm font-semibold text-accent">Probability Calibration</h3>
        <p className="text-xs text-muted mt-0.5">
          Brier scores for {instrument} — lower = better calibrated. A perfectly
          reliable model has Brier = 0.00; always-predicting-50/50 has Brier = 0.25.
        </p>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-xs border-collapse">
          <thead>
            <tr className="border-b border-border text-accent">
              {["Metric", "n", "Brier Score", "Avg Predicted", "Avg Actual", "Verdict"].map(h => (
                <th key={h} className="p-2 text-left font-medium">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(row => {
              const brier = row.avg_brier;
              return (
                <tr key={`${row.metric}-${row.instrument}`} className="border-b border-border/50 hover:bg-ink/30">
                  <td className="p-2 font-mono font-medium">{row.metric}</td>
                  <td className="p-2 font-mono">{row.n}</td>
                  <td className="p-2 font-mono">
                    <BrierCell value={brier} />
                  </td>
                  <td className="p-2 font-mono">
                    {row.avg_predicted != null ? `${(row.avg_predicted * 100).toFixed(0)}%` : "—"}
                  </td>
                  <td className="p-2 font-mono">
                    {row.avg_actual != null ? `${(row.avg_actual * 100).toFixed(0)}%` : "—"}
                  </td>
                  <td className="p-2">
                    <BrierVerdict brier={brier} />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="bg-ink/40 border border-border rounded p-3 text-xs text-muted space-y-1">
        <B>Brier score interpretation:</B>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 mt-1">
          {[
            ["< 0.10", "Excellent", "text-green-400", "Use for sizing decisions"],
            ["0.10–0.16", "Good", "text-green-400/80", "Use for direction and bias"],
            ["0.16–0.22", "Okay", "text-yellow-400", "Use as directional hints only"],
            ["> 0.22", "Poor", "text-red-400", "Don't act on these probabilities"],
          ].map(([range, label, color, usage]) => (
            <div key={range} className={`border border-border rounded p-2 ${color}`}>
              <div className="font-mono font-bold">{range}</div>
              <div>{label}</div>
              <div className={`text-[10px] ${color} opacity-70`}>{usage}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

// ─── Utility Cells ─────────────────────────────────────────────────────────

function BucketBadge({ bucket }: { bucket: string }) {
  const map: Record<string, { label: string; color: string; bg: string }> = {
    very_neg: { label: "very_neg", color: "text-red-400", bg: "bg-red-900/30 border-red-500/50" },
    neg:      { label: "neg",      color: "text-orange-400", bg: "bg-orange-900/30 border-orange-500/50" },
    neutral:  { label: "neutral",  color: "text-green-400", bg: "bg-green-900/30 border-green-500/50" },
    pos:      { label: "pos",      color: "text-yellow-400", bg: "bg-yellow-900/30 border-yellow-500/50" },
    very_pos: { label: "very_pos", color: "text-red-400", bg: "bg-red-900/30 border-red-500/50" },
    unknown:  { label: "unknown",  color: "text-muted", bg: "bg-border/30 border-border" },
  };
  const s = map[bucket] ?? map.unknown;
  return (
    <span className={`px-2 py-0.5 rounded text-xs font-mono border ${s.color} ${s.bg}`}>
      {s.label}
    </span>
  );
}

function SurpriseBadge({ z }: { z: number }) {
  const bucket = z < -1 ? "very_neg" : z < -0.3 ? "neg" : z < 0.3 ? "neutral" : z < 1 ? "pos" : "very_pos";
  return (
    <span className={`px-2 py-0.5 rounded text-xs font-mono border ${BucketBadge({ bucket }).bg} ${BucketBadge({ bucket }).color}`}>
      z={z.toFixed(1)} → {bucket.replace("_", " ")}
    </span>
  );
}

function BarCell({ value }: { value: number | null }) {
  if (value == null) return <span className="text-muted">—</span>;
  const color = value > 60 ? "bg-green-500" : value > 40 ? "bg-yellow-500" : "bg-red-500";
  return (
    <div className="flex items-center gap-1.5">
      <span className="font-mono w-8">{value.toFixed(0)}%</span>
      <div className="flex-1 h-1.5 rounded-full bg-border overflow-hidden">
        <div className={`h-full rounded-full ${color}`} style={{ width: `${value}%` }} />
      </div>
    </div>
  );
}

function ReversionCell({ value }: { value: number | null }) {
  if (value == null) return <span className="text-muted">—</span>;
  const color = value < 30 ? "text-green-400" : value < 50 ? "text-yellow-400" : "text-red-400";
  return <span className={`font-mono ${color}`}>{value.toFixed(0)}%</span>;
}

function DirectionBadge({ dir }: { dir: number }) {
  if (dir > 0) return <span className="text-green-400 font-mono">▲ UP</span>;
  if (dir < 0) return <span className="text-red-400 font-mono">▼ DOWN</span>;
  return <span className="text-muted font-mono">—</span>;
}

function ConfidenceCell({ value }: { value: number | null }) {
  if (value == null) return <span className="text-muted">—</span>;
  const color = value >= 0.70 ? "text-green-400" : value >= 0.60 ? "text-yellow-400" : "text-red-400";
  return (
    <div className="flex items-center gap-1.5">
      <span className={`font-mono ${color}`}>{(value * 100).toFixed(0)}%</span>
      {value < 0.65 && <span className="text-orange-400 text-xs" title="Confidence < 65% = treat as noise">⚠</span>}
    </div>
  );
}

function SourceBadge({ source }: { source: string }) {
  return source === "empirical" ? (
    <span className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-green-900/30 text-green-400 border border-green-500/50">
      empirical
    </span>
  ) : (
    <span className="px-1.5 py-0.5 rounded text-[10px] font-mono bg-yellow-900/30 text-yellow-400 border border-yellow-500/50">
      macro_logic
    </span>
  );
}

function BrierCell({ value }: { value: number | null }) {
  if (value == null) return <span className="text-muted">—</span>;
  const color = value < 0.10 ? "text-green-400" : value < 0.16 ? "text-green-400/80" : value < 0.22 ? "text-yellow-400" : "text-red-400";
  return <span className={`font-mono font-bold ${color}`}>{value.toFixed(4)}</span>;
}

function BrierVerdict({ brier }: { brier: number | null }) {
  if (brier == null) return <span className="text-muted">—</span>;
  if (brier < 0.10) return <span className="text-green-400 text-xs">Use for sizing</span>;
  if (brier < 0.16) return <span className="text-green-400/80 text-xs">Use for direction</span>;
  if (brier < 0.22) return <span className="text-yellow-400 text-xs">Direction hints only</span>;
  return <span className="text-red-400 text-xs">Don't act on this</span>;
}

function B({ children }: { children: React.ReactNode }) {
  return <strong className="text-text/90 font-semibold">{children}</strong>;
}
