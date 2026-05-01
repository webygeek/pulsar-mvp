"""
Telegram alert bot — pushes pre-event playbooks 15 minutes before RBI MPC,
Union Budget, and every F&O expiry day open.

Requires:
  env: TELEGRAM_BOT_TOKEN, TELEGRAM_CHANNEL_ID (or list for pro/free splits)

Subscription tiers:
  FREE   — 2 playbook alerts per week (NIFTY Thursday expiry + next RBI/Budget)
  PRO    — every expiry + every India event + live deviation alerts

Runs as a scheduled job inside the worker; integrates with main.py scheduler.
"""

import asyncio
import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx
import asyncpg

from .forex_alerts import build_forex_alert
from .forex_calendar import upcoming_us_releases

IST = ZoneInfo("Asia/Kolkata")

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
FREE_CHANNEL = os.environ.get("TELEGRAM_FREE_CHANNEL_ID")
PRO_CHANNEL = os.environ.get("TELEGRAM_PRO_CHANNEL_ID")
DATABASE_URL = os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://")


DRY_RUN = not (BOT_TOKEN and (FREE_CHANNEL or PRO_CHANNEL))


async def tg_send(client: httpx.AsyncClient, chat_id: str, text: str) -> None:
    """Sends to Telegram if credentials present; otherwise logs to stdout so the
    paper-test flow can still exercise the alert path end-to-end."""
    if DRY_RUN or not BOT_TOKEN or not chat_id:
        tag = "DRY-RUN" if DRY_RUN else "skip (no chat)"
        print(f"[tg:{tag}] would send to {chat_id or '<no-channel>'}:\n{text}\n")
        return
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    await client.post(url, json={"chat_id": chat_id, "text": text, "parse_mode": "Markdown"})


async def build_rbi_alert(conn) -> str | None:
    """Pull the next RBI MPC + historical summary for BANKNIFTY, format as Markdown."""
    now = datetime.now(tz=timezone.utc)
    upcoming = await conn.fetchrow(
        """
        SELECT event_id, release_time_utc, repo_rate, stance, rbi_regime
        FROM india_events
        WHERE event_type = 'RBI_MPC' AND release_time_utc BETWEEN $1 AND $2
        ORDER BY release_time_utc ASC LIMIT 1
        """,
        now, now + timedelta(hours=24),
    )
    if not upcoming:
        return None

    stats = await conn.fetchrow(
        """
        SELECT COUNT(*) AS n,
               AVG(r.spike_points) AS avg_range,
               AVG(CASE WHEN r.directional_hold_60 THEN 1.0 ELSE 0.0 END) * 100 AS hold_d3,
               AVG(r.max_drawdown_points) AS avg_dd
        FROM india_event_reactions r
        JOIN india_events e ON e.event_id = r.event_id
        WHERE e.event_type = 'RBI_MPC' AND r.instrument = 'BANKNIFTY'
        """
    )
    release_ist = upcoming["release_time_utc"].astimezone(IST)
    return (
        f"*PULSAR India — RBI MPC in {(release_ist - datetime.now(IST)).seconds // 3600}h*\n\n"
        f"📅 {release_ist:%d %b %Y, %H:%M IST}\n"
        f"🏛 Last stance: {upcoming['stance']}\n"
        f"📊 Bank Nifty history (n={stats['n']}):\n"
        f"  • Avg day range: {stats['avg_range']:.0f} pts\n"
        f"  • D+3 directional hold: {stats['hold_d3']:.0f}%\n"
        f"  • Avg max DD: {stats['avg_dd']:.0f} pts\n\n"
        f"Full playbook: pulsar.ai/india/rbi"
    )


async def build_expiry_alert(conn, underlying: str = "NIFTY") -> str | None:
    """Next expiry-day morning alert — straddle edge + max pain."""
    now_ist = datetime.now(IST)
    today = now_ist.date()
    # Find nearest expiry >= today
    nearest = await conn.fetchval(
        """
        SELECT MIN(expiry) FROM options_analytics_daily
        WHERE underlying = $1 AND expiry >= $2
        """,
        underlying, today,
    )
    if not nearest or (nearest - today).days > 3:
        return None
    analytics = await conn.fetchrow(
        """
        SELECT * FROM options_analytics_daily
        WHERE underlying = $1 AND expiry = $2
        ORDER BY trade_date DESC LIMIT 1
        """,
        underlying, nearest,
    )
    if not analytics:
        return None

    hist = await conn.fetchrow(
        """
        SELECT COUNT(*) AS n,
               AVG(spot_close) AS avg_spot
        FROM options_analytics_daily
        WHERE underlying = $1 AND days_to_expiry = 0
        """,
        underlying,
    )

    return (
        f"*PULSAR India — {underlying} Expiry Today*\n\n"
        f"📅 {nearest:%d %b %Y}\n"
        f"💰 Spot: {analytics['spot_close']:.0f}\n"
        f"🎯 ATM straddle: {analytics['atm_straddle_price']:.1f}\n"
        f"📍 Max pain: {analytics['max_pain_strike']:.0f}\n"
        f"📈 PCR (OI): {analytics['pcr_oi']:.2f}\n"
        f"🌡 ATM IV: {analytics['atm_iv']:.1f}%\n\n"
        f"Full playbook: pulsar.ai/india/expiry"
    )


async def dispatch_alerts() -> None:
    """Legacy batch dispatcher (kept for manual invocation / smoke tests)."""
    conn = await asyncpg.connect(DATABASE_URL)
    try:
        rbi = await build_rbi_alert(conn)
        expiry = await build_expiry_alert(conn, "NIFTY")
    finally:
        await conn.close()

    async with httpx.AsyncClient(timeout=10.0) as client:
        if rbi:
            await tg_send(client, FREE_CHANNEL or "", rbi)
            await tg_send(client, PRO_CHANNEL or "", rbi)
        if expiry:
            await tg_send(client, PRO_CHANNEL or "", expiry)


# ---------- Dynamic per-event scheduler ----------
# Reads india_events, queues a job 15 minutes before each future release,
# tracks which we've already dispatched in Redis so restarts don't double-fire.

import redis.asyncio as aioredis
REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")
ALERT_LEAD_MIN = int(os.environ.get("ALERT_LEAD_MIN", "15"))
DISPATCHED_KEY = "pulsar:alerts:dispatched"


async def upcoming_events(conn, hours_ahead: int = 48) -> list[dict]:
    now = datetime.now(IST).astimezone()
    rows = await conn.fetch(
        """
        SELECT event_id, event_type, release_time_utc
        FROM india_events
        WHERE event_type IN ('RBI_MPC', 'UNION_BUDGET', 'IN_CPI')
          AND release_time_utc BETWEEN $1 AND $2
        ORDER BY release_time_utc ASC
        """,
        now, now + timedelta(hours=hours_ahead),
    )
    return [dict(r) for r in rows]


async def already_dispatched(r: aioredis.Redis, event_id: str) -> bool:
    return bool(await r.sismember(DISPATCHED_KEY, str(event_id)))


async def mark_dispatched(r: aioredis.Redis, event_id: str) -> None:
    await r.sadd(DISPATCHED_KEY, str(event_id))
    await r.expire(DISPATCHED_KEY, 60 * 60 * 24 * 30)  # 30 days


async def event_builder(conn, event_type: str) -> str | None:
    """Pick the right builder per event type."""
    if event_type == "RBI_MPC":
        return await build_rbi_alert(conn)
    # Expiry alerts aren't tied to india_events; we schedule those separately.
    return None


async def tick_scheduler() -> None:
    """One poll cycle: find upcoming events within ALERT_LEAD_MIN, fire if not yet sent.
    Idempotent — safe to run every 60s from the main scheduler.
    """
    conn = await asyncpg.connect(DATABASE_URL)
    r = aioredis.from_url(REDIS_URL)
    now = datetime.now(tz=IST).astimezone()
    try:
        events = await upcoming_events(conn)
        fired = 0
        async with httpx.AsyncClient(timeout=10.0) as client:
            for evt in events:
                release = evt["release_time_utc"]
                mins_until = (release - now).total_seconds() / 60.0
                if mins_until > ALERT_LEAD_MIN or mins_until < -5:
                    continue  # too early or already past
                if await already_dispatched(r, evt["event_id"]):
                    continue
                body = await event_builder(conn, evt["event_type"])
                if not body:
                    continue
                await tg_send(client, FREE_CHANNEL or "", body)
                await tg_send(client, PRO_CHANNEL or "", body)
                await mark_dispatched(r, evt["event_id"])
                fired += 1

            # Forex pre-event alerts — 1-cohort playbook at ALERT_LEAD_MIN before each upcoming US macro release
            try:
                forex_events = upcoming_us_releases(hours_ahead=48)
            except Exception as e:
                print(f"[tg-scheduler] forex calendar failed: {e}")
                forex_events = []
            for event_type, release_utc in forex_events:
                mins_until = (release_utc - now).total_seconds() / 60.0
                if mins_until > ALERT_LEAD_MIN or mins_until < -5:
                    continue
                fx_key = f"fx:{event_type}:{release_utc.isoformat()}"
                if await r.sismember(DISPATCHED_KEY, fx_key):
                    continue
                body = await build_forex_alert(conn, event_type, release_utc, instrument="EURUSD")
                if not body:
                    continue
                await tg_send(client, FREE_CHANNEL or "", body)
                await tg_send(client, PRO_CHANNEL or "", body)
                await r.sadd(DISPATCHED_KEY, fx_key)
                await r.expire(DISPATCHED_KEY, 60 * 60 * 24 * 30)
                fired += 1

            # Expiry alert — fire once on expiry-day morning (09:00 IST tolerance ±15min)
            for underlying in ("NIFTY", "BANKNIFTY"):
                today = now.date()
                key = f"expiry:{underlying}:{today}"
                if await r.sismember(DISPATCHED_KEY, key):
                    continue
                expiry_today = await conn.fetchval(
                    "SELECT 1 FROM options_analytics_daily WHERE underlying = $1 AND expiry = $2 LIMIT 1",
                    underlying, today,
                )
                if not expiry_today:
                    continue
                ist_hour = now.astimezone(IST).hour
                ist_min = now.astimezone(IST).minute
                if not (ist_hour == 9 and ist_min >= 0 and ist_min <= 30):
                    continue
                body = await build_expiry_alert(conn, underlying)
                if body:
                    await tg_send(client, PRO_CHANNEL or "", body)
                    await r.sadd(DISPATCHED_KEY, key)
                    fired += 1

        if fired:
            print(f"[tg-scheduler] fired {fired} alerts")
    finally:
        await conn.close()
        await r.close()


if __name__ == "__main__":
    asyncio.run(dispatch_alerts())
