"""Pure-Python technical indicator computations. Small & fast enough for the
per-event candle window we serve (max ~300 1-min candles)."""

from math import sqrt


def sma(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    window_sum = 0.0
    for i, v in enumerate(values):
        window_sum += v
        if i >= period:
            window_sum -= values[i - period]
        if i >= period - 1:
            out[i] = window_sum / period
    return out


def ema(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if len(values) < period:
        return out
    k = 2.0 / (period + 1)
    seed = sum(values[:period]) / period
    out[period - 1] = seed
    for i in range(period, len(values)):
        prev = out[i - 1] or seed
        out[i] = values[i] * k + prev * (1 - k)
    return out


def bollinger(values: list[float], period: int, num_std: float = 2.0):
    mid = sma(values, period)
    upper: list[float | None] = [None] * len(values)
    lower: list[float | None] = [None] * len(values)
    for i in range(period - 1, len(values)):
        window = values[i - period + 1:i + 1]
        m = mid[i] or 0
        var = sum((x - m) ** 2 for x in window) / period
        std = sqrt(var)
        upper[i] = m + num_std * std
        lower[i] = m - num_std * std
    return mid, upper, lower


def compute_indicators(times: list[int], closes: list[float], spec: str) -> list[dict]:
    """
    spec = "sma:20,ema:9,ema:21,bb:20:2" — comma-separated indicator specs
    Returns list of { key, label, values: [{time, value}] } ready for the chart.
    """
    out = []
    for item in spec.split(","):
        item = item.strip().lower()
        if not item:
            continue
        parts = item.split(":")
        kind = parts[0]
        try:
            if kind == "sma" and len(parts) == 2:
                p = int(parts[1])
                vals = sma(closes, p)
                out.append({
                    "key": f"sma:{p}",
                    "label": f"SMA {p}",
                    "kind": "line",
                    "values": [{"time": t, "value": v} for t, v in zip(times, vals) if v is not None],
                })
            elif kind == "ema" and len(parts) == 2:
                p = int(parts[1])
                vals = ema(closes, p)
                out.append({
                    "key": f"ema:{p}",
                    "label": f"EMA {p}",
                    "kind": "line",
                    "values": [{"time": t, "value": v} for t, v in zip(times, vals) if v is not None],
                })
            elif kind == "bb" and len(parts) == 3:
                p = int(parts[1]); k = float(parts[2])
                mid, upper, lower = bollinger(closes, p, k)
                out.append({
                    "key": f"bb:{p}:{k}",
                    "label": f"Bollinger {p} · {k}σ",
                    "kind": "band",
                    "mid":   [{"time": t, "value": v} for t, v in zip(times, mid)   if v is not None],
                    "upper": [{"time": t, "value": v} for t, v in zip(times, upper) if v is not None],
                    "lower": [{"time": t, "value": v} for t, v in zip(times, lower) if v is not None],
                })
        except (ValueError, IndexError):
            continue
    return out
