import csv
import io
from datetime import datetime

import asyncpg
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import text

from .backtester import run_backtest
from .billing import router as billing_router
from .config import settings
from .db import engine
from .envelope import get_cached_envelope
from .indicators import compute_indicators
from .pattern_match import run_pattern_match
from .commodities import router as commodities_router
from .decision import router as decision_router
from .equity import router as equity_router
from .equity_v2 import router as equity_v2_router
from .fno_scanners import router as fno_scanners_router
from .fno_tools import router as fno_router
from .india import router as india_router
from .india_v2 import router as india_v2_router
from .macro_lens import router as macro_router
from .multi_leg_backtest import router as multi_leg_router
from .rotation_backtest import router as rotation_router
from .learn import router as learn_router
from .scanners import router as scanners_router
from .signals import router as signals_router
from .extremes import router as extremes_router
from .sizing import router as sizing_router
from .user_data import router as user_data_router

app = FastAPI(title="PULSAR API", version="0.1.0")

app.include_router(india_router)
app.include_router(india_v2_router)
app.include_router(fno_router)
app.include_router(fno_scanners_router)
app.include_router(multi_leg_router)
app.include_router(equity_router)
app.include_router(equity_v2_router)
app.include_router(scanners_router)
app.include_router(signals_router)
app.include_router(extremes_router)
app.include_router(decision_router)
app.include_router(rotation_router)
app.include_router(macro_router)
app.include_router(sizing_router)
app.include_router(commodities_router)
app.include_router(user_data_router)
app.include_router(learn_router)
app.include_router(billing_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.get("/health")
async def health():
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT 1"))
        db_ok = result.scalar() == 1
    return {
        "status": "ok",
        "db": db_ok,
        "fred_key_loaded": bool(settings.FRED_API_KEY),
    }


@app.get("/events/count")
async def events_count():
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT COUNT(*) FROM economic_events"))
        return {"count": result.scalar()}


@app.get("/events/by-type")
async def events_by_type():
    async with engine.connect() as conn:
        result = await conn.execute(
            text(
                """
                SELECT event_type, COUNT(*) AS n, MIN(release_time_utc) AS earliest,
                       MAX(release_time_utc) AS latest
                FROM economic_events
                GROUP BY event_type
                ORDER BY event_type
                """
            )
        )
        rows = [dict(r._mapping) for r in result]
    return {"events": rows}


@app.get("/reactions/summary")
async def reactions_summary(
    event_type: str,
    instrument: str,
    regime: str | None = None,
    surprise: str | None = None,
):
    """Aggregate reaction stats for one (event_type, instrument) pair, optionally regime-filtered and surprise-filtered."""
    sql = """
        SELECT
          COUNT(*)                                      AS sample_size,
          AVG(r.spike_pips)                              AS avg_spike_pips,
          AVG(ABS(r.lead_up_drift_pips))                 AS avg_abs_drift_pips,
          AVG(r.slippage_range_pips)                    AS avg_slippage_pips,
          AVG(CASE WHEN r.directional_hold_60  THEN 1.0 ELSE 0.0 END) * 100  AS hold_60_pct,
          AVG(CASE WHEN r.directional_hold_240 THEN 1.0 ELSE 0.0 END) * 100  AS hold_240_pct,
          AVG(CASE WHEN r.reversion_minute IS NOT NULL THEN 1.0 ELSE 0.0 END) * 100 AS reversion_rate_pct,
          AVG(r.reversion_minute)                        AS avg_reversion_minute,
          AVG(r.max_drawdown_pips)                       AS avg_max_dd_pips,
          MIN(e.release_time_utc)                        AS first_release,
          MAX(e.release_time_utc)                        AS last_release
        FROM event_reactions r
        JOIN economic_events e ON e.event_id = r.event_id
        WHERE e.event_type = :et AND r.instrument = :inst
    """
    params = {"et": event_type, "inst": instrument}
    if regime:
        sql += " AND e.fed_regime = :regime"
        params["regime"] = regime
    if surprise == "positive":
        sql += " AND e.surprise_raw > 0"
    elif surprise == "negative":
        sql += " AND e.surprise_raw < 0"
    async with engine.connect() as conn:
        row = (await conn.execute(text(sql), params)).one()
    return {
        "event_type": event_type,
        "instrument": instrument,
        "regime": regime or "all",
        "surprise": surprise or "all",
        **{k: (float(v) if v is not None and not isinstance(v, (bool,)) and hasattr(v, "__float__") else v)
           for k, v in dict(row._mapping).items()},
    }


@app.get("/reactions/envelope")
async def reactions_envelope(event_type: str, instrument: str, regime: str | None = None):
    """Per-minute p5/p16/median/p84/p95 pip envelope for the cohort. Cached in Redis."""
    env = await get_cached_envelope(event_type, instrument, regime)
    return {"event_type": event_type, "instrument": instrument, "regime": regime or "all", "envelope": env}


@app.get("/reactions/distributions")
async def reactions_distributions(
    event_type: str,
    instrument: str,
    regime: str | None = None,
    surprise: str | None = None,
):
    """Bundle endpoint — histograms + cross-pair + consistency for a cohort."""
    cohort_filter = "WHERE e.event_type = :et AND r.instrument = :inst"
    params: dict = {"et": event_type, "inst": instrument}
    if regime:
        cohort_filter += " AND e.fed_regime = :regime"
        params["regime"] = regime
    if surprise == "positive":
        cohort_filter += " AND e.surprise_raw > 0"
    elif surprise == "negative":
        cohort_filter += " AND e.surprise_raw < 0"

    histo_sql = f"""
      WITH c AS (
        SELECT r.spike_pips, r.max_drawdown_pips, r.reversion_minute, r.initial_direction
        FROM event_reactions r
        JOIN economic_events e ON e.event_id = r.event_id
        {cohort_filter}
      )
      SELECT
        (SELECT COUNT(*) FROM c)                                                   AS sample,
        (SELECT jsonb_agg(jsonb_build_object('bucket', label, 'n', n) ORDER BY ord)
           FROM (
             SELECT 1 AS ord, '0-10'   AS label, COUNT(*) AS n FROM c WHERE spike_pips <  10 UNION ALL
             SELECT 2, '10-20',   COUNT(*) FROM c WHERE spike_pips >= 10  AND spike_pips <  20 UNION ALL
             SELECT 3, '20-30',   COUNT(*) FROM c WHERE spike_pips >= 20  AND spike_pips <  30 UNION ALL
             SELECT 4, '30-50',   COUNT(*) FROM c WHERE spike_pips >= 30  AND spike_pips <  50 UNION ALL
             SELECT 5, '50-75',   COUNT(*) FROM c WHERE spike_pips >= 50  AND spike_pips <  75 UNION ALL
             SELECT 6, '75-100',  COUNT(*) FROM c WHERE spike_pips >= 75  AND spike_pips < 100 UNION ALL
             SELECT 7, '100+',    COUNT(*) FROM c WHERE spike_pips >= 100
           ) t)                                                                     AS spike_hist,
        (SELECT jsonb_agg(jsonb_build_object('bucket', label, 'n', n) ORDER BY ord)
           FROM (
             SELECT 1 AS ord, '0-10'  AS label, COUNT(*) AS n FROM c WHERE max_drawdown_pips <  10 UNION ALL
             SELECT 2, '10-25',   COUNT(*) FROM c WHERE max_drawdown_pips >= 10  AND max_drawdown_pips <  25 UNION ALL
             SELECT 3, '25-50',   COUNT(*) FROM c WHERE max_drawdown_pips >= 25  AND max_drawdown_pips <  50 UNION ALL
             SELECT 4, '50-100',  COUNT(*) FROM c WHERE max_drawdown_pips >= 50  AND max_drawdown_pips < 100 UNION ALL
             SELECT 5, '100+',    COUNT(*) FROM c WHERE max_drawdown_pips >= 100
           ) t)                                                                     AS dd_hist,
        (SELECT jsonb_agg(jsonb_build_object('bucket', label, 'n', n) ORDER BY ord)
           FROM (
             SELECT 1 AS ord, 'never'  AS label, COUNT(*) AS n FROM c WHERE reversion_minute IS NULL UNION ALL
             SELECT 2, '0-10',    COUNT(*) FROM c WHERE reversion_minute <  10 UNION ALL
             SELECT 3, '10-30',   COUNT(*) FROM c WHERE reversion_minute >= 10  AND reversion_minute <  30 UNION ALL
             SELECT 4, '30-60',   COUNT(*) FROM c WHERE reversion_minute >= 30  AND reversion_minute <  60 UNION ALL
             SELECT 5, '60-120',  COUNT(*) FROM c WHERE reversion_minute >= 60  AND reversion_minute < 120 UNION ALL
             SELECT 6, '120-240', COUNT(*) FROM c WHERE reversion_minute >= 120
           ) t)                                                                     AS rev_hist,
        (SELECT STDDEV_POP(spike_pips) FROM c)                                      AS spike_std,
        (SELECT AVG(spike_pips) FROM c)                                             AS spike_mean,
        (SELECT 100.0 * SUM(CASE WHEN initial_direction = 1 THEN 1 ELSE 0 END) /
                        NULLIF(COUNT(*), 0) FROM c WHERE initial_direction != 0)    AS pct_up
    """

    cross_sql = """
      SELECT r.instrument,
             COUNT(*)                                                     AS n,
             AVG(r.spike_pips)                                             AS avg_spike_pips,
             AVG(CASE WHEN r.directional_hold_60  THEN 1.0 ELSE 0.0 END) * 100 AS hold_60_pct,
             AVG(CASE WHEN r.directional_hold_240 THEN 1.0 ELSE 0.0 END) * 100 AS hold_240_pct,
             AVG(r.max_drawdown_pips)                                     AS avg_max_dd_pips
      FROM event_reactions r
      JOIN economic_events e ON e.event_id = r.event_id
      WHERE e.event_type = :et
      GROUP BY r.instrument
      ORDER BY r.instrument
    """

    async with engine.connect() as conn:
        h_row = (await conn.execute(text(histo_sql), params)).one()
        cross_rows = (await conn.execute(text(cross_sql), {"et": event_type})).all()

    m = dict(h_row._mapping)
    sample = m["sample"] or 0
    spike_mean = float(m["spike_mean"] or 0)
    spike_std = float(m["spike_std"] or 0)
    pct_up = float(m["pct_up"]) if m["pct_up"] is not None else None
    consistency = {
        "spike_mean": round(spike_mean, 2),
        "spike_std": round(spike_std, 2),
        "spike_cv": round(spike_std / spike_mean, 3) if spike_mean > 0 else None,
        "pct_up": round(pct_up, 1) if pct_up is not None else None,
        "direction_agreement_pct": round(abs(pct_up - 50) + 50, 1) if pct_up is not None else None,
    }
    return {
        "event_type": event_type,
        "instrument": instrument,
        "regime": regime or "all",
        "surprise": surprise or "all",
        "sample": sample,
        "spike_hist": m["spike_hist"] or [],
        "dd_hist": m["dd_hist"] or [],
        "rev_hist": m["rev_hist"] or [],
        "consistency": consistency,
        "cross_pair": [dict(r._mapping) for r in cross_rows],
    }


class BacktestRequest(BaseModel):
    event_type: str
    instrument: str
    regime: str | None = None
    surprise: str | None = None
    direction: str                   # "with_initial" | "against_initial" | "long" | "short"
    entry_minute: int                # 5 | 15 | 60
    exit_minute: int                 # 15 | 60 | 240


@app.get("/export/reactions.csv")
async def export_reactions_csv(
    event_type: str,
    instrument: str,
    regime: str | None = None,
    surprise: str | None = None,
):
    """Download the full cohort of reactions as CSV."""
    sql = """
      SELECT e.event_type, e.country, e.release_time_utc, e.actual,
             e.prior_mean_12, e.surprise_raw, e.surprise_norm, e.fed_regime,
             r.instrument, r.lead_up_drift_pips, r.drift_direction, r.spike_pips,
             r.slippage_range_pips, r.initial_direction,
             r.directional_hold_15, r.directional_hold_60, r.directional_hold_240,
             r.reversion_minute, r.max_drawdown_pips, r.resolution_direction,
             r.impact_open, r.impact_close, r.close_15m, r.close_60m, r.close_240m
      FROM event_reactions r
      JOIN economic_events e ON e.event_id = r.event_id
      WHERE e.event_type = :et AND r.instrument = :inst
    """
    params = {"et": event_type, "inst": instrument}
    if regime:
        sql += " AND e.fed_regime = :regime"
        params["regime"] = regime
    if surprise == "positive":
        sql += " AND e.surprise_raw > 0"
    elif surprise == "negative":
        sql += " AND e.surprise_raw < 0"
    sql += " ORDER BY e.release_time_utc"

    async with engine.connect() as conn:
        rows = (await conn.execute(text(sql), params)).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    headers = [
        "event_type", "country", "release_time_utc", "actual",
        "prior_mean_12", "surprise_raw", "surprise_norm", "fed_regime",
        "instrument", "lead_up_drift_pips", "drift_direction", "spike_pips",
        "slippage_range_pips", "initial_direction",
        "directional_hold_15", "directional_hold_60", "directional_hold_240",
        "reversion_minute", "max_drawdown_pips", "resolution_direction",
        "impact_open", "impact_close", "close_15m", "close_60m", "close_240m",
    ]
    writer.writerow(headers)
    for r in rows:
        m = r._mapping
        writer.writerow([m[h] if m[h] is not None else "" for h in headers])

    filename = f"pulsar_{event_type}_{instrument}_{regime or 'all'}_{surprise or 'all'}.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@app.post("/backtest")
async def backtest(req: BacktestRequest):
    db_url = settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(db_url)
    try:
        result = await run_backtest(conn, req.model_dump())
        return result
    finally:
        await conn.close()


@app.get("/pattern-match")
async def pattern_match(event_id: str, instrument: str, at_minute: int = 5, k: int = 5):
    """Simulated Pattern-Match: find K historical analogs of a target event as-of T+at_minute, return verdict + trade setup + actual outcome."""
    db_url = settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://")
    conn = await asyncpg.connect(db_url)
    try:
        return await run_pattern_match(conn, event_id, instrument, at_minute, k)
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        await conn.close()


@app.get("/reactions/by-regime")
async def reactions_by_regime(event_type: str, instrument: str):
    """Compare reactions across Fed regimes for one (event_type, instrument) pair."""
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                SELECT
                  COALESCE(e.fed_regime, 'untagged')             AS regime,
                  COUNT(*)                                        AS n,
                  AVG(r.spike_pips)                               AS avg_spike_pips,
                  AVG(CASE WHEN r.directional_hold_60  THEN 1.0 ELSE 0.0 END) * 100 AS hold_60_pct,
                  AVG(CASE WHEN r.directional_hold_240 THEN 1.0 ELSE 0.0 END) * 100 AS hold_240_pct,
                  AVG(r.max_drawdown_pips)                        AS avg_max_dd_pips
                FROM event_reactions r
                JOIN economic_events e ON e.event_id = r.event_id
                WHERE e.event_type = :et AND r.instrument = :inst
                GROUP BY e.fed_regime
                ORDER BY n DESC
                """
            ),
            {"et": event_type, "inst": instrument},
        )
        return {"event_type": event_type, "instrument": instrument,
                "by_regime": [dict(r._mapping) for r in rows]}


@app.get("/reactions/count")
async def reactions_count():
    async with engine.connect() as conn:
        rows = await conn.execute(
            text(
                """
                SELECT e.event_type, r.instrument, COUNT(*) AS n
                FROM event_reactions r
                JOIN economic_events e ON e.event_id = r.event_id
                GROUP BY e.event_type, r.instrument
                ORDER BY e.event_type, r.instrument
                """
            )
        )
        return {"reactions": [dict(r._mapping) for r in rows]}


@app.get("/events")
async def list_events(event_type: str, limit: int = 50, offset: int = 0, regime: str | None = None):
    sql = """
        SELECT event_id::text, event_type, country, release_time_utc, actual, fed_regime
        FROM economic_events
        WHERE event_type = :et
    """
    params = {"et": event_type, "limit": limit, "offset": offset}
    if regime:
        sql += " AND fed_regime = :regime"
        params["regime"] = regime
    sql += " ORDER BY release_time_utc DESC LIMIT :limit OFFSET :offset"
    async with engine.connect() as conn:
        rows = await conn.execute(text(sql), params)
        return {"events": [dict(r._mapping) for r in rows]}


@app.get("/events/{event_id}")
async def get_event(event_id: str):
    async with engine.connect() as conn:
        result = await conn.execute(
            text(
                """
                SELECT event_id::text, event_type, country, release_time_utc, actual,
                       forecast, prior, surprise_norm, fed_regime
                FROM economic_events WHERE event_id = :id
                """
            ),
            {"id": event_id},
        )
        row = result.first()
    if not row:
        raise HTTPException(404, "event not found")
    return dict(row._mapping)


@app.get("/events/{event_id}/reaction")
async def get_reaction(event_id: str, instrument: str):
    async with engine.connect() as conn:
        result = await conn.execute(
            text(
                """
                SELECT lead_up_drift_pips, drift_direction, spike_pips,
                       slippage_range_pips, initial_direction,
                       directional_hold_15, directional_hold_60, directional_hold_240,
                       reversion_minute, max_drawdown_pips, resolution_direction,
                       impact_open, impact_close,
                       close_5m, close_15m, close_60m, close_240m
                FROM event_reactions
                WHERE event_id = :id AND instrument = :inst
                """
            ),
            {"id": event_id, "inst": instrument},
        )
        row = result.first()
    if not row:
        raise HTTPException(404, "reaction not found")
    return dict(row._mapping)


TIMEFRAME_BUCKET = {
    "1m":  None,          # use base table, no bucketing
    "5m":  "5 minutes",
    "15m": "15 minutes",
    "1h":  "1 hour",
    "4h":  "4 hours",
    "1d":  "1 day",
}


@app.get("/candles")
async def get_candles(
    instrument: str,
    from_: datetime,
    to: datetime,
    timeframe: str = "1m",
    indicators: str | None = None,
):
    if timeframe not in TIMEFRAME_BUCKET:
        raise HTTPException(400, f"timeframe must be one of {list(TIMEFRAME_BUCKET)}")
    bucket = TIMEFRAME_BUCKET[timeframe]
    if bucket is None:
        sql = """
          SELECT time, open, high, low, close, volume
          FROM price_candles
          WHERE instrument = :inst AND time >= :from_ AND time <= :to
          ORDER BY time
        """
    else:
        sql = f"""
          SELECT
            time_bucket(INTERVAL '{bucket}', time) AS time,
            first(open, time) AS open,
            max(high)          AS high,
            min(low)           AS low,
            last(close, time)  AS close,
            sum(volume)        AS volume
          FROM price_candles
          WHERE instrument = :inst AND time >= :from_ AND time <= :to
          GROUP BY 1
          ORDER BY 1
        """
    async with engine.connect() as conn:
        rows = (await conn.execute(text(sql), {"inst": instrument, "from_": from_, "to": to})).all()
    candles_out = [
        {
            "time": int(r._mapping["time"].timestamp()),
            "open": float(r._mapping["open"]),
            "high": float(r._mapping["high"]),
            "low":  float(r._mapping["low"]),
            "close": float(r._mapping["close"]),
            "volume": int(r._mapping["volume"] or 0),
        }
        for r in rows
    ]
    indicator_out: list[dict] = []
    if indicators:
        indicator_out = compute_indicators(
            [c["time"]  for c in candles_out],
            [c["close"] for c in candles_out],
            indicators,
        )
    return {"instrument": instrument, "candles": candles_out, "indicators": indicator_out}


@app.get("/candles/count")
async def candles_count():
    async with engine.connect() as conn:
        total = (await conn.execute(text("SELECT COUNT(*) FROM price_candles"))).scalar()
        by_pair = (
            await conn.execute(
                text(
                    """
                    SELECT instrument,
                           COUNT(*) AS n,
                           MIN(time) AS earliest,
                           MAX(time) AS latest
                    FROM price_candles
                    GROUP BY instrument
                    ORDER BY instrument
                    """
                )
            )
        )
        rows = [dict(r._mapping) for r in by_pair]
    return {"total": total, "by_instrument": rows}
