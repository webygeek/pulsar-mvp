import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import EventChart from "./EventChart";
import Replay from "./Replay";
import Quiz from "./Quiz";
import DependencyTree from "./DependencyTree";
import AnnotatedNifty from "./AnnotatedNifty";
import WeeklyDigest from "./WeeklyDigest";

type Term = { slug: string; term: string; category: string; market: string; why_matters: string };
type SubTab = "glossary" | "replay" | "quiz" | "tree" | "annotated" | "digest";
type Difficulty = "beginner" | "intermediate" | "pro";
type LearnMarket = "all" | "global" | "commodities" | "india";

const DIFFICULTY_KEY = "pulsar_difficulty";
const MARKET_KEY = "pulsar_learn_market";

const MARKET_LABEL: Record<LearnMarket, string> = {
  all: "All markets",
  global: "Global / US",
  commodities: "Commodities",
  india: "India",
};

const CAT_LABEL: Record<string, string> = {
  macro: "Macro Indicators",
  options: "Options / F&O",
  technical: "Technical",
  risk: "Risk & Stats",
  regime: "Regimes",
  score: "Composite Scores",
};

const CAT_COLOR: Record<string, string> = {
  macro: "bg-accent/20 text-accent border-accent/40",
  options: "bg-warn/20 text-warn border-warn/40",
  technical: "bg-ok/20 text-ok border-ok/40",
  risk: "bg-bad/20 text-bad border-bad/40",
  regime: "bg-purple-500/20 text-purple-300 border-purple-500/40",
  score: "bg-blue-500/20 text-blue-300 border-blue-500/40",
};

export default function Learn() {
  const [tab, setTab] = useState<SubTab>("glossary");
  const [difficulty, setDifficulty] = useState<Difficulty>(
    () => (localStorage.getItem(DIFFICULTY_KEY) as Difficulty) || "intermediate"
  );
  const [market, setMarket] = useState<LearnMarket>(
    () => (localStorage.getItem(MARKET_KEY) as LearnMarket) || "india"
  );
  const setDifficultyPersist = (d: Difficulty) => {
    setDifficulty(d);
    localStorage.setItem(DIFFICULTY_KEY, d);
  };
  const setMarketPersist = (m: LearnMarket) => {
    setMarket(m);
    localStorage.setItem(MARKET_KEY, m);
  };

  // India-specific sub-tabs need an India-data notice when market != india
  const isIndiaSpecific = ["replay", "quiz", "tree", "annotated", "digest"].includes(tab);
  const showIndiaWarning = isIndiaSpecific && market !== "india" && market !== "all";

  return (
    <div className="flex flex-col h-full">
      <div className="flex items-center gap-2 px-4 py-2 border-b border-border bg-panel flex-wrap">
        <div className="flex gap-1">
          {(["glossary","replay","quiz","tree","annotated","digest"] as SubTab[]).map(t => (
            <button key={t} onClick={() => setTab(t)}
                    className={`px-3 py-1 text-xs rounded ${
                      tab === t ? "bg-accent/20 text-accent border border-accent/40"
                                : "text-muted hover:text-text border border-border"
                    }`}>
              {SUBTAB_LABEL[t]}
            </button>
          ))}
        </div>
        <div className="ml-auto flex items-center gap-3">
          <div className="flex items-center gap-1">
            <span className="text-muted text-xs">Market</span>
            {(["all","global","commodities","india"] as LearnMarket[]).map(m => (
              <button key={m} onClick={() => setMarketPersist(m)}
                      className={`px-2 py-0.5 text-[11px] rounded border ${
                        market === m ? "bg-accent/20 text-accent border-accent/40"
                                     : "text-muted border-border"
                      }`}>
                {MARKET_LABEL[m]}
              </button>
            ))}
          </div>
          <div className="flex items-center gap-1">
            <span className="text-muted text-xs">Difficulty</span>
            {(["beginner","intermediate","pro"] as Difficulty[]).map(d => (
              <button key={d} onClick={() => setDifficultyPersist(d)}
                      className={`px-2 py-0.5 text-[11px] rounded border ${
                        difficulty === d ? "bg-accent/20 text-accent border-accent/40"
                                          : "text-muted border-border"
                      }`}>
                {d}
              </button>
            ))}
          </div>
        </div>
      </div>
      {showIndiaWarning && (
        <div className="px-4 py-2 text-xs text-warn bg-warn/10 border-b border-warn/30">
          ⓘ This module is currently India-only. Glossary supports all markets;
          replay/quiz/tree/annotated/digest will get global + commodities versions in a future release.
        </div>
      )}
      <div className="flex-1 min-h-0 overflow-auto">
        {tab === "glossary"  && <Glossary difficulty={difficulty} market={market} />}
        {tab === "replay"    && <Replay />}
        {tab === "quiz"      && <Quiz />}
        {tab === "tree"      && <DependencyTree />}
        {tab === "annotated" && <AnnotatedNifty />}
        {tab === "digest"    && <WeeklyDigest />}
      </div>
    </div>
  );
}

const SUBTAB_LABEL: Record<SubTab, string> = {
  glossary: "📖 Glossary",
  replay: "⏪ Replay",
  quiz: "❓ Quiz",
  tree: "🌳 Dependency tree",
  annotated: "📊 Annotated Nifty",
  digest: "📰 Weekly digest",
};

function Glossary({ difficulty, market }: { difficulty: Difficulty; market: LearnMarket }) {
  const [terms, setTerms] = useState<Term[]>([]);
  const [categories, setCategories] = useState<string[]>([]);
  const [filter, setFilter] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<any>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.learn.list(filter ?? undefined, search || undefined, market).then(d => {
      setTerms(d.terms);
      setCategories(d.categories);
      // Auto-select first term when market changes
      if (d.terms.length && (!selected || !d.terms.find((t: Term) => t.slug === selected))) {
        setSelected(d.terms[0].slug);
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [filter, search, market]);

  useEffect(() => {
    if (!selected) return;
    setBusy(true);
    api.learn.term(selected).then(d => { setDetail(d); setBusy(false); });
  }, [selected]);

  const grouped = useMemo(() => {
    const out: Record<string, Term[]> = {};
    terms.forEach(t => { (out[t.category] ??= []).push(t); });
    return out;
  }, [terms]);

  return (
    <div className="flex gap-4 p-4 h-full">
      {/* Left: list */}
      <aside className="w-72 shrink-0 space-y-3 overflow-auto">
        <input value={search} onChange={e => setSearch(e.target.value)}
               placeholder="Search terms…"
               className="w-full bg-ink border border-border rounded px-3 py-2 text-sm" />
        <div className="flex flex-wrap gap-1 text-xs">
          <button onClick={() => setFilter(null)}
                  className={`px-2 py-0.5 rounded border ${
                    filter === null ? "bg-accent/20 text-accent border-accent/40" : "text-muted border-border"
                  }`}>all</button>
          {categories.map(c => (
            <button key={c} onClick={() => setFilter(c)}
                    className={`px-2 py-0.5 rounded border ${
                      filter === c ? CAT_COLOR[c] : "text-muted border-border"
                    }`}>{CAT_LABEL[c] ?? c}</button>
          ))}
        </div>
        <div className="space-y-2">
          {Object.entries(grouped).map(([cat, list]) => (
            <div key={cat}>
              <div className="text-[10px] uppercase tracking-wider text-muted mt-2 mb-1">
                {CAT_LABEL[cat] ?? cat}
              </div>
              {list.map(t => (
                <button key={t.slug} onClick={() => setSelected(t.slug)}
                        className={`w-full text-left px-2 py-1 rounded text-xs ${
                          selected === t.slug
                            ? "bg-accent/15 text-accent"
                            : "hover:bg-border/30 text-text"
                        }`}>
                  <div className="font-medium">{t.term}</div>
                  <div className="text-muted text-[10px] truncate">{t.why_matters}</div>
                </button>
              ))}
            </div>
          ))}
        </div>
      </aside>

      {/* Right: detail */}
      <main className="flex-1 min-w-0 overflow-auto">
        {difficulty === "beginner" && (
          <div className="mb-3 p-3 bg-accent/10 border border-accent/30 rounded text-xs text-accent">
            <b>Beginner mode:</b> Each card explains the concept, why traders care,
            and what to do when the indicator surprises. Hover any underlined word for an instant definition.
          </div>
        )}
        {busy ? (
          <div className="text-muted">loading…</div>
        ) : !detail ? (
          <div className="text-muted">Pick a term on the left.</div>
        ) : (
          <div className="space-y-4">
            {/* Header */}
            <header className="bg-panel border border-border rounded p-4">
              <div className="flex items-baseline justify-between mb-1">
                <h2 className="text-2xl font-semibold">{detail.term}</h2>
                <span className={`px-2 py-0.5 rounded border text-xs ${CAT_COLOR[detail.category]}`}>
                  {CAT_LABEL[detail.category] ?? detail.category}
                </span>
              </div>
              <p className="text-sm text-text mt-2">{detail.definition}</p>
            </header>

            {/* Why it matters + Trade decision */}
            <div className="grid grid-cols-2 gap-4">
              <Card title="Why it matters" tone="accent">
                <p className="text-sm">{detail.why_matters}</p>
              </Card>
              <Card title="Trade decision" tone="ok">
                <p className="text-sm">{detail.trade_decision}</p>
              </Card>
            </div>

            {/* Latest release */}
            {detail.latest_release && (
              <Card title="Latest release (live from your data)" tone="warn">
                <div className="grid grid-cols-3 gap-3 text-sm">
                  <Stat label="Date" value={formatIST(detail.latest_release.release_time)} />
                  <Stat label="Actual" value={detail.latest_release.actual?.toString() ?? "—"} />
                  <Stat label="Prior" value={detail.latest_release.prior?.toString() ?? "—"} />
                  {detail.latest_release.surprise_raw != null && (
                    <Stat label="Surprise" tone={detail.latest_release.surprise_raw > 0 ? "ok" : "bad"}
                          value={`${detail.latest_release.surprise_raw > 0 ? "+" : ""}${detail.latest_release.surprise_raw.toFixed(2)}`} />
                  )}
                  {detail.latest_release.repo_rate != null && (
                    <Stat label="Repo" value={`${detail.latest_release.repo_rate}%`} />
                  )}
                  {detail.latest_release.stance && (
                    <Stat label="Stance" value={detail.latest_release.stance} />
                  )}
                  {detail.latest_release.regime && (
                    <Stat label="Regime" value={detail.latest_release.regime} />
                  )}
                </div>
              </Card>
            )}

            {/* Aggregate impact */}
            {detail.historical_summary && (
              <Card title="Historical impact on Nifty (5-day window)" tone="accent">
                <div className="grid grid-cols-3 gap-3 text-sm">
                  <Stat label="Past releases" value={detail.historical_summary.n_releases?.toString() ?? "—"} />
                  <Stat label="Avg Nifty 5d move"
                        tone={(detail.historical_summary.avg_nifty_5d_pct ?? 0) > 0 ? "ok" : "bad"}
                        value={`${detail.historical_summary.avg_nifty_5d_pct > 0 ? "+" : ""}${detail.historical_summary.avg_nifty_5d_pct}%`} />
                  <Stat label="Up rate" value={`${detail.historical_summary.up_rate_pct}%`} />
                </div>
              </Card>
            )}

            {/* Most-impactful past example */}
            {detail.most_impactful_example && (
              <Card title="Biggest historical reaction" tone="accent">
                <div className="text-sm mb-3">
                  On <span className="font-mono text-accent">{detail.most_impactful_example.date}</span>,
                  this released at <span className="font-mono">{detail.most_impactful_example.actual}</span>
                  {detail.most_impactful_example.surprise_raw != null && (
                    <> (surprise <span className={`font-mono ${
                      detail.most_impactful_example.surprise_raw > 0 ? "text-ok" : "text-bad"
                    }`}>
                      {detail.most_impactful_example.surprise_raw > 0 ? "+" : ""}{detail.most_impactful_example.surprise_raw.toFixed(2)}
                    </span>)</>
                  )}
                  . Nifty moved from{" "}
                  <span className="font-mono">{detail.most_impactful_example.nifty_pre.toFixed(0)}</span> →{" "}
                  <span className="font-mono">{detail.most_impactful_example.nifty_post_5d.toFixed(0)}</span>
                  {" "}=
                  <span className={`font-mono ml-1 ${
                    detail.most_impactful_example.nifty_5d_change_pct > 0 ? "text-ok" : "text-bad"
                  }`}>
                    {detail.most_impactful_example.nifty_5d_change_pct > 0 ? "+" : ""}{detail.most_impactful_example.nifty_5d_change_pct}%
                  </span>
                  {" "}over the next 5 trading days.
                </div>
                <div className="border border-border rounded">
                  <EventChart instrument="NIFTY"
                              releaseTimeUtc={`${detail.most_impactful_example.date}T04:30:00Z`}
                              daysAround={15} />
                </div>
              </Card>
            )}

            {/* Related terms */}
            {detail.related?.length > 0 && (
              <Card title="Related concepts" tone="muted">
                <div className="flex flex-wrap gap-2">
                  {detail.related.map((r: string) => (
                    <button key={r} onClick={() => setSelected(r)}
                            className="px-2 py-1 rounded border border-border text-xs hover:bg-accent/10 hover:text-accent hover:border-accent/40">
                      {r.replace(/_/g, " ")}
                    </button>
                  ))}
                </div>
              </Card>
            )}
          </div>
        )}
      </main>
    </div>
  );
}

function Card({ title, tone, children }:
  { title: React.ReactNode; tone: "accent" | "ok" | "warn" | "bad" | "muted"; children: React.ReactNode }) {
  const border = {
    accent: "border-accent/30", ok: "border-ok/30", warn: "border-warn/30",
    bad: "border-bad/30", muted: "border-border",
  }[tone];
  const titleCls = {
    accent: "text-accent", ok: "text-ok", warn: "text-warn",
    bad: "text-bad", muted: "text-muted",
  }[tone];
  return (
    <section className={`bg-panel border rounded p-4 ${border}`}>
      <h3 className={`text-xs uppercase tracking-wider mb-2 ${titleCls}`}>{title}</h3>
      {children}
    </section>
  );
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: "ok" | "bad" }) {
  const cls = tone === "ok" ? "text-ok" : tone === "bad" ? "text-bad" : "text-text";
  return (
    <div className="border border-border rounded p-2">
      <div className="text-[10px] uppercase text-muted">{label}</div>
      <div className={`font-mono ${cls}`}>{value}</div>
    </div>
  );
}

function formatIST(iso: string) {
  return new Date(iso).toLocaleString("en-IN", {
    day: "2-digit", month: "short", year: "numeric",
    hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata",
  });
}
