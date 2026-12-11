import { cn } from "@/lib/utils";

/**
 * Signed variance meter: zero sits at the centre, bars grow left (shortfall)
 * or right (excess). `pct` is clamped for display only.
 */
export function VarianceMeter({
  pct,
  tolerance = 3,
  className,
}: {
  pct: number | null;
  tolerance?: number;
  className?: string;
}) {
  const value = pct ?? 0;
  const span = Math.max(12, tolerance * 4);
  const width = Math.min(50, (Math.abs(value) / span) * 50);
  const inTolerance = Math.abs(value) <= tolerance;
  const tolWidth = (tolerance / span) * 50;

  return (
    <div className={cn("relative h-2 w-full overflow-hidden rounded-full bg-ink-800", className)}>
      <div
        className="absolute inset-y-0 bg-paper/[0.05]"
        style={{ left: `${50 - tolWidth}%`, width: `${tolWidth * 2}%` }}
      />
      <div className="absolute inset-y-0 left-1/2 w-px bg-paper/25" />
      <div
        className={cn(
          "absolute inset-y-0 rounded-full transition-[width] duration-700 ease-[var(--ease-out-soft)]",
          inTolerance ? "bg-teal" : value > 0 ? "bg-rose" : "bg-brass",
        )}
        style={
          value >= 0
            ? { left: "50%", width: `${width}%` }
            : { right: "50%", width: `${width}%` }
        }
      />
    </div>
  );
}
