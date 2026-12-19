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
  | { ok: false; error: string; source: Source; unauthorized?: boolean; refused?: boolean };

const TIMEOUT_MS = 20_000;

// ---------- the session token ----------
//
// Kept in localStorage. The honest trade-off: a token in localStorage is
// readable by any script that gets onto the page, where an httpOnly cookie
// would not be. A cookie needs the API and the web app to share a site (or
// CORS credentials plus CSRF protection), which is a deployment decision not
// yet made. Revisit before the pilot; the surface is this one module.

const TOKEN_KEY = "infrava.token";

let memoryToken: string | null = null;

export function getToken(): string | null {
  if (memoryToken) return memoryToken;
  if (typeof window === "undefined") return null; // server render: no session
  memoryToken = window.localStorage.getItem(TOKEN_KEY);
  return memoryToken;
}

export function setToken(token: string | null) {
  memoryToken = token;
  if (typeof window === "undefined") return;
  if (token) window.localStorage.setItem(TOKEN_KEY, token);
  else window.localStorage.removeItem(TOKEN_KEY);
}

/**
 * The token to send. Signed in with Clerk: a fresh session token from Clerk
 * (they live about a minute, so one is asked for on every call; Clerk caches
 * and refreshes them). Otherwise the stored Infrava token from password login.
 */
type ClerkGlobal = { session?: { getToken: () => Promise<string | null> } | null };

async function bearerToken(): Promise<string | null> {
  if (typeof window !== "undefined") {
    const clerk = (window as unknown as { Clerk?: ClerkGlobal }).Clerk;
    if (clerk?.session) return await clerk.session.getToken();
  }
  return getToken();
}

/** Thrown for 401, so callers can send the user back to sign in. */
export class Unauthorized extends Error {}

/** Thrown for 403 on /auth/me: signed in, but not let in (e.g. not invited). */
export class Refused extends Error {}

type CallOptions = RequestInit & { auth?: boolean; raw?: boolean };

/** Make a request and hand the successful response to `read`, within one timeout. */
async function request<T>(
  path: string,
  init: CallOptions,
  read: (res: Response) => Promise<T>,
): Promise<T> {
  if (!API_URL) throw new Error("NEXT_PUBLIC_API_URL is not set");

  const { auth = true, raw = false, ...rest } = init;
  const headers = new Headers(rest.headers);
  if (!raw) headers.set("Content-Type", "application/json");
  if (auth) {
    const token = await bearerToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
  try {
    const res = await fetch(`${API_URL}${path}`, { ...rest, signal: controller.signal, headers });
    if (!res.ok) {
      let detail = `${res.status} ${res.statusText}`;
      try {
        const body = (await res.json()) as { detail?: unknown };
        if (typeof body.detail === "string") detail = body.detail;
      } catch {
        /* response had no JSON body */
      }
      if (res.status === 401) throw new Unauthorized(detail);
      if (res.status === 403 && path === "/auth/me") throw new Refused(detail);
      throw new Error(detail);
    }
    return await read(res);
  } finally {
    clearTimeout(timer);
  }
}

function call<T>(path: string, init: CallOptions = {}): Promise<T> {
  return request(path, init, async (res) => (await res.json()) as T);
}

function fail<T>(e: unknown): Result<T> {
  return {
    ok: false,
    error: message(e),
    source: "demo",
    unauthorized: e instanceof Unauthorized,
    refused: e instanceof Refused,
  };
}

// ---------- health ----------

export type Health = { status: string; app: string; tagline: string };

export async function getHealth(): Promise<Result<Health>> {
  try {
    return { ok: true, data: await call<Health>("/health", { auth: false }), source: "api" };
  } catch (e) {
    return fail(e);
  }
}

// ---------- chat ----------

export type ChatIn = {
  message: string;
  sender_role?: string;
  project_id?: string;
};

export type Citation = {
  document: string;
  revision: string | null;
  page: number | null;
  clause: string | null;
  text: string;
};

export type ChatOut = {
  thread_id: string;
  intent: string;
  reply: string;
  citations: Citation[];
};

export async function postChat(body: ChatIn): Promise<Result<ChatOut>> {
  try {
    const data = await call<ChatOut>("/chat", { method: "POST", body: JSON.stringify(body) });
    return { ok: true, data, source: "api" };
  } catch (e) {
    return fail(e);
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
    return fail(e);
  }
}

function message(e: unknown): string {
  if (e instanceof DOMException && e.name === "AbortError") return "The API did not respond in time";
  if (e instanceof TypeError) return "Could not reach the API";
  return e instanceof Error ? e.message : "Unknown error";
}

// ---------- sign in ----------

export type LoginOut = { access_token: string; token_type: string; name: string; email: string };
export type Me = {
  user_id: string;
  company_id: string;
  name: string;
  email: string;
  is_admin?: boolean;
  /** A visitor's own sample company: nothing in it is sent anywhere. */
  is_demo?: boolean;
};

export async function login(email: string, password: string): Promise<Result<LoginOut>> {
  try {
    const data = await call<LoginOut>("/auth/login", {
      method: "POST",
      auth: false,
      body: JSON.stringify({ email, password }),
    });
    setToken(data.access_token);
    return { ok: true, data, source: "api" };
  } catch (e) {
    return fail(e);
  }
}

export async function getMe(): Promise<Result<Me>> {
  try {
    return { ok: true, data: await call<Me>("/auth/me"), source: "api" };
  } catch (e) {
    return fail(e);
  }
}

export function logout() {
  setToken(null);
}

// ---------- projects ----------

export type Project = { id: string; name: string; location: string | null; client: string | null };

export async function listProjects(): Promise<Result<Project[]>> {
  try {
    return { ok: true, data: await call<Project[]>("/projects"), source: "api" };
  } catch (e) {
    return fail(e);
  }
}

// ---------- documents ----------

export type DocumentRow = {
  id: string;
  title: string;
  doc_type: string;
  discipline: string | null;
  chunks: number;
};

export async function listDocuments(projectId: string): Promise<Result<DocumentRow[]>> {
  try {
    const data = await call<DocumentRow[]>(`/projects/${projectId}/documents`);
    return { ok: true, data, source: "api" };
  } catch (e) {
    return fail(e);
  }
}

export type UploadOut = {
  document_id: string;
  pages: number;
  chunks: number;
  duplicate: boolean;
  message: string;
};

export async function uploadDocument(
  projectId: string,
  file: File,
  fields: { doc_type: string; title?: string; discipline?: string; revision?: string },
): Promise<Result<UploadOut>> {
  try {
    const form = new FormData();
    form.append("file", file);
    form.append("doc_type", fields.doc_type);
    if (fields.title) form.append("title", fields.title);
    if (fields.discipline) form.append("discipline", fields.discipline);
    if (fields.revision) form.append("revision", fields.revision);
    // `raw`: the browser sets the multipart Content-Type, including the
    // boundary. Setting it by hand produces a body the server cannot parse.
    const data = await call<UploadOut>(`/projects/${projectId}/documents`, {
      method: "POST",
      raw: true,
      body: form,
    });
    return { ok: true, data, source: "api" };
  } catch (e) {
    return fail(e);
  }
}

export type AskOut = { found: boolean; answer: string; citations: Citation[] };

export async function ask(projectId: string, question: string): Promise<Result<AskOut>> {
  try {
    const data = await call<AskOut>(`/projects/${projectId}/ask`, {
      method: "POST",
      body: JSON.stringify({ question }),
    });
    return { ok: true, data, source: "api" };
  } catch (e) {
    return fail(e);
  }
}

// ---------- approvals ----------

export type ApprovalRow = {
  id: string;
  item_type: string;
  project_id: string | null;
  title: string;
  detail: string;
  status: "pending" | "approved" | "rejected";
  created_at: string | null;
  decided_by: string | null;
  comment: string | null;
};

export async function listApprovals(status = "pending"): Promise<Result<ApprovalRow[]>> {
  try {
    const data = await call<ApprovalRow[]>(`/approvals?status_filter=${status}`);
    return { ok: true, data, source: "api" };
  } catch (e) {
    return fail(e);
  }
}

export async function decideApproval(
  id: string,
  approved: boolean,
  comment?: string,
): Promise<Result<ApprovalRow>> {
  try {
    const data = await call<ApprovalRow>(`/approvals/${id}/decide`, {
      method: "POST",
      body: JSON.stringify({ approved, comment: comment || null }),
    });
    return { ok: true, data, source: "api" };
  } catch (e) {
    return fail(e);
  }
}

// ---------- daily progress reports ----------
//
// These mirror app/tools/reports.py. Every number in them was computed in the
// backend; nothing here adds anything up.

export type TradeTotal = {
  trade: string;
  contractor: string;
  count: number;
  source_ids: string[];
};

export type WorkItem = {
  activity: string;
  location: string;
  /** null is a real answer: "some plastering done" has no quantity. */
  quantity: number | null;
  unit: string;
  source_ids: string[];
};

export type ReportMaterial = {
  material: string;
  movement: "received" | "issued";
  quantity: number;
  unit: string;
  challan_no: string;
  source_ids: string[];
};

export type ReportEquipment = {
  name: string;
  count: number;
  hours: number;
  source_ids: string[];
};

export type ReportIssue = {
  description: string;
  impact: "none" | "delay" | "cost" | "safety" | "quality";
  possible_rfi: boolean;
  source_ids: string[];
};

export type PlanRow = {
  activity: string;
  achieved: number;
  planned: number;
  unit: string;
  variance: number;
  variance_pct: number;
  behind: boolean;
};

export type MergedReport = {
  weather: string;
  manpower: TradeTotal[];
  labour_total: number;
  work_done: WorkItem[];
  materials: ReportMaterial[];
  equipment: ReportEquipment[];
  issues: ReportIssue[];
  against_plan: PlanRow[];
  missing_info: string[];
  update_count: number;
};

export type ReportStatus = "none" | "draft" | "awaiting_approval" | "approved" | "sent";

export type DailyReport = {
  project_id: string;
  report_date: string;
  status: ReportStatus;
  data: MergedReport;
  text: string;
};

/** Today's report, or a named day's. The backend decides "today" in site time. */
export async function getReport(projectId: string, day?: string): Promise<Result<DailyReport>> {
  try {
    const path = day
      ? `/projects/${projectId}/reports/${day}`
      : `/projects/${projectId}/reports`;
    return { ok: true, data: await call<DailyReport>(path), source: "api" };
  } catch (e) {
    return fail(e);
  }
}

/**
 * Download a day's report as a PDF. Fetched rather than linked to, because the
 * request needs the session token and a plain link cannot carry one.
 */
export async function downloadReportPdf(projectId: string, day: string): Promise<Result<null>> {
  try {
    const { blob, name } = await request(
      `/projects/${projectId}/reports/${day}/pdf`,
      {},
      async (res) => ({
        blob: await res.blob(),
        name:
          /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "")?.[1] ??
          `DPR-${day}.pdf`,
      }),
    );
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = name;
    link.click();
    URL.revokeObjectURL(url);
    return { ok: true, data: null, source: "api" };
  } catch (e) {
    return fail(e);
  }
}

// ---------- overview ----------

export type Overview = {
  project_id: string;
  project_name: string;
  today: {
    report_date: string;
    report_status: ReportStatus;
    updates: number;
    labour_total: number;
    work_items: number;
    behind_plan: string[];
    against_plan: PlanRow[];
    weather: string;
    issues: number;
  };
  pending_approvals: number;
  documents: number;
  current_drawings: number;
  boq_items: number;
  /** Report date (YYYY-MM-DD) to status; a day with no report is absent. */
  reports_last_7_days: Record<string, ReportStatus>;
  last_reconciliation: {
    id: string;
    period_from: string;
    period_to: string;
    flagged: number;
    created_at: string;
  } | null;
  material_flags: {
    material: string;
    status: "excess" | "shortfall";
    variance_pct: number | null;
    unit: string;
  }[];
  recent_updates: {
    id: string;
    channel: string;
    kind: string;
    text: string;
    received_at: string;
    sender: string | null;
  }[];
};

export async function getOverview(projectId: string): Promise<Result<Overview>> {
  try {
    const data = await call<Overview>(`/projects/${projectId}/overview`);
    return { ok: true, data, source: "api" };
  } catch (e) {
    return fail(e);
  }
}

export type SubmitReportOut = {
  report_date: string;
  status: ReportStatus;
  approval_thread: string;
  message: string;
};

export async function submitReport(
  projectId: string,
  day: string,
): Promise<Result<SubmitReportOut>> {
  try {
    const data = await call<SubmitReportOut>(`/projects/${projectId}/reports/${day}/submit`, {
      method: "POST",
    });
    return { ok: true, data, source: "api" };
  } catch (e) {
    return fail(e);
  }
}
