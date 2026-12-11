"use client";

import * as React from "react";
import { Table2, BarChart3 } from "lucide-react";
import { cn, formatNum } from "@/lib/utils";

export type ProgressRow = {
  activity: string;
  unit: string;
  planned: number;
  actual: number;
};

/**
 * Actual against plan, one row per activity: a bar for the day's actual with a
 * dashed tick marking the plan. One measure, one axis — the plan is a
 * reference marker, not a second series, so the bars stay comparable.
 */
export function ProgressBullets({ rows, className }: { rows: ProgressRow[]; className?: string }) {
  const [table, setTable] = React.useState(false);
  const max = Math.max(...rows.flatMap((r) => [r.planned, r.actual])) * 1.12;

  return (
    <div className={className}>
      <div className="mb-5 flex items-center justify-between gap-4">
        <div className="flex items-center gap-4 text-[0.75rem] text-dim">
          <span className="flex items-center gap-1.5">
            <span className="h-2.5 w-3.5 rounded-sm bg-viz-2" />
            Actual
          </span>
          <span className="flex items-center gap-1.5">
            <span className="h-3 w-0 border-l-[1.5px] border-dashed border-dim" />
            Plan
          </span>
        </div>

        <button
          onClick={() => setTable((v) => !v)}
          className="focus-ring flex items-center gap-1.5 rounded-full border border-line-soft px-2.5 py-1 text-[0.6875rem] text-faint transition-colors hover:text-paper"
        >
          {table ? <BarChart3 className="size-3" /> : <Table2 className="size-3" />}
          {table ? "Chart" : "Table"}
        </button>
      </div>

      {table ? (
        <table className="w-full text-left text-[0.8125rem]">
          <thead>
            <tr className="border-b border-line-soft text-[0.6875rem] tracking-wide text-faint uppercase">
              <th className="pb-2 font-medium">Activity</th>
              <th className="pb-2 text-right font-medium">Plan</th>
              <th className="pb-2 text-right font-medium">Actual</th>
              <th className="pb-2 text-right font-medium">Of plan</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.activity} className="border-b border-line-soft/50 last:border-0">
                <td className="py-2.5 text-paper">
                  {r.activity} <span className="text-faint">({r.unit})</span>
                </td>
                <td className="tabular py-2.5 text-right text-dim">{formatNum(r.planned)}</td>
                <td className="tabular py-2.5 text-right text-paper">{formatNum(r.actual)}</td>
                <td className="tabular py-2.5 text-right text-dim">
                  {Math.round((r.actual / r.planned) * 100)}%
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <ul className="space-y-4">
          {rows.map((r) => {
            const pct = Math.round((r.actual / r.planned) * 100);
            return (
              <li key={r.activity} className="group">
                <div className="flex items-baseline justify-between gap-3 pb-2">
                  <span className="truncate text-[0.8125rem] text-paper">{r.activity}</span>
                  <span className="tabular shrink-0 text-[0.8125rem] text-dim">
                    {formatNum(r.actual)}{" "}
                    <span className="text-faint">{r.unit}</span>
                  </span>
                </div>

                <div
                  className="relative h-3"
                  title={`${r.activity} — plan ${formatNum(r.planned)} ${r.unit}, actual ${formatNum(r.actual)} ${r.unit} (${pct}% of plan)`}
                >
                  <div className="absolute inset-x-0 top-1/2 h-3 -translate-y-1/2 rounded-[4px] bg-viz-track/60" />
                  <div
                    className={cn(
                      "absolute top-1/2 left-0 h-3 -translate-y-1/2 rounded-r-[4px] transition-[width] duration-700 ease-[var(--ease-out-soft)]",
                      pct >= 100 ? "bg-viz-2" : "bg-viz-3",
                    )}
                    style={{ width: `${(r.actual / max) * 100}%` }}
                  />
                  <span
                    aria-hidden
                    className="absolute top-1/2 h-[1.375rem] -translate-y-1/2 border-l-[1.5px] border-dashed border-dim"
                    style={{ left: `${(r.planned / max) * 100}%` }}
                  />
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
