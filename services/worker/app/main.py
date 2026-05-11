import asyncio
import concurrent.futures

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
from .slicer import slice_all as slice_all_fx
from .slicer_commodity import slice_all_commodities
from .slicer_india import slice_all_india
from .telegram_bot import tick_scheduler as tg_tick
from .extremes_engine import (
    refresh_time_cluster as extremes_refresh_time_cluster,
    resolve_signals as extremes_resolve_signals,
    tick as extremes_tick,
)
from .extremes_backtest import poll_queue as extremes_bt_poll

# ---------------------------------------------------------------------------
# Long-running job runner — plain ThreadPoolExecutor.
#
# APScheduler's AsyncIOScheduler holds the event loop while a job coroutine
# runs. Even `asyncio.to_thread()` doesn't help because the coroutine still
# awaits the thread on the same loop.
#
# Solution: submit sync work to a plain ThreadPoolExecutor — it returns
# immediately (fire-and-forget), leaving the event loop free to run
# extremes_tick (every 60 s) and tg_tick (every 60 s) without skips.
# ---------------------------------------------------------------------------
_executor: concurrent.futures.ThreadPoolExecutor | None = None
_scheduler_ref: AsyncIOScheduler | None = None


def _get_executor() -> concurrent.futures.ThreadPoolExecutor:
    global _executor
    if _executor is None:
        _executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=2, thread_name_prefix="pulsar-worker"
        )
    return _executor


def _run_in_thread(fn, *args, label: str = "job") -> None:
    """Submit `fn(*args)` to the shared thread pool and return immediately.
    Any exception is logged — never propagates."""
    def wrapper():
        try:
            fn(*args)
        except Exception as exc:
            print(f"[worker] {label} raised: {exc}")
    fut = _get_executor().submit(wrapper)
    fut.add_done_callback(lambda f: f.result())


# ---------------------------------------------------------------------------
# Pipelines
# ---------------------------------------------------------------------------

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
    probability forecasts. Runs after FX slicer + India + Commodities."""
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


# ---------------------------------------------------------------------------
# APScheduler wrappers — fire-and-forget into the thread pool.
# ---------------------------------------------------------------------------

def _wrap_coro(coro_fn, label: str):
    """Run an async coroutine fn (no args) in a fresh event loop inside a thread."""
    def _sync_wrapper():
        loop = asyncio.new_event_loop()
        try:
            loop.run_until_complete(coro_fn())
        finally:
            loop.close()
    _run_in_thread(_sync_wrapper, label=label)


def _run_ingest_in_thread():
    """FRED ingest is ~60 s but could block; thread it for safety."""
    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(ingest_all_events())
    finally:
        loop.close()


async def main() -> None:
    global _scheduler_ref
    print("[worker] starting")

    # --- Initial ingestion on boot ---
    # Fast, safe to await inline (sub-second each).
    try:
        await ingest_all_india_events()
    except Exception as e:
        print(f"[worker] initial India events ingest failed: {e}")
    try:
        await seed_all_commodity_events()
    except Exception as e:
        print(f"[worker] initial commodity events seed failed: {e}")

    # FRED ingest (~60 s) → thread so it doesn't delay scheduler start.
    _run_in_thread(_run_ingest_in_thread, label="FRED ingest")

    # FX slicer (30–90 min, 12 instruments) → detached thread.
    # Event loop stays free for extremes_tick + tg_tick from the first second.
    _wrap_coro(slice_all_fx, "FX slicer")

    # Signals pipeline → detached thread.
    _wrap_coro(signals_daily_pipeline, "signals pipeline")

    # --- Scheduler ---
    _scheduler_ref = AsyncIOScheduler(timezone="UTC")

    # FRED daily at 01:00 UTC
    _scheduler_ref.add_job(
        lambda: _run_in_thread(_run_ingest_in_thread, label="FRED ingest"),
        "cron", hour=1, minute=0, id="fred_daily",
    )
    # India macro seed refresh daily at 01:30 UTC
    _scheduler_ref.add_job(
        lambda: _run_in_thread(
            lambda: asyncio.new_event_loop().run_until_complete(ingest_all_india_events()),
            label="India events ingest",
        ),
        "cron", hour=1, minute=30, id="india_events_daily",
    )
    # OPEC seed daily at 01:45 UTC
    _scheduler_ref.add_job(
        lambda: _run_in_thread(
            lambda: asyncio.new_event_loop().run_until_complete(seed_all_commodity_events()),
            label="commodity events seed",
        ),
        "cron", hour=1, minute=45, id="commodity_events_daily",
    )
    # FX slicer daily at 01:55 UTC (reactions fresh before signals at 15:00)
    _scheduler_ref.add_job(
        lambda: _wrap_coro(slice_all_fx, "FX slicer"),
        "cron", hour=1, minute=55, id="fx_slicer_daily",
        max_instances=1,
    )
    # Commodities pipeline at 02:30 UTC
    _scheduler_ref.add_job(
        lambda: _wrap_coro(commodities_daily_pipeline, "commodities pipeline"),
        "cron", hour=2, minute=30, id="commodities_pipeline_daily",
        max_instances=1,
    )
    # India pipeline at 14:00 UTC (19:30 IST, after NSE EOD publishes)
    _scheduler_ref.add_job(
        lambda: _wrap_coro(india_daily_pipeline, "India pipeline"),
        "cron", hour=14, minute=0, id="india_pipeline_daily",
        max_instances=1,
    )
    # Telegram per-event scheduler — every 60 s, idempotent via Redis
    _scheduler_ref.add_job(tg_tick, "interval", minutes=1, id="tg_dynamic_scheduler")
    # Signals pipeline at 15:00 UTC (after FX slicer + commodities + India)
    _scheduler_ref.add_job(
        lambda: _wrap_coro(signals_daily_pipeline, "signals pipeline"),
        "cron", hour=15, minute=0, id="signals_pipeline_daily",
        max_instances=1,
    )
    # Daily-extremes: tick every 60 s, EOD resolve at 23:30 UTC,
    # time-cluster rebuild weekly (Sunday 03:00 UTC, after Friday 22:00 FX close).
    # extremes_tick runs DB queries on millions of rows — push into thread pool so it
    # never blocks the event loop. coalesce=True merges late ticks into one (idempotent).
    _scheduler_ref.add_job(
        lambda: _wrap_coro(extremes_tick, "extremes_tick"),
        "interval", minutes=1,
        id="extremes_tick", coalesce=True,
    )
    _scheduler_ref.add_job(
        extremes_resolve_signals, "cron", hour=23, minute=30,
        id="extremes_resolve_daily",
    )
    _scheduler_ref.add_job(
        extremes_refresh_time_cluster, "cron", day_of_week="sun",
        hour=3, minute=0, id="extremes_time_cluster_weekly",
    )
    # Backtest queue poll — every 30 s.
    _scheduler_ref.add_job(
        extremes_bt_poll, "interval", seconds=30,
        id="extremes_bt_poll", max_instances=1, coalesce=True,
    )

    _scheduler_ref.start()
    print(
        "[worker] scheduler running (FRED 01:00, FX slicer 01:55, Commodities 02:30, "
        "India 14:00, Signals 15:00, Extremes per-min + 23:30 resolve + Sun 03:00 cluster, "
        "TG per-event)"
    )

    stop = asyncio.Event()
    try:
        await stop.wait()
    except (KeyboardInterrupt, SystemExit):
        pass
    finally:
        if _executor:
            _executor.shutdown(wait=False, cancel_futures=True)


if __name__ == "__main__":
    asyncio.run(main())
