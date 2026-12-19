import type { Metadata } from "next";
import { Pilots } from "@/components/app/pilots";

// Renders inside the workspace session gate; see app/app/approvals/page.tsx.
export const instant = false;

export const metadata: Metadata = { title: "Pilot requests" };

export default function PilotsPage() {
  return <Pilots />;
}
