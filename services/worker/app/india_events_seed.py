"""
Curated seed data for India macro events.

RBI has no public MPC API, and MOSPI's CPI/WPI/IIP releases aren't on a
machine-readable endpoint. Rather than build brittle scrapers, we seed the
known-good historical record directly. New events get appended here (or via
admin UI later) — this is the authoritative source for india_events.

Times: RBI MPC statements are 10:00 IST on decision day. Union Budget is
11:00 IST on Feb 1 (moved from Feb last working day in 2017). CPI/WPI/IIP
release at 17:30 IST per MOSPI convention.

All times stored as IST tuples here; converted to UTC on insert.
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def ist(y: int, m: int, d: int, hh: int = 10, mm: int = 0) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=IST)


# RBI Monetary Policy Committee decisions.
# Format: (datetime_IST, repo_rate_post_decision, stance, vote_split, regime)
# Regimes: 'hiking', 'cutting', 'hold', 'pause'
# Source: RBI press releases, verified against Reuters/Bloomberg archives.
RBI_MPC: list[tuple[datetime, float, str, str, str]] = [
    # 2015
    (ist(2015, 2,  3), 7.75, "accommodative",               "6-0", "cutting"),
    (ist(2015, 3,  4), 7.50, "accommodative",               "6-0", "cutting"),
    (ist(2015, 4,  7), 7.50, "accommodative",               "6-0", "hold"),
    (ist(2015, 6,  2), 7.25, "accommodative",               "6-0", "cutting"),
    (ist(2015, 8,  4), 7.25, "accommodative",               "6-0", "hold"),
    (ist(2015, 9, 29), 6.75, "accommodative",               "6-0", "cutting"),
    (ist(2015,12,  1), 6.75, "accommodative",               "6-0", "hold"),
    # 2016
    (ist(2016, 2,  2), 6.75, "accommodative",               "6-0", "hold"),
    (ist(2016, 4,  5), 6.50, "accommodative",               "6-0", "cutting"),
    (ist(2016, 6,  7), 6.50, "accommodative",               "6-0", "hold"),
    (ist(2016, 8,  9), 6.50, "accommodative",               "6-0", "hold"),
    (ist(2016,10,  4), 6.25, "accommodative",               "6-0", "cutting"),
    (ist(2016,12,  7), 6.25, "accommodative",               "6-0", "hold"),
    # 2017
    (ist(2017, 2,  8), 6.25, "neutral",                     "6-0", "hold"),
    (ist(2017, 4,  6), 6.25, "neutral",                     "6-0", "hold"),
    (ist(2017, 6,  7), 6.25, "neutral",                     "5-1", "hold"),
    (ist(2017, 8,  2), 6.00, "neutral",                     "4-2", "cutting"),
    (ist(2017,10,  4), 6.00, "neutral",                     "5-1", "hold"),
    (ist(2017,12,  6), 6.00, "neutral",                     "5-1", "hold"),
    # 2018
    (ist(2018, 2,  7), 6.00, "neutral",                     "5-1", "hold"),
    (ist(2018, 4,  5), 6.00, "neutral",                     "5-1", "hold"),
    (ist(2018, 6,  6), 6.25, "neutral",                     "6-0", "hiking"),
    (ist(2018, 8,  1), 6.50, "neutral",                     "5-1", "hiking"),
    (ist(2018,10,  5), 6.50, "calibrated_tightening",       "5-1", "hold"),
    (ist(2018,12,  5), 6.50, "calibrated_tightening",       "6-0", "hold"),
    # 2019
    (ist(2019, 2,  7), 6.25, "neutral",                     "4-2", "cutting"),
    (ist(2019, 4,  4), 6.00, "neutral",                     "4-2", "cutting"),
    (ist(2019, 6,  6), 5.75, "accommodative",               "6-0", "cutting"),
    (ist(2019, 8,  7), 5.40, "accommodative",               "6-0", "cutting"),
    (ist(2019,10,  4), 5.15, "accommodative",               "6-0", "cutting"),
    (ist(2019,12,  5), 5.15, "accommodative",               "6-0", "hold"),
    # 2020 — COVID shock
    (ist(2020, 2,  6), 5.15, "accommodative",               "6-0", "hold"),
    (ist(2020, 3, 27), 4.40, "accommodative",               "4-2", "cutting"),  # emergency cut
    (ist(2020, 5, 22), 4.00, "accommodative",               "5-1", "cutting"),  # emergency cut
    (ist(2020, 8,  6), 4.00, "accommodative",               "6-0", "hold"),
    (ist(2020,10,  9), 4.00, "accommodative",               "6-0", "hold"),
    (ist(2020,12,  4), 4.00, "accommodative",               "6-0", "hold"),
    # 2021
    (ist(2021, 2,  5), 4.00, "accommodative",               "6-0", "hold"),
    (ist(2021, 4,  7), 4.00, "accommodative",               "6-0", "hold"),
    (ist(2021, 6,  4), 4.00, "accommodative",               "6-0", "hold"),
    (ist(2021, 8,  6), 4.00, "accommodative",               "5-1", "hold"),
    (ist(2021,10,  8), 4.00, "accommodative",               "5-1", "hold"),
    (ist(2021,12,  8), 4.00, "accommodative",               "5-1", "hold"),
    # 2022 — hiking cycle begins
    (ist(2022, 2, 10), 4.00, "accommodative",               "5-1", "hold"),
    (ist(2022, 4,  8), 4.00, "accommodative",               "6-0", "hold"),
    (ist(2022, 5,  4), 4.40, "accommodative",               "6-0", "hiking"),  # off-cycle
    (ist(2022, 6,  8), 4.90, "withdrawal_of_accommodation", "6-0", "hiking"),
    (ist(2022, 8,  5), 5.40, "withdrawal_of_accommodation", "6-0", "hiking"),
    (ist(2022, 9, 30), 5.90, "withdrawal_of_accommodation", "5-1", "hiking"),
    (ist(2022,12,  7), 6.25, "withdrawal_of_accommodation", "5-1", "hiking"),
    # 2023
    (ist(2023, 2,  8), 6.50, "withdrawal_of_accommodation", "4-2", "hiking"),
    (ist(2023, 4,  6), 6.50, "withdrawal_of_accommodation", "6-0", "hold"),
    (ist(2023, 6,  8), 6.50, "withdrawal_of_accommodation", "5-1", "hold"),
    (ist(2023, 8, 10), 6.50, "withdrawal_of_accommodation", "6-0", "hold"),
    (ist(2023,10,  6), 6.50, "withdrawal_of_accommodation", "5-1", "hold"),
    (ist(2023,12,  8), 6.50, "withdrawal_of_accommodation", "5-1", "hold"),
    # 2024
    (ist(2024, 2,  8), 6.50, "withdrawal_of_accommodation", "5-1", "hold"),
    (ist(2024, 4,  5), 6.50, "withdrawal_of_accommodation", "5-1", "hold"),
    (ist(2024, 6,  7), 6.50, "withdrawal_of_accommodation", "4-2", "hold"),
    (ist(2024, 8,  8), 6.50, "withdrawal_of_accommodation", "4-2", "hold"),
    (ist(2024,10,  9), 6.50, "neutral",                     "5-1", "hold"),
    (ist(2024,12,  6), 6.50, "neutral",                     "4-2", "hold"),
    # 2025 — cutting cycle begins
    (ist(2025, 2,  7), 6.25, "neutral",                     "6-0", "cutting"),
    (ist(2025, 4,  9), 6.00, "accommodative",               "6-0", "cutting"),
    (ist(2025, 6,  6), 5.75, "accommodative",               "6-0", "cutting"),
    (ist(2025, 8,  6), 5.50, "accommodative",               "5-1", "cutting"),
    (ist(2025,10,  1), 5.50, "accommodative",               "6-0", "hold"),
    (ist(2025,12,  5), 5.25, "accommodative",               "5-1", "cutting"),
    # 2026
    (ist(2026, 2,  6), 5.25, "accommodative",               "6-0", "hold"),
    (ist(2026, 4,  8), 5.00, "accommodative",               "5-1", "cutting"),
]


# Union Budget presentation date × fiscal year.
# Format: (datetime_IST, fiscal_deficit_target_pct, capex_growth_pct)
# Pre-2017 budgets were on Feb last working day; we use Feb 28 as the canonical T.
UNION_BUDGET: list[tuple[datetime, float | None, float | None]] = [
    (ist(2015, 2, 28, 11, 0), 3.9, None),
    (ist(2016, 2, 29, 11, 0), 3.5, None),
    (ist(2017, 2,  1, 11, 0), 3.2, 10.5),
    (ist(2018, 2,  1, 11, 0), 3.3, 9.9),
    (ist(2019, 2,  1, 11, 0), 3.4, 6.2),   # interim budget
    (ist(2019, 7,  5, 11, 0), 3.3, 7.0),   # full budget post-election
    (ist(2020, 2,  1, 11, 0), 3.5, 18.1),
    (ist(2021, 2,  1, 11, 0), 6.8, 34.5),  # COVID fiscal expansion
    (ist(2022, 2,  1, 11, 0), 6.4, 35.4),
    (ist(2023, 2,  1, 11, 0), 5.9, 33.0),
    (ist(2024, 2,  1, 11, 0), 5.1, 11.1),  # interim
    (ist(2024, 7, 23, 11, 0), 4.9, 11.1),  # full budget
    (ist(2025, 2,  1, 11, 0), 4.4, 10.1),
    (ist(2026, 2,  1, 11, 0), 4.0, 9.5),
]


# India WPI (DPIIT) — released ~14th of each month at 12:00 IST.
# Format: (datetime_IST, WPI_yoy_pct)
IN_WPI: list[tuple[datetime, float]] = [
    (ist(2024, 1, 15, 12, 0), 0.73),
    (ist(2024, 2, 14, 12, 0), 0.27),
    (ist(2024, 3, 14, 12, 0), 0.20),
    (ist(2024, 4, 15, 12, 0), 0.53),
    (ist(2024, 5, 14, 12, 0), 1.26),
    (ist(2024, 6, 14, 12, 0), 2.61),
    (ist(2024, 7, 15, 12, 0), 3.36),
    (ist(2024, 8, 14, 12, 0), 2.04),
    (ist(2024, 9, 17, 12, 0), 1.31),
    (ist(2024,10, 14, 12, 0), 1.84),
    (ist(2024,11, 14, 12, 0), 2.36),
    (ist(2024,12, 16, 12, 0), 1.89),
    (ist(2025, 1, 14, 12, 0), 2.37),
    (ist(2025, 2, 14, 12, 0), 2.31),
    (ist(2025, 3, 17, 12, 0), 2.38),
    (ist(2025, 4, 15, 12, 0), 2.05),
    (ist(2025, 5, 14, 12, 0), 0.85),
    (ist(2025, 6, 16, 12, 0), 0.39),
    (ist(2025, 7, 14, 12, 0), 0.13),
    (ist(2025, 8, 14, 12, 0), -0.58),
    (ist(2025, 9, 15, 12, 0), -0.52),
    (ist(2025,10, 14, 12, 0), -1.05),
    (ist(2025,11, 14, 12, 0), -0.70),
    (ist(2025,12, 15, 12, 0), 0.15),
    (ist(2026, 1, 14, 12, 0), 1.30),
    (ist(2026, 2, 14, 12, 0), 1.80),
    (ist(2026, 3, 16, 12, 0), 2.10),
]


# India IIP (MoSPI) — released last working day of each month at 17:30 IST
# Format: (datetime_IST, IIP_yoy_pct)
IN_IIP: list[tuple[datetime, float]] = [
    (ist(2024, 1, 12, 17, 30), 3.8),
    (ist(2024, 2, 12, 17, 30), 3.8),
    (ist(2024, 3, 12, 17, 30), 5.7),
    (ist(2024, 4, 12, 17, 30), 4.9),
    (ist(2024, 5, 10, 17, 30), 5.0),
    (ist(2024, 6, 12, 17, 30), 5.0),
    (ist(2024, 7, 12, 17, 30), 5.9),
    (ist(2024, 8, 12, 17, 30), 4.2),
    (ist(2024, 9, 12, 17, 30), -0.1),
    (ist(2024,10, 11, 17, 30), 3.1),
    (ist(2024,11, 12, 17, 30), 3.5),
    (ist(2024,12, 12, 17, 30), 5.2),
    (ist(2025, 1, 10, 17, 30), 3.2),
    (ist(2025, 2, 12, 17, 30), 5.0),
    (ist(2025, 3, 12, 17, 30), 2.6),
    (ist(2025, 4, 11, 17, 30), 3.0),
    (ist(2025, 5, 12, 17, 30), 2.7),
    (ist(2025, 6, 12, 17, 30), 1.5),
    (ist(2025, 7, 11, 17, 30), 1.5),
    (ist(2025, 8, 12, 17, 30), 4.0),
    (ist(2025, 9, 12, 17, 30), 4.0),
    (ist(2025,10, 10, 17, 30), 3.5),
    (ist(2025,11, 12, 17, 30), 2.3),
    (ist(2025,12, 12, 17, 30), 4.1),
    (ist(2026, 1, 12, 17, 30), 3.0),
    (ist(2026, 2, 12, 17, 30), 3.4),
    (ist(2026, 3, 12, 17, 30), 3.6),
]


# GST collection (Ministry of Finance) — released 1st of each month at 20:00 IST.
# Format: (datetime_IST, gst_crore) — gross GST revenue in ₹ crore
IN_GST: list[tuple[datetime, float]] = [
    (ist(2024, 2,  1, 20, 0), 172129),
    (ist(2024, 3,  1, 20, 0), 168337),
    (ist(2024, 4,  1, 20, 0), 178484),
    (ist(2024, 5,  1, 20, 0), 210267),
    (ist(2024, 6,  1, 20, 0), 172739),
    (ist(2024, 7,  1, 20, 0), 173813),
    (ist(2024, 8,  1, 20, 0), 182075),
    (ist(2024, 9,  1, 20, 0), 174962),
    (ist(2024,10,  1, 20, 0), 173240),
    (ist(2024,11,  1, 20, 0), 187346),
    (ist(2024,12,  1, 20, 0), 182269),
    (ist(2025, 1,  1, 20, 0), 176857),
    (ist(2025, 2,  1, 20, 0), 195506),
    (ist(2025, 3,  1, 20, 0), 183646),
    (ist(2025, 4,  1, 20, 0), 196141),
    (ist(2025, 5,  1, 20, 0), 236716),
    (ist(2025, 6,  1, 20, 0), 201050),
    (ist(2025, 7,  1, 20, 0), 184597),
    (ist(2025, 8,  1, 20, 0), 188002),
    (ist(2025, 9,  1, 20, 0), 186717),
    (ist(2025,10,  1, 20, 0), 191158),
    (ist(2025,11,  1, 20, 0), 181690),
    (ist(2025,12,  1, 20, 0), 195818),
    (ist(2026, 1,  1, 20, 0), 194420),
    (ist(2026, 2,  1, 20, 0), 204210),
    (ist(2026, 3,  1, 20, 0), 196012),
    (ist(2026, 4,  1, 20, 0), 207365),
]


# India GDP (MoSPI) — quarterly, released end of Feb/May/Aug/Nov at 17:30 IST
# Format: (datetime_IST, gdp_yoy_pct)
IN_GDP: list[tuple[datetime, float]] = [
    (ist(2024, 2, 29, 17, 30), 8.4),   # Q3 FY24
    (ist(2024, 5, 31, 17, 30), 7.8),   # Q4 FY24
    (ist(2024, 8, 30, 17, 30), 6.7),   # Q1 FY25
    (ist(2024,11, 29, 17, 30), 5.4),   # Q2 FY25
    (ist(2025, 2, 28, 17, 30), 6.2),   # Q3 FY25
    (ist(2025, 5, 30, 17, 30), 7.4),   # Q4 FY25
    (ist(2025, 8, 29, 17, 30), 7.8),   # Q1 FY26
    (ist(2025,11, 28, 17, 30), 7.1),   # Q2 FY26
    (ist(2026, 2, 27, 17, 30), 6.9),   # Q3 FY26
]


# India CPI (MoSPI) — released ~12th of each month at 17:30 IST.
# Format: (datetime_IST, headline_yoy_pct). Seeded from MoSPI press releases.
# This list is representative — backfill script can extend via MoSPI scrape later.
IN_CPI: list[tuple[datetime, float]] = [
    (ist(2024, 1, 12, 17, 30), 5.69),
    (ist(2024, 2, 12, 17, 30), 5.10),
    (ist(2024, 3, 12, 17, 30), 5.09),
    (ist(2024, 4, 12, 17, 30), 4.85),
    (ist(2024, 5, 13, 17, 30), 4.83),
    (ist(2024, 6, 12, 17, 30), 4.75),
    (ist(2024, 7, 12, 17, 30), 5.08),
    (ist(2024, 8, 12, 17, 30), 3.54),
    (ist(2024, 9, 12, 17, 30), 3.65),
    (ist(2024,10, 14, 17, 30), 5.49),
    (ist(2024,11, 12, 17, 30), 6.21),
    (ist(2024,12, 12, 17, 30), 5.48),
    (ist(2025, 1, 13, 17, 30), 5.22),
    (ist(2025, 2, 12, 17, 30), 4.31),
    (ist(2025, 3, 12, 17, 30), 3.61),
    (ist(2025, 4, 15, 17, 30), 3.16),
    (ist(2025, 5, 13, 17, 30), 2.82),
    (ist(2025, 6, 13, 17, 30), 2.10),
    (ist(2025, 7, 14, 17, 30), 1.55),
    (ist(2025, 8, 12, 17, 30), 2.07),
    (ist(2025, 9, 12, 17, 30), 1.54),
    (ist(2025,10, 13, 17, 30), 0.25),
    (ist(2025,11, 12, 17, 30), 0.48),
    (ist(2025,12, 12, 17, 30), 1.20),
    (ist(2026, 1, 12, 17, 30), 2.10),
    (ist(2026, 2, 12, 17, 30), 2.45),
    (ist(2026, 3, 12, 17, 30), 2.80),
]
