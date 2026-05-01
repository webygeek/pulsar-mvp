"""
Macro-lens API — regime gauges + fundamental-to-price decision signals.
"""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import text

from .db import engine

router = APIRouter(prefix="/macro", tags=["macro-lens"])


@router.get("/indicators")
async def indicators(limit: int = 365):
    """Unified India + US daily macro series."""
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT * FROM macro_indicators_daily
            ORDER BY trade_date DESC LIMIT :n
        """), {"n": limit})
        return {"rows": [dict(r._mapping) for r in rows]}


@router.get("/surprise-percentile")
async def surprise_percentile(event_type: str, window_years: int = 5):
    """Rank latest surprise vs its own history. 95th percentile = extreme."""
    async with engine.connect() as conn:
        hist = (await conn.execute(text("""
            SELECT surprise_raw FROM india_events
            WHERE event_type = :et AND surprise_raw IS NOT NULL
              AND release_time_utc >= CURRENT_DATE - make_interval(years => :w)
            ORDER BY release_time_utc
        """), {"et": event_type, "w": window_years})).fetchall()
        latest = (await conn.execute(text("""
            SELECT release_time_utc, surprise_raw, actual FROM india_events
            WHERE event_type = :et AND surprise_raw IS NOT NULL
            ORDER BY release_time_utc DESC LIMIT 1
        """), {"et": event_type})).first()

    if not hist or not latest:
        return {"event_type": event_type, "latest": None}
    values = [float(r._mapping["surprise_raw"]) for r in hist]
    current = float(latest._mapping["surprise_raw"])
    below = sum(1 for v in values if v < current)
    pct = below / len(values) * 100
    extreme = "high" if pct >= 95 or pct <= 5 else "elevated" if pct >= 85 or pct <= 15 else "normal"
    return {
        "event_type": event_type, "window_years": window_years,
        "latest_surprise_raw": current,
        "latest_actual": float(latest._mapping["actual"]),
        "latest_release": latest._mapping["release_time_utc"].isoformat(),
        "percentile": round(pct, 1),
        "extreme": extreme,
        "samples": len(values),
    }


@router.get("/wpi-cpi-lead")
async def wpi_cpi_lead():
    """Show correlation between WPI at T and CPI at T+30d (WPI is a leading indicator)."""
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            WITH wpi AS (
              SELECT release_time_utc::date AS d, actual AS wpi FROM india_events
              WHERE event_type = 'IN_WPI' AND actual IS NOT NULL
            ),
            cpi AS (
              SELECT release_time_utc::date AS d, actual AS cpi FROM india_events
              WHERE event_type = 'IN_CPI' AND actual IS NOT NULL
            )
            SELECT w.d AS wpi_date, w.wpi, c.d AS cpi_date, c.cpi,
                   c.d - w.d AS lead_days
            FROM wpi w
            JOIN cpi c ON c.d BETWEEN w.d + INTERVAL '15 days' AND w.d + INTERVAL '45 days'
            ORDER BY w.d DESC
        """))
        pairs = [dict(r._mapping) for r in rows]

    if len(pairs) < 4:
        return {"pairs": [], "correlation": None}
    wpis = [float(p["wpi"]) for p in pairs]
    cpis = [float(p["cpi"]) for p in pairs]
    n = len(wpis)
    mw = sum(wpis)/n; mc = sum(cpis)/n
    cov = sum((wpis[i]-mw)*(cpis[i]-mc) for i in range(n)) / n
    vw = sum((x-mw)**2 for x in wpis)/n
    vc = sum((x-mc)**2 for x in cpis)/n
    denom = (vw*vc)**0.5
    corr = cov/denom if denom > 0 else None
    # Latest WPI → forecast range for next CPI
    latest = pairs[0]
    return {
        "correlation": round(corr, 3) if corr is not None else None,
        "n_pairs": n,
        "latest_wpi_date": str(latest["wpi_date"]),
        "latest_wpi": float(latest["wpi"]),
        "pairs": pairs[:24],
        "interpretation": (
            f"WPI at {float(latest['wpi']):.2f}% implies CPI pressure "
            f"{'up' if float(latest['wpi']) > mw else 'down'} over the next 30d "
            f"(corr {round(corr, 2) if corr else '—'})."
        ),
    }


@router.get("/iip-momentum")
async def iip_momentum():
    """3-month trailing mean of IIP y-o-y + direction."""
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT release_time_utc::date AS d, actual
            FROM india_events WHERE event_type = 'IN_IIP' AND actual IS NOT NULL
            ORDER BY release_time_utc DESC LIMIT 12
        """))
        data = [dict(r._mapping) for r in rows][::-1]
    if len(data) < 3:
        return {"series": [], "momentum_3m": None}
    vals = [float(d["actual"]) for d in data]
    mom_3m = sum(vals[-3:]) / 3
    mom_prior = sum(vals[-6:-3]) / 3 if len(vals) >= 6 else mom_3m
    direction = "rising" if mom_3m > mom_prior + 0.2 else "falling" if mom_3m < mom_prior - 0.2 else "flat"
    return {
        "series": [{"date": str(d["d"]), "iip_yoy": float(d["actual"])} for d in data],
        "mom_3m": round(mom_3m, 2),
        "mom_prior_3m": round(mom_prior, 2),
        "direction": direction,
    }


@router.get("/fiscal-impulse")
async def fiscal_impulse():
    """Year-on-year change in budget capex + fiscal deficit. Positive capex growth +
    widening deficit = stimulative."""
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT release_time_utc::date AS d,
                   fiscal_deficit_pct, capex_growth_pct
            FROM india_events WHERE event_type = 'UNION_BUDGET'
            ORDER BY release_time_utc DESC LIMIT 6
        """))
        rows = [dict(r._mapping) for r in rows]
    if not rows:
        return {"budgets": [], "stance": None}
    latest = rows[0]
    prior = rows[1] if len(rows) > 1 else None
    capex_delta = None
    if prior and latest["capex_growth_pct"] is not None and prior["capex_growth_pct"] is not None:
        capex_delta = float(latest["capex_growth_pct"]) - float(prior["capex_growth_pct"])
    deficit_widening = None
    if prior and latest["fiscal_deficit_pct"] is not None and prior["fiscal_deficit_pct"] is not None:
        deficit_widening = float(latest["fiscal_deficit_pct"]) > float(prior["fiscal_deficit_pct"])
    stance = (
        "stimulative" if capex_delta and capex_delta > 5 else
        "contractionary" if capex_delta and capex_delta < -3 else
        "neutral"
    )
    return {
        "budgets": [
            {"date": str(r["d"]), "fiscal_deficit_pct": float(r["fiscal_deficit_pct"]) if r["fiscal_deficit_pct"] else None,
             "capex_growth_pct": float(r["capex_growth_pct"]) if r["capex_growth_pct"] else None}
            for r in rows
        ],
        "latest": {
            "fiscal_deficit_pct": float(latest["fiscal_deficit_pct"]) if latest["fiscal_deficit_pct"] else None,
            "capex_growth_pct": float(latest["capex_growth_pct"]) if latest["capex_growth_pct"] else None,
            "capex_delta_pct": capex_delta,
            "deficit_widening": deficit_widening,
            "stance": stance,
        },
    }


@router.get("/gst-trajectory")
async def gst_trajectory():
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT release_time_utc::date AS d, actual
            FROM india_events WHERE event_type = 'IN_GST'
            ORDER BY release_time_utc DESC LIMIT 13
        """))
        data = [dict(r._mapping) for r in rows][::-1]
    if len(data) < 12:
        return {"series": [data_to_dict(d) for d in data], "yoy_growth": None}
    latest = float(data[-1]["actual"])
    prior_year = float(data[0]["actual"])
    yoy = (latest / prior_year - 1) * 100
    return {
        "series": [data_to_dict(d) for d in data],
        "latest": latest,
        "prior_year": prior_year,
        "yoy_growth_pct": round(yoy, 2),
        "regime": "strong" if yoy > 10 else "weak" if yoy < 0 else "steady",
    }


def data_to_dict(d):
    return {"date": str(d["d"]), "gst_cr": float(d["actual"]) if d["actual"] else None}


@router.get("/real-yield")
async def real_yield():
    """Nominal repo − CPI YoY. Positive = equity-unfavorable, attractive bonds."""
    async with engine.connect() as conn:
        row = (await conn.execute(text("""
            SELECT * FROM macro_indicators_daily
            ORDER BY trade_date DESC LIMIT 1
        """))).first()
    if not row:
        return {}
    m = row._mapping
    india_real = float(m["india_real_yield"]) if m["india_real_yield"] is not None else None
    us_real    = float(m["us_real_yield"]) if m["us_real_yield"] is not None else None
    def regime(v):
        if v is None: return None
        return "restrictive" if v > 2 else "accommodative" if v < 0 else "neutral"
    return {
        "trade_date": str(m["trade_date"]),
        "india": {
            "repo_rate": float(m["repo_rate"]) if m["repo_rate"] else None,
            "cpi_yoy": float(m["india_cpi_yoy"]) if m["india_cpi_yoy"] is not None else None,
            "real_yield": india_real,
            "regime": regime(india_real),
        },
        "us": {
            "ten_y": float(m["us_10y_yield"]) if m["us_10y_yield"] else None,
            "cpi_yoy": float(m["us_cpi_yoy"]) if m["us_cpi_yoy"] is not None else None,
            "real_yield": us_real,
            "regime": regime(us_real),
        },
    }


@router.get("/erp")
async def equity_risk_premium():
    """Earnings yield of Nifty (proxy via latest ATM analytics + spot) minus 10Y yield.
    Approximation: use 1/P/E from stock_fundamentals where available; else proxy
    via reverse-engineered PE from index levels.
    """
    async with engine.connect() as conn:
        # Use a rough Nifty PE proxy: 22.0 × current is the long-run average; pull any recent
        # For MVP, we use latest Nifty spot × assumed PE of 22 to infer earnings yield
        spot_row = (await conn.execute(text("""
            SELECT close FROM price_candles WHERE instrument='NIFTY'
            ORDER BY time DESC LIMIT 1
        """))).first()
        y10_row = (await conn.execute(text("""
            SELECT yield_10y FROM us_yields_daily WHERE yield_10y IS NOT NULL
            ORDER BY trade_date DESC LIMIT 1
        """))).first()
        india_repo = (await conn.execute(text("""
            SELECT repo_rate FROM india_events WHERE event_type='RBI_MPC'
              AND repo_rate IS NOT NULL ORDER BY release_time_utc DESC LIMIT 1
        """))).scalar()

    if not spot_row:
        return {"note": "no data"}
    # Assumed Nifty PE ~22 — replace with real PE once stock_fundamentals is populated
    assumed_pe = 22.0
    earnings_yield = 100.0 / assumed_pe
    us_erp = (earnings_yield - float(y10_row._mapping["yield_10y"])) if y10_row else None
    india_erp = (earnings_yield - float(india_repo)) if india_repo else None
    return {
        "nifty_spot": float(spot_row._mapping["close"]),
        "assumed_pe": assumed_pe,
        "earnings_yield_pct": round(earnings_yield, 2),
        "us_10y_yield_pct": float(y10_row._mapping["yield_10y"]) if y10_row else None,
        "india_repo_pct": float(india_repo) if india_repo else None,
        "erp_vs_us_10y": round(us_erp, 2) if us_erp is not None else None,
        "erp_vs_india_repo": round(india_erp, 2) if india_erp is not None else None,
        "verdict_india": "equity_attractive" if india_erp and india_erp > 1 else "bond_preferred" if india_erp and india_erp < 0 else "neutral",
    }


@router.get("/taylor-rule")
async def taylor_rule():
    """Taylor rule: fair repo = neutral_rate + 1.5*(CPI - target) + 0.5*(output_gap).
    We approximate output_gap with IIP momentum deviation.
    """
    NEUTRAL = 4.5
    TARGET_CPI = 4.0
    async with engine.connect() as conn:
        cpi = (await conn.execute(text("""
            SELECT actual FROM india_events WHERE event_type='IN_CPI'
              AND actual IS NOT NULL ORDER BY release_time_utc DESC LIMIT 1
        """))).scalar()
        iip_rows = await conn.execute(text("""
            SELECT actual FROM india_events WHERE event_type='IN_IIP'
              AND actual IS NOT NULL ORDER BY release_time_utc DESC LIMIT 6
        """))
        iip = [float(r._mapping["actual"]) for r in iip_rows]
        repo = (await conn.execute(text("""
            SELECT repo_rate FROM india_events WHERE event_type='RBI_MPC'
              AND repo_rate IS NOT NULL ORDER BY release_time_utc DESC LIMIT 1
        """))).scalar()
    if cpi is None or repo is None:
        return {"note": "missing data"}
    cpi_f = float(cpi); repo_f = float(repo)
    iip_avg = (sum(iip)/len(iip)) if iip else 4.0
    output_gap = iip_avg - 4.0   # treating 4% IIP as "normal"
    fair = NEUTRAL + 1.5*(cpi_f - TARGET_CPI) + 0.5*output_gap
    diff = repo_f - fair
    stance = "hawkish" if diff > 0.5 else "dovish" if diff < -0.5 else "neutral"
    return {
        "neutral_rate_assumption": NEUTRAL,
        "cpi_target": TARGET_CPI,
        "current_cpi_yoy": cpi_f,
        "current_repo": repo_f,
        "output_gap_proxy_pct": round(output_gap, 2),
        "fair_repo_pct": round(fair, 2),
        "actual_minus_fair": round(diff, 2),
        "rbi_stance_vs_rule": stance,
    }


@router.get("/fed-rbi-divergence")
async def fed_rbi_divergence():
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT trade_date, fed_funds, repo_rate, fed_rbi_rate_gap
            FROM macro_indicators_daily
            WHERE fed_rbi_rate_gap IS NOT NULL
            ORDER BY trade_date DESC LIMIT 365
        """))
        data = [dict(r._mapping) for r in rows][::-1]
    if not data:
        return {"series": [], "latest_gap": None}
    latest = data[-1]
    return {
        "series": [
            {"d": str(r["trade_date"]),
             "fed": float(r["fed_funds"]) if r["fed_funds"] else None,
             "repo": float(r["repo_rate"]) if r["repo_rate"] else None,
             "gap": float(r["fed_rbi_rate_gap"])}
            for r in data
        ],
        "latest_gap_pct": float(latest["fed_rbi_rate_gap"]),
        "interpretation": (
            "Fed > RBI → INR carry unfavorable, IT benefits"
            if float(latest["fed_rbi_rate_gap"]) > 0
            else "RBI > Fed → INR carry positive, IT headwind"
        ),
    }


@router.get("/output-gap")
async def output_gap_nowcast():
    """Estimate the output gap from IIP — deviation of 12-month moving average
    from a longer-term trend line. Crude but actionable: positive gap = above
    capacity (inflationary), negative = slack (rate-cut bias)."""
    async with engine.connect() as conn:
        rows = await conn.execute(text("""
            SELECT release_time_utc::date AS d, actual
            FROM india_events WHERE event_type = 'IN_IIP' AND actual IS NOT NULL
            ORDER BY release_time_utc
        """))
        data = [dict(r._mapping) for r in rows]
    if len(data) < 24:
        return {"note": "insufficient history", "series": []}
    vals = [float(r["actual"]) for r in data]
    # 12-month MA as "current trend"; 24-month MA as "long-run trend"
    ma_12 = []
    ma_24 = []
    for i in range(len(vals)):
        if i >= 11:
            ma_12.append(sum(vals[i-11:i+1]) / 12)
        else:
            ma_12.append(None)
        if i >= 23:
            ma_24.append(sum(vals[i-23:i+1]) / 24)
        else:
            ma_24.append(None)
    series = [
        {"d": str(data[i]["d"]), "iip": vals[i],
         "ma_12": round(ma_12[i], 2) if ma_12[i] is not None else None,
         "ma_24": round(ma_24[i], 2) if ma_24[i] is not None else None,
         "gap": round(ma_12[i] - ma_24[i], 2) if ma_12[i] is not None and ma_24[i] is not None else None}
        for i in range(len(data))
    ]
    latest = next((s for s in reversed(series) if s["gap"] is not None), None)
    if not latest:
        return {"series": series, "latest_gap": None}
    gap = latest["gap"]
    regime = (
        "above_capacity" if gap > 1 else
        "below_capacity" if gap < -1 else
        "near_neutral"
    )
    return {
        "series": series[-36:],
        "latest_gap_pct": gap,
        "regime": regime,
        "interpretation": (
            "Output above capacity → inflationary pressure, RBI bias hawkish"
            if regime == "above_capacity" else
            "Output below capacity → slack, RBI bias dovish"
            if regime == "below_capacity" else
            "Near neutral — limited macro signal"
        ),
    }


@router.get("/yield-curve")
async def yield_curve():
    """10Y−2Y spread + NY Fed-style recession odds from the term premium inversion.
    Uses Estrella–Mishkin logit: P(recession in 12m) = 1/(1 + exp(-(a + b*spread)))
    with a=-0.5333, b=-0.6715 (classic NY Fed fit). Good predictive track record.
    """
    import math
    async with engine.connect() as conn:
        row = (await conn.execute(text("""
            SELECT trade_date, yield_10y, yield_2y
            FROM us_yields_daily
            WHERE yield_10y IS NOT NULL AND yield_2y IS NOT NULL
            ORDER BY trade_date DESC LIMIT 1
        """))).first()
        history = await conn.execute(text("""
            SELECT trade_date, yield_10y, yield_2y,
                   (yield_10y - yield_2y) AS spread
            FROM us_yields_daily
            WHERE yield_10y IS NOT NULL AND yield_2y IS NOT NULL
            ORDER BY trade_date DESC LIMIT 252
        """))
        hist_rows = [dict(r._mapping) for r in history][::-1]
    if not row:
        return {"note": "no yield data"}
    m = row._mapping
    y10 = float(m["yield_10y"]); y2 = float(m["yield_2y"])
    spread = y10 - y2
    # Estrella-Mishkin logit
    logit = -0.5333 - 0.6715 * spread
    p_recession = 1.0 / (1.0 + math.exp(-logit))
    regime = (
        "inverted_deep" if spread < -0.5 else
        "inverted"     if spread < 0 else
        "flat"         if spread < 0.5 else
        "steep"        if spread > 2 else
        "normal"
    )
    return {
        "trade_date": str(m["trade_date"]),
        "yield_10y": y10,
        "yield_2y":  y2,
        "spread_pct": round(spread, 3),
        "p_recession_12m_pct": round(p_recession * 100, 2),
        "regime": regime,
        "series": [
            {"d": str(r["trade_date"]), "spread": float(r["spread"])}
            for r in hist_rows
        ],
    }


@router.get("/cross-asset-regime")
async def cross_asset_regime():
    """Composite risk-on/off from breadth + recent Nifty return + regime."""
    async with engine.connect() as conn:
        nifty = await conn.execute(text("""
            SELECT time::date AS d, close FROM price_candles
            WHERE instrument='NIFTY' ORDER BY time DESC LIMIT 60
        """))
        closes = [float(r._mapping["close"]) for r in nifty][::-1]
        breadth_row = (await conn.execute(text("""
            SELECT AVG(avg_return_pct) AS avg21
            FROM sector_daily WHERE trade_date >= CURRENT_DATE - INTERVAL '21 days'
        """))).first()
    if len(closes) < 20:
        return {"note": "insufficient data"}
    ret_21d = (closes[-1] / closes[-21] - 1) * 100 if len(closes) >= 21 else None
    breadth_21 = float(breadth_row._mapping["avg21"]) if breadth_row and breadth_row._mapping["avg21"] is not None else None
    score = 0
    if ret_21d and ret_21d > 2: score += 2
    elif ret_21d and ret_21d < -2: score -= 2
    if breadth_21 and breadth_21 > 0: score += 1
    elif breadth_21 and breadth_21 < 0: score -= 1
    regime = "risk_on" if score >= 2 else "risk_off" if score <= -2 else "neutral"
    return {
        "nifty_return_21d_pct": round(ret_21d, 2) if ret_21d else None,
        "sector_breadth_21d_pct": round(breadth_21, 3) if breadth_21 else None,
        "composite_score": score,
        "regime": regime,
    }
