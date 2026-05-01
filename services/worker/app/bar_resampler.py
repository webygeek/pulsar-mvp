"""
Resamples 1-min OHLCV bars to higher timeframes.

Two paths:
  - DB hot-path: TimescaleDB time_bucket aggregation on `price_candles`.
  - CSV cold-path: read year files for backtesting / cache warm-up.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import asyncpg
import pandas as pd

DATABASE_URL = os.environ.get("DATABASE_URL", "").replace("postgresql+asyncpg://", "postgresql://")
DATA_DIR = Path(os.environ.get("PRICE_DATA_DIR", "/data/prices"))

# minutes per higher TF — used by both paths
TF_MINUTES = {"1m": 1, "5m": 5, "15m": 15, "30m": 30, "1h": 60, "4h": 240, "1d": 1440}


# ---------- DB path ----------

async def fetch_resampled(
    conn: asyncpg.Connection,
    instrument: str,
    timeframe: str,
    start: datetime,
    end: datetime,
) -> list[dict]:
    if timeframe not in TF_MINUTES:
        raise ValueError(f"unknown timeframe {timeframe}")
    if timeframe == "1m":
        rows = await conn.fetch(
            """
            SELECT time AS bucket, open, high, low, close, volume
            FROM price_candles
            WHERE instrument = $1 AND time >= $2 AND time < $3
            ORDER BY time
            """,
            instrument, start, end,
        )
        return [dict(r) for r in rows]

    interval = timedelta(minutes=TF_MINUTES[timeframe])
    rows = await conn.fetch(
        f"""
        SELECT
          time_bucket($1::interval, time) AS bucket,
          first(open, time)  AS open,
          max(high)          AS high,
          min(low)           AS low,
          last(close, time)  AS close,
          sum(volume)        AS volume
        FROM price_candles
        WHERE instrument = $2 AND time >= $3 AND time < $4
        GROUP BY bucket
        ORDER BY bucket
        """,
        interval, instrument, start, end,
    )
    return [dict(r) for r in rows]


# ---------- CSV path (backtest / warm-up) ----------

_CSV_PAIR_DIRS = {"EURUSD": "eurusd", "GBPUSD": "gbpusd", "USDJPY": "usdjpy"}


def load_csv_year(instrument: str, year: int) -> pd.DataFrame:
    sub = _CSV_PAIR_DIRS.get(instrument)
    if not sub:
        raise ValueError(f"no CSV mapping for {instrument}")
    fp = DATA_DIR / sub / f"{year}.csv"
    if not fp.exists():
        return pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume"])
    df = pd.read_csv(fp)
    df["time"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    return df.set_index("time")[["open", "high", "low", "close", "volume"]]


def load_csv_range(instrument: str, start_year: int, end_year: int) -> pd.DataFrame:
    frames = [load_csv_year(instrument, y) for y in range(start_year, end_year + 1)]
    nonempty = [f for f in frames if not f.empty]
    return pd.concat(nonempty) if nonempty else pd.DataFrame()


_PANDAS_RULE = {"5m": "5min", "15m": "15min", "30m": "30min", "1h": "1H", "4h": "4H", "1d": "1D"}


def resample_df(df: pd.DataFrame, timeframe: str) -> pd.DataFrame:
    if timeframe == "1m" or df.empty:
        return df
    rule = _PANDAS_RULE[timeframe]
    return df.resample(rule, label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    ).dropna(subset=["open"])


# ---------- Day window helpers ----------

def trading_day_window(asof: datetime) -> tuple[datetime, datetime]:
    """FX trading day = [00:00 UTC, 24:00 UTC) of asof's date."""
    d = asof.astimezone(timezone.utc).date()
    start = datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
    return start, start + timedelta(days=1)


def asia_session_window(asof: datetime) -> tuple[datetime, datetime]:
    """Asian session ~ Tokyo: 23:00 UTC prev-day → 07:00 UTC."""
    start, _ = trading_day_window(asof)
    return start - timedelta(hours=1), start + timedelta(hours=7)
