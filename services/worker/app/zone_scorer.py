"""
Zone-probability scorer for daily extremes.

Each factor returns a score in [0, 1]. Final zone_prob = sum(weight_i * score_i).
Weights live in `extremes_factor_weights` and are normalised at scoring time.

The scorer also computes a fundamentals BIAS — a directional vector built from
today's economic events × cross-asset chains × surprise sign. The bias does
two things:
  1. Asymmetrically boosts the zone score for the side aligned with bias
     (bullish bias → 'low' candidate gets priority because the day's L is
     usually printed early then trended away from).
  2. Is exposed in zone_factors and bias_drivers for the UI.

Pure functions — no DB writes. The orchestrator passes pre-fetched data.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any

# Pip size per pair (smallest tradable price increment in price units).
PIP_SIZE = {"EURUSD": 0.0001, "GBPUSD": 0.0001, "USDJPY": 0.01}

# Currencies present in each pair, ordered (base, quote).
PAIR_CCY = {"EURUSD": ("EUR", "USD"), "GBPUSD": ("GBP", "USD"), "USDJPY": ("USD", "JPY")}

# Map event country code → currency it affects most directly.
COUNTRY_CCY = {"US": "USD", "EU": "EUR", "DE": "EUR", "GB": "GBP", "UK": "GBP", "JP": "JPY"}


# ---------- 1. time-of-day cluster prior ----------

def score_time_cluster(asof: datetime, time_cluster_row: dict | None, side: str) -> float:
    if time_cluster_row is None:
        return 0.0
    p = time_cluster_row["p_high"] if side == "high" else time_cluster_row["p_low"]
    # raw probabilities are tiny (~0.01-0.05 per 15-min bucket). Rescale so the
    # top buckets register near 1.0. A 4% bucket is meaningful.
    return min(1.0, float(p) * 25.0)


# ---------- 2. ADR completion ----------

def score_adr_completion(current_high: float, current_low: float, adr_pips: float, pip_size: float, side: str) -> float:
    if adr_pips <= 0 or pip_size <= 0:
        return 0.0
    used = (current_high - current_low) / pip_size
    pct = used / adr_pips
    # Curve: 0 at <50% used, ramps to 1.0 at 100%, plateau above.
    if pct < 0.5:
        return 0.0
    if pct >= 1.0:
        return 1.0
    return (pct - 0.5) / 0.5


# ---------- 3. event proximity ----------

def score_event_proximity(asof: datetime, todays_events: list[dict]) -> tuple[float, list[dict]]:
    """Score is high when a high-impact event released within last 30min OR is due in next 30min."""
    if not todays_events:
        return 0.0, []
    best = 0.0
    drivers: list[dict] = []
    for ev in todays_events:
        rel = ev["release_time_utc"]
        if rel.tzinfo is None:
            rel = rel.replace(tzinfo=timezone.utc)
        delta_min = (rel - asof).total_seconds() / 60.0
        score = 0.0
        if -30 <= delta_min <= 30:
            score = 1.0 - abs(delta_min) / 30.0
        elif -120 <= delta_min < -30:
            score = max(0.0, 0.4 - (abs(delta_min) - 30) / 90.0 * 0.4)
        if score > best:
            best = score
        if score > 0.0:
            drivers.append({
                "event_type": ev["event_type"],
                "country": ev.get("country"),
                "minutes_from_now": round(delta_min, 1),
                "surprise_z": ev.get("surprise_z_consensus") or ev.get("surprise_norm"),
                "score": round(score, 3),
            })
    return best, drivers


# ---------- 4. liquidity pool proximity ----------

def score_liquidity_pool(price: float, levels: dict, pip_size: float) -> float:
    pools = []
    for k in ("prev_day_high", "prev_day_low", "prev_week_high", "prev_week_low",
              "asia_high", "asia_low"):
        v = levels.get(k)
        if v is not None:
            pools.append(float(v))
    pools.extend(_round_numbers_near(price, pip_size))
    if not pools:
        return 0.0
    nearest = min(abs(price - p) / pip_size for p in pools)
    # within 5 pips → strong; within 20 → moderate; beyond 40 → 0
    if nearest <= 5:
        return 1.0 - nearest / 10.0
    if nearest <= 20:
        return 0.5 - (nearest - 5) / 30.0
    if nearest <= 40:
        return max(0.0, 0.2 - (nearest - 20) / 100.0)
    return 0.0


def _round_numbers_near(price: float, pip_size: float) -> list[float]:
    # nearest 50-pip and 100-pip round numbers
    grid = pip_size * 50
    n = round(price / grid)
    return [n * grid, (n - 1) * grid, (n + 1) * grid]


# ---------- 5. session phase ----------

def score_session_phase(asof: datetime) -> float:
    """Sessions where reversals cluster: London open (07:00-08:00 UTC), London close
    (15:00-16:30 UTC), NY afternoon (18:00-20:00 UTC). Asia overnight scores low."""
    h = asof.hour + asof.minute / 60.0
    if 7.0 <= h <= 8.5:
        return 1.0
    if 12.5 <= h <= 14.0:    # NY open
        return 0.85
    if 15.0 <= h <= 16.5:    # London close
        return 1.0
    if 18.0 <= h <= 20.0:    # NY afternoon fix
        return 0.7
    if 0.0 <= h <= 6.0:      # Asia
        return 0.15
    return 0.4


# ---------- 6. higher-TF exhaustion ----------

def score_higher_tf_exhaustion(daily_bar: dict | None, daily_atr14: float | None, pip_size: float) -> float:
    if not daily_bar or not daily_atr14 or daily_atr14 <= 0 or pip_size <= 0:
        return 0.0
    body = abs(daily_bar["close"] - daily_bar["open"]) / pip_size
    atr_pips = daily_atr14 / pip_size
    ratio = body / atr_pips
    if ratio < 0.6:
        return 0.0
    return min(1.0, (ratio - 0.6) / 0.9)


# ---------- 7. pivot proximity ----------

def score_pivot_proximity(price: float, levels: dict, pip_size: float) -> float:
    pivots = [levels.get(k) for k in ("pivot_r1", "pivot_r2", "pivot_r3",
                                      "pivot_s1", "pivot_s2", "pivot_s3")]
    pivots = [float(p) for p in pivots if p is not None]
    if not pivots:
        return 0.0
    nearest = min(abs(price - p) / pip_size for p in pivots)
    if nearest <= 8:
        return 1.0 - nearest / 16.0
    if nearest <= 25:
        return 0.5 - (nearest - 8) / 50.0
    return 0.0


# ---------- 8. session VWAP deviation ----------

def score_vwap_deviation(price: float, vwap: float, vwap_std: float, pip_size: float) -> float:
    if not vwap or not vwap_std or vwap_std <= 0:
        return 0.0
    z = abs(price - vwap) / vwap_std
    if z < 1.5:
        return 0.0
    return min(1.0, (z - 1.5) / 1.5)


# ---------- 9. correlated pair alignment ----------

def score_correlated_pair(pair: str, dxy_at_extreme: bool | None, side: str) -> float:
    """USD-major pairs: if DXY is at 5-day extreme aligned with our side, boost."""
    if dxy_at_extreme is None:
        return 0.0
    return 0.8 if dxy_at_extreme else 0.0


# ---------- 10. fundamentals bias ----------

def compute_fundamentals_bias(pair: str, todays_events: list[dict], chains: list[dict]) -> dict:
    """Build a directional bias for `pair` from today's surprises + cross-asset chains.

    Returns: {"dir": +1/-1/0, "strength": 0..1, "drivers": [...]}
    """
    base, quote = PAIR_CCY[pair]
    # accumulate signed effect on `pair` (positive = pair should rise)
    total_effect = 0.0
    abs_effect = 0.0
    drivers: list[dict] = []

    # build chain lookup: (event_type, downstream_instrument) -> edge
    chain_idx: dict[tuple[str, str], dict] = {}
    for c in chains:
        chain_idx[(c["event_type"], c["downstream_instrument"])] = c

    for ev in todays_events:
        sz = ev.get("surprise_z_consensus")
        if sz is None:
            sz = ev.get("surprise_norm")
        if sz is None:
            continue
        # 1) direct chain edge for this pair
        edge = chain_idx.get((ev["event_type"], pair))
        if edge:
            confidence = float(edge.get("confidence") or 0.5)
            mag = float(edge.get("magnitude_avg") or 0.0)
            sign = int(edge["expected_direction"]) * (1 if float(sz) >= 0 else -1)
            effect = sign * confidence * min(1.0, mag / 30.0) * min(1.0, abs(float(sz)))
            total_effect += effect
            abs_effect  += abs(effect)
            drivers.append({
                "event_type": ev["event_type"],
                "surprise_z": float(sz),
                "expected_dir": sign,
                "via": "chain",
                "weight": round(effect, 4),
            })
            continue
        # 2) fallback: monetary-policy heuristic via affected currency
        ev_ccy = COUNTRY_CCY.get((ev.get("country") or "").upper())
        if not ev_ccy:
            continue
        # hawkish surprise (hot CPI, hot NFP, hawkish rate decision) → ev_ccy strengthens
        hawk_types = {"CPI", "CORE_CPI", "NFP", "PCE", "CORE_PCE", "FED_FUNDS", "ECB_RATE", "BOE_RATE", "BOJ_RATE", "GDP"}
        if ev["event_type"] not in hawk_types:
            continue
        ccy_dir = 1 if float(sz) >= 0 else -1
        # translate currency direction to pair direction
        if ev_ccy == base:
            pair_dir = ccy_dir
        elif ev_ccy == quote:
            pair_dir = -ccy_dir
        else:
            continue
        effect = pair_dir * 0.4 * min(1.0, abs(float(sz)))
        total_effect += effect
        abs_effect  += abs(effect)
        drivers.append({
            "event_type": ev["event_type"],
            "surprise_z": float(sz),
            "expected_dir": pair_dir,
            "via": "heuristic",
            "weight": round(effect, 4),
        })

    if abs_effect == 0:
        return {"dir": 0, "strength": 0.0, "drivers": []}
    direction = 1 if total_effect > 0 else -1
    strength = min(1.0, abs(total_effect))
    return {"dir": direction, "strength": round(strength, 4), "drivers": drivers}


def score_fundamentals_bias(bias: dict, side: str) -> float:
    """Asymmetric: if bias is bullish, the day's LOW is the high-prob extreme to detect
    (price reversed up from there). Bearish bias → HIGH is the high-prob extreme."""
    if bias["dir"] == 0:
        return 0.0
    if bias["dir"] > 0 and side == "low":
        return bias["strength"]
    if bias["dir"] < 0 and side == "high":
        return bias["strength"]
    return bias["strength"] * 0.2  # against-bias side gets some credit, less


# ---------- master scorer ----------

def score_zone(
    *,
    pair: str,
    asof: datetime,
    side: str,
    weights: dict[str, float],
    current_high: float,
    current_low: float,
    last_price: float,
    adr_pips: float,
    levels: dict,
    time_cluster_row: dict | None,
    todays_events: list[dict],
    chains: list[dict],
    daily_bar: dict | None,
    daily_atr_pips: float | None,
    session_vwap: float | None,
    session_vwap_std: float | None,
    dxy_at_extreme: bool | None,
) -> dict:
    pip = PIP_SIZE[pair]
    candidate_price = current_high if side == "high" else current_low

    bias = compute_fundamentals_bias(pair, todays_events, chains)

    raw = {
        "time_cluster":         score_time_cluster(asof, time_cluster_row, side),
        "adr_completion":       score_adr_completion(current_high, current_low, adr_pips, pip, side),
        "event_proximity":      score_event_proximity(asof, todays_events)[0],
        "liquidity_pool":       score_liquidity_pool(candidate_price, levels, pip),
        "session_phase":        score_session_phase(asof),
        "higher_tf_exhaustion": score_higher_tf_exhaustion(daily_bar, daily_atr_pips * pip if daily_atr_pips else None, pip),
        "pivot_proximity":      score_pivot_proximity(candidate_price, levels, pip),
        "vwap_deviation":       score_vwap_deviation(candidate_price, session_vwap, session_vwap_std, pip) if session_vwap else 0.0,
        "correlated_pair":      score_correlated_pair(pair, dxy_at_extreme, side),
        "fundamentals_bias":    score_fundamentals_bias(bias, side),
    }

    # normalise weights over factors actually defined
    total_w = sum(weights.get(k, 0.0) for k in raw) or 1.0
    contributions = {k: round(weights.get(k, 0.0) * v / total_w, 4) for k, v in raw.items()}
    zone_prob = round(sum(contributions.values()), 4)

    _, ev_drivers = score_event_proximity(asof, todays_events)
    return {
        "side": side,
        "zone_prob": zone_prob,
        "raw_scores": {k: round(v, 4) for k, v in raw.items()},
        "contributions": contributions,
        "bias": bias,
        "event_drivers": ev_drivers,
        "candidate_price": candidate_price,
    }
