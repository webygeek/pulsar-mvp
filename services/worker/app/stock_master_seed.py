"""
Seed stock_master with Nifty-500 membership flags + sector classification.

Covers top ~150 names by market cap with hand-curated sector tags (the other
~350 Nifty-500 names are auto-upserted from the CM Bhav Copy without sector
tags until we add a scraper for NSE's Industry Allocation report).

Sector taxonomy follows NSE's own (NIFTY-classified) sector buckets, which
map cleanly to the Nifty sector indices.
"""

import asyncio
import os

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

DATABASE_URL = os.environ["DATABASE_URL"]
engine = create_async_engine(DATABASE_URL)


# (symbol, name, sector, industry, nifty_50, nifty_100, nifty_200, nifty_500, nifty_bank, nifty_it)
ROWS: list[tuple] = [
    # -------- Banking (Nifty Bank 12) --------
    ("HDFCBANK","HDFC Bank","Financial Services","Private Bank",True,True,True,True,True,False),
    ("ICICIBANK","ICICI Bank","Financial Services","Private Bank",True,True,True,True,True,False),
    ("SBIN","State Bank of India","Financial Services","Public Sector Bank",True,True,True,True,True,False),
    ("KOTAKBANK","Kotak Mahindra Bank","Financial Services","Private Bank",True,True,True,True,True,False),
    ("AXISBANK","Axis Bank","Financial Services","Private Bank",True,True,True,True,True,False),
    ("INDUSINDBK","IndusInd Bank","Financial Services","Private Bank",True,True,True,True,True,False),
    ("BANKBARODA","Bank of Baroda","Financial Services","Public Sector Bank",False,True,True,True,True,False),
    ("PNB","Punjab National Bank","Financial Services","Public Sector Bank",False,True,True,True,True,False),
    ("FEDERALBNK","Federal Bank","Financial Services","Private Bank",False,True,True,True,True,False),
    ("AUBANK","AU Small Finance Bank","Financial Services","Small Finance Bank",False,True,True,True,True,False),
    ("IDFCFIRSTB","IDFC First Bank","Financial Services","Private Bank",False,True,True,True,True,False),
    ("BANDHANBNK","Bandhan Bank","Financial Services","Private Bank",False,False,True,True,True,False),
    # -------- NBFC / Finance --------
    ("BAJFINANCE","Bajaj Finance","Financial Services","NBFC",True,True,True,True,False,False),
    ("BAJAJFINSV","Bajaj Finserv","Financial Services","NBFC",True,True,True,True,False,False),
    ("CHOLAFIN","Cholamandalam Investment","Financial Services","NBFC",False,True,True,True,False,False),
    ("HDFCLIFE","HDFC Life Insurance","Financial Services","Insurance",True,True,True,True,False,False),
    ("SBILIFE","SBI Life Insurance","Financial Services","Insurance",True,True,True,True,False,False),
    ("ICICIPRULI","ICICI Prudential Life","Financial Services","Insurance",False,True,True,True,False,False),
    ("ICICIGI","ICICI Lombard","Financial Services","Insurance",False,True,True,True,False,False),
    ("LICI","Life Insurance Corporation","Financial Services","Insurance",False,True,True,True,False,False),
    ("SHRIRAMFIN","Shriram Finance","Financial Services","NBFC",True,True,True,True,False,False),
    ("MUTHOOTFIN","Muthoot Finance","Financial Services","NBFC",False,True,True,True,False,False),
    ("HDFCAMC","HDFC AMC","Financial Services","Asset Management",False,True,True,True,False,False),
    ("MFSL","Max Financial Services","Financial Services","Insurance",False,False,True,True,False,False),
    # -------- IT (Nifty IT 10) --------
    ("INFY","Infosys","Information Technology","IT Services",True,True,True,True,False,True),
    ("TCS","Tata Consultancy Services","Information Technology","IT Services",True,True,True,True,False,True),
    ("HCLTECH","HCL Technologies","Information Technology","IT Services",True,True,True,True,False,True),
    ("TECHM","Tech Mahindra","Information Technology","IT Services",True,True,True,True,False,True),
    ("WIPRO","Wipro","Information Technology","IT Services",True,True,True,True,False,True),
    ("LTIM","LTIMindtree","Information Technology","IT Services",True,True,True,True,False,True),
    ("PERSISTENT","Persistent Systems","Information Technology","IT Services",False,True,True,True,False,True),
    ("COFORGE","Coforge","Information Technology","IT Services",False,True,True,True,False,True),
    ("MPHASIS","Mphasis","Information Technology","IT Services",False,True,True,True,False,True),
    ("OFSS","Oracle Financial Services","Information Technology","IT Products",False,False,True,True,False,True),
    ("KPITTECH","KPIT Technologies","Information Technology","IT Services",False,True,True,True,False,False),
    # -------- Energy / Oil & Gas --------
    ("RELIANCE","Reliance Industries","Oil Gas & Consumable Fuels","Integrated Oil & Gas",True,True,True,True,False,False),
    ("ONGC","Oil & Natural Gas Corp","Oil Gas & Consumable Fuels","E&P",True,True,True,True,False,False),
    ("IOC","Indian Oil Corp","Oil Gas & Consumable Fuels","Refining & Marketing",False,True,True,True,False,False),
    ("BPCL","Bharat Petroleum","Oil Gas & Consumable Fuels","Refining & Marketing",True,True,True,True,False,False),
    ("HINDPETRO","Hindustan Petroleum","Oil Gas & Consumable Fuels","Refining & Marketing",False,True,True,True,False,False),
    ("GAIL","GAIL India","Oil Gas & Consumable Fuels","Gas Utility",False,True,True,True,False,False),
    ("OIL","Oil India","Oil Gas & Consumable Fuels","E&P",False,True,True,True,False,False),
    ("PETRONET","Petronet LNG","Oil Gas & Consumable Fuels","Gas Utility",False,True,True,True,False,False),
    ("COALINDIA","Coal India","Oil Gas & Consumable Fuels","Coal",True,True,True,True,False,False),
    # -------- Power / Utilities --------
    ("POWERGRID","Power Grid Corp","Power","Transmission",True,True,True,True,False,False),
    ("NTPC","NTPC","Power","Generation",True,True,True,True,False,False),
    ("ADANIPOWER","Adani Power","Power","Generation",False,True,True,True,False,False),
    ("TATAPOWER","Tata Power","Power","Integrated",False,True,True,True,False,False),
    ("ADANIGREEN","Adani Green Energy","Power","Renewables",False,True,True,True,False,False),
    ("ADANITRANS","Adani Energy Solutions","Power","Transmission",False,True,True,True,False,False),
    ("JSWENERGY","JSW Energy","Power","Integrated",False,True,True,True,False,False),
    ("NHPC","NHPC","Power","Hydro Generation",False,True,True,True,False,False),
    # -------- Metals & Mining --------
    ("TATASTEEL","Tata Steel","Metals & Mining","Steel",True,True,True,True,False,False),
    ("JSWSTEEL","JSW Steel","Metals & Mining","Steel",True,True,True,True,False,False),
    ("HINDALCO","Hindalco Industries","Metals & Mining","Aluminium",True,True,True,True,False,False),
    ("SAIL","Steel Authority","Metals & Mining","Steel",False,True,True,True,False,False),
    ("VEDL","Vedanta","Metals & Mining","Diversified Metals",False,True,True,True,False,False),
    ("JINDALSTEL","Jindal Steel & Power","Metals & Mining","Steel",False,True,True,True,False,False),
    ("NMDC","NMDC","Metals & Mining","Iron Ore",False,True,True,True,False,False),
    ("NATIONALUM","National Aluminium","Metals & Mining","Aluminium",False,True,True,True,False,False),
    # -------- Auto --------
    ("MARUTI","Maruti Suzuki","Automobiles","Passenger Vehicles",True,True,True,True,False,False),
    ("M&M","Mahindra & Mahindra","Automobiles","Passenger Vehicles",True,True,True,True,False,False),
    ("TATAMOTORS","Tata Motors","Automobiles","Commercial & Passenger Vehicles",True,True,True,True,False,False),
    ("BAJAJ-AUTO","Bajaj Auto","Automobiles","Two-Wheelers",True,True,True,True,False,False),
    ("HEROMOTOCO","Hero MotoCorp","Automobiles","Two-Wheelers",True,True,True,True,False,False),
    ("TVSMOTOR","TVS Motor","Automobiles","Two-Wheelers",False,True,True,True,False,False),
    ("EICHERMOT","Eicher Motors","Automobiles","Commercial Vehicles",True,True,True,True,False,False),
    ("ASHOKLEY","Ashok Leyland","Automobiles","Commercial Vehicles",False,True,True,True,False,False),
    # -------- Auto Ancillaries --------
    ("BOSCHLTD","Bosch","Automobiles","Auto Components",False,True,True,True,False,False),
    ("BAJAJHLDNG","Bajaj Holdings","Financial Services","Holding Company",False,True,True,True,False,False),
    ("MRF","MRF","Automobiles","Tyres",False,True,True,True,False,False),
    ("MOTHERSON","Samvardhana Motherson","Automobiles","Auto Components",False,True,True,True,False,False),
    ("TIINDIA","Tube Investments","Automobiles","Auto Components",False,True,True,True,False,False),
    # -------- FMCG --------
    ("HINDUNILVR","Hindustan Unilever","Fast Moving Consumer Goods","Packaged Foods & Personal Care",True,True,True,True,False,False),
    ("ITC","ITC","Fast Moving Consumer Goods","Diversified",True,True,True,True,False,False),
    ("NESTLEIND","Nestle India","Fast Moving Consumer Goods","Packaged Foods",True,True,True,True,False,False),
    ("BRITANNIA","Britannia Industries","Fast Moving Consumer Goods","Packaged Foods",True,True,True,True,False,False),
    ("DABUR","Dabur India","Fast Moving Consumer Goods","Personal Care",False,True,True,True,False,False),
    ("GODREJCP","Godrej Consumer","Fast Moving Consumer Goods","Personal Care",False,True,True,True,False,False),
    ("MARICO","Marico","Fast Moving Consumer Goods","Personal Care",False,True,True,True,False,False),
    ("COLPAL","Colgate-Palmolive","Fast Moving Consumer Goods","Personal Care",False,True,True,True,False,False),
    ("TATACONSUM","Tata Consumer","Fast Moving Consumer Goods","Packaged Foods",True,True,True,True,False,False),
    ("UBL","United Breweries","Fast Moving Consumer Goods","Beverages",False,True,True,True,False,False),
    ("MCDOWELL-N","United Spirits","Fast Moving Consumer Goods","Alcoholic Beverages",False,True,True,True,False,False),
    # -------- Pharma --------
    ("SUNPHARMA","Sun Pharmaceutical","Healthcare","Pharmaceuticals",True,True,True,True,False,False),
    ("CIPLA","Cipla","Healthcare","Pharmaceuticals",True,True,True,True,False,False),
    ("DRREDDY","Dr. Reddy's Laboratories","Healthcare","Pharmaceuticals",True,True,True,True,False,False),
    ("DIVISLAB","Divi's Laboratories","Healthcare","Pharmaceuticals",True,True,True,True,False,False),
    ("LUPIN","Lupin","Healthcare","Pharmaceuticals",False,True,True,True,False,False),
    ("AUROPHARMA","Aurobindo Pharma","Healthcare","Pharmaceuticals",False,True,True,True,False,False),
    ("TORNTPHARM","Torrent Pharmaceuticals","Healthcare","Pharmaceuticals",False,True,True,True,False,False),
    ("ZYDUSLIFE","Zydus Lifesciences","Healthcare","Pharmaceuticals",False,True,True,True,False,False),
    ("APOLLOHOSP","Apollo Hospitals","Healthcare","Healthcare Services",True,True,True,True,False,False),
    ("MAXHEALTH","Max Healthcare","Healthcare","Healthcare Services",False,True,True,True,False,False),
    # -------- Cement & Construction Materials --------
    ("ULTRACEMCO","UltraTech Cement","Construction Materials","Cement",True,True,True,True,False,False),
    ("SHREECEM","Shree Cement","Construction Materials","Cement",False,True,True,True,False,False),
    ("AMBUJACEM","Ambuja Cements","Construction Materials","Cement",False,True,True,True,False,False),
    ("ACC","ACC","Construction Materials","Cement",False,True,True,True,False,False),
    ("DALBHARAT","Dalmia Bharat","Construction Materials","Cement",False,True,True,True,False,False),
    # -------- Construction & Engineering --------
    ("LT","Larsen & Toubro","Construction","Engineering & Construction",True,True,True,True,False,False),
    ("ADANIENT","Adani Enterprises","Diversified","Conglomerate",True,True,True,True,False,False),
    ("ADANIPORTS","Adani Ports & SEZ","Services","Port",True,True,True,True,False,False),
    ("ADANIENSOL","Adani Energy Solutions","Power","Transmission",False,True,True,True,False,False),
    ("GRASIM","Grasim Industries","Construction Materials","Diversified",True,True,True,True,False,False),
    ("SIEMENS","Siemens","Capital Goods","Electrical Equipment",False,True,True,True,False,False),
    ("ABB","ABB India","Capital Goods","Electrical Equipment",False,True,True,True,False,False),
    ("BHEL","Bharat Heavy Electricals","Capital Goods","Heavy Engineering",False,True,True,True,False,False),
    # -------- Telecom --------
    ("BHARTIARTL","Bharti Airtel","Telecommunication","Wireless Telecom",True,True,True,True,False,False),
    ("IDEA","Vodafone Idea","Telecommunication","Wireless Telecom",False,True,True,True,False,False),
    ("INDUSTOWER","Indus Towers","Telecommunication","Towers",False,True,True,True,False,False),
    # -------- Media / Consumer Services --------
    ("TITAN","Titan Company","Consumer Durables","Jewellery",True,True,True,True,False,False),
    ("ASIANPAINT","Asian Paints","Consumer Durables","Paints",True,True,True,True,False,False),
    ("BERGEPAINT","Berger Paints","Consumer Durables","Paints",False,True,True,True,False,False),
    ("PIDILITIND","Pidilite Industries","Chemicals","Specialty Chemicals",False,True,True,True,False,False),
    ("HAVELLS","Havells India","Consumer Durables","Electrical Equipment",False,True,True,True,False,False),
    ("DLF","DLF","Realty","Realty",False,True,True,True,False,False),
    ("GODREJPROP","Godrej Properties","Realty","Realty",False,True,True,True,False,False),
    ("OBEROIRLTY","Oberoi Realty","Realty","Realty",False,True,True,True,False,False),
    ("PHOENIXLTD","Phoenix Mills","Realty","Retail Malls",False,True,True,True,False,False),
    # -------- Consumer --------
    ("TRENT","Trent","Consumer Services","Retailing",True,True,True,True,False,False),
    ("DMART","Avenue Supermarts","Consumer Services","Retailing",False,True,True,True,False,False),
    ("NAUKRI","Info Edge","Consumer Services","Internet",False,True,True,True,False,False),
    ("ZOMATO","Zomato","Consumer Services","Food Delivery",True,True,True,True,False,False),
    ("NYKAA","FSN E-Commerce","Consumer Services","E-Commerce",False,True,True,True,False,False),
    ("PAYTM","One 97 Communications","Financial Services","Fintech",False,True,True,True,False,False),
    # -------- Chemicals --------
    ("UPL","UPL","Chemicals","Agrochemicals",True,True,True,True,False,False),
    ("SRF","SRF","Chemicals","Specialty Chemicals",False,True,True,True,False,False),
    ("PIIND","PI Industries","Chemicals","Agrochemicals",False,True,True,True,False,False),
    ("AARTIIND","Aarti Industries","Chemicals","Specialty Chemicals",False,True,True,True,False,False),
    # -------- Capital Goods --------
    ("CUMMINSIND","Cummins India","Capital Goods","Industrial Products",False,True,True,True,False,False),
    ("ABCAPITAL","Aditya Birla Capital","Financial Services","NBFC",False,True,True,True,False,False),
    ("SUPREMEIND","Supreme Industries","Industrial Manufacturing","Plastics",False,True,True,True,False,False),
    ("POLYCAB","Polycab India","Capital Goods","Cables",False,True,True,True,False,False),
]


async def seed() -> None:
    async with engine.begin() as conn:
        for r in ROWS:
            await conn.execute(
                text(
                    """
                    INSERT INTO stock_master
                      (symbol, name, sector, industry,
                       nifty_50, nifty_100, nifty_200, nifty_500, nifty_bank, nifty_it)
                    VALUES (:s, :n, :sec, :ind, :n50, :n100, :n200, :n500, :nb, :nit)
                    ON CONFLICT (symbol) DO UPDATE SET
                      name=EXCLUDED.name, sector=EXCLUDED.sector, industry=EXCLUDED.industry,
                      nifty_50=EXCLUDED.nifty_50, nifty_100=EXCLUDED.nifty_100,
                      nifty_200=EXCLUDED.nifty_200, nifty_500=EXCLUDED.nifty_500,
                      nifty_bank=EXCLUDED.nifty_bank, nifty_it=EXCLUDED.nifty_it
                    """
                ),
                {
                    "s": r[0], "n": r[1], "sec": r[2], "ind": r[3],
                    "n50": r[4], "n100": r[5], "n200": r[6], "n500": r[7],
                    "nb": r[8], "nit": r[9],
                },
            )
    print(f"[stock_master] seeded {len(ROWS)} symbols")


if __name__ == "__main__":
    asyncio.run(seed())
