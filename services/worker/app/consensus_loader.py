"""
Loads street consensus from manually-curated CSVs in /data/consensus/*.csv.

CSV columns (header required):
  event_type,country,release_time_utc,consensus,source

  release_time_utc must match an existing economic_events row to within
  the same UTC date *and* event_type+country (we tolerate intraday timestamp
  drift between sources by matching on the day).

After loading, recomputes surprise_z_consensus = (actual - consensus) / rolling
stddev of (actual - consensus) over the trailing 12 events with consensus.

The trailing-12 *proxy* (prior_mean_12 / surprise_norm) remains untouched —
it is the fallback when consensus is missing. Each event's surprise_source
is set to 'consensus' if consensus_value is present, else 'proxy'.
"""

import asyncio
import csv
import os
import statistics
from datetime import date
from pathlib import Path

import asyncpg

DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
CONSENSUS_DIR = Path(os.environ.get("CONSENSUS_DIR", "/data/consensus"))
WINDOW = 12


async def _load_csv(conn: asyncpg.Connection, path: Path) -> int:
    loaded = 0
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                event_type = row["event_type"].strip()
                country = row["country"].strip()
                release_date = date.fromisoformat(row["release_time_utc"].strip()[:10])  # YYYY-MM-DD → date
                consensus = float(row["consensus"])
                source = row.get("source", "manual").strip() or "manual"
            except (KeyError, ValueError) as e:
                print(f"[consensus] skip bad row in {path.name}: {e}")
                continue

            result = await conn.execute(
                """
                UPDATE economic_events
                SET consensus_value  = $1,
                    consensus_source = $2
                WHERE event_type = $3
                  AND country    = $4
                  AND release_time_utc::date = $5
                """,
                consensus, source, event_type, country, release_date,
            )
            # asyncpg returns 'UPDATE n'
            if result.startswith("UPDATE ") and int(result.split()[1]) > 0:
                loaded += 1
    return loaded


async def _recompute_consensus_surprise(conn: asyncpg.Connection) -> int:
    """Compute surprise_z_consensus per (event_type, country) series using rolling stdev
    of (actual - consensus) over trailing WINDOW events that had consensus."""
    series = await conn.fetch(
        """
        SELECT DISTINCT event_type, country
        FROM economic_events
        WHERE consensus_value IS NOT NULL AND actual IS NOT NULL
        """
    )
    total = 0
    for s in series:
        rows = await conn.fetch(
            """
            SELECT event_id, actual, consensus_value, release_time_utc
            FROM economic_events
            WHERE event_type = $1 AND country = $2
              AND consensus_value IS NOT NULL AND actual IS NOT NULL
            ORDER BY release_time_utc
            """,
            s["event_type"], s["country"],
        )
        if not rows:
            continue
        diffs = [float(r["actual"] - r["consensus_value"]) for r in rows]
        updates = []
        for i, r in enumerate(rows):
            window = diffs[max(0, i - WINDOW):i]
            if len(window) >= 4:
                stdv = statistics.pstdev(window)
                z = (diffs[i] / stdv) if stdv > 0 else 0.0
            else:
                z = None
            updates.append((r["event_id"], z))
        await conn.executemany(
            """
            UPDATE economic_events
            SET surprise_z_consensus = $2,
                surprise_source      = 'consensus'
            WHERE event_id = $1
            """,
            updates,
        )
        total += len(updates)
        print(f"[consensus] {s['event_type']} ({s['country']}): scored {len(updates)} consensus events")

    # Anything still without surprise_source falls back to proxy
    await conn.execute(
        """
        UPDATE economic_events
        SET surprise_source = 'proxy'
        WHERE surprise_source IS NULL AND surprise_norm IS NOT NULL
        """
    )
    return total


async def load_all() -> None:
    if not CONSENSUS_DIR.exists():
        print(f"[consensus] dir {CONSENSUS_DIR} not found, skipping")
        return
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        total = 0
        for path in sorted(CONSENSUS_DIR.glob("*.csv")):
            n = await _load_csv(conn, path)
            print(f"[consensus] {path.name}: matched & updated {n} events")
            total += n
        print(f"[consensus] loaded {total} consensus values across all CSVs")
        scored = await _recompute_consensus_surprise(conn)
        print(f"[consensus] scored {scored} events with consensus-based surprise z")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(load_all())
