"""
Multi-leg options backtester — runs a generic strategy (iron condor / butterfly /
strangle / calendar proxy) across every historical expiry in the DB and returns
trade-by-trade P&L, win rate, avg P&L per trade.

Entry convention (per expiry cycle):
  - Open position on T-dte_days at specified strike distances from spot
  - Close at expiry using the futures expiry close
  - Legs priced from options_chain_daily at entry
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlalchemy import text

from .db import engine

router = APIRouter(prefix="/fno", tags=["multi-leg"])


class LegSpec(BaseModel):
    option_type: Literal["CE", "PE"]
    strike_offset_pct: float          # +x% = OTM call, -x% = OTM put
    qty: int                          # positive = long, negative = short


class MultiLegBacktest(BaseModel):
    underlying: Literal["NIFTY", "BANKNIFTY", "SENSEX"]
    legs: list[LegSpec]
    entry_dte: int = 7                # days before expiry to enter
    lot_size: int = 25
    max_expiries: int = 40


@router.post("/multi-leg-backtest")
async def multi_leg_backtest(cfg: MultiLegBacktest):
    """Replay the strategy across every past expiry. For each expiry:
       1. Find the trade date ≈ (expiry - entry_dte).
       2. For each leg, compute its strike from spot × offset, pick the closest
          available strike on the chain, record its close price (entry premium).
       3. At expiry, compute leg payoff given the expiry-day index_futures_daily close.
       4. Net P&L = Σ (intrinsic - entry) × qty × lot_size for longs and mirrored for shorts.
    """
    if not cfg.legs:
        raise HTTPException(400, "need at least one leg")

    async with engine.connect() as conn:
        expiries = (await conn.execute(text("""
            SELECT DISTINCT expiry FROM options_chain_daily
            WHERE underlying = :u AND expiry < CURRENT_DATE
            ORDER BY expiry DESC LIMIT :n
        """), {"u": cfg.underlying, "n": cfg.max_expiries})).scalars().all()

        trades = []
        for exp in expiries:
            # Find trade date nearest to (expiry - entry_dte)
            target_day_row = (await conn.execute(text("""
                SELECT trade_date FROM options_analytics_daily
                WHERE underlying = :u AND expiry = :e
                  AND trade_date <= :e - make_interval(days => :dte)
                ORDER BY trade_date DESC LIMIT 1
            """), {"u": cfg.underlying, "e": exp, "dte": cfg.entry_dte})).first()
            if not target_day_row:
                continue
            td = target_day_row._mapping["trade_date"]

            # Entry spot
            spot_row = (await conn.execute(text("""
                SELECT spot_close FROM options_analytics_daily
                WHERE underlying = :u AND expiry = :e AND trade_date = :td LIMIT 1
            """), {"u": cfg.underlying, "e": exp, "td": td})).first()
            if not spot_row or spot_row._mapping["spot_close"] is None:
                continue
            spot = float(spot_row._mapping["spot_close"])

            # For each leg, find the nearest available strike + its entry close
            leg_details = []
            valid = True
            for leg in cfg.legs:
                target_strike = spot * (1 + leg.strike_offset_pct / 100)
                chain_row = (await conn.execute(text("""
                    SELECT strike, close FROM options_chain_daily
                    WHERE underlying = :u AND expiry = :e AND trade_date = :td
                      AND option_type = :ot AND close IS NOT NULL
                    ORDER BY ABS(strike - :t) ASC LIMIT 1
                """), {"u": cfg.underlying, "e": exp, "td": td,
                       "ot": leg.option_type, "t": target_strike})).first()
                if not chain_row or chain_row._mapping["close"] is None:
                    valid = False; break
                leg_details.append({
                    "option_type": leg.option_type,
                    "strike": float(chain_row._mapping["strike"]),
                    "entry_price": float(chain_row._mapping["close"]),
                    "qty": leg.qty,
                })
            if not valid:
                continue

            # Expiry close from futures (converges to spot at expiry)
            exp_close_row = (await conn.execute(text("""
                SELECT close FROM index_futures_daily
                WHERE underlying = :u AND expiry = :e AND trade_date = :e LIMIT 1
            """), {"u": cfg.underlying, "e": exp})).first()
            if not exp_close_row or exp_close_row._mapping["close"] is None:
                continue
            expiry_price = float(exp_close_row._mapping["close"])

            # Compute P&L
            pnl_per_share = 0.0
            for leg in leg_details:
                intrinsic = (max(expiry_price - leg["strike"], 0) if leg["option_type"] == "CE"
                             else max(leg["strike"] - expiry_price, 0))
                # qty > 0 (long): pnl = (intrinsic - entry) * qty
                # qty < 0 (short): pnl = (entry - intrinsic) * abs(qty)  ↔  (intrinsic - entry) * qty
                pnl_per_share += (intrinsic - leg["entry_price"]) * leg["qty"]
            pnl_inr = pnl_per_share * cfg.lot_size

            trades.append({
                "expiry": str(exp),
                "entry_date": str(td),
                "entry_spot": spot,
                "expiry_price": expiry_price,
                "legs": leg_details,
                "pnl_per_share": round(pnl_per_share, 2),
                "pnl_inr": round(pnl_inr, 2),
            })

    if not trades:
        return {"n": 0, "note": "no tradeable expiries in range"}

    wins = sum(1 for t in trades if t["pnl_inr"] > 0)
    total = sum(t["pnl_inr"] for t in trades)
    best = max(trades, key=lambda t: t["pnl_inr"])
    worst = min(trades, key=lambda t: t["pnl_inr"])

    return {
        "config": cfg.model_dump(),
        "summary": {
            "n_trades": len(trades),
            "win_rate_pct": round(wins / len(trades) * 100, 2),
            "total_pnl_inr": round(total, 2),
            "avg_pnl_inr": round(total / len(trades), 2),
            "best_trade": {"expiry": best["expiry"], "pnl_inr": best["pnl_inr"]},
            "worst_trade": {"expiry": worst["expiry"], "pnl_inr": worst["pnl_inr"]},
        },
        "trades": trades[:50],
    }
