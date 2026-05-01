"""
Builds cross_asset_chains: per-event_type edges to downstream instruments
with expected direction, avg magnitude, and direction-agreement confidence.

Two sources are upserted independently (UNIQUE on (event_type, downstream, source)):

  source='macro_logic'  hand-curated mapping from macro economics (always present)
  source='empirical'    refreshed from event_reactions / commodity_event_reactions

Consumers should prefer empirical when sample_size >= 8 with confidence >= 0.65,
falling back to macro_logic otherwise.
"""

import asyncio
import os

import asyncpg

DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")

# (event_type, downstream_instrument, expected_direction_on_positive_surprise,
#  magnitude_avg, magnitude_unit, confidence, notes)
MACRO_LOGIC_EDGES: list[tuple] = [
    # ---- US CPI / Core CPI hot → USD bid, gold offered, EM weak ----
    ("CORE_CPI", "DXY",       +1, 0.40,  "pct",  0.72, "USD bid on hawkish repricing"),
    ("CORE_CPI", "EURUSD",    -1, 35.0,  "pips", 0.70, "Inverse of DXY"),
    ("CORE_CPI", "GBPUSD",    -1, 40.0,  "pips", 0.66, "Inverse of DXY"),
    ("CORE_CPI", "USDJPY",    +1, 45.0,  "pips", 0.68, "Real-yield differential"),
    ("CORE_CPI", "USDINR",    +1, 0.15,  "pct",  0.62, "EM FX weakens on USD bid"),
    ("CORE_CPI", "GOLD",      -1, 0.80,  "pct",  0.64, "Real yields up → gold down"),
    ("CORE_CPI", "BRENT",     -1, 0.50,  "pct",  0.55, "Demand-destruction repricing, low conv"),
    ("CORE_CPI", "INFY.NS",   +1, 0.60,  "pct",  0.58, "IT exporters benefit from USDINR up"),
    ("CORE_CPI", "TCS.NS",    +1, 0.55,  "pct",  0.58, "IT exporters benefit from USDINR up"),
    ("CORE_CPI", "HDFCBANK.NS", -1, 0.70, "pct", 0.55, "Rate-sensitive, FII outflow risk"),
    ("CORE_CPI", "NIFTY",     -1, 0.45,  "pct",  0.55, "FII outflow on hawkish Fed"),

    ("CPI",      "DXY",       +1, 0.35,  "pct",  0.68, "USD bid"),
    ("CPI",      "EURUSD",    -1, 30.0,  "pips", 0.66, "Inverse of DXY"),
    ("CPI",      "GOLD",      -1, 0.70,  "pct",  0.60, "Headline less reliable than core"),
    ("CPI",      "USDINR",    +1, 0.12,  "pct",  0.58, "EM FX softer"),

    # ---- NFP strong → USD bid, gold offered, equities mixed ----
    ("NFP",      "DXY",       +1, 0.45,  "pct",  0.70, "Strong jobs → USD bid"),
    ("NFP",      "EURUSD",    -1, 40.0,  "pips", 0.68, "Inverse of DXY"),
    ("NFP",      "USDJPY",    +1, 50.0,  "pips", 0.70, "Yield differential widens"),
    ("NFP",      "GOLD",      -1, 0.90,  "pct",  0.62, "Real yields up"),
    ("NFP",      "BRENT",     +1, 0.60,  "pct",  0.55, "Demand-pulse, low conv"),
    ("NFP",      "USDINR",    +1, 0.18,  "pct",  0.60, "EM FX softer"),
    ("NFP",      "NIFTY",     -1, 0.40,  "pct",  0.52, "Marginal FII headwind"),

    # ---- FOMC hike → USD bid, gold offered, EM hit ----
    ("FOMC",     "DXY",       +1, 0.55,  "pct",  0.75, "Direct rate effect"),
    ("FOMC",     "EURUSD",    -1, 50.0,  "pips", 0.72, "Direct USD bid"),
    ("FOMC",     "GOLD",      -1, 1.10,  "pct",  0.68, "Real yields up sharply"),
    ("FOMC",     "USDINR",    +1, 0.22,  "pct",  0.66, "EM FX hit"),
    ("FOMC",     "NIFTY",     -1, 0.65,  "pct",  0.60, "FII outflow on hawkish Fed"),
    ("FOMC",     "BANKNIFTY", -1, 0.85,  "pct",  0.58, "Rate-sensitive bank index"),

    # ---- RBI hike → INR bid, banks mixed (NIM up but credit slows) ----
    ("RBI_REPO", "USDINR",    -1, 0.18,  "pct",  0.65, "INR bid on hawkish RBI"),
    ("RBI_REPO", "NIFTY",     -1, 0.40,  "pct",  0.55, "Tighter financial conditions"),
    ("RBI_REPO", "BANKNIFTY", -1, 0.55,  "pct",  0.52, "Credit growth headwind > NIM benefit"),
    ("RBI_REPO", "HDFCBANK.NS", -1, 0.60, "pct", 0.52, "Same as BANKNIFTY logic"),

    # ---- EIA crude inventory build → oil offered, energy stocks down ----
    ("EIA_CRUDE", "BRENT",    -1, 1.40,  "pct",  0.66, "Inventory glut → oil down"),
    ("EIA_CRUDE", "WTI",      -1, 1.60,  "pct",  0.70, "Direct US inventory"),
    ("EIA_CRUDE", "USDINR",   -1, 0.10,  "pct",  0.55, "Lower oil → better INR (oil importer)"),
    ("EIA_CRUDE", "RELIANCE.NS", -1, 0.90, "pct", 0.58, "Refining margin pressure"),
    ("EIA_CRUDE", "ONGC.NS",  -1, 1.20,  "pct",  0.62, "Upstream realisation drops"),

    # ---- China PMI strong → commodities bid, AUD bid ----
    ("CHINA_PMI", "COPPER",   +1, 1.10,  "pct",  0.66, "China demand pulse"),
    ("CHINA_PMI", "BRENT",    +1, 0.90,  "pct",  0.60, "China demand pulse"),
    ("CHINA_PMI", "AUDUSD",   +1, 35.0,  "pips", 0.62, "AUD = China proxy"),
    ("CHINA_PMI", "TATASTEEL.NS", +1, 1.30, "pct", 0.55, "Steel realisation"),
]


async def seed_macro_logic_chains(conn: asyncpg.Connection) -> int:
    rows = [(et, ds, ed, mag, unit, conf, "macro_logic", note)
            for (et, ds, ed, mag, unit, conf, note) in MACRO_LOGIC_EDGES]
    await conn.executemany(
        """
        INSERT INTO cross_asset_chains
            (event_type, downstream_instrument, expected_direction,
             magnitude_avg, magnitude_unit, confidence, source, notes)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
        ON CONFLICT (event_type, downstream_instrument, source) DO UPDATE
        SET expected_direction = EXCLUDED.expected_direction,
            magnitude_avg      = EXCLUDED.magnitude_avg,
            magnitude_unit     = EXCLUDED.magnitude_unit,
            confidence         = EXCLUDED.confidence,
            notes              = EXCLUDED.notes,
            computed_at        = NOW()
        """,
        rows,
    )
    return len(rows)


async def refresh_empirical_chains(conn: asyncpg.Connection) -> int:
    """For each (event_type, instrument) in the FX + commodity reaction tables
    with >= 8 samples, compute direction-agreement and avg |move|, then upsert
    as source='empirical'."""

    fx_rows = await conn.fetch("""
        SELECT e.event_type, r.instrument,
               COUNT(*)                                                   AS n,
               AVG(ABS(r.spike_pips))                                     AS mag,
               AVG(CASE WHEN r.initial_direction = 1 THEN 1.0 ELSE 0.0 END) AS p_up,
               AVG(CASE WHEN r.initial_direction = -1 THEN 1.0 ELSE 0.0 END) AS p_dn
        FROM event_reactions r
        JOIN economic_events e ON e.event_id = r.event_id
        WHERE r.initial_direction != 0
        GROUP BY e.event_type, r.instrument
        HAVING COUNT(*) >= 8
    """)

    comm_rows = await conn.fetch("""
        SELECT e.event_type, r.instrument,
               COUNT(*)                                                   AS n,
               AVG(ABS(r.d1_move_pct))                                    AS mag,
               AVG(CASE WHEN r.d1_move_pct > 0 THEN 1.0 ELSE 0.0 END)     AS p_up,
               AVG(CASE WHEN r.d1_move_pct < 0 THEN 1.0 ELSE 0.0 END)     AS p_dn
        FROM commodity_event_reactions r
        JOIN economic_events e ON e.event_id = r.event_id
        WHERE r.d1_move_pct IS NOT NULL
        GROUP BY e.event_type, r.instrument
        HAVING COUNT(*) >= 8
    """)

    upserts = []
    tagged = [("pips", r) for r in fx_rows] + [("pct", r) for r in comm_rows]
    for unit, row in tagged:
        p_up = float(row["p_up"])
        p_dn = float(row["p_dn"])
        if p_up >= p_dn:
            direction, conf = +1, p_up
        else:
            direction, conf = -1, p_dn
        upserts.append((
            row["event_type"], row["instrument"], direction,
            float(row["mag"]) if row["mag"] is not None else 0.0,
            unit, round(conf, 3), int(row["n"]),
            "empirical", f"refreshed from {row['n']} historical reactions",
        ))

    if upserts:
        await conn.executemany(
            """
            INSERT INTO cross_asset_chains
                (event_type, downstream_instrument, expected_direction,
                 magnitude_avg, magnitude_unit, confidence, sample_size, source, notes)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
            ON CONFLICT (event_type, downstream_instrument, source) DO UPDATE
            SET expected_direction = EXCLUDED.expected_direction,
                magnitude_avg      = EXCLUDED.magnitude_avg,
                magnitude_unit     = EXCLUDED.magnitude_unit,
                confidence         = EXCLUDED.confidence,
                sample_size        = EXCLUDED.sample_size,
                notes              = EXCLUDED.notes,
                computed_at        = NOW()
            """,
            upserts,
        )
    return len(upserts)


async def run_all() -> None:
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        n_logic = await seed_macro_logic_chains(conn)
        print(f"[chain] seeded {n_logic} macro_logic edges")
        n_emp = await refresh_empirical_chains(conn)
        print(f"[chain] refreshed {n_emp} empirical edges")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(run_all())
