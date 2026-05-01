"""
Simulated Pattern-Match engine.

Given a target event + instrument + "as-of minute N", find the K historical
reactions whose first-N-minute fingerprint looks closest, then report:
  - analog trajectories (sparse: 5 / 15 / 60 / 240 min offsets in pips)
  - probability rows (follow %, reversion %, avg pips)
  - a 4-state statistical verdict with confidence
  - a concrete trade setup (entry/SL/TP/hold/EV) derived from analog stats
  - the actual realized outcome for post-reveal

Designed to be algorithm-identical to a future live-mode — the only thing that
changes for live is swapping "historical first-N-min" with "streaming first-N-min".
"""

from statistics import fmean, pstdev
from typing import Any

PIP_SIZE = {"EURUSD": 0.0001, "GBPUSD": 0.0001, "USDJPY": 0.01}

DIR_PENALTY = 40.0   # distance penalty for mismatched initial direction
SIM_MINUTES = (5, 15, 60)   # simulation offsets the UI can pick

TRAJECTORY_POINTS = (5, 15, 60, 240)


def pips(delta: float, instrument: str) -> float:
    return delta / PIP_SIZE[instrument]


def _vector(r: dict, at_minute: int) -> dict[str, float | int]:
    """What's 'known' at T+at_minute. All in pips space where comparable."""
    v: dict[str, float | int] = {
        "drift_pips": float(r["lead_up_drift_pips"] or 0),
        "drift_dir":  int(r["drift_direction"] or 0),
    }
    if at_minute >= 5:
        v["spike_pips"]       = float(r["spike_pips"] or 0)
        v["slippage_pips"]    = float(r["slippage_range_pips"] or 0)
        v["initial_dir"]      = int(r["initial_direction"] or 0)
    if at_minute >= 15:
        v["close_15m_pips"]   = _offset_pips(r, "close_15m", r["instrument"])
    if at_minute >= 60:
        v["close_60m_pips"]   = _offset_pips(r, "close_60m", r["instrument"])
    return v


def _offset_pips(r: dict, col: str, instrument: str) -> float:
    v = r.get(col)
    imp = r.get("impact_open")
    if v is None or imp is None:
        return 0.0
    return pips(float(v) - float(imp), instrument)


def _distance(a: dict, b: dict) -> float:
    d = abs(a["drift_pips"] - b["drift_pips"]) * 0.5
    if "spike_pips" in a and "spike_pips" in b:
        d += abs(a["spike_pips"] - b["spike_pips"]) * 1.0
        d += abs(a["slippage_pips"] - b["slippage_pips"]) * 0.3
        if a["initial_dir"] != b["initial_dir"]:
            d += DIR_PENALTY
    if "close_15m_pips" in a and "close_15m_pips" in b:
        d += abs(a["close_15m_pips"] - b["close_15m_pips"]) * 0.8
    if "close_60m_pips" in a and "close_60m_pips" in b:
        d += abs(a["close_60m_pips"] - b["close_60m_pips"]) * 0.6
    return d


def _similarity_pct(dist: float, ref_scale: float = 80.0) -> float:
    """Convert raw distance to a 0-100 similarity score. Smooth + bounded."""
    return max(0.0, min(100.0, 100.0 * (1.0 - dist / ref_scale)))


def _trajectory(r: dict, instrument: str) -> list[dict]:
    out = []
    for m in TRAJECTORY_POINTS:
        col = "close_5m" if m == 5 else f"close_{m}m"
        p = _offset_pips(r, col, instrument)
        if r.get(col) is not None:
            out.append({"minute": m, "pips": round(p, 2)})
    return out


def _analog_outcome_in_target_direction(r: dict, target_dir: int) -> dict[str, float | None]:
    """Measure an analog's outcome signed in the target's initial direction."""
    instrument = r["instrument"]
    imp = float(r["impact_open"]) if r["impact_open"] is not None else None
    if imp is None or target_dir == 0:
        return {"p60": None, "p240": None, "final_dir_matches": None}
    def _px(col):
        v = r.get(col)
        return float(v) if v is not None else None
    p60 = _px("close_60m")
    p240 = _px("close_240m")
    final_same = None if p240 is None else ((p240 - imp) * target_dir > 0)
    return {
        "p60":  None if p60  is None else round(pips((p60  - imp) * target_dir, instrument), 2),
        "p240": None if p240 is None else round(pips((p240 - imp) * target_dir, instrument), 2),
        "final_dir_matches": final_same,
    }


def _compute_verdict_and_setup(
    target_reaction: dict,
    analogs: list[dict],
    instrument: str,
) -> dict[str, Any]:
    initial_dir = int(target_reaction["initial_direction"] or 0)
    impact_open = float(target_reaction["impact_open"] or 0)
    n = len(analogs)

    # signed outcomes in target direction
    per = [_analog_outcome_in_target_direction(a["raw"], initial_dir) for a in analogs]
    p60_vals  = [x["p60"]  for x in per if x["p60"]  is not None]
    p240_vals = [x["p240"] for x in per if x["p240"] is not None]

    pct_follow_60  = round(100 * sum(1 for v in p60_vals  if v > 0) / max(1, len(p60_vals)),  1) if p60_vals  else None
    pct_follow_240 = round(100 * sum(1 for v in p240_vals if v > 0) / max(1, len(p240_vals)), 1) if p240_vals else None
    avg_p60  = round(fmean(p60_vals),  2) if p60_vals  else None
    avg_p240 = round(fmean(p240_vals), 2) if p240_vals else None
    std_p60  = round(pstdev(p60_vals), 2) if len(p60_vals) > 1 else 0.0

    reversion_pct = round(100 * sum(1 for a in analogs if a["raw"]["reversion_minute"] is not None) / max(1, n), 1)
    max_dd_vals = [float(a["raw"]["max_drawdown_pips"] or 0) for a in analogs]
    worst_dd = round(max(max_dd_vals), 1) if max_dd_vals else 0
    avg_dd   = round(fmean(max_dd_vals), 1) if max_dd_vals else 0

    # Verdict rules
    warnings: list[str] = []
    if n < 5: warnings.append(f"Sample size only {n} — low statistical power")

    if n < 3:
        verdict = "INSUFFICIENT"
        confidence = "LOW"
        reason = f"Only {n} analog{'s' if n != 1 else ''} found in this cohort"
    elif pct_follow_60 is not None and avg_p60 is not None and pct_follow_60 >= 65 and avg_p60 >= 12:
        verdict = "FOLLOW"
        if pct_follow_60 >= 75 and avg_p60 >= 22 and n >= 5:
            confidence = "HIGH"
        elif n >= 5:
            confidence = "MEDIUM"
        else:
            confidence = "LOW"
        reason = f"{pct_follow_60}% of analogs continued initial direction, avg +{avg_p60}p at 60 min"
    elif reversion_pct >= 75 and avg_p60 is not None and avg_p60 <= 0:
        verdict = "FADE"
        confidence = "MEDIUM" if n >= 5 else "LOW"
        reason = f"{reversion_pct}% of analogs reverted; avg {avg_p60}p at 60 min in initial direction"
    else:
        verdict = "UNCLEAR"
        confidence = "LOW"
        reason = f"Mixed signal — {pct_follow_60}% follow, avg {avg_p60}p; no directional edge"

    if std_p60 > 25:
        warnings.append(f"Wide outcome spread (±{std_p60}p at 60m) — low consensus")

    # Trade setup
    trade = None
    if verdict == "FOLLOW" and initial_dir != 0 and avg_p60 is not None:
        sl_pips  = max(20.0, round(avg_dd * 1.2, 1))
        tp1_pips = round(avg_p60, 1)
        tp2_pips = round(max(avg_p60, (avg_p240 or avg_p60)), 1)
        p_win    = (pct_follow_60 or 0) / 100.0
        # simple EV using TP1 as target, SL as stop
        ev = round(p_win * tp1_pips - (1 - p_win) * sl_pips, 2)
        trade = {
            "direction": "long" if initial_dir > 0 else "short",
            "entry_minute": 5,
            "entry_price": round(float(target_reaction.get("close_5m") or target_reaction.get("impact_close") or impact_open), 5),
            "sl_pips":  sl_pips,
            "tp1_pips": tp1_pips,
            "tp2_pips": tp2_pips,
            "hold_minutes": 60,
            "expected_value_pips": ev,
            "probability_profitable": pct_follow_60,
        }
    elif verdict == "FADE" and initial_dir != 0 and avg_p60 is not None:
        # fade: enter opposite direction
        fade_dir = -initial_dir
        sl_pips  = max(20.0, round(avg_dd * 1.0, 1))
        tp1_pips = round(abs(avg_p60) if avg_p60 else 20, 1)
        trade = {
            "direction": "long" if fade_dir > 0 else "short",
            "entry_minute": 5,
            "entry_price": round(float(target_reaction.get("close_5m") or impact_open), 5),
            "sl_pips":  sl_pips,
            "tp1_pips": tp1_pips,
            "tp2_pips": tp1_pips,
            "hold_minutes": 60,
            "expected_value_pips": None,
            "probability_profitable": reversion_pct,
        }

    return {
        "verdict": verdict,
        "confidence": confidence,
        "reason": reason,
        "warnings": warnings,
        "probability": {
            "n": n,
            "pct_follow_60":  pct_follow_60,
            "pct_follow_240": pct_follow_240,
            "avg_pips_60":    avg_p60,
            "avg_pips_240":   avg_p240,
            "reversion_rate_pct": reversion_pct,
            "avg_max_dd_pips": avg_dd,
            "worst_max_dd_pips": worst_dd,
            "outcome_std_60_pips": std_p60,
        },
        "trade_setup": trade,
    }


async def run_pattern_match(
    conn,
    event_id: str,
    instrument: str,
    at_minute: int = 5,
    k: int = 5,
) -> dict[str, Any]:
    if at_minute not in SIM_MINUTES:
        raise ValueError(f"at_minute must be one of {SIM_MINUTES}")

    # 1. Fetch target event + its reaction
    target_row = await conn.fetchrow(
        """
        SELECT e.event_id::text, e.event_type, e.country, e.release_time_utc,
               e.actual, e.forecast, e.surprise_raw, e.fed_regime,
               r.lead_up_drift_pips, r.drift_direction,
               r.spike_pips, r.slippage_range_pips, r.initial_direction,
               r.directional_hold_15, r.directional_hold_60, r.directional_hold_240,
               r.reversion_minute, r.max_drawdown_pips, r.resolution_direction,
               r.impact_open, r.impact_close,
               r.close_5m, r.close_15m, r.close_60m, r.close_240m,
               r.instrument
        FROM economic_events e
        JOIN event_reactions r ON r.event_id = e.event_id
        WHERE e.event_id = $1 AND r.instrument = $2
        """,
        event_id, instrument,
    )
    if target_row is None:
        raise ValueError("no reaction for (event_id, instrument)")
    target = dict(target_row)
    target_vec = _vector(target, at_minute)

    # 2. Candidate pool: same event_type, same instrument, same regime (if target has one)
    #    — excluding the target itself
    regime = target.get("fed_regime")
    candidates = await conn.fetch(
        """
        SELECT e.event_id::text, e.event_type, e.country, e.release_time_utc,
               e.surprise_raw, e.fed_regime,
               r.lead_up_drift_pips, r.drift_direction,
               r.spike_pips, r.slippage_range_pips, r.initial_direction,
               r.directional_hold_60, r.directional_hold_240,
               r.reversion_minute, r.max_drawdown_pips, r.resolution_direction,
               r.impact_open, r.impact_close,
               r.close_5m, r.close_15m, r.close_60m, r.close_240m,
               r.instrument
        FROM economic_events e
        JOIN event_reactions r ON r.event_id = e.event_id
        WHERE e.event_type = $1 AND r.instrument = $2 AND e.event_id <> $3
          AND ($4::text IS NULL OR e.fed_regime = $4)
          AND r.impact_open IS NOT NULL
        """,
        target["event_type"], instrument, event_id, regime,
    )
    if not candidates:
        # Fallback: drop regime filter
        candidates = await conn.fetch(
            """
            SELECT e.event_id::text, e.event_type, e.country, e.release_time_utc,
                   e.surprise_raw, e.fed_regime,
                   r.lead_up_drift_pips, r.drift_direction,
                   r.spike_pips, r.slippage_range_pips, r.initial_direction,
                   r.directional_hold_60, r.directional_hold_240,
                   r.reversion_minute, r.max_drawdown_pips, r.resolution_direction,
                   r.impact_open, r.impact_close,
                   r.close_5m, r.close_15m, r.close_60m, r.close_240m,
                   r.instrument
            FROM economic_events e
            JOIN event_reactions r ON r.event_id = e.event_id
            WHERE e.event_type = $1 AND r.instrument = $2 AND e.event_id <> $3
              AND r.impact_open IS NOT NULL
            """,
            target["event_type"], instrument, event_id,
        )

    # 3. Score each
    scored = []
    for c in candidates:
        cd = dict(c)
        cvec = _vector(cd, at_minute)
        dist = _distance(target_vec, cvec)
        scored.append((dist, cd))
    scored.sort(key=lambda x: x[0])
    top = scored[:k]

    analogs = []
    for dist, c in top:
        analogs.append({
            "event_id": c["event_id"],
            "release_time": c["release_time_utc"].isoformat(),
            "regime": c.get("fed_regime"),
            "surprise_raw": float(c["surprise_raw"]) if c.get("surprise_raw") is not None else None,
            "similarity_pct": round(_similarity_pct(dist), 1),
            "distance": round(dist, 2),
            "initial_direction": int(c["initial_direction"] or 0),
            "trajectory": _trajectory(c, instrument),
            "final_direction": int(c["resolution_direction"] or 0),
            "raw": c,
        })

    # 4. Verdict + setup
    vs = _compute_verdict_and_setup(target, analogs, instrument)

    # 5. Actual outcome of target, sliced into pip-space
    target_initial_dir = int(target["initial_direction"] or 0)
    target_impact = float(target["impact_open"] or 0)
    def _actual_px(col):
        v = target.get(col)
        return float(v) if v is not None else None

    actual = {
        "close_5m_pips":   round(pips((_actual_px("close_5m")   or target_impact) - target_impact, instrument) * (target_initial_dir or 1), 2),
        "close_15m_pips":  round(pips((_actual_px("close_15m")  or target_impact) - target_impact, instrument) * (target_initial_dir or 1), 2) if _actual_px("close_15m") else None,
        "close_60m_pips":  round(pips((_actual_px("close_60m")  or target_impact) - target_impact, instrument) * (target_initial_dir or 1), 2) if _actual_px("close_60m") else None,
        "close_240m_pips": round(pips((_actual_px("close_240m") or target_impact) - target_impact, instrument) * (target_initial_dir or 1), 2) if _actual_px("close_240m") else None,
        "max_drawdown_pips": float(target["max_drawdown_pips"] or 0),
        "reversion_minute":  target["reversion_minute"],
    }

    # 6. Simulate the trade setup against the actual outcome (for post-reveal)
    realized = None
    if vs["trade_setup"]:
        ts = vs["trade_setup"]
        # If FOLLOW: direction = target_initial_dir; if FADE: opposite.
        trade_dir = target_initial_dir if vs["verdict"] == "FOLLOW" else -target_initial_dir
        # Did price hit SL first or TP1 first? Use max_drawdown + close_60m as coarse proxy.
        # If max_drawdown >= sl_pips → SL hit (loss).
        # Else if close_60m in direction >= tp1_pips → TP1 hit (win).
        # Else mark-to-market at T+60.
        if float(target["max_drawdown_pips"] or 0) >= ts["sl_pips"]:
            realized = {"outcome": "stop_loss", "pips": -ts["sl_pips"]}
        elif actual["close_60m_pips"] is not None and actual["close_60m_pips"] >= ts["tp1_pips"]:
            realized = {"outcome": "take_profit", "pips": ts["tp1_pips"]}
        else:
            realized = {"outcome": "time_exit", "pips": actual["close_60m_pips"] or 0.0}
        # Flip sign for FADE direction check
        if trade_dir != target_initial_dir:
            # actual values are signed to target_initial_dir; fade inverts them
            if actual["close_60m_pips"] is not None:
                inverted = -actual["close_60m_pips"]
                if float(target["max_drawdown_pips"] or 0) >= ts["sl_pips"]:
                    realized = {"outcome": "stop_loss", "pips": -ts["sl_pips"]}
                elif inverted >= ts["tp1_pips"]:
                    realized = {"outcome": "take_profit", "pips": ts["tp1_pips"]}
                else:
                    realized = {"outcome": "time_exit", "pips": inverted}

    return {
        "target": {
            "event_id": target["event_id"],
            "event_type": target["event_type"],
            "instrument": instrument,
            "release_time": target["release_time_utc"].isoformat(),
            "actual": float(target["actual"]) if target.get("actual") is not None else None,
            "surprise_raw": float(target["surprise_raw"]) if target.get("surprise_raw") is not None else None,
            "regime": target.get("fed_regime"),
            "initial_direction": target_initial_dir,
            "impact_open": target_impact,
        },
        "simulation": {
            "at_minute": at_minute,
            "known_vector": {k2: (round(v, 2) if isinstance(v, float) else v) for k2, v in target_vec.items()},
            "k": k,
        },
        "analogs": [{k2: v for k2, v in a.items() if k2 != "raw"} for a in analogs],
        **vs,
        "actual_outcome": actual,
        "realized": realized,
    }
