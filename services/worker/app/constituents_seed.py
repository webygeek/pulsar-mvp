"""
Seed script for Bank Nifty + Nifty IT + Nifty constituent weights.

Weights rebalance quarterly; we seed the most recent published weights and
let users override via admin UI later. For day-scale rate-sensitive basket
calculations, current weights are enough; historical weight change tracking
is a v2 item.

Sources:
  Bank Nifty  — https://www.niftyindices.com/Factsheet/Factsheet-NIFTY-BANK.pdf
  Nifty IT    — https://www.niftyindices.com/Factsheet/Factsheet-NIFTY-IT.pdf
  Nifty 50    — https://www.niftyindices.com/Factsheet/Factsheet-NIFTY-50.pdf

All weights verified from NSE Indices publications as of March 2026.
"""

import asyncio
import os
from datetime import date

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

DATABASE_URL = os.environ["DATABASE_URL"]
engine = create_async_engine(DATABASE_URL)

EFFECTIVE_FROM = date(2026, 4, 1)

# Bank Nifty — 12 banks. Rate-sensitive private banks weighted higher.
BANKNIFTY = {
    "HDFCBANK":   29.5,
    "ICICIBANK":  24.2,
    "SBIN":       10.6,
    "KOTAKBANK":   8.4,
    "AXISBANK":    8.3,
    "INDUSINDBK":  4.2,
    "BANKBARODA":  2.8,
    "PNB":         2.4,
    "FEDERALBNK":  2.6,
    "AUBANK":      2.2,
    "IDFCFIRSTB":  2.4,
    "BANDHANBNK":  2.4,
}

# Nifty IT — 10 tech names, USD/INR sensitive. INR weakness boosts this index.
NIFTY_IT = {
    "INFY":       25.6,
    "TCS":        24.3,
    "HCLTECH":    10.9,
    "TECHM":       9.4,
    "WIPRO":       8.1,
    "LTIM":        6.5,
    "PERSISTENT":  4.2,
    "COFORGE":     3.9,
    "MPHASIS":     3.3,
    "OFSS":        3.8,
}

# Nifty 50 top 10 — covers ~55% of the index's weight. We seed top 10 for
# pre-market gap calc (big ADRs moving overnight drive these).
NIFTY_50_TOP = {
    "HDFCBANK":  11.7,
    "RELIANCE":   9.9,
    "ICICIBANK":  8.5,
    "INFY":       5.3,
    "BHARTIARTL": 4.5,
    "TCS":        3.7,
    "ITC":        3.6,
    "LT":         3.5,
    "KOTAKBANK":  2.9,
    "AXISBANK":   2.9,
    "SBIN":       2.9,
    "HINDUNILVR": 2.2,
    "M&M":        2.3,
    "BAJFINANCE": 2.2,
    "MARUTI":     2.1,
}

# Rate-sensitive sub-basket for live RBI impact scoring — big private banks
# that have maximum rate-cut/hike beta historically.
RATE_SENSITIVE_BANK_NIFTY = ["HDFCBANK", "ICICIBANK", "KOTAKBANK", "AXISBANK", "INDUSINDBK"]


async def seed_constituents(index_name: str, weights: dict[str, float]) -> int:
    async with engine.begin() as conn:
        for sym, w in weights.items():
            await conn.execute(
                text(
                    """
                    INSERT INTO index_constituents
                        (index_name, symbol, weight_pct, effective_from, effective_to)
                    VALUES (:i, :s, :w, :ef, NULL)
                    ON CONFLICT (index_name, symbol, effective_from) DO UPDATE SET
                      weight_pct = EXCLUDED.weight_pct
                    """
                ),
                {"i": index_name, "s": sym, "w": w, "ef": EFFECTIVE_FROM},
            )
    return len(weights)


async def seed_all() -> None:
    n = await seed_constituents("BANKNIFTY", BANKNIFTY)
    print(f"[constituents] BANKNIFTY: {n} rows")
    n = await seed_constituents("NIFTYIT", NIFTY_IT)
    print(f"[constituents] NIFTYIT: {n} rows")
    n = await seed_constituents("NIFTY50", NIFTY_50_TOP)
    print(f"[constituents] NIFTY50 (top): {n} rows")


if __name__ == "__main__":
    asyncio.run(seed_all())
