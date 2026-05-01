"""
Strategy Backtester — runs a rule-based strategy across all matching historical
reactions and returns aggregate P&L stats.

v0 supports time-based exits using pre-computed close snapshots in event_reactions
(impact_open, close_5m, close_15m, close_60m, close_240m). SL/TP simulation will
come in v1 (needs candle-level scan).

Strategy schema:
  {
    event_type: "NFP",
    instrument: "EURUSD",
    regime: "rate_hiking" | null,
    surprise: "positive" | "negative" | null,           # filter by proxy surprise sign
    direction: "with_initial" | "against_initial" | "long" | "short",
    entry_minute: 5 | 15 | 60,                          # offset from T
    exit_minute:  15 | 60 | 240,                        # offset from T, > entry
  }
"""

from decimal import Decimal
from statistics import fmean, pstdev
from typing import Any

PIP_SIZE = {"EURUSD": 0.0001, "GBPUSD": 0.0001, "USDJPY": 0.01}

ENTRY_COL = {5: "close_5m", 15: "close_15m", 60: "close_60m", 240: "close_240m"}


def _pips(delta: float, instrument: str) -> float:
    return delta / PIP_SIZE[instrument]


def _resolve_direction(rule: str, initial: int | None) -> int:
    if rule == "long":  return 1
    if rule == "short": return -1
    if initial in (1, -1):
        return initial if rule == "with_initial" else -initial
    return 0


async def run_backtest(conn, strategy: dict) -> dict[str, Any]:
    event_type = strategy["event_type"]
    instrument = strategy["instrument"]
    regime     = strategy.get("regime")
    surprise   = strategy.get("surprise")      # "positive" | "negative" | None
    direction  = strategy["direction"]
    entry_m    = int(strategy["entry_minute"])
    exit_m     = int(strategy["exit_minute"])

    if entry_m not in ENTRY_COL or exit_m not in ENTRY_COL:
        raise ValueError(f"entry/exit_minute must be one of {list(ENTRY_COL)}")
    if exit_m <= entry_m:
        raise ValueError("exit_minute must be > entry_minute")

    entry_col = ENTRY_COL[entry_m]
    exit_col  = ENTRY_COL[exit_m]

    sql = f"""
        SELECT e.event_id::text AS event_id,
               e.release_time_utc,
               e.surprise_raw,
               r.initial_direction,
               r.{entry_col} AS entry_px,
               r.{exit_col}  AS exit_px
        FROM event_reactions r
        JOIN economic_events e ON e.event_id = r.event_id
        WHERE e.event_type = $1 AND r.instrument = $2
          AND r.{entry_col} IS NOT NULL AND r.{exit_col} IS NOT NULL
    """
    params: list = [event_type, instrument]
    if regime:
        sql += f" AND e.fed_regime = ${len(params)+1}"
        params.append(regime)
    if surprise == "positive":
        sql += " AND e.surprise_raw > 0"
    elif surprise == "negative":
        sql += " AND e.surprise_raw < 0"
    sql += " ORDER BY e.release_time_utc"

    rows = await conn.fetch(sql, *params)

    trades = []
    for r in rows:
        dir_ = _resolve_direction(direction, r["initial_direction"])
        if dir_ == 0:
            continue
        entry = float(r["entry_px"]); exit_ = float(r["exit_px"])
        pnl_pips = _pips((exit_ - entry) * dir_, instrument)
        trades.append({
            "event_id": r["event_id"],
            "release_time": r["release_time_utc"].isoformat(),
            "direction": dir_,
            "entry": entry,
            "exit": exit_,
            "pnl_pips": round(pnl_pips, 2),
        })

    if not trades:
        return {"trades": [], "aggregate": {"n": 0}}

    pnls = [t["pnl_pips"] for t in trades]
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p <= 0]
    total = sum(pnls)
    mean  = fmean(pnls)
    std   = pstdev(pnls) if len(pnls) > 1 else 0.0

    # running equity curve + max drawdown (in pips)
    equity = 0.0
    peak = 0.0
    max_dd = 0.0
    curve = []
    for t in trades:
        equity += t["pnl_pips"]
        peak = max(peak, equity)
        dd = peak - equity
        max_dd = max(max_dd, dd)
        curve.append({"release_time": t["release_time"], "equity_pips": round(equity, 2)})

    # simple year breakdown
    by_year: dict[int, list[float]] = {}
    for t in trades:
        y = int(t["release_time"][:4])
        by_year.setdefault(y, []).append(t["pnl_pips"])
    years = {y: {"n": len(p), "total_pips": round(sum(p), 1)} for y, p in by_year.items()}

    return {
        "aggregate": {
            "n": len(trades),
            "wins": len(wins),
            "losses": len(losses),
            "win_rate_pct": round(100 * len(wins) / len(trades), 1),
            "total_pips": round(total, 1),
            "avg_pips": round(mean, 2),
            "avg_win_pips": round(fmean(wins), 2) if wins else 0.0,
            "avg_loss_pips": round(fmean(losses), 2) if losses else 0.0,
            "sharpe_ish": round(mean / std, 3) if std > 0 else 0.0,
            "max_drawdown_pips": round(max_dd, 1),
        },
        "trades": trades,
        "equity_curve": curve,
        "by_year": years,
    }
