"use client";

import * as React from "react";
import { listApprovals } from "@/lib/api";
import { useSession } from "./session";

/**
 * How many approvals are waiting, for the sidebar badge and the topbar button.
 *
 * Two places show this number and a third (the queue itself) changes it, so it
 * lives in one provider rather than being fetched per component. The count is
 * always the backend's; when the call fails it shows nothing at all rather
 * than a stale or invented figure.
 */

const CountCtx = React.createContext(0);
const RefreshCtx = React.createContext<() => void>(() => {});

export function usePendingCount() {
  return React.useContext(CountCtx);
}

/** Call after deciding an approval, so the badge and button catch up. */
export function useRefreshPending() {
  return React.useContext(RefreshCtx);
}

export function PendingCountProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const { status } = useSession();
  const [count, setCount] = React.useState(0);
  const [nonce, setNonce] = React.useState(0);

  React.useEffect(() => {
    if (status !== "signed-in") return;
    let cancelled = false;
    listApprovals("pending").then((res) => {
      if (cancelled) return;
      setCount(res.ok ? res.data.length : 0);
    });
    return () => {
      cancelled = true;
    };
  }, [status, nonce]);

  const refresh = React.useCallback(() => setNonce((n) => n + 1), []);

  return (
    <RefreshCtx.Provider value={refresh}>
      <CountCtx.Provider value={count}>{children}</CountCtx.Provider>
    </RefreshCtx.Provider>
  );
}
