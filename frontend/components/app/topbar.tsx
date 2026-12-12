"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Menu, X, Bell, Search } from "lucide-react";
import { NAV } from "./nav-items";
import { SidebarContent } from "./sidebar";
import { ApiStatusBadge } from "./api-status";
import { usePendingCount } from "./pending-count";
import { Button } from "@/components/ui/button";

export function Topbar() {
  const pathname = usePathname();
  const [open, setOpen] = React.useState(false);
  const current = NAV.find((n) => n.href === pathname) ?? NAV[0];
  const pending = usePendingCount();

  return (
    <>
      <header className="glass sticky top-0 z-30 flex h-16 items-center gap-3 border-x-0 border-t-0 px-4 sm:px-6">
        <button
          onClick={() => setOpen(true)}
          aria-label="Open navigation"
          className="focus-ring grid size-9 shrink-0 place-items-center rounded-lg text-dim hover:text-paper lg:hidden"
        >
          <Menu className="size-5" />
        </button>

        <div className="min-w-0 flex-1">
          <h1 className="truncate font-display text-[0.9375rem] font-semibold text-paper">
            {current.label}
          </h1>
          <p className="truncate text-[0.75rem] text-faint">{current.hint}</p>
        </div>

        <div className="flex items-center gap-2">
          <button
            aria-label="Search"
            className="focus-ring hidden size-9 place-items-center rounded-lg text-faint hover:text-paper sm:grid"
          >
            <Search className="size-[1.0625rem]" />
          </button>
          <Link
            href="/app/approvals"
            aria-label="Approvals waiting"
            className="focus-ring relative grid size-9 place-items-center rounded-lg text-faint hover:text-paper"
          >
            <Bell className="size-[1.0625rem]" />
            {pending > 0 ? (
              <span className="absolute top-2 right-2 size-1.5 rounded-full bg-brass" />
            ) : null}
          </Link>
          <ApiStatusBadge className="hidden sm:inline-flex" />
          {pending > 0 ? (
            <Link href="/app/approvals" className="hidden md:block">
              <Button size="sm">Review {pending}</Button>
            </Link>
          ) : null}
        </div>
      </header>

      {open ? (
        <div className="fixed inset-0 z-50 lg:hidden">
          <button
            aria-label="Close navigation"
            onClick={() => setOpen(false)}
            className="absolute inset-0 bg-ink-990/80 backdrop-blur-sm"
          />
          <div className="absolute inset-y-0 left-0 w-[17rem] border-r border-line-soft bg-ink-900">
            <button
              onClick={() => setOpen(false)}
              aria-label="Close navigation"
              className="focus-ring absolute top-4 right-3 grid size-8 place-items-center rounded-lg text-faint hover:text-paper"
            >
              <X className="size-4" />
            </button>
            <SidebarContent onNavigate={() => setOpen(false)} />
          </div>
        </div>
      ) : null}
    </>
  );
}
