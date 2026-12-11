import type { Metadata } from "next";
import { Materials } from "@/components/app/materials";

export const metadata: Metadata = { title: "Materials" };

export default function MaterialsPage() {
  return <Materials />;
}
