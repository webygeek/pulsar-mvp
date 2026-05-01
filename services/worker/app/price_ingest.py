"""
Bulk-ingest Dukascopy CSVs into TimescaleDB.

CSV format (from dukascopy-node):
    timestamp,open,high,low,close,volume
    1262332800000,1.43295,1.43322,1.43280,1.43310,4.6

Strategy:
  COPY each file into a TEMP table, then INSERT ... ON CONFLICT DO NOTHING
  into the hypertable. This gives both fast bulk loads and idempotent re-runs.
"""

import asyncio
import csv
import os
from datetime import datetime, timezone
from pathlib import Path

import asyncpg

# asyncpg takes a plain postgres:// URL — strip SQLAlchemy's +asyncpg suffix
DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
DATA_DIR = Path(os.environ.get("PRICE_DATA_DIR", "/data/prices"))

PAIR_MAP = {
    "eurusd": "EURUSD",
    "gbpusd": "GBPUSD",
    "usdjpy": "USDJPY",
}


def rows_from_csv(csv_path: Path, instrument: str):
    with open(csv_path, "r", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            ts_ms_raw = row.get("timestamp") or row.get("time")
            if not ts_ms_raw:
                continue
            try:
                ts_ms = int(ts_ms_raw)
            except ValueError:
                continue
            ts = datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc)
            try:
                yield (
                    ts,
                    instrument,
                    float(row["open"]),
                    float(row["high"]),
                    float(row["low"]),
                    float(row["close"]),
                    int(float(row.get("volume") or 0)),
                    False,
                )
            except (ValueError, KeyError):
                continue


async def ingest_file(conn: asyncpg.Connection, csv_path: Path, instrument: str) -> int:
    records = list(rows_from_csv(csv_path, instrument))
    if not records:
        print(f"[price] {csv_path.name}: empty — skipping")
        return 0

    async with conn.transaction():
        await conn.execute(
            """
            CREATE TEMP TABLE tmp_candles (
                time         TIMESTAMPTZ NOT NULL,
                instrument   VARCHAR(20) NOT NULL,
                open         NUMERIC(12,5) NOT NULL,
                high         NUMERIC(12,5) NOT NULL,
                low          NUMERIC(12,5) NOT NULL,
                close        NUMERIC(12,5) NOT NULL,
                volume       BIGINT,
                is_synthetic BOOLEAN
            ) ON COMMIT DROP
            """
        )
        await conn.copy_records_to_table(
            "tmp_candles",
            records=records,
            columns=["time", "instrument", "open", "high", "low", "close", "volume", "is_synthetic"],
        )
        await conn.execute(
            """
            INSERT INTO price_candles
                (time, instrument, open, high, low, close, volume, is_synthetic)
            SELECT time, instrument, open, high, low, close, volume, is_synthetic
            FROM tmp_candles
            ON CONFLICT (instrument, time) DO NOTHING
            """
        )
    print(f"[price] {instrument} {csv_path.name}: {len(records)} rows upserted")
    return len(records)


async def ingest_all() -> None:
    if not DATA_DIR.exists():
        print(f"[price] data dir {DATA_DIR} does not exist — nothing to ingest")
        return
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        total = 0
        for pair_lower, pair_upper in PAIR_MAP.items():
            pair_dir = DATA_DIR / pair_lower
            if not pair_dir.exists():
                print(f"[price] no directory for {pair_upper} at {pair_dir}")
                continue
            for csv_path in sorted(pair_dir.glob("*.csv")):
                total += await ingest_file(conn, csv_path, pair_upper)
        print(f"[price] TOTAL upserted: {total}")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(ingest_all())
