/**
 * Dukascopy 1-min OHLCV bulk fetcher.
 *
 * Usage:
 *   node fetch.mjs --smoke                           # 1 week of EUR/USD (fast sanity check)
 *   node fetch.mjs                                   # all pairs, all years (2010 -> now)
 *   node fetch.mjs --pairs eurusd,gbpusd             # specific pairs only
 *   node fetch.mjs --from 2020 --to 2021             # specific year range (inclusive)
 *
 * Output: <repo>/data/prices/<pair>/<year>.csv
 * Resumable: existing files are skipped.
 */

import { getHistoricalRates } from "dukascopy-node";
import { writeFileSync, mkdirSync, existsSync, statSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const DATA_ROOT = resolve(__dirname, "..", "..", "data", "prices");

function parseArgs(argv) {
  const args = { pairs: ["eurusd", "gbpusd", "usdjpy"], from: 2010, to: new Date().getFullYear(), smoke: false };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--smoke") args.smoke = true;
    else if (a === "--pairs") args.pairs = argv[++i].split(",").map(s => s.trim().toLowerCase());
    else if (a === "--from") args.from = parseInt(argv[++i], 10);
    else if (a === "--to") args.to = parseInt(argv[++i], 10);
  }
  return args;
}

async function fetchYear(pair, year) {
  const outDir = resolve(DATA_ROOT, pair);
  const outPath = resolve(outDir, `${year}.csv`);
  if (existsSync(outPath) && statSync(outPath).size > 0) {
    console.log(`[skip] ${pair}/${year}.csv exists (${statSync(outPath).size} bytes)`);
    return;
  }
  const now = new Date();
  const from = new Date(`${year}-01-01T00:00:00Z`);
  const to = year === now.getUTCFullYear()
    ? now
    : new Date(`${year}-12-31T23:59:59Z`);
  console.log(`[fetch] ${pair.toUpperCase()} ${year} (${from.toISOString()} -> ${to.toISOString()})`);
  const started = Date.now();
  try {
    const data = await getHistoricalRates({
      instrument: pair,
      dates: { from, to },
      timeframe: "m1",
      format: "csv",
      volumes: true,
      ignoreFlats: true,
    });
    mkdirSync(outDir, { recursive: true });
    writeFileSync(outPath, data);
    const lines = data.split("\n").length - 1;
    const secs = ((Date.now() - started) / 1000).toFixed(1);
    console.log(`[ok]   ${pair}/${year}.csv  ${lines} rows  ${secs}s`);
  } catch (e) {
    console.error(`[err]  ${pair}/${year}: ${e.message}`);
  }
}

async function smoke() {
  const pair = "eurusd";
  const outDir = resolve(DATA_ROOT, pair);
  const outPath = resolve(outDir, "smoke.csv");
  const from = new Date("2024-01-01T00:00:00Z");
  const to   = new Date("2024-01-07T23:59:59Z");
  console.log(`[smoke] EUR/USD ${from.toISOString()} -> ${to.toISOString()}`);
  const data = await getHistoricalRates({
    instrument: pair,
    dates: { from, to },
    timeframe: "m1",
    format: "csv",
    volumes: true,
    ignoreFlats: true,
  });
  mkdirSync(outDir, { recursive: true });
  writeFileSync(outPath, data);
  const lines = data.split("\n").length - 1;
  console.log(`[smoke] wrote ${outPath}  (${lines} rows)`);
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  if (args.smoke) {
    await smoke();
    return;
  }
  console.log(`[cfg] pairs=${args.pairs.join(",")} years=${args.from}..${args.to}`);
  for (const pair of args.pairs) {
    for (let y = args.from; y <= args.to; y++) {
      await fetchYear(pair, y);
    }
  }
  console.log("[done]");
}

main().catch(e => {
  console.error(e);
  process.exit(1);
});
