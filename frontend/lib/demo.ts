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
