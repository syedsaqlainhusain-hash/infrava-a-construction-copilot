"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { ChevronsUpDown, Check, ExternalLink } from "lucide-react";
import { Logo } from "@/components/site/logo";
import { NAV } from "./nav-items";
import { PROJECTS, CURRENT_USER } from "@/lib/demo";
import { cn } from "@/lib/utils";

export function ProjectSwitcher() {
  const [open, setOpen] = React.useState(false);
  const [active, setActive] = React.useState(PROJECTS[0]);
  const ref = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  return (
    <div ref={ref} className="relative">
      <button
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        className="focus-ring flex w-full items-center gap-3 rounded-xl border border-line-soft bg-ink-900/60 p-2.5 text-left transition-colors hover:border-line hover:bg-surface-2"
      >
        <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-gradient-to-br from-indigo to-teal-600 text-[0.6875rem] font-semibold text-ink-950">
          {active.name.slice(0, 2).toUpperCase()}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-[0.8125rem] font-medium text-paper">
            {active.name}
          </span>
          <span className="block truncate text-[0.6875rem] text-faint">
            {active.client} · {active.city}
          </span>
        </span>
        <ChevronsUpDown className="size-3.5 shrink-0 text-faint" />
      </button>

      {open ? (
        <div className="glass absolute top-full left-0 z-30 mt-2 w-full overflow-hidden rounded-xl p-1 shadow-[0_24px_60px_-28px_rgba(0,0,0,0.95)]">
          {PROJECTS.map((p) => (
            <button
              key={p.id}
              onClick={() => {
                setActive(p);
                setOpen(false);
              }}
              className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[0.8125rem] text-dim hover:bg-paper/5 hover:text-paper"
            >
              <span className="min-w-0 flex-1 truncate">{p.name}</span>
              {p.id === active.id ? <Check className="size-3.5 text-brass" /> : null}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

export function SidebarContent({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();

  return (
    <div className="flex h-full flex-col gap-6 p-4">
      <Link href="/" className="focus-ring rounded-full px-1">
        <Logo />
      </Link>

      <ProjectSwitcher />

      <nav className="flex-1">
        <ul className="space-y-1">
          {NAV.map((item) => {
            const active = pathname === item.href;
            return (
              <li key={item.href}>
                <Link
                  href={item.href}
                  onClick={onNavigate}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "focus-ring group relative flex items-center gap-3 rounded-xl px-3 py-2.5 text-[0.875rem] transition-all duration-300",
                    active
                      ? "bg-gradient-to-r from-brass/[0.16] to-transparent text-paper"
                      : "text-dim hover:bg-paper/[0.04] hover:text-paper",
                  )}
                >
                  {active ? (
                    <span className="absolute top-1/2 left-0 h-5 w-[2px] -translate-y-1/2 rounded-full bg-brass" />
                  ) : null}
                  <item.icon
                    className={cn(
                      "size-[1.0625rem] shrink-0 transition-colors",
                      active ? "text-brass" : "text-faint group-hover:text-dim",
                    )}
                  />
                  <span className="flex-1 truncate">{item.label}</span>
                  {item.badge ? (
                    <span className="tabular rounded-full bg-brass/15 px-1.5 py-0.5 text-[0.6875rem] text-brass-300">
                      {item.badge}
                    </span>
                  ) : null}
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>

      <div className="space-y-3 border-t border-line-soft pt-4">
        <a
          href="http://localhost:8000/docs"
          target="_blank"
          rel="noreferrer"
          className="focus-ring flex items-center gap-2 rounded-lg px-3 py-2 text-[0.75rem] text-faint transition-colors hover:text-dim"
        >
          <ExternalLink className="size-3.5" />
          API docs
        </a>
        <div className="flex items-center gap-3 rounded-xl px-2 py-1.5">
          <span className="grid size-8 shrink-0 place-items-center rounded-full bg-surface-3 text-[0.6875rem] font-semibold text-dim">
            {CURRENT_USER.initials}
          </span>
          <span className="min-w-0">
            <span className="block truncate text-[0.8125rem] text-paper">{CURRENT_USER.name}</span>
            <span className="block truncate text-[0.6875rem] text-faint">{CURRENT_USER.role}</span>
          </span>
        </div>
      </div>
    </div>
  );
}

export function Sidebar() {
  return (
    <aside className="fixed inset-y-0 left-0 hidden w-[17rem] border-r border-line-soft bg-ink-900/40 lg:block">
      <SidebarContent />
    </aside>
  );
}
