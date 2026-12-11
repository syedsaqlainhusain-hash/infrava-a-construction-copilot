"use client";

import dynamic from "next/dynamic";
import { cn } from "@/lib/utils";

const ColumnScene = dynamic(() => import("./column-scene"), { ssr: false, loading: () => null });

export function ColumnView({ className }: { className?: string }) {
  return (
    <div className={cn("relative", className)}>
      <div
        aria-hidden
        className="absolute inset-0 bg-[radial-gradient(55%_55%_at_50%_45%,color-mix(in_oklab,var(--brass-500)_16%,transparent),transparent_72%)]"
      />
      <ColumnScene />
    </div>
  );
}
