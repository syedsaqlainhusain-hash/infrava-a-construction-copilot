/**
 * Thin client for the Infrava FastAPI backend.
 *
 * Every call degrades to demo mode rather than throwing, so the web app is
 * usable (and reviewable) before the backend is running. `source` on each
 * result says whether the numbers came from the API or from demo fixtures —
 * the UI must always show which.
 */

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "";

export type Source = "api" | "demo";

export type Result<T> =
  | { ok: true; data: T; source: Source }
  | { ok: false; error: string; source: Source };

const TIMEOUT_MS = 20_000;

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  if (!API_URL) throw new Error("NEXT_PUBLIC_API_URL is not set");

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  try {
    const res = await fetch(`${API_URL}${path}`, {
      ...init,
      signal: controller.signal,
      headers: { "Content-Type": "application/json", ...init?.headers },
    });
    if (!res.ok) {
      let detail = `${res.status} ${res.statusText}`;
      try {
        const body = (await res.json()) as { detail?: unknown };
        if (typeof body.detail === "string") detail = body.detail;
      } catch {
        /* response had no JSON body */
      }
      throw new Error(detail);
    }
    return (await res.json()) as T;
  } finally {
    clearTimeout(timer);
  }
}

// ---------- health ----------

export type Health = { status: string; app: string; tagline: string };

export async function getHealth(): Promise<Result<Health>> {
  try {
    return { ok: true, data: await call<Health>("/health"), source: "api" };
  } catch (e) {
    return { ok: false, error: message(e), source: "demo" };
  }
}

// ---------- chat ----------

export type ChatIn = {
  message: string;
  sender_role?: string;
  project_id?: string;
};

export type ChatOut = { thread_id: string; intent: string; reply: string };

export async function postChat(body: ChatIn): Promise<Result<ChatOut>> {
  try {
    const data = await call<ChatOut>("/chat", { method: "POST", body: JSON.stringify(body) });
    return { ok: true, data, source: "api" };
  } catch (e) {
    return { ok: false, error: message(e), source: "demo" };
  }
}

// ---------- material reconciliation ----------

export type WorkDone = { activity: string; quantity: number };

export type MaterialStock = {
  material: string;
  opening?: number | null;
  received?: number;
  closing?: number | null;
  issued?: number | null;
};

export type ReconciliationRow = {
  material: string;
  theoretical: number;
  actual: number;
  variance: number;
  variance_pct: number | null;
  status: "ok" | "excess" | "shortfall" | "no_norm";
};

export type ReconcileIn = {
  work: WorkDone[];
  stock: MaterialStock[];
  tolerance_pct?: number;
};

export async function postReconcile(body: ReconcileIn): Promise<Result<ReconciliationRow[]>> {
  try {
    const data = await call<ReconciliationRow[]>("/materials/reconcile", {
      method: "POST",
      body: JSON.stringify(body),
    });
    return { ok: true, data, source: "api" };
  } catch (e) {
    return { ok: false, error: message(e), source: "demo" };
  }
}

function message(e: unknown): string {
  if (e instanceof DOMException && e.name === "AbortError") return "The API did not respond in time";
  if (e instanceof TypeError) return "Could not reach the API";
  return e instanceof Error ? e.message : "Unknown error";
}
