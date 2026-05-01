import { useState } from "react";
import IndiaGuide from "./IndiaGuide";
import ExpiryPlaybook from "./ExpiryPlaybook";
import RBIPlaybook from "./RBIPlaybook";
import IndiaEvents from "./IndiaEvents";
import FnoProTools from "./FnoProTools";
import Intelligence from "./Intelligence";
import Portfolio from "./Portfolio";
import Stocks from "./Stocks";
import Sectors from "./Sectors";
import Scanners from "./Scanners";
import Pairs from "./Pairs";
import Backtests from "./Backtests";
import MacroLens from "./MacroLens";
import DecisionHelper from "./DecisionHelper";
import SavedAlerts from "./SavedAlerts";

type Tab = "expiry" | "rbi" | "events" | "tools" | "intel"
         | "portfolio" | "stocks" | "sectors"
         | "scanners" | "pairs" | "backtests"
         | "macro" | "decision" | "saved";

export default function IndiaApp() {
  const [tab, setTab] = useState<Tab>("expiry");
  const [underlying, setUnderlying] = useState<"NIFTY" | "BANKNIFTY" | "SENSEX">("NIFTY");
  const [showGuide, setShowGuide] = useState(false);

  return (
    <div className="flex flex-col h-full w-full overflow-hidden">
      {showGuide && <IndiaGuide onClose={() => setShowGuide(false)} />}
      <div className="flex items-center gap-2 px-4 py-2 border-b border-border bg-panel">
        <div className="flex gap-1">
          <TabBtn active={tab === "expiry"}    onClick={() => setTab("expiry")}>Expiry Playbook</TabBtn>
          <TabBtn active={tab === "rbi"}       onClick={() => setTab("rbi")}>RBI MPC</TabBtn>
          <TabBtn active={tab === "events"}    onClick={() => setTab("events")}>Events</TabBtn>
          <TabBtn active={tab === "tools"}     onClick={() => setTab("tools")}>F&amp;O Tools</TabBtn>
          <TabBtn active={tab === "intel"}     onClick={() => setTab("intel")}>Intelligence</TabBtn>
          <span className="mx-2 text-muted">·</span>
          <TabBtn active={tab === "portfolio"} onClick={() => setTab("portfolio")}>Portfolio</TabBtn>
          <TabBtn active={tab === "stocks"}    onClick={() => setTab("stocks")}>Stocks</TabBtn>
          <TabBtn active={tab === "sectors"}   onClick={() => setTab("sectors")}>Sectors</TabBtn>
          <TabBtn active={tab === "scanners"}  onClick={() => setTab("scanners")}>Scanners</TabBtn>
          <TabBtn active={tab === "pairs"}     onClick={() => setTab("pairs")}>Pairs</TabBtn>
          <TabBtn active={tab === "backtests"} onClick={() => setTab("backtests")}>Backtests</TabBtn>
          <span className="mx-2 text-muted">·</span>
          <TabBtn active={tab === "macro"}     onClick={() => setTab("macro")}>Macro Lens</TabBtn>
          <TabBtn active={tab === "decision"}  onClick={() => setTab("decision")}>Decision Helper</TabBtn>
          <TabBtn active={tab === "saved"}     onClick={() => setTab("saved")}>Saved + Alerts</TabBtn>
        </div>
        <div className="ml-auto flex items-center gap-2">
          <button
            onClick={() => setShowGuide(true)}
            className="px-2 py-1 text-xs rounded border border-accent/40 text-accent hover:bg-accent/20"
          >
            ?
          </button>
          <span className="text-muted text-xs">Underlying</span>
          {(["NIFTY", "BANKNIFTY", "SENSEX"] as const).map(u => (
            <button
              key={u}
              onClick={() => setUnderlying(u)}
              className={`px-2 py-1 text-xs rounded ${
                underlying === u
                  ? "bg-accent/20 text-accent border border-accent/40"
                  : "text-muted hover:text-text border border-border"
              }`}
            >
              {u}
            </button>
          ))}
        </div>
      </div>
      <div className="flex-1 min-h-0 overflow-auto">
        {tab === "expiry"    && <ExpiryPlaybook underlying={underlying} />}
        {tab === "rbi"       && <RBIPlaybook instrument={underlying} />}
        {tab === "events"    && <IndiaEvents instrument={underlying} />}
        {tab === "tools"     && <FnoProTools underlying={underlying} />}
        {tab === "intel"     && <Intelligence underlying={underlying} />}
        {tab === "portfolio" && <Portfolio />}
        {tab === "stocks"    && <Stocks />}
        {tab === "sectors"   && <Sectors />}
        {tab === "scanners"  && <Scanners />}
        {tab === "pairs"     && <Pairs />}
        {tab === "backtests" && <Backtests />}
        {tab === "macro"     && <MacroLens />}
        {tab === "decision"  && <DecisionHelper />}
        {tab === "saved"     && <SavedAlerts />}
      </div>
    </div>
  );
}

function TabBtn({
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
