"""
Forex pre-event alert composer.

Given an upcoming US macro event (type + release time), pulls the relevant
cohort stats from economic_events/event_reactions and formats a Telegram
playbook message. Instrument defaults to EUR/USD; easy to fan out to all 3
majors later.
"""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import asyncpg


ET = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")


EVENT_LABELS = {
    "CPI":          "US CPI",
    "CORE_CPI":     "US Core CPI",
    "NFP":          "US Non-Farm Payrolls",
    "UNEMPLOYMENT": "US Unemployment Rate",
    "PCE":          "US PCE",
    "CORE_PCE":     "US Core PCE",
    "GDP":          "US GDP (Advance)",
}


async def _current_fed_regime(conn: asyncpg.Connection) -> str | None:
    row = await conn.fetchrow(
        """
        SELECT fed_regime
        FROM economic_events
        WHERE fed_regime IS NOT NULL
        ORDER BY release_time_utc DESC
        LIMIT 1
        """
    )
    return row["fed_regime"] if row else None


async def _cohort_stats(
    conn: asyncpg.Connection,
    event_type: str,
    instrument: str,
    regime: str | None,
) -> dict | None:
    """Cohort base rates for this event × instrument, filtered by current Fed regime
    if one is detected. Falls back to 'all regimes' if the regime-filtered cohort
    is too thin."""
    sql = """
      SELECT COUNT(*)                                              AS n,
             AVG(r.spike_pips)                                      AS avg_spike,
             AVG(CASE WHEN r.directional_hold_60  THEN 1.0 ELSE 0.0 END) * 100 AS hold_60,
             AVG(CASE WHEN r.directional_hold_240 THEN 1.0 ELSE 0.0 END) * 100 AS hold_240,
             AVG(r.max_drawdown_pips)                              AS avg_dd,
             AVG(CASE WHEN r.reversion_minute IS NOT NULL THEN 1.0 ELSE 0.0 END) * 100 AS reversion
      FROM event_reactions r
      JOIN economic_events e ON e.event_id = r.event_id
      WHERE e.event_type = $1 AND r.instrument = $2
    """
    args: list = [event_type, instrument]
    if regime:
        sql += " AND e.fed_regime = $3"
        args.append(regime)

    row = await conn.fetchrow(sql, *args)
    if not row or row["n"] < 5:
        if regime is None:
            return None
        # regime cohort too thin → fall back to full history
        return await _cohort_stats(conn, event_type, instrument, None)
    return dict(row)


async def build_forex_alert(
    conn: asyncpg.Connection,
    event_type: str,
    release_time_utc: datetime,
    instrument: str = "EURUSD",
) -> str | None:
    label = EVENT_LABELS.get(event_type, event_type)
    now = datetime.now(tz=timezone.utc)
    mins_to_release = max(0, int((release_time_utc - now).total_seconds() // 60))

    regime = await _current_fed_regime(conn)
    stats = await _cohort_stats(conn, event_type, instrument, regime)
    if not stats:
        return None

    release_et = release_time_utc.astimezone(ET)
    regime_str = regime.replace("_", " ") if regime else "unknown"

    # shape a short edge recommendation
    edge = "hold / no clear edge"
    if stats["hold_60"] and stats["hold_60"] >= 70 and stats["avg_spike"] and stats["avg_spike"] >= 25:
        edge = f"FOLLOW initial direction — {int(stats['hold_60'])}% hold @ 60m historically"
    elif stats["reversion"] and stats["reversion"] >= 80 and stats["avg_spike"] and stats["avg_spike"] < 20:
        edge = f"FADE initial move — {int(stats['reversion'])}% reverted historically"

    sl_suggest = int(round(float(stats["avg_dd"]) * 1.2)) if stats["avg_dd"] else None

    return (
        f"*PULSAR Forex — {label} in {mins_to_release} min*\n\n"
        f"📅 {release_et:%a %d %b %Y · %H:%M ET}\n"
        f"🏛 Current Fed regime: `{regime_str}`\n"
        f"💱 {instrument} playbook — n={stats['n']} historical "
        f"{'(' + regime_str + ' regime)' if regime else '(all regimes)'}:\n"
        f"  • Avg spike (first 5 min): {stats['avg_spike']:.0f} pips\n"
        f"  • Directional hold @ 60 min: {stats['hold_60']:.0f}%\n"
        f"  • Directional hold @ 240 min: {stats['hold_240']:.0f}%\n"
        f"  • Avg max drawdown: {stats['avg_dd']:.0f} pips\n"
        f"  • Reversion rate: {stats['reversion']:.0f}%\n\n"
        f"🎯 Edge: {edge}\n"
        + (f"🛑 Suggested stop: ~{sl_suggest} pips\n" if sl_suggest else "")
        + f"\nFull analysis: pulsar.ai/forex"
    )
