"use client";

import dynamic from "next/dynamic";
import { cn } from "@/lib/utils";

const SceneCanvas = dynamic(() => import("./scene-canvas"), {
  ssr: false,
  loading: () => <SiteViewSkeleton />,
});

function SiteViewSkeleton() {
  return (
    <div className="absolute inset-0 grid-blueprint opacity-40">
      <div className="absolute inset-0 bg-[radial-gradient(60%_50%_at_50%_45%,color-mix(in_oklab,var(--brass-500)_14%,transparent),transparent_70%)]" />
    </div>
  );
}

/** WebGL is loaded on the client only; the skeleton keeps the layout stable. */
export function SiteView({
  className,
  variant = "hero",
  castFloors,
}: {
  className?: string;
  variant?: "hero" | "compact";
  castFloors?: number;
}) {
  return (
    <div className={cn("relative overflow-hidden", className)}>
      <SceneCanvas variant={variant} castFloors={castFloors} />
    </div>
  );
}
