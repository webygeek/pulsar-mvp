"""
Forward calendar for US macro releases. Rule-based — 90%+ accurate for monthly
data. FOMC/ECB schedules are announced but we only handle rate-path events we
can react to with existing data.

Release-day conventions (US Eastern time, 08:30 ET for everything except FOMC):
  NFP / UNEMPLOYMENT   1st Friday of month
  CPI / CORE_CPI       2nd Wednesday of month (approx; actual 10-15th, varies)
  PCE / CORE_PCE       Last Friday of month (approx for "last business day")
  GDP (advance)        Last Thursday of Jan / Apr / Jul / Oct

Accuracy note: CPI in particular wobbles by 1-3 days per month. For alert
cadence at 15-min lead time, +/- 1 day noise is fine because the alert fires
based on release_time_utc match, not the prediction itself. We keep a seed
list of known-exact future dates in a small override table when we grow one.
"""

import calendar
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")

SUPPORTED_EVENTS = ("CPI", "CORE_CPI", "NFP", "UNEMPLOYMENT", "PCE", "CORE_PCE", "GDP")


def _first_weekday(year: int, month: int, weekday: int) -> date:
    """weekday: 0 = Monday, 4 = Friday."""
    for d in range(1, 8):
        dt = date(year, month, d)
        if dt.weekday() == weekday:
            return dt
    raise RuntimeError("unreachable")


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    return _first_weekday(year, month, weekday) + timedelta(days=7 * (n - 1))


def _last_weekday(year: int, month: int, weekday: int) -> date:
    last_day = calendar.monthrange(year, month)[1]
    for d in range(last_day, 0, -1):
        dt = date(year, month, d)
        if dt.weekday() == weekday:
            return dt
    raise RuntimeError("unreachable")


def _at_0830_et(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, 8, 30, tzinfo=ET).astimezone(UTC)


def _candidate_for(event_type: str, year: int, month: int) -> datetime | None:
    try:
        if event_type in ("NFP", "UNEMPLOYMENT"):
            return _at_0830_et(_first_weekday(year, month, 4))       # 1st Friday
        if event_type in ("CPI", "CORE_CPI"):
            return _at_0830_et(_nth_weekday(year, month, 2, 2))      # 2nd Wednesday
        if event_type in ("PCE", "CORE_PCE"):
            return _at_0830_et(_last_weekday(year, month, 4))        # last Friday
        if event_type == "GDP":
            if month in (1, 4, 7, 10):
                return _at_0830_et(_last_weekday(year, month, 3))    # last Thursday, post-quarter
            return None
    except Exception:
        return None
    return None


def upcoming_us_releases(
    now: datetime | None = None,
    hours_ahead: int = 72,
    event_types: tuple[str, ...] = SUPPORTED_EVENTS,
) -> list[tuple[str, datetime]]:
    """Return (event_type, release_time_utc) pairs scheduled within hours_ahead."""
    if now is None:
        now = datetime.now(tz=UTC)
    horizon = now + timedelta(hours=hours_ahead)

    out: list[tuple[str, datetime]] = []
    for et in event_types:
        for months_ahead in range(3):
            ref = now.astimezone(ET) + timedelta(days=31 * months_ahead)
            cand = _candidate_for(et, ref.year, ref.month)
            if cand and now < cand <= horizon:
                out.append((et, cand))
    out.sort(key=lambda x: x[1])
    # Dedup — GDP can map to the same month twice in the lookahead window
    seen: set[tuple[str, datetime]] = set()
    deduped: list[tuple[str, datetime]] = []
    for et, t in out:
        key = (et, t)
        if key not in seen:
            seen.add(key)
            deduped.append(key)
    return deduped


if __name__ == "__main__":
    for et, t in upcoming_us_releases(hours_ahead=14 * 24):
        print(f"{et:<14} {t.astimezone(ET):%Y-%m-%d %H:%M ET}")
