"""
Equity API — stock-level signals, portfolio holdings, sector rotation, tax-loss.

Endpoints:
  /stocks/search                 — symbol autocomplete
  /stocks/{symbol}/signals       — latest exit-score + all indicators
  /stocks/{symbol}/candles       — OHLC history
  /stocks/{symbol}/results       — past 8 quarters + next announcement
  /stocks/{symbol}/actions       — upcoming corporate actions
  /stocks/{symbol}/dip-or-top    — pattern match vs past drawdowns
  /stocks/exit-watchlist         — stocks currently flagged EXIT
  /sectors/rotation              — 21d / 63d sector returns leaderboard
  /sectors/breadth               — % of stocks above 50-DMA per sector

  /portfolio/import              — POST CSV lines, upsert holdings
  /portfolio                     — GET holdings + live enrichment (exit-score joined)
  /portfolio/concentration       — top-N weight, sector breakdown
  /portfolio/correlation         — pairwise return correlation
  /portfolio/tax-loss            — losers ranked for STCG/LTCG harvest
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import text

from .db import engine

router = APIRouter(prefix="", tags=["equity"])


def _email(header: str | None) -> str:
    if not header:
        raise HTTPException(401, "missing X-User-Email header")
    return header.lower().strip()


# ================================================================
# Stocks
# ================================================================

@router.get("/stocks/search")
async def stock_search(q: str = "", limit: int = 20):
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                SELECT symbol, name, sector, nifty_50, nifty_100, nifty_500
                FROM stock_master
                WHERE symbol ILIKE :p OR name ILIKE :p
                ORDER BY (nifty_50::int + nifty_100::int * 0.5) DESC, symbol
                LIMIT :n
                """
            ),
            {"p": f"%{q}%", "n": limit},
        )
        return {"results": [dict(r._mapping) for r in rows]}


@router.get("/stocks/{symbol}/signals")
async def stock_signals(symbol: str):
    symbol = symbol.upper()
    async with engine.connect() as conn:
        signal = (await conn.execute(
            text(
                """
                SELECT * FROM stock_signals_daily
                WHERE symbol = :s
                ORDER BY trade_date DESC LIMIT 1
                """
            ),
            {"s": symbol},
        )).first()
        master = (await conn.execute(
            text("SELECT symbol, name, sector, industry FROM stock_master WHERE symbol = :s"),
            {"s": symbol},
        )).first()
        playbook = (await conn.execute(
            text("SELECT * FROM results_playbook WHERE symbol = :s"),
            {"s": symbol},
        )).first()
        upcoming = (await conn.execute(
            text(
                """
                SELECT quarter, announce_date FROM results_calendar
                WHERE symbol = :s AND announce_date >= CURRENT_DATE
                ORDER BY announce_date LIMIT 1
                """
            ),
            {"s": symbol},
        )).first()
    return {
        "symbol": symbol,
        "master": dict(master._mapping) if master else None,
        "signal": dict(signal._mapping) if signal else None,
        "results_playbook": dict(playbook._mapping) if playbook else None,
        "next_result": dict(upcoming._mapping) if upcoming else None,
    }


@router.get("/stocks/{symbol}/candles")
async def stock_candles(symbol: str, days: int = 252):
    symbol = symbol.upper()
    since = datetime.utcnow() - timedelta(days=days * 2)  # calendar cushion
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                SELECT time, open, high, low, close, volume, value
                FROM stock_candles
                WHERE symbol = :s AND time >= :from_
                ORDER BY time DESC LIMIT :n
                """
            ),
            {"s": symbol, "from_": since, "n": days},
        )
        return {
            "symbol": symbol,
            "candles": [
                {
                    "time": int(r._mapping["time"].timestamp()),
                    "open": float(r._mapping["open"]),
                    "high": float(r._mapping["high"]),
                    "low":  float(r._mapping["low"]),
                    "close": float(r._mapping["close"]),
                    "volume": int(r._mapping["volume"] or 0),
                }
                for r in rows
            ][::-1],  # oldest → newest
        }


@router.get("/stocks/{symbol}/results")
async def stock_results(symbol: str):
    symbol = symbol.upper()
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                SELECT quarter, announce_date, eps_actual, eps_estimate,
                       revenue_actual, revenue_estimate, guidance
                FROM results_calendar
                WHERE symbol = :s
                ORDER BY announce_date DESC
                """
            ),
            {"s": symbol},
        )
        return {"symbol": symbol, "results": [dict(r._mapping) for r in rows]}


@router.get("/stocks/{symbol}/actions")
async def stock_actions(symbol: str, days_ahead: int = 180):
    symbol = symbol.upper()
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                SELECT action_type, ex_date, record_date, details
                FROM corporate_actions
                WHERE symbol = :s AND ex_date BETWEEN CURRENT_DATE - INTERVAL '30 days'
                                                  AND CURRENT_DATE + make_interval(days => :n)
                ORDER BY ex_date DESC
                """
            ),
            {"s": symbol, "n": days_ahead},
        )
        return {"symbol": symbol, "actions": [dict(r._mapping) for r in rows]}


@router.get("/stocks/{symbol}/dip-or-top")
async def dip_or_top(symbol: str, lookback_days: int = 500):
    """Pattern match: over the last N sessions, when this stock dropped ≥5% from a
    20d high, how many recovered to the high within 30 days vs. kept falling?
    """
    symbol = symbol.upper()
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                SELECT time::date AS d, close
                FROM stock_candles
                WHERE symbol = :s
                ORDER BY time DESC LIMIT :n
                """
            ),
            {"s": symbol, "n": lookback_days},
        )
        data = [dict(r._mapping) for r in rows][::-1]

    if len(data) < 60:
        return {"symbol": symbol, "samples": 0, "recovery_rate_pct": None, "verdict": "insufficient_data"}

    closes = [float(d["close"]) for d in data]
    dates = [d["d"] for d in data]

    # Find each 5%-from-20d-high event
    recoveries = 0
    extensions = 0
    events = 0
    for i in range(20, len(closes) - 30):
        window_high = max(closes[i - 20:i])
        pct_down = (closes[i] - window_high) / window_high * 100
        if pct_down > -5:
            continue
        events += 1
        future_closes = closes[i + 1:i + 31]
        if any(c >= window_high for c in future_closes):
            recoveries += 1
        elif min(future_closes) <= closes[i] * 0.95:  # dropped another 5%
            extensions += 1
    if events == 0:
        return {"symbol": symbol, "samples": 0, "recovery_rate_pct": None, "verdict": "no_analogs"}
    rate = recoveries / events * 100
    verdict = "dip" if rate >= 55 else "top" if rate <= 35 else "mixed"
    return {
        "symbol": symbol,
        "samples": events,
        "recovery_rate_pct": round(rate, 1),
        "extension_rate_pct": round(extensions / events * 100, 1),
        "verdict": verdict,
    }


@router.get("/stocks/exit-watchlist")
async def exit_watchlist(tag: Literal["EXIT", "TRIM", "HOLD"] = "EXIT", limit: int = 50):
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                WITH latest AS (
                  SELECT DISTINCT ON (symbol) *
                  FROM stock_signals_daily
                  ORDER BY symbol, trade_date DESC
                )
                SELECT l.symbol, m.name, m.sector,
                       l.close, l.rsi_14, l.pct_from_52w_high,
                       l.exit_score, l.exit_tag, l.suggested_stop,
                       l.drawdown_from_peak_pct
                FROM latest l
                LEFT JOIN stock_master m ON m.symbol = l.symbol
                WHERE l.exit_tag = :tag
                ORDER BY l.exit_score DESC
                LIMIT :n
                """
            ),
            {"tag": tag, "n": limit},
        )
        return {"tag": tag, "stocks": [dict(r._mapping) for r in rows]}


# ================================================================
# Sectors
# ================================================================

@router.get("/sectors/rotation")
async def sectors_rotation(window_days: int = 63):
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                SELECT sector,
                       AVG(avg_return_pct) * :n AS cum_return_pct,
                       AVG(breadth_pct) AS avg_breadth
                FROM sector_daily
                WHERE trade_date >= CURRENT_DATE - make_interval(days => :n)
                GROUP BY sector
                ORDER BY cum_return_pct DESC
                """
            ),
            {"n": window_days},
        )
        return {"window_days": window_days, "sectors": [dict(r._mapping) for r in rows]}


@router.get("/sectors/breadth")
async def sectors_breadth(limit_days: int = 30):
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                SELECT trade_date, sector, breadth_pct, avg_return_pct
                FROM sector_daily
                WHERE trade_date >= CURRENT_DATE - make_interval(days => :n)
                ORDER BY trade_date DESC, sector
                """
            ),
            {"n": limit_days},
        )
        return {"rows": [dict(r._mapping) for r in rows]}


# ================================================================
# Portfolio
# ================================================================

class HoldingIn(BaseModel):
    symbol: str
    quantity: float
    avg_cost: float
    acquired_on: date | None = None
    notes: str | None = None


class PortfolioImport(BaseModel):
    holdings: list[HoldingIn]


@router.post("/portfolio/import")
async def portfolio_import(body: PortfolioImport, x_user_email: str | None = Header(default=None)):
    email = _email(x_user_email)
    async with engine.begin() as conn:
        for h in body.holdings:
            await conn.execute(
                text(
                    """
                    INSERT INTO portfolio_holdings
                      (user_email, symbol, quantity, avg_cost, acquired_on, notes)
                    VALUES (:e, :s, :q, :c, :a, :n)
                    ON CONFLICT (user_email, symbol) DO UPDATE SET
                      quantity=EXCLUDED.quantity, avg_cost=EXCLUDED.avg_cost,
                      acquired_on=EXCLUDED.acquired_on, notes=EXCLUDED.notes,
                      updated_at=NOW()
                    """
                ),
                {"e": email, "s": h.symbol.upper(), "q": h.quantity,
                 "c": h.avg_cost, "a": h.acquired_on, "n": h.notes},
            )
    return {"imported": len(body.holdings)}


@router.get("/portfolio")
async def portfolio_get(x_user_email: str | None = Header(default=None)):
    email = _email(x_user_email)
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                WITH latest AS (
                  SELECT DISTINCT ON (symbol) *
                  FROM stock_signals_daily ORDER BY symbol, trade_date DESC
                )
                SELECT h.symbol, h.quantity, h.avg_cost, h.acquired_on, h.notes,
                       m.name, m.sector,
                       l.close, l.rsi_14, l.pct_from_52w_high, l.atr_14,
                       l.exit_score, l.exit_tag, l.suggested_stop,
                       l.drawdown_from_peak_pct,
                       (l.close - h.avg_cost) * h.quantity AS unrealized_pnl,
                       (l.close / h.avg_cost - 1) * 100 AS unrealized_pnl_pct,
                       h.quantity * l.close AS market_value
                FROM portfolio_holdings h
                LEFT JOIN stock_master m ON m.symbol = h.symbol
                LEFT JOIN latest l ON l.symbol = h.symbol
                WHERE h.user_email = :e
                ORDER BY market_value DESC NULLS LAST
                """
            ),
            {"e": email},
        )
        holdings = [dict(r._mapping) for r in rows]

    total_mv = sum(float(h["market_value"] or 0) for h in holdings)
    total_cost = sum(float(h["avg_cost"] or 0) * float(h["quantity"] or 0) for h in holdings)
    total_pnl = total_mv - total_cost
    return {
        "email": email,
        "holdings": holdings,
        "totals": {
            "market_value": round(total_mv, 2),
            "cost_basis": round(total_cost, 2),
            "unrealized_pnl": round(total_pnl, 2),
            "unrealized_pnl_pct": round((total_mv / total_cost - 1) * 100, 2) if total_cost else None,
        },
    }


@router.get("/portfolio/concentration")
async def portfolio_concentration(x_user_email: str | None = Header(default=None)):
    email = _email(x_user_email)
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                WITH latest AS (
                  SELECT DISTINCT ON (symbol) * FROM stock_signals_daily
                  ORDER BY symbol, trade_date DESC
                )
                SELECT h.symbol, m.sector,
                       h.quantity * l.close AS mv
                FROM portfolio_holdings h
                LEFT JOIN stock_master m ON m.symbol = h.symbol
                LEFT JOIN latest l ON l.symbol = h.symbol
                WHERE h.user_email = :e AND l.close IS NOT NULL
                """
            ),
            {"e": email},
        )
        data = [dict(r._mapping) for r in rows]

    total = sum(float(r["mv"] or 0) for r in data)
    if not total:
        return {"total_mv": 0, "by_symbol": [], "by_sector": []}

    by_symbol = sorted(
        [{"symbol": r["symbol"], "weight_pct": float(r["mv"]) / total * 100} for r in data],
        key=lambda x: x["weight_pct"], reverse=True,
    )
    sector_mv: dict[str, float] = {}
    for r in data:
        sec = r["sector"] or "Unclassified"
        sector_mv[sec] = sector_mv.get(sec, 0) + float(r["mv"] or 0)
    by_sector = sorted(
        [{"sector": s, "weight_pct": v / total * 100} for s, v in sector_mv.items()],
        key=lambda x: x["weight_pct"], reverse=True,
    )
    top1 = by_symbol[0]["weight_pct"] if by_symbol else 0
    top3 = sum(h["weight_pct"] for h in by_symbol[:3])
    top5 = sum(h["weight_pct"] for h in by_symbol[:5])
    return {
        "total_mv": round(total, 2),
        "top_1_pct": round(top1, 2),
        "top_3_pct": round(top3, 2),
        "top_5_pct": round(top5, 2),
        "by_symbol": by_symbol,
        "by_sector": by_sector,
    }


@router.get("/portfolio/correlation")
async def portfolio_correlation(x_user_email: str | None = Header(default=None), window_days: int = 90):
    email = _email(x_user_email)
    async with engine.connect() as conn:
        syms = (await conn.execute(
            text("SELECT symbol FROM portfolio_holdings WHERE user_email = :e"),
            {"e": email},
        )).scalars().all()
        if len(syms) < 2:
            return {"matrix": [], "symbols": list(syms)}

        rows = await conn.execute(
            text(
                """
                SELECT symbol, time::date AS d, close
                FROM stock_candles
                WHERE symbol = ANY(:syms)
                  AND time >= CURRENT_DATE - make_interval(days => :n)
                ORDER BY symbol, time
                """
            ),
            {"syms": syms, "n": window_days},
        )
        data = [dict(r._mapping) for r in rows]

    # Build returns per symbol
    by_sym: dict[str, list[tuple[date, float]]] = {}
    for r in data:
        by_sym.setdefault(r["symbol"], []).append((r["d"], float(r["close"])))
    returns: dict[str, dict[date, float]] = {}
    for sym, series in by_sym.items():
        rets: dict[date, float] = {}
        for i in range(1, len(series)):
            rets[series[i][0]] = series[i][1] / series[i - 1][1] - 1
        returns[sym] = rets

    common_dates = set.intersection(*(set(r.keys()) for r in returns.values()))
    common_dates = sorted(common_dates)
    if len(common_dates) < 20:
        return {"matrix": [], "symbols": list(syms), "note": "insufficient overlapping history"}

    symbols = sorted(returns.keys())
    matrix = []
    for a in symbols:
        row = []
        for b in symbols:
            a_r = [returns[a][d] for d in common_dates]
            b_r = [returns[b][d] for d in common_dates]
            n = len(a_r)
            mean_a = sum(a_r) / n; mean_b = sum(b_r) / n
            cov = sum((a_r[i] - mean_a) * (b_r[i] - mean_b) for i in range(n)) / n
            var_a = sum((x - mean_a) ** 2 for x in a_r) / n
            var_b = sum((x - mean_b) ** 2 for x in b_r) / n
            denom = (var_a ** 0.5) * (var_b ** 0.5)
            row.append(round(cov / denom, 3) if denom > 0 else None)
        matrix.append(row)
    return {"symbols": symbols, "matrix": matrix, "window_days": window_days}


@router.get("/portfolio/export.csv")
async def portfolio_export(x_user_email: str | None = Header(default=None)):
    """Stream user's holdings + live signals as CSV."""
    from fastapi.responses import StreamingResponse
    import csv, io
    email = _email(x_user_email)
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            WITH latest AS (
              SELECT DISTINCT ON (symbol) * FROM stock_signals_daily
              ORDER BY symbol, trade_date DESC
            )
            SELECT h.symbol, h.quantity, h.avg_cost, h.acquired_on,
                   l.close, l.rsi_14, l.exit_score, l.exit_tag, l.suggested_stop,
                   l.pct_from_52w_high, l.atr_14
            FROM portfolio_holdings h
            LEFT JOIN latest l ON l.symbol = h.symbol
            WHERE h.user_email = :e
            ORDER BY h.symbol
        """), {"e": email})
        data = [dict(r._mapping) for r in rows]

    buf = io.StringIO()
    w = csv.writer(buf)
    headers = ["symbol", "quantity", "avg_cost", "acquired_on", "ltp",
               "rsi_14", "exit_score", "exit_tag", "suggested_stop",
               "pct_from_52w_high", "atr_14",
               "market_value", "unrealized_pnl", "unrealized_pnl_pct"]
    w.writerow(headers)
    for r in data:
        ltp = float(r["close"]) if r["close"] else None
        qty = float(r["quantity"])
        cost = float(r["avg_cost"]) if r["avg_cost"] else None
        mv = qty * ltp if ltp else None
        pnl = (ltp - cost) * qty if ltp and cost else None
        pnl_pct = (ltp / cost - 1) * 100 if ltp and cost else None
        w.writerow([
            r["symbol"], qty, cost, r["acquired_on"], ltp,
            r["rsi_14"], r["exit_score"], r["exit_tag"],
            r["suggested_stop"], r["pct_from_52w_high"], r["atr_14"],
            round(mv, 2) if mv else "", round(pnl, 2) if pnl else "",
            round(pnl_pct, 2) if pnl_pct else "",
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=pulsar_holdings.csv"},
    )


@router.get("/portfolio/exit-quality")
async def exit_quality(x_user_email: str | None = Header(default=None)):
    """Retrospective check on each currently-held stock: what was the highest
    exit_score the position has ever flagged in your holding period? If it
    flagged EXIT/TRIM and is now down from peak, you would have been better
    off acting then."""
    email = _email(x_user_email)
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT h.symbol, h.acquired_on, h.avg_cost, l.close
            FROM portfolio_holdings h
            LEFT JOIN (
              SELECT DISTINCT ON (symbol) symbol, close FROM stock_signals_daily
              ORDER BY symbol, trade_date DESC
            ) l ON l.symbol = h.symbol
            WHERE h.user_email = :e
        """), {"e": email})
        holdings = [dict(r._mapping) for r in rows]

        results = []
        for h in holdings:
            if not h["acquired_on"]:
                continue
            peak = (await conn.execute(text("""
                SELECT close, exit_score, exit_tag, trade_date
                FROM stock_signals_daily
                WHERE symbol = :s AND trade_date >= :a
                ORDER BY exit_score DESC NULLS LAST LIMIT 1
            """), {"s": h["symbol"], "a": h["acquired_on"]})).first()
            high = (await conn.execute(text("""
                SELECT MAX(close) AS hi, MIN(close) AS lo FROM stock_candles
                WHERE symbol = :s AND time::date >= :a
            """), {"s": h["symbol"], "a": h["acquired_on"]})).first()
            if not peak:
                continue
            current = float(h["close"]) if h["close"] else None
            peak_close = float(peak._mapping["close"]) if peak._mapping["close"] else None
            high_close = float(high._mapping["hi"]) if high and high._mapping["hi"] else None
            optimal_exit_score = float(peak._mapping["exit_score"]) if peak._mapping["exit_score"] else 0
            current_score_row = (await conn.execute(text("""
                SELECT exit_score FROM stock_signals_daily WHERE symbol = :s
                ORDER BY trade_date DESC LIMIT 1
            """), {"s": h["symbol"]})).first()
            current_score = float(current_score_row._mapping["exit_score"]) if current_score_row else 0

            you_vs_peak = ((current - high_close) / high_close * 100) if current and high_close else None
            results.append({
                "symbol": h["symbol"],
                "acquired_on": str(h["acquired_on"]) if h["acquired_on"] else None,
                "avg_cost": float(h["avg_cost"]) if h["avg_cost"] else None,
                "current": current,
                "peak_close_since_buy": high_close,
                "you_vs_peak_pct": round(you_vs_peak, 2) if you_vs_peak is not None else None,
                "best_exit_score_observed": optimal_exit_score,
                "best_exit_date": str(peak._mapping["trade_date"]),
                "best_exit_tag": peak._mapping["exit_tag"],
                "current_exit_score": current_score,
                "missed_exit": optimal_exit_score >= 70 and (you_vs_peak or 0) < -5,
            })
    summary_missed = sum(1 for r in results if r.get("missed_exit"))
    return {
        "holdings": results,
        "summary": {
            "n_holdings": len(results),
            "n_missed_exits": summary_missed,
            "missed_exit_pct": round(summary_missed / len(results) * 100, 1) if results else None,
        },
        "note": "'missed_exit' = stock flagged EXIT score ≥70 since buy AND price has since fallen ≥5% from peak.",
    }


@router.get("/portfolio/tax-loss")
async def portfolio_tax_loss(x_user_email: str | None = Header(default=None)):
    """Identify losers ripe for tax-loss harvesting.
       Long-term losses (>= 365 days held) offset LTCG at 12.5%.
       Short-term losses (< 365 days) offset STCG at 20%.
    """
    email = _email(x_user_email)
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                WITH latest AS (
                  SELECT DISTINCT ON (symbol) symbol, close FROM stock_signals_daily
                  ORDER BY symbol, trade_date DESC
                )
                SELECT h.symbol, h.quantity, h.avg_cost, h.acquired_on,
                       l.close,
                       (l.close - h.avg_cost) * h.quantity AS unrealized_pnl,
                       CURRENT_DATE - h.acquired_on AS days_held
                FROM portfolio_holdings h
                LEFT JOIN latest l ON l.symbol = h.symbol
                WHERE h.user_email = :e
                  AND l.close IS NOT NULL
                  AND l.close < h.avg_cost
                ORDER BY (l.close - h.avg_cost) * h.quantity ASC
                """
            ),
            {"e": email},
        )
        losses = []
        for r in rows:
            m = r._mapping
            days_held = m["days_held"]
            is_long_term = days_held is not None and days_held >= 365
            losses.append({
                "symbol": m["symbol"],
                "qty": float(m["quantity"]),
                "avg_cost": float(m["avg_cost"]),
                "close": float(m["close"]),
                "unrealized_pnl": float(m["unrealized_pnl"]),
                "days_held": days_held,
                "classification": "LTCL" if is_long_term else "STCL",
                "tax_offset_at_20pct": round(abs(float(m["unrealized_pnl"])) * 0.20, 2) if not is_long_term else None,
                "tax_offset_at_12_5pct": round(abs(float(m["unrealized_pnl"])) * 0.125, 2) if is_long_term else None,
            })
    total_stcl = sum(l["unrealized_pnl"] for l in losses if l["classification"] == "STCL")
    total_ltcl = sum(l["unrealized_pnl"] for l in losses if l["classification"] == "LTCL")
    return {
        "losses": losses,
        "total_stcl": round(total_stcl, 2),
        "total_ltcl": round(total_ltcl, 2),
        "max_tax_savings": round(abs(total_stcl) * 0.20 + abs(total_ltcl) * 0.125, 2),
        "note": "Stay invested in the same stock for 30 days before re-entry to avoid wash-sale reclassification under Indian tax rules.",
    }
