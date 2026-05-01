"""
Daily-extremes API.

Routes are declared with literal prefixes BEFORE wildcard {pair} routes so
FastAPI doesn't shadow /backtest, /all, /hit-rate as `pair=BACKTEST`.

  GET  /signals/daily_extremes/all
  GET  /signals/daily_extremes/hit-rate
  POST /signals/daily_extremes/backtest
  GET  /signals/daily_extremes/backtest                  -> list runs
  GET  /signals/daily_extremes/backtest/{run_id}         -> single run
  GET  /signals/daily_extremes/backtest/{run_id}/signals
  GET  /signals/daily_extremes/{pair}                    -> live state
  GET  /signals/daily_extremes/{pair}/signals?day=
  GET  /signals/daily_extremes/{pair}/levels?day=
  GET  /signals/daily_extremes/{pair}/factors
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text

from .db import engine

VALID_PAIRS = {"EURUSD", "GBPUSD", "USDJPY"}

router = APIRouter(prefix="/signals/daily_extremes", tags=["daily_extremes"])


# ---------- literal-prefix routes (must come first) ----------

@router.get("/all")
async def state_all():
    async with engine.connect() as conn:
        rows = (await conn.execute(text("SELECT * FROM daily_extremes_state ORDER BY pair"))).all()
    return {"pairs": [dict(r._mapping) for r in rows]}


@router.get("/hit-rate")
async def hit_rate(days: int = Query(30, ge=1, le=365), max_pips: float = Query(20.0, gt=0)):
    sql = """
      SELECT pair, side,
             count(*) AS n_signals,
             count(*) FILTER (WHERE pips_distance <= :max_pips) AS n_hit,
             round(avg(pips_distance)::numeric, 2)             AS avg_pips_distance,
             round(avg(confidence)::numeric, 4)                AS avg_confidence
      FROM daily_extremes_signals
      WHERE resolved = TRUE
        AND trading_day >= (CURRENT_DATE - :days::int)
      GROUP BY pair, side
      ORDER BY pair, side
    """
    async with engine.connect() as conn:
        rows = (await conn.execute(text(sql), {"days": days, "max_pips": max_pips})).all()
    return {"days": days, "max_pips_for_hit": max_pips, "results": [dict(r._mapping) for r in rows]}


class BacktestRequest(BaseModel):
    pair: str
    start_date: date
    end_date: date
    arm_threshold: float = Field(0.55, ge=0.0, le=1.0)
    fire_threshold: float = Field(0.45, ge=0.0, le=1.0)


@router.post("/backtest")
async def enqueue_backtest(req: BacktestRequest):
    pair = req.pair.upper()
    if pair not in VALID_PAIRS:
        raise HTTPException(400, f"unsupported pair {pair}")
    if req.end_date < req.start_date:
        raise HTTPException(400, "end_date < start_date")
    if (req.end_date - req.start_date).days > 365:
        raise HTTPException(400, "backtest range capped at 365 days")
    async with engine.begin() as conn:
        weights_rows = (await conn.execute(
            text("SELECT factor_name, weight FROM extremes_factor_weights WHERE pair = :p"),
            {"p": pair},
        )).all()
        if not weights_rows:
            raise HTTPException(400, f"no weights configured for {pair}")
        weights = {r._mapping["factor_name"]: float(r._mapping["weight"]) for r in weights_rows}
        row = (await conn.execute(
            text("""INSERT INTO extremes_backtest_runs
                    (pair, start_date, end_date, arm_threshold, fire_threshold,
                     weights_snapshot, status)
                    VALUES (:p, :s, :e, :arm, :fire, CAST(:w AS jsonb), 'queued')
                    RETURNING run_id"""),
            {"p": pair, "s": req.start_date, "e": req.end_date,
             "arm": req.arm_threshold, "fire": req.fire_threshold,
             "w": json.dumps(weights)},
        )).first()
    return {"run_id": str(row._mapping["run_id"]), "status": "queued",
            "pair": pair, "start_date": str(req.start_date), "end_date": str(req.end_date),
            "note": "worker polls every 30s — GET /backtest/{run_id} for status"}


@router.get("/backtest")
async def list_backtests(pair: str | None = None, limit: int = Query(20, ge=1, le=200)):
    sql = """SELECT run_id, pair, start_date, end_date, status,
                    n_signals, n_hit_within_20p, hit_rate, avg_pips_distance,
                    median_pips_dist, started_at, finished_at, error_msg
             FROM extremes_backtest_runs"""
    params: dict = {"lim": limit}
    if pair:
        sql += " WHERE pair = :p"
        params["p"] = pair.upper()
    sql += " ORDER BY started_at DESC LIMIT :lim"
    async with engine.connect() as conn:
        rows = (await conn.execute(text(sql), params)).all()
    return {"runs": [dict(r._mapping) for r in rows]}


@router.get("/backtest/{run_id}")
async def get_backtest(run_id: str):
    async with engine.connect() as conn:
        row = (await conn.execute(
            text("SELECT * FROM extremes_backtest_runs WHERE run_id = :r"),
            {"r": run_id},
        )).first()
    if not row:
        raise HTTPException(404, f"run {run_id} not found")
    return dict(row._mapping)


@router.get("/backtest/{run_id}/signals")
async def get_backtest_signals(run_id: str, limit: int = Query(500, ge=1, le=5000)):
    async with engine.connect() as conn:
        rows = (await conn.execute(
            text("""SELECT * FROM extremes_backtest_signals
                    WHERE run_id = :r ORDER BY fired_at LIMIT :lim"""),
            {"r": run_id, "lim": limit},
        )).all()
    return {"run_id": run_id, "count": len(rows), "signals": [dict(r._mapping) for r in rows]}


# ---------- /{pair}/* wildcard routes (must come last) ----------

@router.get("/{pair}")
async def state_one(pair: str):
    pair = pair.upper()
    async with engine.connect() as conn:
        row = (await conn.execute(
            text("SELECT * FROM daily_extremes_state WHERE pair = :p"),
            {"p": pair},
        )).first()
    if not row:
        raise HTTPException(404, f"no state yet for {pair} — engine may not have ticked")
    return dict(row._mapping)


@router.get("/{pair}/signals")
async def signals_for_day(pair: str, day: date | None = Query(None)):
    pair = pair.upper()
    target = day or datetime.now(timezone.utc).date()
    async with engine.connect() as conn:
        rows = (await conn.execute(
            text("""SELECT * FROM daily_extremes_signals
                    WHERE pair = :p AND trading_day = :d
                    ORDER BY fired_at"""),
            {"p": pair, "d": target},
        )).all()
    return {"pair": pair, "day": str(target), "signals": [dict(r._mapping) for r in rows]}


@router.get("/{pair}/levels")
async def levels_for_day(pair: str, day: date | None = Query(None)):
    pair = pair.upper()
    target = day or datetime.now(timezone.utc).date()
    async with engine.connect() as conn:
        row = (await conn.execute(
            text("SELECT * FROM extremes_daily_levels WHERE pair = :p AND trading_day = :d"),
            {"p": pair, "d": target},
        )).first()
    if not row:
        raise HTTPException(404, f"no levels for {pair} on {target}")
    return dict(row._mapping)


@router.get("/{pair}/factors")
async def factor_weights(pair: str):
    pair = pair.upper()
    async with engine.connect() as conn:
        rows = (await conn.execute(
            text("""SELECT factor_name, weight, updated_at
                    FROM extremes_factor_weights
                    WHERE pair = :p
                    ORDER BY weight DESC"""),
            {"p": pair},
        )).all()
    if not rows:
        raise HTTPException(404, f"no weights configured for {pair}")
    return {"pair": pair, "weights": [dict(r._mapping) for r in rows]}
