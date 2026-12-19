/**
 * Thin client for the Infrava FastAPI backend.
 *
 * A call that fails returns the reason, and the page shows it. Nothing here or
 * in the pages stands in for a missing answer: an invented figure that looks
 * like a real one is worse than an error.
 */

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "";

export type Source = "api" | "demo";

export type Result<T> =
  | { ok: true; data: T; source: Source }
  | { ok: false; error: string; source: Source; unauthorized?: boolean; refused?: boolean };

const TIMEOUT_MS = 20_000;
// An answer can wait its turn at the model provider, and a drawing set can take
// minutes to upload from a site's connection.
const SLOW_TIMEOUT_MS = 60_000;
const UPLOAD_TIMEOUT_MS = 5 * 60_000;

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

type CallOptions = RequestInit & { auth?: boolean; raw?: boolean; timeout?: number };

/** Make a request and hand the successful response to `read`, within one timeout. */
async function request<T>(
  path: string,
  init: CallOptions,
  read: (res: Response) => Promise<T>,
): Promise<T> {
  if (!API_URL) throw new Error("NEXT_PUBLIC_API_URL is not set");

  const { auth = true, raw = false, timeout, ...rest } = init;
  const headers = new Headers(rest.headers);
  if (!raw) headers.set("Content-Type", "application/json");
  if (auth) {
    const token = await bearerToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);
  }

  const controller = new AbortController();
  const limit = timeout ?? (raw ? UPLOAD_TIMEOUT_MS : TIMEOUT_MS);
  const timer = setTimeout(() => controller.abort(), limit);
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
  doc_type?: string | null;
  text: string;
};

/** "item 3.2" of a BOQ, "cl. 5.2" of anything else. */
export function citedPlace(c: Citation): string | null {
  if (!c.clause) return null;
  return c.doc_type === "boq" ? `item ${c.clause}` : `cl. ${c.clause}`;
}

export type ChatOut = {
  thread_id: string;
  intent: string;
  reply: string;
  citations: Citation[];
};

export async function postChat(body: ChatIn): Promise<Result<ChatOut>> {
  try {
    const data = await call<ChatOut>("/chat", {
      method: "POST",
      timeout: SLOW_TIMEOUT_MS,
      body: JSON.stringify(body),
    });
    return { ok: true, data, source: "api" };
  } catch (e) {
    return fail(e);
  }
}

// ---------- material reconciliation ----------

export type MaterialLine = {
  material: string;
  unit: string;
  theoretical: number | null;
  actual: number | null;
  variance: number | null;
  variance_pct: number | null;
  status: "ok" | "excess" | "shortfall" | "no_norm" | "no_actual";
};

export type ReconciliationRun = {
  id: string;
  created_at: string | null;
  result: {
    period_from: string;
    period_to: string;
    tolerance_pct: number;
    lines: MaterialLine[];
    unmatched_work: { activity: string; quantity: number; unit: string; reason: string }[];
    notes: string[];
    flagged: number;
  };
};

export const listReconciliations = (projectId: string) =>
  read<{ id: string }[]>(`/projects/${projectId}/materials/reconciliations`);
export const getReconciliation = (projectId: string, runId: string) =>
  read<ReconciliationRun>(`/projects/${projectId}/materials/reconciliations/${runId}`);
export const runReconciliation = (projectId: string, from: string, to: string) =>
  send<ReconciliationRun>(`/projects/${projectId}/materials/reconcile`, "POST", {
    date_from: from,
    date_to: to,
  });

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
  company?: string;
  /** Runs Infrava itself: decides on pilot requests. The API checks it again. */
  is_platform_owner?: boolean;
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
      timeout: SLOW_TIMEOUT_MS,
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

/** One message, voice note or photo behind a day's report. */
export type SiteUpdate = {
  id: string;
  received_at: string;
  channel: string;
  kind: "text" | "voice" | "photo" | "file";
  sender: string | null;
  text: string;
  excluded: boolean;
  corrections: number;
  file_url: string | null;
};

export async function listSiteUpdates(
  projectId: string,
  day: string,
): Promise<Result<SiteUpdate[]>> {
  try {
    const data = await call<SiteUpdate[]>(`/projects/${projectId}/reports/${day}/updates`);
    return { ok: true, data, source: "api" };
  } catch (e) {
    return fail(e);
  }
}

/** The file sent with an update, as a blob: an <img src> cannot carry the session token. */
export async function getUpdateFile(projectId: string, updateId: string): Promise<Result<Blob>> {
  try {
    const data = await request(`/projects/${projectId}/updates/${updateId}/file`, {}, (res) =>
      res.blob(),
    );
    return { ok: true, data, source: "api" };
  } catch (e) {
    return fail(e);
  }
}

/** Save a file from the API. Fetched, not linked to: a link cannot carry the token. */
async function download(path: string, fallback: string): Promise<Result<null>> {
  try {
    const { blob, name } = await request(path, {}, async (res) => ({
      blob: await res.blob(),
      name:
        /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "")?.[1] ?? fallback,
    }));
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

/** Download a day's report as a PDF. */
export function downloadReportPdf(projectId: string, day: string): Promise<Result<null>> {
  return download(`/projects/${projectId}/reports/${day}/pdf`, `DPR-${day}.pdf`);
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

// ---------- pilot requests ----------

export type PilotRequest = {
  id: string;
  company_name: string;
  contact_name: string;
  contact_role: string;
  email: string;
  phone: string;
  project_name: string;
  location: string;
  status: "new" | "approved" | "declined";
  created_at: string;
  decided_at: string | null;
};

async function send<T>(
  path: string,
  method: string,
  body?: unknown,
  auth = true,
): Promise<Result<T>> {
  try {
    const data = await call<T>(path, {
      method,
      auth,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    return { ok: true, data, source: "api" };
  } catch (e) {
    return fail(e);
  }
}

async function read<T>(path: string): Promise<Result<T>> {
  try {
    return { ok: true, data: await call<T>(path), source: "api" };
  } catch (e) {
    return fail(e);
  }
}

/** The public form. No sign-in. */
export const requestPilot = (body: Record<string, string>) =>
  send<{ message: string }>("/pilots", "POST", body, false);

export const listPilots = () => read<PilotRequest[]>("/pilots");
export const downloadPilots = () => download("/pilots/export.xlsx", "pilot-requests.xlsx");
export const declinePilot = (id: string) => send<PilotRequest>(`/pilots/${id}/decline`, "POST");
export const approvePilot = (
  id: string,
  body: { company_name: string; project_name: string; location: string },
) => send<PilotRequest>(`/pilots/${id}/approve`, "POST", body);

// ---------- project setup ----------

export type Person = {
  id: string;
  name: string;
  email: string | null;
  phone: string | null;
  is_admin: boolean;
};

export type Member = {
  user_id: string;
  name: string;
  email: string | null;
  phone: string | null;
  role: string;
};

export type ProjectSettings = Project & { report_recipients: string[]; reminders: boolean };

export const createProject = (body: { name: string; location?: string }) =>
  send<Project>("/projects", "POST", body);
export const getProjectSettings = (id: string) => read<ProjectSettings>(`/projects/${id}/settings`);
export const updateProject = (
  id: string,
  body: Partial<Omit<ProjectSettings, "id">>,
) => send<ProjectSettings>(`/projects/${id}`, "PATCH", body);

export const listPeople = () => read<Person[]>("/users");
export const addPerson = (body: { name: string; email: string; phone?: string }) =>
  send<Person>("/users", "POST", body);
export const setPersonPhone = (id: string, phone: string) =>
  send<Person>(`/users/${id}`, "PATCH", { phone: phone || null });
export const listMembers = (projectId: string) => read<Member[]>(`/projects/${projectId}/members`);
export const setMember = (projectId: string, userId: string, role: string) =>
  send<Member>(`/projects/${projectId}/members/${userId}`, "PUT", { role });

export async function removeMember(projectId: string, userId: string): Promise<Result<null>> {
  try {
    const path = `/projects/${projectId}/members/${userId}`;
    await request(path, { method: "DELETE" }, (res) => res.text()); // 204: no JSON
    return { ok: true, data: null, source: "api" };
  } catch (e) {
    return fail(e);
  }
}

/** How much of the reference data is in, for the setup checklist. */
export async function getSetupCounts(
  projectId: string,
): Promise<{ documents: number; boq: number; plan: number; norms: number } | null> {
  const [documents, boq, plan, norms] = await Promise.all([
    listDocuments(projectId),
    read<{ items: number }>(`/projects/${projectId}/boq/summary`),
    read<unknown[]>(`/projects/${projectId}/plan`),
    read<unknown[]>(`/projects/${projectId}/norms`),
  ]);
  if (!documents.ok || !boq.ok || !plan.ok || !norms.ok) return null;
  return {
    documents: documents.data.length,
    boq: boq.data.items,
    plan: plan.data.length,
    norms: norms.data.length,
  };
}

export async function importSheet(
  projectId: string,
  kind: "plan" | "norms",
  file: File,
): Promise<Result<{ saved: number }>> {
  try {
    const form = new FormData();
    form.append("file", file);
    const data = await call<{ saved: number }>(`/projects/${projectId}/${kind}/import`, {
      method: "POST",
      raw: true,
      body: form,
    });
    return { ok: true, data, source: "api" };
  } catch (e) {
    return fail(e);
  }
}
