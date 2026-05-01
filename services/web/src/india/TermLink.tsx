/**
 * TermLink — wraps any text with a hover tooltip pulling from /learn/term/:slug.
 * Caches term lookups in module-scope to avoid refetching.
 *
 * Usage:
 *   <TermLink slug="taylor_rule">Taylor Rule</TermLink>
 *   <TermLink slug="max_pain" inline>Max Pain</TermLink>
 */

import { useEffect, useState } from "react";
import { api } from "../api";

const cache: Record<string, any> = {};

type Props = {
  slug: string;
  children: React.ReactNode;
  inline?: boolean;
};

export default function TermLink({ slug, children, inline = false }: Props) {
  const [open, setOpen] = useState(false);
  const [data, setData] = useState<any>(cache[slug] ?? null);

  useEffect(() => {
    if (!open || cache[slug]) return;
    api.learn.term(slug).then(d => {
      cache[slug] = d;
      setData(d);
    }).catch(() => {});
  }, [open, slug]);

  return (
    <span
      className={`relative cursor-help ${inline ? "" : "underline decoration-dotted decoration-muted"}`}
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
    >
      {children}
      {open && (
        <span className="absolute z-50 bottom-full left-0 mb-1 w-72 bg-panel border border-border rounded p-3 text-xs shadow-lg pointer-events-none">
          {!data ? (
            <span className="text-muted">loading…</span>
          ) : (
            <>
              <div className="font-semibold text-accent mb-1">{data.term}</div>
              <div className="text-text mb-2">{data.definition}</div>
              {data.why_matters && (
                <div className="text-muted mb-1">
                  <b className="text-warn">Why:</b> {data.why_matters}
                </div>
              )}
              {data.historical_summary?.avg_nifty_5d_pct != null && (
                <div className="text-muted">
                  <b className="text-ok">Live:</b> last {data.historical_summary.n_releases} releases
                  → Nifty 5d avg{" "}
                  <span className={
                    data.historical_summary.avg_nifty_5d_pct > 0 ? "text-ok" : "text-bad"
                  }>
                    {data.historical_summary.avg_nifty_5d_pct > 0 ? "+" : ""}{data.historical_summary.avg_nifty_5d_pct}%
                  </span>
                </div>
              )}
              <div className="text-[10px] text-muted mt-1 italic">→ Open Learn tab for full detail</div>
            </>
          )}
        </span>
      )}
    </span>
  );
}
