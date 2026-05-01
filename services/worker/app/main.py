import asyncio

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from .china_macro_ingest import ingest_all_china
from .commodity_aggregator import run_all as run_commodity_aggregator
from .commodity_events_seed import seed_all_commodity_events
from .commodity_price_ingest import ingest_all_commodities
from .consensus_loader import load_all as load_consensus
from .cross_asset_correlator import run_all as refresh_chains
from .eia_ingest import ingest_all_eia
from .fred_ingest import ingest_all_events
from .lme_ingest import ingest_all_lme
from .nse_ingest import ingest_latest as ingest_nse_latest
from .options_analytics import compute_all as compute_options_analytics
from .probability_calibrator import score_all as score_probabilities
from .rbi_ingest import ingest_all_india_events
from .slicer_commodity import slice_all_commodities
from .slicer_india import slice_all_india
from .telegram_bot import tick_scheduler as tg_tick
from .extremes_engine import (
    refresh_time_cluster as extremes_refresh_time_cluster,
    resolve_signals as extremes_resolve_signals,
    tick as extremes_tick,
)
from .extremes_backtest import poll_queue as extremes_bt_poll


async def india_daily_pipeline() -> None:
    """Full India refresh: Bhav Copy → options analytics → slicer. Runs nightly."""
    try:
        await ingest_nse_latest()
    except Exception as e:
        print(f"[worker] NSE ingest failed: {e}")
    try:
        await compute_options_analytics()
    except Exception as e:
        print(f"[worker] options analytics failed: {e}")
    try:
        await slice_all_india()
    except Exception as e:
        print(f"[worker] India slicer failed: {e}")


async def signals_daily_pipeline() -> None:
    """Refresh signals layer: consensus CSVs → cross-asset chains → calibrate
    probability forecasts. Runs after FRED + India + Commodities so it sees
    today's events and reactions."""
    try:
        await load_consensus()
    except Exception as e:
        print(f"[worker] consensus loader failed: {e}")
    try:
        await refresh_chains()
    except Exception as e:
        print(f"[worker] cross-asset chain refresh failed: {e}")
    try:
        await score_probabilities()
    except Exception as e:
        print(f"[worker] probability calibrator failed: {e}")


async def commodities_daily_pipeline() -> None:
    """Full commodities refresh: prices → events → China/LME ingest →
    slicer → aggregator. Runs nightly."""
    try:
        await ingest_all_commodities()
    except Exception as e:
        print(f"[worker] commodity price ingest failed: {e}")
    try:
        await ingest_all_eia()
    except Exception as e:
        print(f"[worker] EIA ingest failed: {e}")
    try:
        await ingest_all_china()
    except Exception as e:
        print(f"[worker] China macro ingest failed: {e}")
    try:
        await ingest_all_lme()
    except Exception as e:
        print(f"[worker] LME ingest failed: {e}")
    try:
        await slice_all_commodities()
    except Exception as e:
        print(f"[worker] commodity slicer failed: {e}")
    try:
        await run_commodity_aggregator()
    except Exception as e:
        print(f"[worker] commodity aggregator failed: {e}")


async def main() -> None:
    print("[worker] starting")

    # Initial ingestion on boot
    try:
        await ingest_all_events()
    except Exception as e:
        print(f"[worker] initial FRED ingest failed: {e}")
    try:
        await ingest_all_india_events()
    except Exception as e:
        print(f"[worker] initial India events ingest failed: {e}")
    try:
        await seed_all_commodity_events()
    except Exception as e:
        print(f"[worker] initial commodity events seed failed: {e}")
    try:
        await signals_daily_pipeline()
    except Exception as e:
        print(f"[worker] initial signals pipeline failed: {e}")

    scheduler = AsyncIOScheduler(timezone="UTC")
    # FRED (US) daily at 01:00 UTC
    scheduler.add_job(ingest_all_events, "cron", hour=1, minute=0, id="fred_daily")
    # India macro seed refresh daily at 01:30 UTC (cheap, picks up any seed edits)
    scheduler.add_job(ingest_all_india_events, "cron", hour=1, minute=30, id="india_events_daily")
    # Commodities seed (OPEC hand-curated) daily at 01:45 UTC
    scheduler.add_job(seed_all_commodity_events, "cron", hour=1, minute=45, id="commodity_events_daily")
    # Commodities price + inventory + China + LME + slicer + aggregator at 02:00 UTC
    scheduler.add_job(commodities_daily_pipeline, "cron", hour=2, minute=0, id="commodities_pipeline_daily")
    # NSE Bhav Copy + options analytics + slicer at 14:00 UTC (19:30 IST, after EOD files publish)
    scheduler.add_job(india_daily_pipeline, "cron", hour=14, minute=0, id="india_pipeline_daily")
    # Telegram dynamic scheduler — polls india_events every minute, fires T-15min before
    # each upcoming event; idempotent via Redis dispatched-set. Expiry-day 09:00 IST
    # alert is handled inside tg_tick as well.
    scheduler.add_job(tg_tick, "interval", minutes=1, id="tg_dynamic_scheduler")
    # Signals pipeline at 14:30 UTC (after FRED 01:00 + Commodities 02:00 + India 14:00)
    scheduler.add_job(signals_daily_pipeline, "cron", hour=14, minute=30, id="signals_pipeline_daily")
    # Daily-extremes engine: live tick every minute, EOD resolve at 23:30 UTC, time-cluster
    # rebuild weekly (Sunday 03:00 UTC, after the FX week closes Friday 22:00 UTC).
    scheduler.add_job(extremes_tick, "interval", minutes=1, id="extremes_tick",
                      max_instances=1, coalesce=True)
    scheduler.add_job(extremes_resolve_signals, "cron", hour=23, minute=30,
                      id="extremes_resolve_daily")
    scheduler.add_job(extremes_refresh_time_cluster, "cron", day_of_week="sun",
                      hour=3, minute=0, id="extremes_time_cluster_weekly")
    # Backtest queue poll — picks up runs enqueued via API every 30s.
    scheduler.add_job(extremes_bt_poll, "interval", seconds=30, id="extremes_bt_poll",
                      max_instances=1, coalesce=True)
    scheduler.start()
    print("[worker] scheduler running (FRED 01:00, Commodities 02:00, India 14:00, "
          "Signals 14:30, Extremes per-min + 23:30 resolve + Sun 03:00 cluster, TG per-event)")

    stop = asyncio.Event()
    try:
        await stop.wait()
    except (KeyboardInterrupt, SystemExit):
        pass


if __name__ == "__main__":
    asyncio.run(main())
