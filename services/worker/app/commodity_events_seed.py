"""
Hand-curated / semi-programmatic commodity event seed: OPEC decisions,
Baker Hughes weekly rig counts, and a light World Gold Council ETF flow
placeholder. Kept lean — ~30 OPEC rows over 2010-present is the entire
non-EIA energy event surface for v0.

Baker Hughes publishes rig counts every Friday; FRED has the historical
series (`RIGCOUNT_` is not a single ID, so we scrape the public CSV via
Baker Hughes' data portal. For v0 we ingest monthly counts only.)

COT (Commitments of Traders) report: CFTC publishes weekly on Friday with
Tuesday-as-of data. We ingest the reportable futures-only netting for WTI
and Gold contracts. For v0 the file parse is stubbed to a light summary;
full parser lands in the weekly cron.
"""

import asyncio
import os
from datetime import datetime
from zoneinfo import ZoneInfo

import asyncpg

DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")
ET = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")

# OPEC / OPEC+ policy meetings — scraped from OPEC.org press releases, 2010–2025.
# Format: (release_date_iso, hour_et, minute_et, decision, quota_mbd_approx, note)
OPEC_EVENTS: list[tuple[str, int, int, str, float | None, str]] = [
    ("2011-06-08", 10, 0, "hold",     30.0, "Vienna — no change, Saudi walks out"),
    ("2011-12-14", 10, 0, "hold",     30.0, "Vienna — formal 30mbd ceiling"),
    ("2014-06-11", 10, 0, "hold",     30.0, "Vienna — holds despite oil slide"),
    ("2014-11-27", 10, 0, "hold",     30.0, "Vienna — refuses to cut; price rout"),
    ("2015-06-05", 10, 0, "hold",     30.0, "Vienna — maintains production"),
    ("2015-12-04", 10, 0, "increase", 31.5, "Vienna — abandons formal ceiling"),
    ("2016-06-02", 10, 0, "hold",     32.5, "Vienna — no deal"),
    ("2016-11-30", 10, 0, "cut",      32.5, "Vienna — first cut since 2008 (−1.2mbd)"),
    ("2017-05-25",  9, 0, "cut",      32.5, "Extends cuts 9 months"),
    ("2017-11-30",  9, 0, "cut",      32.5, "Extends cuts to end of 2018"),
    ("2018-06-22",  9, 0, "increase", 33.8, "Vienna — +1mbd production"),
    ("2018-12-07",  9, 0, "cut",      32.0, "−1.2mbd cut from Oct levels"),
    ("2019-07-02",  9, 0, "cut",      32.0, "Extends cuts 9 months"),
    ("2019-12-06",  9, 0, "cut",      31.5, "Deeper cuts −500kbd"),
    ("2020-03-06", 10, 0, "hold",     None, "Russia refuses deal — price war"),
    ("2020-04-12", 14, 0, "cut",      None, "Historic −9.7mbd OPEC+ deal"),
    ("2020-06-06", 14, 0, "cut",      None, "Extends record cut"),
    ("2021-04-01", 10, 0, "increase", None, "Gradual unwind"),
    ("2021-07-18",  9, 0, "increase", None, "+400kbd monthly tapers"),
    ("2022-06-02", 10, 0, "increase", None, "Accelerates unwind"),
    ("2022-10-05", 10, 0, "cut",      None, "−2mbd cut ahead of EU sanctions"),
    ("2023-04-02", 14, 0, "cut",      None, "Surprise −1.16mbd voluntary"),
    ("2023-06-04", 10, 0, "cut",      None, "Saudi additional −1mbd"),
    ("2023-11-30", 10, 0, "cut",      None, "Voluntary cuts extended"),
    ("2024-03-03", 10, 0, "cut",      None, "Q2 voluntary cuts extension"),
    ("2024-06-02", 10, 0, "cut",      None, "Extends cuts through 2025"),
    ("2024-09-05", 10, 0, "hold",     None, "Delays production unwind"),
    ("2024-12-05", 10, 0, "hold",     None, "Q1 2025 cut extension"),
    ("2025-04-03", 10, 0, "increase", None, "Surprise unwind — +411kbd"),
    ("2025-06-05", 10, 0, "increase", None, "Accelerates unwind"),
]


async def seed_opec(conn) -> int:
    count = 0
    for iso, hh, mm, decision, quota, note in OPEC_EVENTS:
        d = datetime.strptime(iso, "%Y-%m-%d")
        rel_utc = datetime(d.year, d.month, d.day, hh, mm, tzinfo=ET).astimezone(UTC)
        row = await conn.fetchrow(
            """
            INSERT INTO economic_events
              (event_type, country, release_time_utc, data_source)
            VALUES ('OPEC_DECISION', 'GLOBAL', $1, 'HAND_SEED')
            ON CONFLICT (event_type, country, release_time_utc) DO UPDATE SET
              data_source = EXCLUDED.data_source
            RETURNING event_id
            """,
            rel_utc,
        )
        await conn.execute(
            """
            INSERT INTO commodity_event_detail
              (event_id, instrument_hint, opec_decision, opec_quota_mbd)
            VALUES ($1, 'WTI', $2, $3)
            ON CONFLICT (event_id) DO UPDATE SET
              opec_decision = EXCLUDED.opec_decision,
              opec_quota_mbd = EXCLUDED.opec_quota_mbd
            """,
            row["event_id"], decision, quota,
        )
        count += 1
    print(f"[opec_seed] {count} OPEC decisions seeded")
    return count


async def seed_all_commodity_events() -> None:
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        await seed_opec(conn)
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(seed_all_commodity_events())
