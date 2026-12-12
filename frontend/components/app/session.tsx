"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import {
  getMe,
  listProjects,
  logout as clearToken,
  type Me,
  type Project,
} from "@/lib/api";

type Status = "loading" | "signed-in" | "signed-out";

type SessionValue = {
  status: Status;
  me: Me | null;
  projects: Project[];
  project: Project | null;
  selectProject: (id: string) => void;
  signOut: () => void;
  /** Re-read the session after signing in. */
  refresh: () => void;
};

const Ctx = React.createContext<SessionValue>({
  status: "loading",
  me: null,
  projects: [],
  project: null,
  selectProject: () => {},
  signOut: () => {},
  refresh: () => {},
});

export function useSession() {
  return React.useContext(Ctx);
}

const PROJECT_KEY = "infrava.project";

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [status, setStatus] = React.useState<Status>("loading");
  const [me, setMe] = React.useState<Me | null>(null);
  const [projects, setProjects] = React.useState<Project[]>([]);
  const [projectId, setProjectId] = React.useState<string | null>(null);
  const [nonce, setNonce] = React.useState(0);

  React.useEffect(() => {
    let cancelled = false;

    // The token is asked about rather than trusted: only the server knows
    // whether it is still valid, so one /auth/me call settles both "is there
    // a session" and "is it still good". State is set after the await, never
    // synchronously inside the effect.
    getMe().then(async (who) => {
      if (cancelled) return;
      if (!who.ok) {
        setStatus("signed-out");
        setMe(null);
        return;
      }
      setMe(who.data);
      setStatus("signed-in");

      const list = await listProjects();
      if (cancelled || !list.ok) return;
      setProjects(list.data);
      const remembered =
        typeof window !== "undefined" ? window.localStorage.getItem(PROJECT_KEY) : null;
      const chosen = list.data.find((p) => p.id === remembered) ?? list.data[0] ?? null;
      setProjectId(chosen?.id ?? null);
    });

    return () => {
      cancelled = true;
    };
  }, [nonce]);

  const selectProject = React.useCallback((id: string) => {
    setProjectId(id);
    if (typeof window !== "undefined") window.localStorage.setItem(PROJECT_KEY, id);
  }, []);

  const signOut = React.useCallback(() => {
    clearToken();
    setMe(null);
    setProjects([]);
    setProjectId(null);
    setStatus("signed-out");
  }, []);

  const refresh = React.useCallback(() => {
    setStatus("loading");
    setNonce((n) => n + 1);
  }, []);

  const project = projects.find((p) => p.id === projectId) ?? null;

  const value = React.useMemo(
    () => ({ status, me, projects, project, selectProject, signOut, refresh }),
    [status, me, projects, project, selectProject, signOut, refresh],
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

/**
 * Keeps the workspace behind a sign-in.
 *
 * This is a convenience, not the protection: the guard is in the API, which
 * refuses every request without a valid token. Hiding the pages only saves a
 * signed-out visitor from looking at empty furniture.
 */
export function RequireSession({ children }: { children: React.ReactNode }) {
  const { status } = useSession();
  const router = useRouter();

  React.useEffect(() => {
    if (status === "signed-out") router.replace("/login");
  }, [status, router]);

  if (status === "signed-in") return <>{children}</>;

  return (
    <div className="flex min-h-screen items-center justify-center px-6">
      <p className="text-sm text-faint">
        {status === "loading" ? "Checking your session…" : "Taking you to sign in…"}
      </p>
    </div>
  );
}
