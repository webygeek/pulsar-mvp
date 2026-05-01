# fetch-prices

One-shot Dukascopy 1-min OHLCV downloader. Writes CSVs to `<repo>/data/prices/<pair>/<year>.csv`.
Resumable — existing non-empty files are skipped on re-run.

## Usage

```bash
cd tools/fetch-prices
npm install                   # one-time

# Smoke test: 1 week of EUR/USD, ~5000 rows, < 1 min
npm run smoke

# Full bulk: all 3 pairs, 2010 -> now. Takes 30-90 min depending on network.
npm run fetch:all

# Specific pair / year range
node fetch.mjs --pairs eurusd --from 2020 --to 2022
```

## Output layout

```
data/prices/
├── eurusd/
│   ├── 2010.csv
│   ├── 2011.csv
│   └── ...
├── gbpusd/
└── usdjpy/
```

Each CSV: `timestamp,open,high,low,close,volume` with Unix-millisecond timestamps.
