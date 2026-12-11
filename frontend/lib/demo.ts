/**
 * Demo fixtures for the web app before the backend endpoints exist.
 *
 * Reconciliation figures here were computed from `EXAMPLE_NORMS` in
 * `backend/app/tools/materials.py` and hand-checked. The UI must label
 * anything from this file as demo data — never as a project's real numbers.
 */

import type { MaterialStock, ReconciliationRow, WorkDone } from "./api";

export const PROJECTS = [
  { id: "tower-b", name: "Riverside — Tower B", client: "Shreeji Developers", city: "Pune" },
  { id: "tower-a", name: "Riverside — Tower A", client: "Shreeji Developers", city: "Pune" },
  { id: "hosur-plant", name: "Hosur Plant — Phase 2", client: "Velmurugan EPC", city: "Hosur" },
];

export const CURRENT_USER = {
  name: "Ananya Rao",
  role: "Project Manager",
  initials: "AR",
};

/* ---------- material reconciliation ---------- */

export const DEMO_WORK: WorkDone[] = [
  { activity: "RCC_M25_m3", quantity: 142 },
  { activity: "PLASTER_12MM_m2", quantity: 310 },
  { activity: "BRICKWORK_230_m3", quantity: 24 },
];

export const DEMO_STOCK: MaterialStock[] = [
  { material: "cement_bags", opening: 180, received: 1200, closing: 125 },
  { material: "sand_m3", issued: 72.1 },
  { material: "aggregate_m3", issued: 115.1 },
  { material: "bricks_nos", issued: 12150 },
];

/** Precomputed by the backend's `reconcile()` for the inputs above. */
export const DEMO_RECONCILIATION: ReconciliationRow[] = [
  {
    material: "cement_bags",
    theoretical: 1198.2,
    actual: 1255,
    variance: 56.8,
    variance_pct: 4.74,
    status: "excess",
  },
  {
    material: "sand_m3",
    theoretical: 71.49,
    actual: 72.1,
    variance: 0.61,
    variance_pct: 0.85,
    status: "ok",
  },
  {
    material: "aggregate_m3",
    theoretical: 119.28,
    actual: 115.1,
    variance: -4.18,
    variance_pct: -3.5,
    status: "shortfall",
  },
  {
    material: "bricks_nos",
    theoretical: 12000,
    actual: 12150,
    variance: 150,
    variance_pct: 1.25,
    status: "ok",
  },
];

export const MATERIAL_LABELS: Record<string, { label: string; unit: string }> = {
  cement_bags: { label: "Cement", unit: "bags of 50 kg" },
  sand_m3: { label: "Sand", unit: "m³" },
  aggregate_m3: { label: "Aggregate", unit: "m³" },
  bricks_nos: { label: "Bricks", unit: "nos" },
  steel_mt: { label: "Steel", unit: "MT" },
};

export const ACTIVITY_LABELS: Record<string, string> = {
  RCC_M25_m3: "RCC M25 (m³)",
  BRICKWORK_230_m3: "Brickwork 230 mm (m³)",
  PLASTER_12MM_m2: "Plaster 12 mm (m²)",
};

/* ---------- approvals ---------- */

export type Approval = {
  id: string;
  kind: "Daily report" | "Variance flag" | "Procurement" | "Email";
  title: string;
  summary: string;
  raisedBy: string;
  waitingFor: string;
  severity: "routine" | "attention" | "urgent";
};

export const DEMO_APPROVALS: Approval[] = [
  {
    id: "apr-1",
    kind: "Daily report",
    title: "DPR · 10 Dec · Tower B",
    summary:
      "Drafted from 14 site messages and 3 voice notes. L7 slab cast 142 m³, plaster 310 m², 2 pours deferred to 11 Dec.",
    raisedBy: "Daily Site Report agent",
    waitingFor: "2 h 10 m",
    severity: "routine",
  },
  {
    id: "apr-2",
    kind: "Variance flag",
    title: "Cement +4.74% against work done",
    summary:
      "1,255 bags issued against 1,198.2 theoretical for 1–10 Dec. Beyond the ±3% tolerance for this project.",
    raisedBy: "Material Reconciliation agent",
    waitingFor: "35 m",
    severity: "attention",
  },
  {
    id: "apr-3",
    kind: "Procurement",
    title: "Reorder 8 mm stirrup steel · 2.4 MT",
    summary:
      "Stock covers 4 working days at the current pour rate. Draft enquiry to 3 approved vendors, nothing sent yet.",
    raisedBy: "Coordinator",
    waitingFor: "1 d 4 h",
    severity: "urgent",
  },
  {
    id: "apr-4",
    kind: "Email",
    title: "Reply to consultant RFI · beam B-412",
    summary:
      "Answer drafted with citation to structural spec Rev C, page 14, clause 5.2. Needs the design engineer's sign-off.",
    raisedBy: "Document Intelligence agent",
    waitingFor: "6 h",
    severity: "attention",
  },
];

/* ---------- documents ---------- */

export type Doc = {
  id: string;
  name: string;
  revision: string;
  kind: "Drawing" | "Specification" | "BOQ" | "Contract";
  pages: number;
  indexed: string;
};

export const DEMO_DOCS: Doc[] = [
  { id: "d1", name: "Structural GA — Tower B", revision: "Rev C", kind: "Drawing", pages: 48, indexed: "10 Dec" },
  { id: "d2", name: "Structural specification", revision: "Rev C", kind: "Specification", pages: 126, indexed: "10 Dec" },
  { id: "d3", name: "BOQ — Civil & finishes", revision: "v4", kind: "BOQ", pages: 31, indexed: "09 Dec" },
  { id: "d4", name: "Work order — civil package", revision: "Signed", kind: "Contract", pages: 22, indexed: "02 Dec" },
  { id: "d5", name: "Architectural floor plans L1–L14", revision: "Rev F", kind: "Drawing", pages: 64, indexed: "08 Dec" },
];

export type Citation = { doc: string; revision: string; page: number; clause?: string };

export const DEMO_ANSWER = {
  question: "What is the reinforcement for beam B-412?",
  answer:
    "Beam B-412 is 300 × 600 mm with 4 bars of 20 mm dia at the bottom, 2 bars of 16 mm dia at the top, and 8 mm dia two-legged stirrups at 150 mm centres, closing to 100 mm centres over a 900 mm length at each support.",
  citations: [
    { doc: "Structural GA — Tower B", revision: "Rev C", page: 14, clause: "Beam schedule" },
    { doc: "Structural specification", revision: "Rev C", page: 86, clause: "5.2" },
  ] as Citation[],
};

/* ---------- daily report ---------- */

export const DEMO_DPR = {
  date: "10 December 2026",
  project: "Riverside — Tower B",
  weather: "Clear, 31 °C · no rain stoppage",
  manpower: [
    { trade: "Mason", planned: 24, actual: 22 },
    { trade: "Bar bender", planned: 16, actual: 16 },
    { trade: "Carpenter", planned: 12, actual: 9 },
    { trade: "Helper", planned: 30, actual: 31 },
  ],
  progress: [
    { activity: "RCC M25 — L7 slab", unit: "m³", planned: 150, actual: 142 },
    { activity: "Plaster 12 mm — L4 internal", unit: "m²", planned: 280, actual: 310 },
    { activity: "Brickwork 230 mm — L5", unit: "m³", planned: 30, actual: 24 },
  ],
  issues: [
    "Carpenter shortage of 3 against plan; shuttering for L8 beams slipped by half a day.",
    "Aggregate delivery short by 4 m³ against challan — store keeper raised with vendor.",
  ],
  sources: [
    { at: "06:42", from: "Site engineer (voice, Hinglish)", text: "L7 slab cast ho gaya, 142 cube daala" },
    { at: "11:15", from: "Store keeper (photo)", text: "Challan #4471 — 40 m³ aggregate" },
    { at: "17:58", from: "Supervisor (text)", text: "Plaster L4 finished 310 sqm, brickwork 24 cube only" },
  ],
};

/* ---------- activity feed ---------- */

export const DEMO_FEED = [
  { at: "17:58", agent: "Daily Site Report", text: "DPR for 10 Dec drafted — waiting for approval", tone: "brass" as const },
  { at: "16:20", agent: "Material Reconciliation", text: "Cement variance +4.74% flagged for 1–10 Dec", tone: "rose" as const },
  { at: "14:05", agent: "Document Intelligence", text: "Answered RFI on beam B-412 with 2 citations", tone: "teal" as const },
  { at: "11:15", agent: "Coordinator", text: "Challan photo routed to material reconciliation", tone: "indigo" as const },
  { at: "09:30", agent: "Document Intelligence", text: "Structural spec Rev C indexed — 126 pages", tone: "teal" as const },
  { at: "06:42", agent: "Coordinator", text: "Voice note transcribed and classified as work done", tone: "indigo" as const },
];
