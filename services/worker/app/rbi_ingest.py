"""
India macro event ingestion.

Loads the curated seed (india_events_seed.py) into india_events. Idempotent —
upserts on (event_type, release_time_utc). Also derives forecast/prior/
surprise from sequential observations so the slicer and regime logic have
the fields they need.
"""

import os
from datetime import datetime
from statistics import stdev
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from .india_events_seed import IN_CPI, IN_GDP, IN_GST, IN_IIP, IN_WPI, RBI_MPC, UNION_BUDGET

DATABASE_URL = os.environ["DATABASE_URL"]
UTC = ZoneInfo("UTC")

engine = create_async_engine(DATABASE_URL)


def to_utc(dt: datetime) -> datetime:
    return dt.astimezone(UTC)


def rolling_surprise(values: list[float], idx: int, window: int = 12) -> tuple[float | None, float | None]:
    """Surprise vs. rolling mean of prior `window` observations; normalized by their stdev."""
    prior = values[max(0, idx - window):idx]
    if len(prior) < 3:
        return None, None
    mean_prior = sum(prior) / len(prior)
    raw = values[idx] - mean_prior
    if len(prior) < 2:
        return raw, None
    sd = stdev(prior)
    return raw, (raw / sd if sd > 0 else None)


async def ingest_rbi_mpc() -> int:
    count = 0
    async with engine.begin() as conn:
        for i, (dt_ist, repo, stance, vote, regime) in enumerate(RBI_MPC):
            prior_repo = RBI_MPC[i - 1][1] if i > 0 else None
            surprise_raw = (repo - prior_repo) if prior_repo is not None else None
            await conn.execute(
                text(
                    """
                    INSERT INTO india_events
                        (event_type, release_time_utc, actual, prior, surprise_raw,
                         repo_rate, stance, vote_split, rbi_regime, data_source)
                    VALUES ('RBI_MPC', :rt, :actual, :prior, :sraw,
                            :repo, :stance, :vote, :regime, 'RBI')
                    ON CONFLICT (event_type, release_time_utc) DO UPDATE SET
                      actual=EXCLUDED.actual, prior=EXCLUDED.prior,
                      surprise_raw=EXCLUDED.surprise_raw, repo_rate=EXCLUDED.repo_rate,
                      stance=EXCLUDED.stance, vote_split=EXCLUDED.vote_split,
                      rbi_regime=EXCLUDED.rbi_regime
                    """
                ),
                {"rt": to_utc(dt_ist), "actual": repo, "prior": prior_repo,
                 "sraw": surprise_raw, "repo": repo, "stance": stance,
                 "vote": vote, "regime": regime},
            )
            count += 1
    print(f"[rbi] RBI_MPC: {count} rows upserted")
    return count


async def ingest_budget() -> int:
    count = 0
    async with engine.begin() as conn:
        for i, (dt_ist, fd_pct, capex_pct) in enumerate(UNION_BUDGET):
            prior_fd = UNION_BUDGET[i - 1][1] if i > 0 else None
            await conn.execute(
                text(
                    """
                    INSERT INTO india_events
                        (event_type, release_time_utc, actual, prior,
                         fiscal_deficit_pct, capex_growth_pct, data_source)
                    VALUES ('UNION_BUDGET', :rt, :actual, :prior,
                            :fd, :capex, 'PIB')
                    ON CONFLICT (event_type, release_time_utc) DO UPDATE SET
                      actual=EXCLUDED.actual, prior=EXCLUDED.prior,
                      fiscal_deficit_pct=EXCLUDED.fiscal_deficit_pct,
                      capex_growth_pct=EXCLUDED.capex_growth_pct
                    """
                ),
                {"rt": to_utc(dt_ist), "actual": fd_pct, "prior": prior_fd,
                 "fd": fd_pct, "capex": capex_pct},
            )
            count += 1
    print(f"[rbi] UNION_BUDGET: {count} rows upserted")
    return count


async def ingest_monthly_series(
    event_type: str, series: list[tuple[datetime, float]], source: str
) -> int:
    """Generic upsert for a monthly scalar series with rolling surprise calc."""
    count = 0
    values = [v for _, v in series]
    async with engine.begin() as conn:
        for i, (dt_ist, val) in enumerate(series):
            prior = values[i - 1] if i > 0 else None
            raw, norm = rolling_surprise(values, i)
            await conn.execute(
                text(
                    """
                    INSERT INTO india_events
                        (event_type, release_time_utc, actual, prior,
                         surprise_raw, surprise_norm, data_source)
                    VALUES (:et, :rt, :actual, :prior, :sraw, :snorm, :src)
                    ON CONFLICT (event_type, release_time_utc) DO UPDATE SET
                      actual=EXCLUDED.actual, prior=EXCLUDED.prior,
                      surprise_raw=EXCLUDED.surprise_raw,
                      surprise_norm=EXCLUDED.surprise_norm
                    """
                ),
                {"et": event_type, "rt": to_utc(dt_ist), "actual": val, "prior": prior,
                 "sraw": raw, "snorm": norm, "src": source},
            )
            count += 1
    print(f"[rbi] {event_type}: {count} rows upserted")
    return count


async def ingest_cpi() -> int:
    return await ingest_monthly_series("IN_CPI", IN_CPI, "MOSPI")


async def ingest_wpi() -> int:
    return await ingest_monthly_series("IN_WPI", IN_WPI, "DPIIT")


async def ingest_iip() -> int:
    return await ingest_monthly_series("IN_IIP", IN_IIP, "MOSPI")


async def ingest_gst() -> int:
    return await ingest_monthly_series("IN_GST", IN_GST, "MOF")


async def ingest_gdp() -> int:
    return await ingest_monthly_series("IN_GDP", IN_GDP, "MOSPI")


async def ingest_all_india_events() -> None:
    print(f"[rbi] starting India event ingestion at {datetime.utcnow().isoformat()}Z")
    await ingest_rbi_mpc()
    await ingest_budget()
    await ingest_cpi()
    await ingest_wpi()
    await ingest_iip()
    await ingest_gst()
    await ingest_gdp()
    print("[rbi] India event ingestion complete")


if __name__ == "__main__":
    import asyncio
    asyncio.run(ingest_all_india_events())
