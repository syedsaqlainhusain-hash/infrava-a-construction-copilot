import { Suspense } from "react";
import type { Metadata } from "next";
import { Reports } from "@/components/app/reports";

// This page renders inside the workspace session gate (components/app/session.tsx),
// which must ask the API who the signed-in user is before it shows anything. That
// check cannot be prefetched, so instant navigation is not achievable here and
// validating for it would only report a fact we already know.
export const instant = false;

export const metadata: Metadata = { title: "Daily reports" };

export default function ReportsPage() {
  // Reports reads ?day= from the address, which is only known in the browser.
  return (
    <Suspense>
      <Reports />
    </Suspense>
  );
}
