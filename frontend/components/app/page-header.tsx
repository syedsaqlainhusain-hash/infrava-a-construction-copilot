import * as React from "react";
import { cn } from "@/lib/utils";

export function PageHeader({
  title,
  lede,
  actions,
  className,
}: {
  title: string;
  lede?: string;
  actions?: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-wrap items-end justify-between gap-4 pb-6", className)}>
      <div>
        <h2 className="font-display text-2xl font-semibold text-paper">{title}</h2>
        {lede ? <p className="mt-1.5 max-w-xl text-[0.875rem] leading-relaxed text-dim">{lede}</p> : null}
      </div>
      {actions ? <div className="flex items-center gap-2">{actions}</div> : null}
    </div>
  );
}
