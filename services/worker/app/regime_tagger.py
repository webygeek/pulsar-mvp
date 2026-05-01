"""
Regime tagger — classifies each economic event by the prevailing Fed regime
at the time of release, based on the FED_FUNDS monthly series already in the DB.

Regime rules (simple, robust for MVP):
  zirp         -> Fed Funds rate < 0.25%  (effectively QE/ZIRP era)
  rate_hiking  -> rate delta over trailing ~3 months > +0.25%
  rate_cutting -> rate delta over trailing ~3 months < -0.25%
  on_hold      -> otherwise

Writes into economic_events.fed_regime.
"""

import asyncio
import os

import asyncpg

DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")


def classify(rate: float, rate_3m_ago: float | None) -> str:
    if rate < 0.25:
        return "zirp"
    if rate_3m_ago is None:
        return "on_hold"
    delta = rate - rate_3m_ago
    if delta > 0.25:
        return "rate_hiking"
    if delta < -0.25:
        return "rate_cutting"
    return "on_hold"


async def tag_regimes():
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        ffr_rows = await conn.fetch(
            """
            SELECT release_time_utc AS t, actual AS rate
            FROM economic_events
            WHERE event_type = 'FED_FUNDS' AND actual IS NOT NULL
            ORDER BY release_time_utc
            """
        )
        if len(ffr_rows) < 4:
            print("[regime] not enough FED_FUNDS data to tag")
            return
        print(f"[regime] {len(ffr_rows)} FED_FUNDS observations available")

        events = await conn.fetch(
            """
            SELECT event_id, event_type, release_time_utc
            FROM economic_events
            WHERE event_type <> 'FED_FUNDS'
            ORDER BY release_time_utc
            """
        )

        updates = 0
        tallies: dict[str, int] = {}
        for evt in events:
            T = evt["release_time_utc"]
            # Find the most recent FFR observation at or before event time
            current = None
            three_ago = None
            for i, ffr in enumerate(ffr_rows):
                if ffr["t"] > T:
                    break
                current = ffr
                # look back three months (FFR monthly, so 3 observations earlier)
                if i >= 3:
                    three_ago = ffr_rows[i - 3]
            if current is None:
                continue
            regime = classify(float(current["rate"]), float(three_ago["rate"]) if three_ago else None)
            await conn.execute(
                "UPDATE economic_events SET fed_regime = $1 WHERE event_id = $2",
                regime, evt["event_id"],
            )
            updates += 1
            tallies[regime] = tallies.get(regime, 0) + 1

        print(f"[regime] tagged {updates} events")
        for regime, n in sorted(tallies.items()):
            print(f"[regime]   {regime:<14} {n}")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(tag_regimes())
