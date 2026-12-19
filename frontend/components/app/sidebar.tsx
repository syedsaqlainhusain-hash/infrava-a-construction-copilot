"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { ChevronsUpDown, Check, ExternalLink, LogOut } from "lucide-react";
import { Logo } from "@/components/site/logo";
import { NAV } from "./nav-items";
import { useSession } from "./session";
import { usePendingCount } from "./pending-count";
import { API_URL } from "@/lib/api";
import { cn } from "@/lib/utils";

/** "Riverside - Tower B" -> "RT"; a single word -> its first two letters. */
function initials(name: string) {
  const words = name.split(/[^A-Za-z0-9]+/).filter(Boolean);
  if (words.length >= 2) return (words[0][0] + words[1][0]).toUpperCase();
  return name.slice(0, 2).toUpperCase();
}

export function ProjectSwitcher() {
  const { projects, project, selectProject } = useSession();
  const [open, setOpen] = React.useState(false);
  const ref = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  if (!project) {
    return (
      <div className="rounded-xl border border-line-soft bg-ink-900/60 p-2.5 text-[0.75rem] text-faint">
        {projects.length === 0 ? (
          <Link href="/app/setup" className="focus-ring rounded text-brass-300 hover:text-paper">
            Add your first project
          </Link>
        ) : (
          "Loading projects…"
        )}
      </div>
    );
  }

  const subtitle = [project.client, project.location]
    .filter(Boolean)
    .join(" · ");

  return (
    <div ref={ref} className="relative">
      <button
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-label="Switch project"
        className="focus-ring flex w-full items-center gap-3 rounded-xl border border-line-soft bg-ink-900/60 p-2.5 text-left transition-colors hover:border-line hover:bg-surface-2"
      >
        <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-gradient-to-br from-indigo to-teal-600 text-[0.6875rem] font-semibold text-ink-950">
          {initials(project.name)}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-[0.8125rem] font-medium text-paper">
            {project.name}
          </span>
          <span className="block truncate text-[0.6875rem] text-faint">
            {subtitle || "No client or location recorded"}
          </span>
        </span>
        <ChevronsUpDown className="size-3.5 shrink-0 text-faint" />
      </button>

      {open ? (
        <div className="glass absolute top-full left-0 z-30 mt-2 w-full overflow-hidden rounded-xl p-1 shadow-[0_24px_60px_-28px_rgba(0,0,0,0.95)]">
          {projects.map((p) => (
            <button
              key={p.id}
              onClick={() => {
                selectProject(p.id);
                setOpen(false);
              }}
              className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-[0.8125rem] text-dim hover:bg-paper/5 hover:text-paper"
            >
              <span className="min-w-0 flex-1 truncate">{p.name}</span>
              {p.id === project.id ? (
                <Check className="size-3.5 text-brass" />
              ) : null}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

export function SidebarContent({ onNavigate }: { onNavigate?: () => void }) {
  const pathname = usePathname();
  const { me, signOut } = useSession();
  const pending = usePendingCount();

  return (
    <div className="flex h-full flex-col gap-6 p-4">
      <Link href="/" className="focus-ring rounded-full px-1">
        <Logo />
      </Link>

      <ProjectSwitcher />

      <nav className="flex-1">
        <ul className="space-y-1">
          {NAV.filter((i) => !i.ownerOnly || me?.is_platform_owner).map((item) => {
            const active = pathname === item.href;
            // The only counted badge is the approval queue, and the count is
            // the backend's, not a fixture.
            const badge =
              item.href === "/app/approvals" && pending > 0
                ? String(pending)
                : null;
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
                  {badge ? (
                    <span className="tabular rounded-full bg-brass/15 px-1.5 py-0.5 text-[0.6875rem] text-brass-300">
                      {badge}
                    </span>
                  ) : null}
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>

      <div className="space-y-3 border-t border-line-soft pt-4">
        {process.env.NODE_ENV === "development" ? (
          <a
            href={`${API_URL}/docs`}
            target="_blank"
            rel="noreferrer"
            className="focus-ring flex items-center gap-2 rounded-lg px-3 py-2 text-[0.75rem] text-faint transition-colors hover:text-dim"
          >
            <ExternalLink className="size-3.5" />
            API docs
          </a>
        ) : null}
        <div className="flex items-center gap-3 rounded-xl px-2 py-1.5">
          <span className="grid size-8 shrink-0 place-items-center rounded-full bg-surface-3 text-[0.6875rem] font-semibold text-dim">
            {me ? initials(me.name) : "··"}
          </span>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-[0.8125rem] text-paper">
              {me?.name ?? "—"}
            </span>
            <span className="block truncate text-[0.6875rem] text-faint" title={me?.email ?? ""}>
              {me?.company || me?.email || ""}
            </span>
          </span>
          <button
            onClick={signOut}
            aria-label="Sign out"
            title="Sign out"
            className="focus-ring grid size-8 shrink-0 place-items-center rounded-lg text-faint transition-colors hover:text-paper"
          >
            <LogOut className="size-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
}

export function Sidebar() {
  return (
    // z-20 matters: the content column beside this is `relative`, comes later
    // in the DOM and would otherwise paint over the sidebar and swallow every
    // click on it -- its `pl-[17rem]` only moves the content, not the box. The
    // topbar stays above at z-30 and the mobile drawer at z-50.
    <aside className="fixed inset-y-0 left-0 z-20 hidden w-[17rem] border-r border-line-soft bg-ink-900/40 lg:block">
      <SidebarContent />
    </aside>
  );
}
