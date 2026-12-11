import * as React from "react";
import { cn, formatNum } from "@/lib/utils";

/** 12-point sparkline: history recessive, the latest point on the accent. */
function Sparkline({ points, accent = "var(--viz-2)" }: { points: number[]; accent?: string }) {
  if (points.length < 2) return null;

  const w = 104;
  const h = 28;
  const min = Math.min(...points);
  const max = Math.max(...points);
  const span = max - min || 1;
  const x = (i: number) => (i / (points.length - 1)) * (w - 4) + 2;
  const y = (v: number) => h - 4 - ((v - min) / span) * (h - 8);
  const path = points.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(" ");
  const last = points.length - 1;

  return (
    <svg viewBox={`0 0 ${w} ${h}`} width={w} height={h} aria-hidden className="shrink-0">
      <path d={path} fill="none" stroke="var(--viz-track)" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
      <circle cx={x(last)} cy={y(points[last])} r={4} fill={accent} stroke="var(--surface-2)" strokeWidth={2} />
    </svg>
  );
}

export function StatTile({
  label,
  value,
  unit,
  delta,
  deltaNote,
  /** true when a rise is good — sets the delta colour by direction × meaning */
  upIsGood = true,
  trend,
  accent = "var(--viz-2)",
  className,
}: {
  label: string;
  value: string | number;
  unit?: string;
  delta?: number;
  deltaNote?: string;
  upIsGood?: boolean;
  trend?: number[];
  accent?: string;
  className?: string;
}) {
  const good = delta === undefined ? null : delta === 0 ? null : delta > 0 === upIsGood;

  return (
    <div className={cn("surface-card rounded-2xl p-4", className)}>
      <div className="text-[0.75rem] text-faint">{label}</div>

      <div className="mt-2.5 flex items-end justify-between gap-3">
        <div className="flex items-baseline gap-1.5">
          <span className="tabular font-display text-[1.75rem] leading-none font-semibold text-paper">
            {typeof value === "number" ? formatNum(value) : value}
          </span>
          {unit ? <span className="text-[0.8125rem] text-faint">{unit}</span> : null}
        </div>
        {trend ? <Sparkline points={trend} accent={accent} /> : null}
      </div>

      {delta || deltaNote ? (
        <div className="mt-3 flex items-center gap-2 text-[0.75rem]">
          {delta ? (
            <span
              className={cn(
                "tabular font-medium",
                good === null ? "text-dim" : good ? "text-teal-400" : "text-rose-400",
              )}
            >
              {delta > 0 ? "+" : ""}
              {formatNum(delta)}
              {deltaNote ? "" : "%"}
            </span>
          ) : null}
          {deltaNote ? <span className="text-faint">{deltaNote}</span> : null}
        </div>
      ) : null}
    </div>
  );
}
