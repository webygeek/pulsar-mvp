"""
Stateless price-action pattern detector.

Each detector takes a list of recent bars (oldest -> newest, dicts with
open/high/low/close/volume keys) plus the candidate H/L price and side
('high' or 'low'), and returns a weight in [0, 1]. 0 = pattern not present.

The orchestrator only invokes this when zone_prob >= threshold, so detectors
do not need to know anything about zones — they just rate the latest bar
action against the candidate extreme.
"""

from __future__ import annotations

from typing import Sequence


Bar = dict


# ---------- helpers ----------

def _body(b: Bar) -> float:
    return abs(b["close"] - b["open"])


def _range(b: Bar) -> float:
    return max(b["high"] - b["low"], 1e-9)


def _upper_wick(b: Bar) -> float:
    return b["high"] - max(b["open"], b["close"])


def _lower_wick(b: Bar) -> float:
    return min(b["open"], b["close"]) - b["low"]


def _is_bull(b: Bar) -> bool:
    return b["close"] > b["open"]


def _atr(bars: Sequence[Bar], n: int = 20) -> float:
    if len(bars) < 2:
        return 0.0
    sl = bars[-min(n, len(bars)):]
    trs = [max(b["high"] - b["low"],
               abs(b["high"] - prev["close"]),
               abs(b["low"]  - prev["close"]))
           for prev, b in zip(sl[:-1], sl[1:])]
    return sum(trs) / max(len(trs), 1)


# ---------- single-bar patterns ----------

def pin_bar(bars: Sequence[Bar], side: str) -> float:
    if not bars:
        return 0.0
    b = bars[-1]
    rng = _range(b)
    body_ratio = _body(b) / rng
    if body_ratio > 0.4:
        return 0.0
    if side == "high":
        wick_ratio = _upper_wick(b) / rng
    else:
        wick_ratio = _lower_wick(b) / rng
    if wick_ratio < 0.55:
        return 0.0
    return min(1.0, (wick_ratio - 0.55) / 0.35 * 0.6 + 0.4)


def exhaustion_bar(bars: Sequence[Bar], side: str) -> float:
    if len(bars) < 21:
        return 0.0
    atr = _atr(bars[:-1], 20)
    if atr <= 0:
        return 0.0
    b = bars[-1]
    rng_mult = _range(b) / atr
    if rng_mult < 2.5:
        return 0.0
    closes_against = (side == "high" and b["close"] < b["open"]) or \
                     (side == "low"  and b["close"] > b["open"])
    if not closes_against:
        return 0.0
    return min(1.0, (rng_mult - 2.5) / 2.0 * 0.5 + 0.5)


# ---------- two-bar patterns ----------

def engulfing(bars: Sequence[Bar], side: str) -> float:
    if len(bars) < 2:
        return 0.0
    prev, cur = bars[-2], bars[-1]
    if side == "high":
        # bearish engulfing at high
        if not (_is_bull(prev) and not _is_bull(cur)):
            return 0.0
        if cur["open"] >= prev["close"] and cur["close"] <= prev["open"]:
            ratio = _body(cur) / max(_body(prev), 1e-9)
            return min(1.0, 0.5 + 0.2 * min(ratio, 2.5))
    else:
        # bullish engulfing at low
        if not (not _is_bull(prev) and _is_bull(cur)):
            return 0.0
        if cur["open"] <= prev["close"] and cur["close"] >= prev["open"]:
            ratio = _body(cur) / max(_body(prev), 1e-9)
            return min(1.0, 0.5 + 0.2 * min(ratio, 2.5))
    return 0.0


def tweezer(bars: Sequence[Bar], side: str, tol_pips: float, pip_size: float) -> float:
    if len(bars) < 2 or pip_size <= 0:
        return 0.0
    a, b = bars[-2], bars[-1]
    if side == "high":
        diff_pips = abs(a["high"] - b["high"]) / pip_size
        if diff_pips > tol_pips:
            return 0.0
        if not (_is_bull(a) and not _is_bull(b)):
            return 0.0
    else:
        diff_pips = abs(a["low"] - b["low"]) / pip_size
        if diff_pips > tol_pips:
            return 0.0
        if not (not _is_bull(a) and _is_bull(b)):
            return 0.0
    return max(0.0, 1.0 - diff_pips / max(tol_pips, 1.0)) * 0.7


# ---------- multi-bar structural patterns ----------

def liquidity_sweep(bars: Sequence[Bar], side: str, prior_extreme: float, pip_size: float) -> float:
    """price pierces prior_extreme by a few pips then closes back inside within 1-3 bars."""
    if len(bars) < 4 or prior_extreme is None or pip_size <= 0:
        return 0.0
    look = bars[-4:]
    if side == "high":
        pierced = [i for i, b in enumerate(look) if b["high"] > prior_extreme]
        if not pierced:
            return 0.0
        i = pierced[0]
        # check at least one subsequent bar closes back below prior extreme
        if any(look[j]["close"] < prior_extreme for j in range(i + 1, len(look))):
            pierce_pips = (look[i]["high"] - prior_extreme) / pip_size
            # sweet spot 2-15 pips
            if 1 <= pierce_pips <= 25:
                return min(1.0, 0.6 + 0.02 * pierce_pips)
    else:
        pierced = [i for i, b in enumerate(look) if b["low"] < prior_extreme]
        if not pierced:
            return 0.0
        i = pierced[0]
        if any(look[j]["close"] > prior_extreme for j in range(i + 1, len(look))):
            pierce_pips = (prior_extreme - look[i]["low"]) / pip_size
            if 1 <= pierce_pips <= 25:
                return min(1.0, 0.6 + 0.02 * pierce_pips)
    return 0.0


def double_extreme(bars: Sequence[Bar], side: str, pip_size: float, tol_pips: float = 4.0) -> float:
    """double top / double bottom across last ~30 bars, with intervening pullback."""
    if len(bars) < 8 or pip_size <= 0:
        return 0.0
    window = bars[-30:] if len(bars) > 30 else bars
    n = len(window)
    if side == "high":
        first_idx = max(range(n - 5), key=lambda i: window[i]["high"])
        first = window[first_idx]["high"]
        recent = window[-1]["high"]
        if abs(recent - first) / pip_size > tol_pips:
            return 0.0
        between = window[first_idx + 1: -1]
        if not between:
            return 0.0
        trough = min(b["low"] for b in between)
        pullback_pips = (first - trough) / pip_size
        if pullback_pips < 8:
            return 0.0
        return min(1.0, 0.5 + 0.02 * pullback_pips - 0.05 * abs(recent - first) / pip_size)
    else:
        first_idx = min(range(n - 5), key=lambda i: window[i]["low"])
        first = window[first_idx]["low"]
        recent = window[-1]["low"]
        if abs(recent - first) / pip_size > tol_pips:
            return 0.0
        between = window[first_idx + 1: -1]
        if not between:
            return 0.0
        peak = max(b["high"] for b in between)
        pullback_pips = (peak - first) / pip_size
        if pullback_pips < 8:
            return 0.0
        return min(1.0, 0.5 + 0.02 * pullback_pips - 0.05 * abs(recent - first) / pip_size)


def failure_swing(bars: Sequence[Bar], side: str) -> float:
    """after new HH (LL), price breaks the most recent intermediate swing low (high)."""
    if len(bars) < 10:
        return 0.0
    look = bars[-10:]
    if side == "high":
        peak_idx = max(range(len(look)), key=lambda i: look[i]["high"])
        if peak_idx >= len(look) - 2:
            return 0.0
        post = look[peak_idx + 1:]
        pre  = look[:peak_idx]
        if not pre:
            return 0.0
        recent_swing_low = min(b["low"] for b in pre[-5:])
        if any(b["close"] < recent_swing_low for b in post):
            return 0.7
    else:
        trough_idx = min(range(len(look)), key=lambda i: look[i]["low"])
        if trough_idx >= len(look) - 2:
            return 0.0
        post = look[trough_idx + 1:]
        pre  = look[:trough_idx]
        if not pre:
            return 0.0
        recent_swing_high = max(b["high"] for b in pre[-5:])
        if any(b["close"] > recent_swing_high for b in post):
            return 0.7
    return 0.0


# ---------- orchestration ----------

def detect_all(
    bars_1m: Sequence[Bar],
    bars_5m: Sequence[Bar],
    candidate_price: float,
    side: str,
    pip_size: float,
    prior_day_extreme: float | None,
) -> list[dict]:
    """Run every detector and return list of {pattern, weight, side, tf}."""
    out: list[dict] = []

    def _add(name: str, w: float, tf: str):
        if w > 0:
            out.append({"pattern": name, "weight": round(w, 4), "side": side, "tf": tf})

    _add("pin_bar_1m",            pin_bar(bars_1m, side),            "1m")
    _add("exhaustion_bar_5m",     exhaustion_bar(bars_5m, side),     "5m")
    _add("engulfing_5m",          engulfing(bars_5m, side),          "5m")
    _add("tweezer_5m",            tweezer(bars_5m, side, 3.0, pip_size), "5m")
    if prior_day_extreme is not None:
        _add("liquidity_sweep_1m", liquidity_sweep(bars_1m, side, prior_day_extreme, pip_size), "1m")
    _add("double_extreme_5m",     double_extreme(bars_5m, side, pip_size), "5m")
    _add("failure_swing_5m",      failure_swing(bars_5m, side),      "5m")

    return out


def aggregate_pattern_weight(patterns: list[dict]) -> float:
    """Combine multiple firing patterns. Use noisy-OR so stacked signals reinforce
    without exceeding 1.0. Single strong pattern == its weight."""
    if not patterns:
        return 0.0
    prod = 1.0
    for p in patterns:
        prod *= (1.0 - p["weight"])
    return round(1.0 - prod, 4)
