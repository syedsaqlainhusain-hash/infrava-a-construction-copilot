import Link from "next/link";
import { Logo } from "./logo";

// Static so the page can be prerendered: reading the clock during render
// makes the output non-deterministic. Bump it when the year turns.
const COPYRIGHT_YEAR = 2026;

const groups = [
  {
    title: "Product",
    links: [
      { label: "Agents", href: "#agents" },
      { label: "How it works", href: "#how" },
      { label: "Trust", href: "#trust" },
      { label: "Open the app", href: "/app" },
    ],
  },
  {
    title: "Company",
    links: [
      { label: "Pilot cohort", href: "#pilot" },
      { label: "Careers", href: "#pilot" },
      { label: "Contact", href: "#pilot" },
    ],
  },
];

export function SiteFooter() {
  return (
    <footer className="relative border-t border-line-soft">
      <div className="mx-auto max-w-6xl px-5 py-14 sm:px-6">
        <div className="grid gap-10 sm:grid-cols-[1.4fr_1fr_1fr]">
          <div>
            <Logo />
            <p className="mt-4 max-w-xs text-[0.875rem] leading-relaxed text-faint">
              An agentic AI copilot for construction companies. Built for Indian sites, in SI units
              and INR, in the language your site actually speaks.
            </p>
          </div>

          {groups.map((g) => (
            <nav key={g.title}>
              <h3 className="text-[0.6875rem] font-semibold tracking-[0.14em] text-dim uppercase">
                {g.title}
              </h3>
              <ul className="mt-4 space-y-2.5">
                {g.links.map((l) => (
                  <li key={l.label}>
                    <Link
                      href={l.href}
                      className="focus-ring rounded text-[0.875rem] text-faint transition-colors hover:text-paper"
                    >
                      {l.label}
                    </Link>
                  </li>
                ))}
              </ul>
            </nav>
          ))}
        </div>

        <div className="mt-12 flex flex-col gap-3 border-t border-line-soft pt-6 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-[0.75rem] text-faint">
            © {COPYRIGHT_YEAR} Infrava. Every site, under control.
          </p>
          <p className="text-[0.75rem] text-faint">
            Pre-release. Figures shown on this page are illustrative.
          </p>
        </div>
      </div>
    </footer>
  );
}
