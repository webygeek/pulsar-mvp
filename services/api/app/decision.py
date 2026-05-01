"""
Decision-helper API — event sector winners, stock leaderboards, similar-setup
finder, conviction scores, portfolio event calendar, catalyst clustering.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Header, HTTPException
from sqlalchemy import text

from .db import engine

router = APIRouter(prefix="", tags=["decision"])


def _email(header: str | None) -> str:
    if not header:
        raise HTTPException(401, "missing X-User-Email header")
    return header.lower().strip()


# ---------- Event × Sector winner heatmap ----------

@router.get("/decision/event-sector-winners")
async def event_sector_winners(event_type: str, regime: str = "ALL", surprise_dir: int = 99):
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT sector, n_samples, avg_return_pct, median_return_pct,
                   up_rate_pct, avg_abs_move_pct
            FROM event_sector_stats
            WHERE event_type = :et AND regime = :reg AND surprise_dir = :sd
            ORDER BY avg_return_pct DESC
        """), {"et": event_type, "reg": regime, "sd": surprise_dir})
        return {
            "event_type": event_type, "regime": regime, "surprise_dir": surprise_dir,
            "sectors": [dict(r._mapping) for r in rows],
        }


# ---------- Event × Stock leaderboard ----------

@router.get("/decision/event-stock-leaderboard")
async def event_stock_leaderboard(event_type: str,
                                   regime: str = "ALL",
                                   surprise_dir: int = 99,
                                   limit: int = 20,
                                   order: Literal["conviction","avg_return","up_rate"] = "conviction"):
    order_col = {
        "conviction": "conviction_score",
        "avg_return": "avg_return_pct",
        "up_rate":    "up_rate_pct",
    }[order]
    async with engine.connect() as conn:
        rows = await conn.execute(text(f"""
            SELECT ess.symbol, m.name, m.sector,
                   ess.n_samples, ess.avg_return_pct, ess.median_return_pct,
                   ess.up_rate_pct, ess.best_return_pct, ess.worst_return_pct,
                   ess.consistency, ess.conviction_score
            FROM event_stock_stats ess
            LEFT JOIN stock_master m ON m.symbol = ess.symbol
            WHERE event_type = :et AND regime = :reg AND surprise_dir = :sd
            ORDER BY {order_col} DESC NULLS LAST
            LIMIT :n
        """), {"et": event_type, "reg": regime, "sd": surprise_dir, "n": limit})
        return {
            "event_type": event_type, "regime": regime, "surprise_dir": surprise_dir,
            "order_by": order,
            "stocks": [dict(r._mapping) for r in rows],
        }


# ---------- Similar-setup finder ----------

@router.get("/decision/similar-setup")
async def similar_setup(event_type: str,
                         regime: str = "ALL",
                         surprise_bucket: int = 99,
                         limit: int = 20):
    """Find past events with the same (event_type, regime, surprise_bucket) signature,
    and report the median 5-day return they produced."""
    async with engine.connect() as conn:
        # Signatures
        sigs = await conn.execute(text("""
            SELECT es.event_id::text, es.release_date, es.surprise_bucket, es.regime
            FROM event_signature es
            WHERE es.event_type = :et
              AND (:reg = 'ALL' OR es.regime = :reg)
              AND (:sb = 99 OR es.surprise_bucket = :sb)
            ORDER BY es.release_date DESC
            LIMIT :n
        """), {"et": event_type, "reg": regime, "sb": surprise_bucket, "n": limit})
        events = [dict(r._mapping) for r in sigs]
        # For each, compute next-5d NIFTY return
        enriched = []
        for ev in events:
            row = (await conn.execute(text("""
                WITH base AS (
                  SELECT close FROM price_candles
                  WHERE instrument = 'NIFTY' AND time::date <= :d
                  ORDER BY time DESC LIMIT 1
                ),
                fwd AS (
                  SELECT close FROM price_candles
                  WHERE instrument = 'NIFTY' AND time::date >= :d + INTERVAL '5 days'
                  ORDER BY time ASC LIMIT 1
                )
                SELECT (SELECT close FROM base) AS pre, (SELECT close FROM fwd) AS post
            """), {"d": ev["release_date"]})).first()
            pre = row._mapping["pre"]; post = row._mapping["post"]
            if pre and post:
                ret = (float(post)-float(pre))/float(pre)*100
                ev["nifty_5d_return_pct"] = round(ret, 2)
            enriched.append(ev)
    rets = [e["nifty_5d_return_pct"] for e in enriched if "nifty_5d_return_pct" in e]
    median = sorted(rets)[len(rets)//2] if rets else None
    up_rate = sum(1 for r in rets if r > 0) / len(rets) * 100 if rets else None
    return {
        "event_type": event_type, "regime": regime, "surprise_bucket": surprise_bucket,
        "analogs": enriched,
        "median_5d_return_pct": round(median, 2) if median is not None else None,
        "up_rate_pct": round(up_rate, 2) if up_rate is not None else None,
        "n": len(rets),
    }


# ---------- Regime-conditional expected returns per stock ----------

@router.get("/decision/regime-expected-return")
async def regime_expected_return(symbol: str, event_type: str = "RBI_MPC"):
    """For a given stock, show expected return by RBI regime."""
    symbol = symbol.upper()
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT regime, n_samples, avg_return_pct, up_rate_pct, conviction_score
            FROM event_stock_stats
            WHERE event_type = :et AND symbol = :s AND surprise_dir = 99
            ORDER BY regime
        """), {"et": event_type, "s": symbol})
        return {"symbol": symbol, "event_type": event_type,
                "by_regime": [dict(r._mapping) for r in rows]}


# ---------- Portfolio-aware event calendar ----------

@router.get("/decision/portfolio-event-calendar")
async def portfolio_event_calendar(x_user_email: str | None = Header(default=None), days_ahead: int = 60):
    email = _email(x_user_email)
    async with engine.connect() as conn:
        holdings = (await conn.execute(
            text("SELECT symbol FROM portfolio_holdings WHERE user_email = :e"),
            {"e": email},
        )).scalars().all()

        # Upcoming India macro events
        india = await conn.execute(text("""
            SELECT event_id::text, event_type, release_time_utc
            FROM india_events
            WHERE release_time_utc BETWEEN NOW() AND NOW() + make_interval(days => :n)
            ORDER BY release_time_utc
        """), {"n": days_ahead})
        macro = [dict(r._mapping) for r in india]

        # Upcoming results for user's stocks
        results = []
        if holdings:
            results_rows = await conn.execute(text("""
                SELECT symbol, quarter, announce_date
                FROM results_calendar
                WHERE symbol = ANY(:syms) AND announce_date BETWEEN CURRENT_DATE
                                                             AND CURRENT_DATE + make_interval(days => :n)
                ORDER BY announce_date
            """), {"syms": list(holdings), "n": days_ahead})
            results = [dict(r._mapping) for r in results_rows]

        # For each macro event, estimate expected portfolio move using each holding's
        # conviction average × weight
        enriched_macro = []
        if holdings:
            for ev in macro:
                avg_impact = 0.0
                n = 0
                stats = await conn.execute(text("""
                    SELECT symbol, avg_return_pct FROM event_stock_stats
                    WHERE event_type = :et AND regime = 'ALL' AND surprise_dir = 99
                      AND symbol = ANY(:syms)
                """), {"et": ev["event_type"], "syms": list(holdings)})
                for r in stats:
                    v = r._mapping["avg_return_pct"]
                    if v is not None:
                        avg_impact += float(v); n += 1
                ev["expected_portfolio_move_pct"] = round(avg_impact / n, 2) if n else None
                enriched_macro.append(ev)
        else:
            enriched_macro = macro

    return {
        "holdings_count": len(holdings),
        "macro_events": enriched_macro,
        "results": results,
    }


# ---------- Stance change detector ----------

@router.get("/decision/stance-changes")
async def stance_changes(window_days: int = 30, top_n_stocks: int = 10):
    """Detect every RBI MPC where stance changed vs prior meeting, then aggregate
    each stock's average return over the next window_days. Returns a leaderboard
    of stocks that historically rallied (or sank) most when stance flipped."""
    async with engine.connect() as conn:
        # Sequence of MPC events with stance and prior stance
        events = (await conn.execute(text("""
            WITH ordered AS (
              SELECT event_id, release_time_utc, stance,
                     LAG(stance) OVER (ORDER BY release_time_utc) AS prev_stance
              FROM india_events WHERE event_type = 'RBI_MPC'
            )
            SELECT event_id::text, release_time_utc::date AS d, stance, prev_stance
            FROM ordered WHERE prev_stance IS NOT NULL AND stance != prev_stance
            ORDER BY release_time_utc
        """))).fetchall()
        changes = [dict(r._mapping) for r in events]

        if not changes:
            return {"changes": [], "stocks": []}

        # For each stance change, pull each stock's window_days return
        per_stock: dict[str, list[float]] = {}
        for ch in changes:
            d = ch["d"]
            rows = await conn.execute(text("""
                WITH base AS (
                  SELECT symbol, close FROM (
                    SELECT DISTINCT ON (symbol) symbol, close, time::date AS dd
                    FROM stock_candles WHERE time::date <= :d
                    ORDER BY symbol, time DESC
                  ) t
                ),
                fwd AS (
                  SELECT symbol, close FROM (
                    SELECT DISTINCT ON (symbol) symbol, close, time::date AS dd
                    FROM stock_candles
                    WHERE time::date >= :d + make_interval(days => :n)
                    ORDER BY symbol, time ASC
                  ) t
                )
                SELECT b.symbol, (f.close - b.close) / b.close * 100 AS ret_pct
                FROM base b JOIN fwd f ON f.symbol = b.symbol
                WHERE b.close > 0
            """), {"d": d, "n": window_days})
            for r in rows:
                per_stock.setdefault(r._mapping["symbol"], []).append(float(r._mapping["ret_pct"]))

    # Aggregate
    results = []
    for sym, vals in per_stock.items():
        if len(vals) < 2:
            continue
        avg = sum(vals) / len(vals)
        up = sum(1 for v in vals if v > 0) / len(vals) * 100
        results.append({
            "symbol": sym, "n_changes": len(vals),
            "avg_return_pct": round(avg, 2),
            "up_rate_pct": round(up, 1),
            "best": round(max(vals), 2),
            "worst": round(min(vals), 2),
        })
    results.sort(key=lambda r: r["avg_return_pct"], reverse=True)
    return {
        "window_days": window_days,
        "stance_changes": [
            {"date": str(c["d"]), "from": c["prev_stance"], "to": c["stance"]}
            for c in changes
        ],
        "winners": results[:top_n_stocks],
        "losers":  results[-top_n_stocks:][::-1] if len(results) > top_n_stocks else [],
    }


# ---------- Vote-split impact ----------

@router.get("/decision/vote-split-impact")
async def vote_split_impact(instrument: str = "BANKNIFTY"):
    """Group RBI MPCs by vote split (e.g. '6-0', '4-2') and report each group's
    Bank Nifty / Nifty / Sensex avg reaction."""
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT e.vote_split,
                   COUNT(*) AS n,
                   AVG(r.spike_points) AS avg_range,
                   AVG(r.lead_up_drift_points) AS avg_drift,
                   AVG(r.max_drawdown_points) AS avg_dd,
                   AVG(CASE WHEN r.directional_hold_60  THEN 1.0 ELSE 0.0 END) * 100 AS hold_d3_pct,
                   AVG(CASE WHEN r.directional_hold_240 THEN 1.0 ELSE 0.0 END) * 100 AS hold_d5_pct,
                   AVG(r.resolution_direction) AS avg_res_dir
            FROM india_event_reactions r
            JOIN india_events e ON e.event_id = r.event_id
            WHERE e.event_type = 'RBI_MPC' AND r.instrument = :inst
              AND e.vote_split IS NOT NULL
            GROUP BY e.vote_split
            ORDER BY n DESC
        """), {"inst": instrument})
        return {"instrument": instrument,
                "by_vote_split": [dict(r._mapping) for r in rows]}


# ---------- Catalyst clustering ----------

@router.get("/decision/catalyst-clusters")
async def catalyst_clusters(days: int = 10):
    """Flag weeks with 2+ major events; return the upcoming cluster list."""
    async with engine.connect() as conn:
        macro_rows = await conn.execute(text("""
            SELECT event_type, release_time_utc::date AS d FROM india_events
            WHERE release_time_utc BETWEEN NOW() - INTERVAL '3 days'
                                       AND NOW() + INTERVAL '60 days'
            UNION ALL
            SELECT event_type, release_time_utc::date AS d FROM economic_events
            WHERE release_time_utc BETWEEN NOW() - INTERVAL '3 days'
                                       AND NOW() + INTERVAL '60 days'
              AND event_type IN ('CPI','CORE_CPI','NFP','GDP','PCE','CORE_PCE')
            ORDER BY d
        """))
        events = [dict(r._mapping) for r in macro_rows]

    # Sliding window of N days; count events
    clusters = []
    for i in range(len(events)):
        ev_date = events[i]["d"]
        bucket = [e for e in events if 0 <= (e["d"] - ev_date).days < days]
        if len(bucket) >= 2:
            label = f"{ev_date.isoformat()} → +{days}d"
            # Dedupe by first-date
            already = any(c["start"] == ev_date.isoformat() for c in clusters)
            if not already:
                clusters.append({
                    "start": ev_date.isoformat(),
                    "count": len(bucket),
                    "events": [{"type": e["event_type"], "date": str(e["d"])} for e in bucket],
                })
    return {"clusters": clusters}
