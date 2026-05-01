"""
Computes per-event surprise_raw + surprise_norm using a trailing-12 proxy:
  forecast_proxy   = mean(actual of prior 12 events of same type)
  surprise_raw     = actual - forecast_proxy
  surprise_norm    = surprise_raw / stddev(prior 12)

This is a statistical stand-in for market consensus — "was this print anomalous
vs. recent history?" — used until we wire a real forecast feed (TradingEconomics
free tier has poor US coverage; paid is $50/mo).

Runs per event_type + country. Skips FED_FUNDS (metadata only) and the first
12 events of each series (insufficient history).
"""

import asyncio
import os
import statistics

import asyncpg

DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
WINDOW = 12
EXCLUDED = {"FED_FUNDS"}


async def compute_all():
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        series = await conn.fetch(
            """
            SELECT DISTINCT event_type, country FROM economic_events
            WHERE event_type <> ALL($1::text[])
            """,
            list(EXCLUDED),
        )
        total = 0
        for s in series:
            rows = await conn.fetch(
                """
                SELECT event_id, actual, release_time_utc
                FROM economic_events
                WHERE event_type = $1 AND country = $2 AND actual IS NOT NULL
                ORDER BY release_time_utc
                """,
                s["event_type"], s["country"],
            )
            if len(rows) < WINDOW + 1:
                print(f"[surprise] {s['event_type']} ({s['country']}): only {len(rows)} events, skipping")
                continue

            actuals = [float(r["actual"]) for r in rows]
            updates = []
            for i in range(WINDOW, len(rows)):
                window = actuals[i - WINDOW:i]
                mean = statistics.fmean(window)
                stdv = statistics.pstdev(window) if len(window) > 1 else 0.0
                raw = actuals[i] - mean
                norm = (raw / stdv) if stdv > 0 else 0.0
                updates.append((rows[i]["event_id"], mean, stdv, raw, norm))

            await conn.executemany(
                """
                UPDATE economic_events
                SET prior_mean_12 = $2,
                    prior_std_12  = $3,
                    surprise_raw  = $4,
                    surprise_norm = $5
                WHERE event_id = $1
                """,
                updates,
            )
            total += len(updates)
            print(f"[surprise] {s['event_type']} ({s['country']}): updated {len(updates)} events")
        print(f"[surprise] TOTAL updated: {total}")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(compute_all())
