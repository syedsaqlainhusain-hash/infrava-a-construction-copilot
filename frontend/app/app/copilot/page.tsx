import type { Metadata } from "next";
import { Copilot } from "@/components/app/copilot";

export const metadata: Metadata = { title: "Copilot" };

export default function CopilotPage() {
  return <Copilot />;
}
