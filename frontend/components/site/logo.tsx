import { cn } from "@/lib/utils";

/**
 * Infrava mark: three rising members on a baseline — a frame going up,
 * read left to right as progress.
 */
export function Logo({ className }: { className?: string }) {
  return (
    <span className={cn("inline-flex items-center gap-2.5", className)}>
      <span className="relative grid size-8 place-items-center rounded-[0.6rem] bg-gradient-to-br from-brass-400 via-brass to-brass-700 shadow-[0_6px_18px_-8px_var(--brass-600)]">
        <svg viewBox="0 0 24 24" className="size-[1.1rem]" aria-hidden>
          <g fill="none" stroke="#1a1206" strokeWidth="2.1" strokeLinecap="round">
            <path d="M4 20V13" />
            <path d="M12 20V8" />
            <path d="M20 20V4" />
            <path d="M3 20h18" strokeWidth="1.6" opacity="0.65" />
          </g>
        </svg>
      </span>
      <span className="font-display text-[1.0625rem] font-semibold tracking-[-0.02em] text-paper">
        Infrava
      </span>
    </span>
  );
}
