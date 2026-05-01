import { ReactNode } from "react";

type Props = {
  content: ReactNode;
  children: ReactNode;
  side?: "top" | "bottom";
  align?: "start" | "center" | "end";
  width?: string; // e.g. "w-64"
};

export default function Tooltip({
  content,
  children,
  side = "bottom",
  align = "center",
  width = "w-64",
}: Props) {
  const alignClass =
    align === "start" ? "left-0"
    : align === "end" ? "right-0"
    : "left-1/2 -translate-x-1/2";

  return (
    <span className="relative inline-flex group">
      {children}
      <span
        className={`
          pointer-events-none absolute z-50 ${alignClass}
          ${side === "bottom" ? "top-full mt-2" : "bottom-full mb-2"}
          ${width}
          bg-panel border border-border rounded px-2 py-1.5 text-xs text-text leading-snug
          opacity-0 group-hover:opacity-100 transition-opacity shadow-lg
        `}
      >
        {content}
      </span>
    </span>
  );
}
