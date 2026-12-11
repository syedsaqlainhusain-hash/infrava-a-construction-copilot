"use client";

import * as React from "react";
import { getHealth, API_URL } from "@/lib/api";
import { cn } from "@/lib/utils";

type State = { state: "checking" | "live" | "demo"; detail: string };

const Ctx = React.createContext<State>({ state: "checking", detail: "" });

export function useApiStatus() {
  return React.useContext(Ctx);
}

const INITIAL: State = API_URL
  ? { state: "checking", detail: "" }
  : { state: "demo", detail: "NEXT_PUBLIC_API_URL is not set" };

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
          : { state: "demo", detail: r.error },
      );
    });
    return () => {
      cancelled = true;
    };
  }, []);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

/** Always-visible badge: the user must know whether figures are live or demo. */
export function ApiStatusBadge({ className }: { className?: string }) {
  const { state, detail } = useApiStatus();

  const look = {
    checking: { dot: "bg-faint", text: "text-faint", label: "Checking API" },
    live: { dot: "bg-teal", text: "text-teal-400", label: "API connected" },
    demo: { dot: "bg-brass", text: "text-brass-300", label: "Demo data" },
  }[state];

  return (
    <span
      title={state === "demo" ? `${detail} — showing demo fixtures` : detail}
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

/** Inline explainer for pages whose figures would come from the backend. */
export function DemoNotice({ className }: { className?: string }) {
  const { state, detail } = useApiStatus();
  if (state !== "demo") return null;

  return (
    <div
      className={cn(
        "flex items-start gap-3 rounded-xl border border-brass/20 bg-brass/[0.07] px-4 py-3 text-[0.8125rem] leading-relaxed text-dim",
        className,
      )}
    >
      <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-brass" />
      <p>
        <span className="text-paper">Demo data.</span> {detail}. Start the backend with{" "}
        <code className="tabular rounded bg-ink-900 px-1.5 py-0.5 text-[0.75rem] text-brass-300">
          uvicorn app.main:app --reload
        </code>{" "}
        and set <code className="tabular text-brass-300">NEXT_PUBLIC_API_URL</code> to see figures
        computed by the backend.
      </p>
    </div>
  );
}
