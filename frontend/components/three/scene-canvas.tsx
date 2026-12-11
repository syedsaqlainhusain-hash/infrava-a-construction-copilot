"use client";

import * as React from "react";
import { Canvas } from "@react-three/fiber";
import { ACESFilmicToneMapping } from "three";
import { SiteScene, type SiteSceneProps } from "./site-scene";
import { usePrefersReducedMotion } from "./use-reduced-motion";
import { CAMERA } from "./camera-presets";
import { cn } from "@/lib/utils";

/**
 * The 3D site. Pauses when scrolled out of view or when the tab is hidden,
 * and renders a single still frame for anyone who asked for reduced motion.
 */
export function SceneCanvas({
  className,
  variant = "hero",
  castFloors,
}: {
  className?: string;
  variant?: SiteSceneProps["variant"];
  castFloors?: number;
}) {
  const reduced = usePrefersReducedMotion();
  const host = React.useRef<HTMLDivElement>(null);
  const [visible, setVisible] = React.useState(true);
  const [ready, setReady] = React.useState(false);

  React.useEffect(() => {
    const el = host.current;
    if (!el) return;
    const io = new IntersectionObserver(([entry]) => setVisible(entry.isIntersecting), {
      rootMargin: "120px",
    });
    io.observe(el);
    const onVis = () => setVisible(!document.hidden && !!el.getBoundingClientRect().height);
    document.addEventListener("visibilitychange", onVis);
    return () => {
      io.disconnect();
      document.removeEventListener("visibilitychange", onVis);
    };
  }, []);

  const animate = visible && !reduced;

  return (
    <div ref={host} className={cn("relative h-full w-full", className)}>
      <Canvas
        shadows
        dpr={[1, 1.75]}
        frameloop={animate ? "always" : "demand"}
        gl={{ antialias: true, powerPreference: "high-performance", alpha: false }}
        camera={{ ...CAMERA[variant ?? "hero"], near: 0.1, far: 120 }}
        onCreated={({ gl }) => {
          gl.toneMapping = ACESFilmicToneMapping;
          gl.toneMappingExposure = 1.32;
          setReady(true);
        }}
      >
        <React.Suspense fallback={null}>
          <SiteScene animate={animate} variant={variant} castFloors={castFloors} />
        </React.Suspense>
      </Canvas>

      {/* fades the canvas into the page instead of ending on a hard edge */}
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(135%_95%_at_52%_20%,transparent_62%,color-mix(in_oklab,var(--ink-950)_85%,transparent)_100%)]"
      />
      <div
        aria-hidden
        className={cn(
          "pointer-events-none absolute inset-0 bg-ink-950 transition-opacity duration-1000",
          ready ? "opacity-0" : "opacity-100",
        )}
      />
    </div>
  );
}

export default SceneCanvas;
