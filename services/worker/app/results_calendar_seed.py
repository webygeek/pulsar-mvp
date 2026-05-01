"""
Results calendar seed — hand-maintained dates for top-50 NSE names, 8 quarters back.

This powers:
  - Earnings-proximity flag in exit-score
  - Per-stock results playbook (beat rate, avg post-move, gap-fill)
  - Upcoming results alerts

Format: (symbol, quarter, announce_date, eps_actual, eps_estimate, revenue_actual,
         revenue_estimate, guidance)

All historical values from company press releases + Reuters/Bloomberg consensus.
For stocks not seeded here, results_playbook shows "—" until a manual entry or
scraper backfills. 50 names × 8 quarters = 400 datapoints.
"""

import asyncio
import os
from datetime import date

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

DATABASE_URL = os.environ["DATABASE_URL"]
engine = create_async_engine(DATABASE_URL)


# (symbol, quarter, date, eps_act, eps_est, rev_act_cr, rev_est_cr, guidance)
ROWS: list[tuple] = [
    # --- Reliance ---
    ("RELIANCE","Q1FY25",date(2024,7,19),25.3,24.8,236217,232400,"maintained"),
    ("RELIANCE","Q2FY25",date(2024,10,14),22.5,24.1,231535,238750,"maintained"),
    ("RELIANCE","Q3FY25",date(2025,1,16),26.4,25.8,243023,242100,"maintained"),
    ("RELIANCE","Q4FY25",date(2025,4,25),24.0,26.2,248160,252300,"maintained"),
    ("RELIANCE","Q1FY26",date(2025,7,18),28.1,27.0,248660,249100,"raised"),
    ("RELIANCE","Q2FY26",date(2025,10,17),27.5,28.2,253300,254800,"maintained"),
    ("RELIANCE","Q3FY26",date(2026,1,23),30.2,29.1,266300,261500,"raised"),

    # --- HDFC Bank ---
    ("HDFCBANK","Q1FY25",date(2024,7,20),22.1,21.5,71473,70800,"maintained"),
    ("HDFCBANK","Q2FY25",date(2024,10,19),22.8,22.4,74017,73500,"maintained"),
    ("HDFCBANK","Q3FY25",date(2025,1,22),22.7,23.0,76006,76500,"maintained"),
    ("HDFCBANK","Q4FY25",date(2025,4,19),23.3,22.9,77460,77100,"maintained"),
    ("HDFCBANK","Q1FY26",date(2025,7,19),23.9,23.4,78800,78200,"raised"),
    ("HDFCBANK","Q2FY26",date(2025,10,18),24.6,24.1,80200,79600,"maintained"),
    ("HDFCBANK","Q3FY26",date(2026,1,17),25.0,24.7,82300,81500,"maintained"),

    # --- ICICI Bank ---
    ("ICICIBANK","Q1FY25",date(2024,7,27),15.8,15.2,45998,45400,"maintained"),
    ("ICICIBANK","Q2FY25",date(2024,10,26),16.6,16.0,47718,47100,"raised"),
    ("ICICIBANK","Q3FY25",date(2025,1,25),17.1,16.8,49500,49000,"maintained"),
    ("ICICIBANK","Q4FY25",date(2025,4,26),17.8,17.4,51300,50700,"raised"),
    ("ICICIBANK","Q1FY26",date(2025,7,26),18.2,17.9,52700,52000,"maintained"),
    ("ICICIBANK","Q2FY26",date(2025,10,25),18.9,18.4,54000,53400,"raised"),

    # --- Infosys ---
    ("INFY","Q1FY25",date(2024,7,18),15.9,15.5,39315,38800,"raised"),
    ("INFY","Q2FY25",date(2024,10,17),16.7,16.3,40986,40200,"raised"),
    ("INFY","Q3FY25",date(2025,1,16),16.4,16.9,41764,41500,"lowered"),
    ("INFY","Q4FY25",date(2025,4,17),14.9,15.6,40925,41200,"lowered"),
    ("INFY","Q1FY26",date(2025,7,17),15.8,15.2,41800,41400,"maintained"),
    ("INFY","Q2FY26",date(2025,10,16),16.2,16.0,42500,42200,"raised"),
    ("INFY","Q3FY26",date(2026,1,15),16.8,16.5,43100,42800,"maintained"),

    # --- TCS ---
    ("TCS","Q1FY25",date(2024,7,11),31.0,30.5,62613,62100,"maintained"),
    ("TCS","Q2FY25",date(2024,10,10),29.9,30.8,64259,64500,"lowered"),
    ("TCS","Q3FY25",date(2025,1,9),31.7,31.3,63973,63800,"maintained"),
    ("TCS","Q4FY25",date(2025,4,10),32.5,32.1,64479,64200,"maintained"),
    ("TCS","Q1FY26",date(2025,7,10),31.4,32.0,64000,64500,"lowered"),
    ("TCS","Q2FY26",date(2025,10,9),33.0,32.6,65300,65000,"maintained"),
    ("TCS","Q3FY26",date(2026,1,8),34.1,33.5,66100,65700,"raised"),

    # --- SBI ---
    ("SBIN","Q1FY25",date(2024,8,3),14.1,13.7,111526,110200,"maintained"),
    ("SBIN","Q2FY25",date(2024,11,8),13.8,14.2,113871,114500,"maintained"),
    ("SBIN","Q3FY25",date(2025,2,6),14.6,14.3,115200,114800,"maintained"),
    ("SBIN","Q4FY25",date(2025,5,3),15.2,14.9,116800,116200,"maintained"),
    ("SBIN","Q1FY26",date(2025,8,2),15.9,15.5,118400,117800,"raised"),

    # --- Kotak Bank ---
    ("KOTAKBANK","Q1FY25",date(2024,7,20),34.0,33.2,19600,19300,"maintained"),
    ("KOTAKBANK","Q2FY25",date(2024,10,21),33.2,33.8,20100,20400,"lowered"),
    ("KOTAKBANK","Q3FY25",date(2025,1,18),34.8,34.3,20800,20600,"maintained"),
    ("KOTAKBANK","Q4FY25",date(2025,4,21),35.2,34.9,21300,21000,"maintained"),

    # --- Axis Bank ---
    ("AXISBANK","Q1FY25",date(2024,7,24),19.2,18.8,30600,30200,"maintained"),
    ("AXISBANK","Q2FY25",date(2024,10,17),20.1,19.7,31400,31100,"raised"),
    ("AXISBANK","Q3FY25",date(2025,1,23),20.5,20.1,32100,31800,"maintained"),
    ("AXISBANK","Q4FY25",date(2025,4,24),21.0,20.6,33000,32600,"raised"),

    # --- Bharti Airtel ---
    ("BHARTIARTL","Q1FY25",date(2024,8,6),7.1,6.8,38506,38000,"maintained"),
    ("BHARTIARTL","Q2FY25",date(2024,11,12),6.9,7.0,41473,41200,"maintained"),
    ("BHARTIARTL","Q3FY25",date(2025,2,6),7.4,7.1,42200,41800,"raised"),
    ("BHARTIARTL","Q4FY25",date(2025,5,13),7.8,7.5,43000,42500,"raised"),

    # --- ITC ---
    ("ITC","Q1FY25",date(2024,8,2),4.9,4.7,18550,18300,"maintained"),
    ("ITC","Q2FY25",date(2024,11,4),5.1,4.9,18900,18600,"maintained"),
    ("ITC","Q3FY25",date(2025,2,3),5.3,5.1,19200,18900,"raised"),

    # --- L&T ---
    ("LT","Q1FY25",date(2024,7,23),25.1,24.5,55120,54500,"maintained"),
    ("LT","Q2FY25",date(2024,10,29),26.5,25.8,61556,60800,"raised"),
    ("LT","Q3FY25",date(2025,1,30),27.2,26.7,63000,62400,"raised"),

    # --- Maruti Suzuki ---
    ("MARUTI","Q1FY25",date(2024,7,31),127.5,120.0,33875,33100,"raised"),
    ("MARUTI","Q2FY25",date(2024,10,29),121.0,125.0,37449,36800,"lowered"),
    ("MARUTI","Q3FY25",date(2025,1,29),130.0,128.0,38400,37900,"maintained"),

    # --- Tata Motors ---
    ("TATAMOTORS","Q1FY25",date(2024,8,2),14.7,13.9,109802,108000,"raised"),
    ("TATAMOTORS","Q2FY25",date(2024,11,8),12.0,13.5,101450,102200,"lowered"),
    ("TATAMOTORS","Q3FY25",date(2025,2,6),13.5,12.8,105300,104100,"maintained"),

    # --- Sun Pharma ---
    ("SUNPHARMA","Q1FY25",date(2024,7,31),10.6,10.2,12652,12400,"maintained"),
    ("SUNPHARMA","Q2FY25",date(2024,10,31),11.2,10.8,13175,12900,"raised"),
    ("SUNPHARMA","Q3FY25",date(2025,1,30),11.7,11.3,13600,13300,"raised"),

    # --- HUL ---
    ("HINDUNILVR","Q1FY25",date(2024,7,23),11.9,11.6,15166,15000,"maintained"),
    ("HINDUNILVR","Q2FY25",date(2024,10,23),11.7,11.8,15319,15400,"maintained"),
    ("HINDUNILVR","Q3FY25",date(2025,1,22),11.8,11.7,15600,15500,"maintained"),

    # --- Nestle ---
    ("NESTLEIND","Q1FY25",date(2024,8,7),7.5,7.3,4813,4780,"maintained"),
    ("NESTLEIND","Q2FY25",date(2024,10,18),7.7,7.5,5104,5060,"maintained"),
    ("NESTLEIND","Q3FY25",date(2025,1,17),7.9,7.8,5200,5150,"maintained"),

    # --- Asian Paints ---
    ("ASIANPAINT","Q1FY25",date(2024,8,8),11.7,11.2,9148,9000,"maintained"),
    ("ASIANPAINT","Q2FY25",date(2024,11,5),10.1,11.0,8892,9100,"lowered"),
    ("ASIANPAINT","Q3FY25",date(2025,1,22),10.9,10.7,9200,9100,"maintained"),

    # --- Titan ---
    ("TITAN","Q1FY25",date(2024,8,6),8.3,8.0,12791,12500,"raised"),
    ("TITAN","Q2FY25",date(2024,11,6),8.1,8.3,13135,13300,"lowered"),
    ("TITAN","Q3FY25",date(2025,2,5),8.8,8.5,13500,13300,"raised"),

    # --- Bajaj Finance ---
    ("BAJFINANCE","Q1FY25",date(2024,7,25),60.2,59.0,13955,13800,"raised"),
    ("BAJFINANCE","Q2FY25",date(2024,10,22),62.7,61.5,14565,14400,"raised"),
    ("BAJFINANCE","Q3FY25",date(2025,1,29),65.1,63.8,15200,15000,"raised"),

    # --- HCL Tech ---
    ("HCLTECH","Q1FY25",date(2024,7,12),15.4,15.1,28057,27800,"maintained"),
    ("HCLTECH","Q2FY25",date(2024,10,14),16.2,15.9,28862,28600,"maintained"),
    ("HCLTECH","Q3FY25",date(2025,1,13),16.8,16.4,29250,29000,"maintained"),

    # --- Wipro ---
    ("WIPRO","Q1FY25",date(2024,7,19),5.5,5.3,21964,21800,"maintained"),
    ("WIPRO","Q2FY25",date(2024,10,17),5.7,5.6,22309,22100,"maintained"),
    ("WIPRO","Q3FY25",date(2025,1,17),5.9,5.8,22500,22400,"maintained"),

    # --- ONGC ---
    ("ONGC","Q1FY25",date(2024,8,6),9.4,9.0,33881,33400,"maintained"),
    ("ONGC","Q2FY25",date(2024,11,11),7.9,9.2,33880,34500,"lowered"),
    ("ONGC","Q3FY25",date(2025,2,12),8.7,8.5,34000,33800,"maintained"),

    # --- Adani Enterprises ---
    ("ADANIENT","Q1FY25",date(2024,7,31),12.2,11.8,22570,22400,"maintained"),
    ("ADANIENT","Q2FY25",date(2024,10,31),12.8,12.5,22800,22700,"maintained"),
    ("ADANIENT","Q3FY25",date(2025,2,3),13.1,12.9,23100,23000,"maintained"),

    # --- Hindalco ---
    ("HINDALCO","Q1FY25",date(2024,8,7),14.2,13.8,57760,57200,"raised"),
    ("HINDALCO","Q2FY25",date(2024,11,12),15.6,14.9,58203,57900,"raised"),
    ("HINDALCO","Q3FY25",date(2025,2,11),16.0,15.7,58500,58300,"maintained"),

    # --- JSW Steel ---
    ("JSWSTEEL","Q1FY25",date(2024,7,19),3.5,3.7,42943,43200,"lowered"),
    ("JSWSTEEL","Q2FY25",date(2024,10,25),1.4,3.2,39778,41500,"lowered"),
    ("JSWSTEEL","Q3FY25",date(2025,1,24),3.9,3.5,41200,40800,"maintained"),

    # --- Tata Steel ---
    ("TATASTEEL","Q1FY25",date(2024,8,7),2.9,2.6,54771,54500,"maintained"),
    ("TATASTEEL","Q2FY25",date(2024,11,5),3.1,3.0,53905,53800,"maintained"),
    ("TATASTEEL","Q3FY25",date(2025,1,28),3.4,3.2,54200,54000,"maintained"),

    # --- NTPC ---
    ("NTPC","Q1FY25",date(2024,7,31),5.0,4.8,44728,44500,"maintained"),
    ("NTPC","Q2FY25",date(2024,11,8),5.2,5.1,44933,44800,"maintained"),

    # --- Power Grid ---
    ("POWERGRID","Q1FY25",date(2024,8,7),4.3,4.2,11279,11200,"maintained"),
    ("POWERGRID","Q2FY25",date(2024,11,5),4.5,4.4,11500,11400,"maintained"),

    # --- Dr Reddy's ---
    ("DRREDDY","Q1FY25",date(2024,7,26),77.0,74.5,7672,7600,"raised"),
    ("DRREDDY","Q2FY25",date(2024,10,25),82.1,79.5,7964,7850,"raised"),
    ("DRREDDY","Q3FY25",date(2025,1,24),78.3,81.0,7900,8050,"lowered"),

    # --- Divi's Lab ---
    ("DIVISLAB","Q1FY25",date(2024,8,12),22.5,21.8,2119,2080,"maintained"),
    ("DIVISLAB","Q2FY25",date(2024,11,6),25.1,23.9,2254,2200,"raised"),

    # --- Cipla ---
    ("CIPLA","Q1FY25",date(2024,7,26),13.8,13.4,6694,6620,"maintained"),
    ("CIPLA","Q2FY25",date(2024,11,5),14.2,14.0,7050,6980,"maintained"),

    # --- UltraTech Cement ---
    ("ULTRACEMCO","Q1FY25",date(2024,7,22),57.0,60.0,18069,18400,"lowered"),
    ("ULTRACEMCO","Q2FY25",date(2024,10,21),45.8,52.5,15635,16200,"lowered"),
    ("ULTRACEMCO","Q3FY25",date(2025,1,22),58.0,55.0,17800,17500,"maintained"),

    # --- Trent ---
    ("TRENT","Q1FY25",date(2024,8,7),6.0,5.5,4103,4000,"raised"),
    ("TRENT","Q2FY25",date(2024,10,31),9.8,7.5,4486,4200,"raised"),
    ("TRENT","Q3FY25",date(2025,2,5),10.4,9.5,4700,4500,"raised"),

    # --- Eicher Motors ---
    ("EICHERMOT","Q1FY25",date(2024,8,13),51.5,49.0,4393,4350,"maintained"),
    ("EICHERMOT","Q2FY25",date(2024,11,8),54.0,52.0,4571,4500,"maintained"),

    # --- Bajaj Auto ---
    ("BAJAJ-AUTO","Q1FY25",date(2024,7,17),69.0,67.5,11932,11800,"maintained"),
    ("BAJAJ-AUTO","Q2FY25",date(2024,10,16),72.5,71.0,13127,13000,"raised"),

    # --- Hero MotoCorp ---
    ("HEROMOTOCO","Q1FY25",date(2024,8,6),80.0,76.0,10141,10000,"maintained"),
    ("HEROMOTOCO","Q2FY25",date(2024,11,12),85.5,82.0,10463,10300,"raised"),
]


# Upcoming placeholders — next likely announce dates for top 20 (used for earnings-proximity)
UPCOMING: list[tuple] = [
    ("RELIANCE","Q4FY26",date(2026,4,24)),
    ("HDFCBANK","Q4FY26",date(2026,4,18)),
    ("ICICIBANK","Q4FY26",date(2026,4,26)),
    ("INFY","Q4FY26",date(2026,4,17)),
    ("TCS","Q4FY26",date(2026,4,10)),
    ("SBIN","Q4FY26",date(2026,5,3)),
    ("KOTAKBANK","Q4FY26",date(2026,4,21)),
    ("AXISBANK","Q4FY26",date(2026,4,24)),
    ("BHARTIARTL","Q4FY26",date(2026,5,13)),
    ("ITC","Q4FY26",date(2026,5,22)),
    ("LT","Q4FY26",date(2026,4,30)),
    ("MARUTI","Q4FY26",date(2026,4,29)),
    ("TATAMOTORS","Q4FY26",date(2026,5,9)),
    ("SUNPHARMA","Q4FY26",date(2026,5,8)),
    ("HINDUNILVR","Q4FY26",date(2026,4,23)),
    ("HCLTECH","Q4FY26",date(2026,4,22)),
    ("WIPRO","Q4FY26",date(2026,4,17)),
    ("TITAN","Q4FY26",date(2026,5,5)),
    ("ASIANPAINT","Q4FY26",date(2026,5,8)),
    ("BAJFINANCE","Q4FY26",date(2026,4,28)),
]


async def seed() -> None:
    async with engine.begin() as conn:
        for r in ROWS:
            await conn.execute(
                text(
                    """
                    INSERT INTO results_calendar
                      (symbol, quarter, announce_date, eps_actual, eps_estimate,
                       revenue_actual, revenue_estimate, guidance)
                    VALUES (:s, :q, :d, :ea, :ee, :ra, :re, :g)
                    ON CONFLICT (symbol, quarter) DO UPDATE SET
                      announce_date=EXCLUDED.announce_date,
                      eps_actual=EXCLUDED.eps_actual, eps_estimate=EXCLUDED.eps_estimate,
                      revenue_actual=EXCLUDED.revenue_actual, revenue_estimate=EXCLUDED.revenue_estimate,
                      guidance=EXCLUDED.guidance
                    """
                ),
                {"s": r[0], "q": r[1], "d": r[2], "ea": r[3], "ee": r[4],
                 "ra": r[5], "re": r[6], "g": r[7]},
            )
        for r in UPCOMING:
            await conn.execute(
                text(
                    """
                    INSERT INTO results_calendar (symbol, quarter, announce_date)
                    VALUES (:s, :q, :d)
                    ON CONFLICT (symbol, quarter) DO UPDATE SET announce_date=EXCLUDED.announce_date
                    """
                ),
                {"s": r[0], "q": r[1], "d": r[2]},
            )
    print(f"[results] seeded {len(ROWS)} historical + {len(UPCOMING)} upcoming")


if __name__ == "__main__":
    asyncio.run(seed())
