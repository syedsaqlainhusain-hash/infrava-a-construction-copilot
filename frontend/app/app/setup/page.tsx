import type { Metadata } from "next";
import { Setup } from "@/components/app/setup";

// Renders inside the workspace session gate; see app/app/approvals/page.tsx.
export const instant = false;

export const metadata: Metadata = { title: "Project setup" };

export default function SetupPage() {
  return <Setup />;
}
