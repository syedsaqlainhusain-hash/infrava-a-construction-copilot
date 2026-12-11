import type { Metadata } from "next";
import { Sidebar } from "@/components/app/sidebar";
import { Topbar } from "@/components/app/topbar";
import { ApiStatusProvider } from "@/components/app/api-status";

export const metadata: Metadata = {
  title: "Workspace",
  description: "Infrava workspace: copilot, documents, daily reports, materials and approvals.",
};

export default function AppLayout({ children }: LayoutProps<"/app">) {
  return (
    <ApiStatusProvider>
      <div className="relative flex min-h-screen flex-1 flex-col">
        <div
          aria-hidden
          className="pointer-events-none fixed inset-0 bg-[radial-gradient(90%_55%_at_82%_-10%,color-mix(in_oklab,var(--indigo-600)_13%,transparent),transparent_60%),radial-gradient(70%_50%_at_8%_105%,color-mix(in_oklab,var(--brass-600)_11%,transparent),transparent_62%)]"
        />
        <Sidebar />
        <div className="relative flex min-h-screen flex-1 flex-col lg:pl-[17rem]">
          <Topbar />
          <main className="flex-1 px-4 py-6 sm:px-6 sm:py-8">
            <div className="mx-auto w-full max-w-6xl">{children}</div>
          </main>
        </div>
      </div>
    </ApiStatusProvider>
  );
}
