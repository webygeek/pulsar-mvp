import { useEffect, useState } from "react";
import { api } from "../api";

const CAT_FILL: Record<string, string> = {
  macro: "#5b8cff",
  options: "#e8a63a",
  technical: "#1fbf75",
  risk: "#e34e4e",
  regime: "#b794f4",
  score: "#4fd1c5",
};

export default function DependencyTree() {
  const [graph, setGraph] = useState<any>(null);
  const [hover, setHover] = useState<string | null>(null);

  useEffect(() => {
    api.learn.depGraph().then(setGraph);
  }, []);

  if (!graph) return <div className="p-6 text-muted">Loading dependency graph…</div>;

  const nodeMap = Object.fromEntries(graph.nodes.map((n: any) => [n.id, n]));
  const W = 1700, H = 720;

  return (
    <div className="p-4 space-y-3">
      <header className="bg-panel border border-border rounded p-4">
        <h2 className="text-sm font-semibold text-accent">Indicator dependency tree</h2>
        <div className="text-xs text-muted mt-1">
          How macro indicators feed into each other and ultimately drive Nifty / sector / option prices.
          Hover a node to highlight its connections.
        </div>
      </header>
      <section className="bg-panel border border-border rounded p-2 overflow-auto">
        <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", minHeight: 700 }}>
          <defs>
            <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5"
                    markerWidth="6" markerHeight="6" orient="auto">
              <path d="M 0 0 L 10 5 L 0 10 z" fill="#7a828e" />
            </marker>
            <marker id="arrow-hi" viewBox="0 0 10 10" refX="9" refY="5"
                    markerWidth="6" markerHeight="6" orient="auto">
              <path d="M 0 0 L 10 5 L 0 10 z" fill="#5b8cff" />
            </marker>
          </defs>

          {/* Edges */}
          {graph.edges.map((e: any, i: number) => {
            const a = nodeMap[e.from], b = nodeMap[e.to];
            if (!a || !b) return null;
            const highlighted = hover && (hover === e.from || hover === e.to);
            return (
              <g key={i}>
                <line x1={a.x + 50} y1={a.y + 18} x2={b.x} y2={b.y + 18}
                      stroke={highlighted ? "#5b8cff" : "#3a4250"}
                      strokeWidth={highlighted ? 2 : 1}
                      markerEnd={highlighted ? "url(#arrow-hi)" : "url(#arrow)"} />
                {e.label && (
                  <text x={(a.x + 50 + b.x) / 2} y={(a.y + 18 + b.y + 18) / 2 - 4}
                        textAnchor="middle" fontSize="9"
                        fill={highlighted ? "#b9c0c9" : "#5d6571"}>
                    {e.label}
                  </text>
                )}
              </g>
            );
          })}

          {/* Nodes */}
          {graph.nodes.map((n: any) => (
            <g key={n.id}
               onMouseEnter={() => setHover(n.id)}
               onMouseLeave={() => setHover(null)}
               style={{ cursor: "pointer" }}>
              <rect x={n.x} y={n.y} width="120" height="36" rx="6"
                    fill={CAT_FILL[n.category] ?? "#3a4250"}
                    fillOpacity={hover === n.id ? 0.95 : 0.7}
                    stroke={hover === n.id ? "#fff" : "transparent"} strokeWidth="1.5" />
              <text x={n.x + 60} y={n.y + 22} textAnchor="middle"
                    fontSize="12" fontWeight="600" fill="#0b0d10">
                {n.label}
              </text>
            </g>
          ))}
        </svg>
        <div className="flex gap-3 px-4 py-2 text-xs text-muted">
          {Object.entries(CAT_FILL).map(([cat, color]) => (
            <div key={cat} className="flex items-center gap-1">
              <span className="w-3 h-3 rounded inline-block" style={{ background: color }} />
              {cat}
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
