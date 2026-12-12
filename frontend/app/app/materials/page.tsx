import type { Metadata } from "next";
import { Materials } from "@/components/app/materials";

// This page renders inside the workspace session gate (components/app/session.tsx),
// which must ask the API who the signed-in user is before it shows anything. That
// check cannot be prefetched, so instant navigation is not achievable here and
// validating for it would only report a fact we already know.
export const instant = false;

export const metadata: Metadata = { title: "Materials" };

export default function MaterialsPage() {
  return <Materials />;
}
