"""
User-data API — saved scans library + alert subscriptions.
Schema lives in 04_user_data_schema.sql.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import text

from .db import engine

router = APIRouter(prefix="", tags=["user-data"])


def _email(header: str | None) -> str:
    if not header:
        raise HTTPException(401, "missing X-User-Email header")
    return header.lower().strip()


# ---------- Saved scans ----------

class ScanCreate(BaseModel):
    name: str
    scan_type: str          # 'breakout' / 'crossover' / 'relative_value' / 'custom'
    params: dict[str, Any]


@router.get("/scans")
async def list_scans(x_user_email: str | None = Header(default=None)):
    email = _email(x_user_email)
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT scan_id::text, name, scan_type, params, created_at
            FROM saved_scans WHERE user_email = :e
            ORDER BY created_at DESC
        """), {"e": email})
        return {"scans": [dict(r._mapping) for r in rows]}


@router.post("/scans")
async def create_scan(body: ScanCreate, x_user_email: str | None = Header(default=None)):
    email = _email(x_user_email)
    import json
    async with engine.begin() as conn:
        scan_id = (await conn.execute(text("""
            INSERT INTO saved_scans (user_email, name, scan_type, params)
            VALUES (:e, :n, :t, CAST(:p AS jsonb))
            ON CONFLICT (user_email, name) DO UPDATE
              SET scan_type = EXCLUDED.scan_type, params = EXCLUDED.params
            RETURNING scan_id::text
        """), {"e": email, "n": body.name, "t": body.scan_type,
               "p": json.dumps(body.params)})).scalar()
    return {"scan_id": scan_id, "name": body.name}


@router.delete("/scans/{scan_id}")
async def delete_scan(scan_id: str, x_user_email: str | None = Header(default=None)):
    email = _email(x_user_email)
    async with engine.begin() as conn:
        await conn.execute(
            text("DELETE FROM saved_scans WHERE scan_id::text = :s AND user_email = :e"),
            {"s": scan_id, "e": email},
        )
    return {"ok": True}


@router.post("/scans/{scan_id}/run")
async def run_saved_scan(scan_id: str, x_user_email: str | None = Header(default=None)):
    """Execute a saved scan against current data and return matches.
    Maps scan_type+params to the canonical /scanners endpoint.
    """
    from .scanners import (
        golden_cross, death_cross, fifty_two_w_high, fifty_two_w_low,
        volume_spike, ma_crossover, relative_value, momentum_top,
        oversold_bounce, overbought_fade,
    )
    email = _email(x_user_email)
    async with engine.connect() as conn:
        row = (await conn.execute(
            text("""SELECT scan_type, params FROM saved_scans
                    WHERE scan_id::text = :s AND user_email = :e"""),
            {"s": scan_id, "e": email},
        )).first()
    if not row:
        raise HTTPException(404, "scan not found")

    scan_type = row._mapping["scan_type"]
    params = row._mapping["params"] or {}
    universe = params.get("universe", "nifty200")

    handler_map = {
        "golden_cross":    lambda: golden_cross(universe=universe),
        "death_cross":     lambda: death_cross(universe=universe),
        "52w_high":        lambda: fifty_two_w_high(universe=universe),
        "52w_low":         lambda: fifty_two_w_low(universe=universe),
        "volume_spike":    lambda: volume_spike(universe=universe, mult=params.get("mult", 3.0)),
        "ma_crossover":    lambda: ma_crossover(
                              fast=params.get("fast", 20),
                              slow=params.get("slow", 50),
                              direction=params.get("direction", "bullish"),
                              universe=universe,
                          ),
        "relative_value":  lambda: relative_value(universe=universe),
        "momentum_top":    lambda: momentum_top(universe=universe),
        "oversold":        lambda: oversold_bounce(universe=universe),
        "overbought":      lambda: overbought_fade(universe=universe),
        "breakout":        lambda: fifty_two_w_high(universe=universe),  # alias
        "crossover":       lambda: golden_cross(universe=universe),       # alias
    }
    handler = handler_map.get(scan_type)
    if not handler:
        raise HTTPException(400, f"unknown scan_type '{scan_type}'")
    result = await handler()
    return {"scan_id": scan_id, "scan_type": scan_type, "params": params, "result": result}


# ---------- Alert subscriptions ----------

class AlertCreate(BaseModel):
    kind: str                              # 'price_above' / 'price_below' / 'exit_tag' / 'event_proximity'
    symbol: str | None = None
    threshold: float | None = None
    params: dict[str, Any] | None = None


@router.get("/alerts")
async def list_alerts(x_user_email: str | None = Header(default=None)):
    email = _email(x_user_email)
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT sub_id::text, kind, symbol, threshold, params, active, created_at
            FROM alert_subscriptions WHERE user_email = :e
            ORDER BY created_at DESC
        """), {"e": email})
        return {"alerts": [dict(r._mapping) for r in rows]}


@router.post("/alerts")
async def create_alert(body: AlertCreate, x_user_email: str | None = Header(default=None)):
    email = _email(x_user_email)
    import json
    async with engine.begin() as conn:
        sub_id = (await conn.execute(text("""
            INSERT INTO alert_subscriptions (user_email, kind, symbol, threshold, params)
            VALUES (:e, :k, :s, :t, CAST(:p AS jsonb))
            RETURNING sub_id::text
        """), {"e": email, "k": body.kind,
               "s": body.symbol.upper() if body.symbol else None,
               "t": body.threshold,
               "p": json.dumps(body.params or {})})).scalar()
    return {"sub_id": sub_id}


@router.patch("/alerts/{sub_id}")
async def toggle_alert(sub_id: str, active: bool, x_user_email: str | None = Header(default=None)):
    email = _email(x_user_email)
    async with engine.begin() as conn:
        await conn.execute(text("""
            UPDATE alert_subscriptions SET active = :a
            WHERE sub_id::text = :s AND user_email = :e
        """), {"s": sub_id, "e": email, "a": active})
    return {"ok": True}


@router.delete("/alerts/{sub_id}")
async def delete_alert(sub_id: str, x_user_email: str | None = Header(default=None)):
    email = _email(x_user_email)
    async with engine.begin() as conn:
        await conn.execute(
            text("DELETE FROM alert_subscriptions WHERE sub_id::text = :s AND user_email = :e"),
            {"s": sub_id, "e": email},
        )
    return {"ok": True}
