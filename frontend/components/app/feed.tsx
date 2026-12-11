import { DEMO_FEED } from "@/lib/demo";
import { cn } from "@/lib/utils";

const dot = {
  brass: "bg-brass",
  rose: "bg-rose",
  teal: "bg-teal",
  indigo: "bg-indigo",
};

export function ActivityFeed({ limit = 6 }: { limit?: number }) {
  return (
    <ol className="space-y-0">
      {DEMO_FEED.slice(0, limit).map((e, i, arr) => (
        <li key={`${e.at}-${e.agent}`} className="relative flex gap-3.5 pb-5 last:pb-0">
          {i < arr.length - 1 ? (
            <span
              aria-hidden
              className="absolute top-4 left-[0.1875rem] h-[calc(100%-0.75rem)] w-px bg-line-soft"
            />
          ) : null}
          <span
            aria-hidden
            className={cn("relative z-10 mt-1.5 size-[0.4375rem] shrink-0 rounded-full", dot[e.tone])}
          />
          <div className="min-w-0 flex-1">
            <div className="flex items-baseline gap-2">
              <span className="text-[0.8125rem] font-medium text-paper">{e.agent}</span>
              <span className="tabular text-[0.6875rem] text-faint">{e.at}</span>
            </div>
            <p className="mt-0.5 text-[0.8125rem] leading-relaxed text-dim">{e.text}</p>
          </div>
        </li>
      ))}
    </ol>
  );
}
