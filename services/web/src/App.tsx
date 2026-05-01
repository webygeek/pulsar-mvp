import { useState } from "react";
import ForexApp from "./ForexApp";
import CommoditiesLens from "./global/CommoditiesLens";
import DailyExtremes from "./global/DailyExtremes";
import IndiaApp from "./india/IndiaApp";
import Learn from "./india/Learn";

type Market = "forex" | "extremes" | "commodities" | "india" | "learn";

const MARKET_LABEL: Record<Market, string> = {
  forex:       "Global",
  extremes:    "Daily Extremes",
  commodities: "Commodities",
  india:       "India",
  learn:       "Learn",
};

export default function App() {
  const [market, setMarket] = useState<Market>("forex");

  return (
    <div className="flex flex-col h-screen w-screen overflow-hidden bg-ink text-text">
      <header className="flex items-center gap-4 px-4 py-2 border-b border-border bg-panel">
        <div className="font-semibold tracking-wide">
          <span className="text-accent">PULSAR</span>
          <span className="text-muted text-xs ml-2">{MARKET_LABEL[market]}</span>
        </div>
        <nav className="flex gap-1 ml-6">
          <MarketButton active={market === "forex"} onClick={() => setMarket("forex")}>
            Forex / US Macro
          </MarketButton>
          <MarketButton active={market === "extremes"} onClick={() => setMarket("extremes")}>
            Daily Extremes
          </MarketButton>
          <MarketButton active={market === "commodities"} onClick={() => setMarket("commodities")}>
            Commodities
          </MarketButton>
          <MarketButton active={market === "india"} onClick={() => setMarket("india")}>
            India F&amp;O
          </MarketButton>
          <span className="mx-2 text-muted self-center">·</span>
          <MarketButton active={market === "learn"} onClick={() => setMarket("learn")}>
            📖 Learn
          </MarketButton>
        </nav>
      </header>
      <div className="flex-1 min-h-0">
        {market === "forex"       ? <ForexApp />
          : market === "extremes"    ? <DailyExtremes />
          : market === "commodities" ? <CommoditiesLens />
          : market === "learn"       ? <Learn />
          : <IndiaApp />}
      </div>
    </div>
  );
}

function MarketButton({
  active, onClick, children,
}: { active: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      onClick={onClick}
      className={`px-3 py-1 text-sm rounded ${
        active
          ? "bg-accent/20 text-accent border border-accent/40"
          : "text-muted hover:text-text hover:bg-border/40"
      }`}
    >
      {children}
    </button>
  );
}
