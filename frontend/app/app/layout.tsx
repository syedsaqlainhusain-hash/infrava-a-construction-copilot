import type { Metadata } from "next";
import { Sidebar } from "@/components/app/sidebar";
import { Topbar } from "@/components/app/topbar";
import { DemoBanner } from "@/components/app/demo-banner";
import { ApiStatusProvider } from "@/components/app/api-status";
import { RequireSession, SessionProvider } from "@/components/app/session";
import { PendingCountProvider } from "@/components/app/pending-count";

export const metadata: Metadata = {
  title: "Workspace",
  description:
    "Infrava workspace: copilot, documents, daily reports, materials and approvals.",
};

// Navigating into the workspace is not instant, and saying so is honest rather
// than a workaround: the first render has to ask the API whether the session is
// still valid, and the answer cannot be prefetched or cached — that is the
// point of checking it. `cacheComponents` is on, so without this declaration
// Next drops the segment from rendering and reports that it could not validate
// instant navigation. Pages below may still be instant on their own.
export const instant = false;

export default function AppLayout({ children }: LayoutProps<"/app">) {
  return (
    <ApiStatusProvider>
      <SessionProvider>
        <RequireSession>
          <PendingCountProvider>
            <div className="relative flex min-h-screen flex-1 flex-col">
              <div
                aria-hidden
                className="pointer-events-none fixed inset-0 bg-[radial-gradient(90%_55%_at_82%_-10%,color-mix(in_oklab,var(--indigo-600)_13%,transparent),transparent_60%),radial-gradient(70%_50%_at_8%_105%,color-mix(in_oklab,var(--brass-600)_11%,transparent),transparent_62%)]"
              />
              <Sidebar />
              <div className="relative flex min-h-screen flex-1 flex-col lg:pl-[17rem]">
                <Topbar />
                <DemoBanner />
                <main className="flex-1 px-4 py-6 sm:px-6 sm:py-8">
                  <div className="mx-auto w-full max-w-6xl">{children}</div>
                </main>
              </div>
            </div>
          </PendingCountProvider>
        </RequireSession>
      </SessionProvider>
    </ApiStatusProvider>
  );
}
