"use client";

import * as React from "react";
import { getHealth, API_URL } from "@/lib/api";
import { cn } from "@/lib/utils";

type State = { state: "checking" | "live" | "offline"; detail: string };

const Ctx = React.createContext<State>({ state: "checking", detail: "" });

export function useApiStatus() {
  return React.useContext(Ctx);
}

const INITIAL: State = API_URL
  ? { state: "checking", detail: "" }
  : { state: "offline", detail: "NEXT_PUBLIC_API_URL is not set" };

export function ApiStatusProvider({ children }: { children: React.ReactNode }) {
  const [value, setValue] = React.useState<State>(INITIAL);

  React.useEffect(() => {
    if (!API_URL) return;
    let cancelled = false;
    getHealth().then((r) => {
      if (cancelled) return;
      setValue(
        r.ok
          ? { state: "live", detail: `${r.data.app} · ${r.data.status}` }
          : { state: "offline", detail: r.error },
      );
    });
    return () => {
      cancelled = true;
    };
  }, []);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

/** Always-visible badge: whether the pages can reach the backend at all. */
export function ApiStatusBadge({ className }: { className?: string }) {
  const { state, detail } = useApiStatus();

  const look = {
    checking: { dot: "bg-faint", text: "text-faint", label: "Connecting" },
    live: { dot: "bg-teal", text: "text-teal-400", label: "Connected" },
    offline: { dot: "bg-rose", text: "text-rose-400", label: "Offline" },
  }[state];

  return (
    <span
      title={detail}
      className={cn(
        "inline-flex items-center gap-2 rounded-full border border-line-soft bg-ink-900/70 px-2.5 py-1 text-[0.6875rem] font-medium",
        look.text,
        className,
      )}
    >
      <span className={cn("size-1.5 rounded-full", look.dot, state !== "checking" && "animate-pulse-soft")} />
      {look.label}
    </span>
  );
}
