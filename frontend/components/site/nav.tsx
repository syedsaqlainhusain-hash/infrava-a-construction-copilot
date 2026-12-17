"use client";

import * as React from "react";
import Link from "next/link";
import { ArrowUpRight, Menu, X } from "lucide-react";
import { Logo } from "./logo";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const links = [
  { href: "#agents", label: "Agents" },
  { href: "#how", label: "How it works" },
  { href: "#trust", label: "Trust" },
  { href: "#pilot", label: "Pilot" },
];

export function SiteNav() {
  const [scrolled, setScrolled] = React.useState(false);
  const [open, setOpen] = React.useState(false);

  React.useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 12);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <header className="fixed inset-x-0 top-0 z-50 px-4 pt-3 sm:px-6">
      <nav
        className={cn(
          "mx-auto flex h-14 max-w-6xl items-center gap-6 rounded-full px-4 transition-all duration-500 ease-[var(--ease-out-soft)] sm:px-5",
          scrolled
            ? "glass border-paper/10 shadow-[0_20px_50px_-30px_rgba(0,0,0,0.95)]"
            : "border-transparent bg-transparent",
        )}
      >
        <Link href="/" className="focus-ring rounded-full">
          <Logo />
        </Link>

        <ul className="ml-2 hidden items-center gap-1 md:flex">
          {links.map((l) => (
            <li key={l.href}>
              <a
                href={l.href}
                className="focus-ring rounded-full px-3 py-2 text-[0.8125rem] text-dim transition-colors duration-200 hover:text-paper"
              >
                {l.label}
              </a>
            </li>
          ))}
        </ul>

        <div className="ml-auto flex items-center gap-2">
          <Link href="/app" className="hidden sm:block">
            <Button variant="ghost" size="sm">
              Sign in
            </Button>
          </Link>
          <Link href="/sign-up" className="hidden sm:block">
            <Button variant="secondary" size="sm">
              Try the demo
            </Button>
          </Link>
          <a href="#pilot" className="hidden sm:block">
            <Button size="sm">
              Book a pilot
              <ArrowUpRight />
            </Button>
          </a>
          <button
            onClick={() => setOpen((v) => !v)}
            aria-label={open ? "Close menu" : "Open menu"}
            aria-expanded={open}
            className="focus-ring grid size-9 place-items-center rounded-full text-dim hover:text-paper md:hidden"
          >
            {open ? <X className="size-5" /> : <Menu className="size-5" />}
          </button>
        </div>
      </nav>

      {open ? (
        <div className="glass mx-auto mt-2 max-w-6xl overflow-hidden rounded-2xl p-2 md:hidden">
          {links.map((l) => (
            <a
              key={l.href}
              href={l.href}
              onClick={() => setOpen(false)}
              className="block rounded-xl px-4 py-3 text-sm text-dim hover:bg-paper/5 hover:text-paper"
            >
              {l.label}
            </a>
          ))}
          <Link
            href="/sign-up"
            onClick={() => setOpen(false)}
            className="block rounded-xl px-4 py-3 text-sm text-brass-300 hover:bg-brass/10"
          >
            Try the demo
          </Link>
          <Link
            href="/app"
            onClick={() => setOpen(false)}
            className="block rounded-xl px-4 py-3 text-sm text-dim hover:bg-paper/5 hover:text-paper"
          >
            Sign in
          </Link>
        </div>
      ) : null}
    </header>
  );
}
